#!/usr/bin/env python3
"""Build vertical Twitch Shorts with streamer PiP and Russian speech subtitles."""
import json
import re
import subprocess
import textwrap
from pathlib import Path

import imageio_ffmpeg
from faster_whisper import WhisperModel

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
URL = "https://www.twitch.tv/videos/2945953946"
OUT = Path("out")
WORK = Path("work")
SUBS = OUT / "subtitles"

SECTIONS = [
    ("moment_01", 1 * 3600 + 23 * 60, 1 * 3600 + 23 * 60 + 15),
    ("moment_02", 1 * 3600 + 23 * 60 + 40, 1 * 3600 + 23 * 60 + 45),
    ("moment_03", 1 * 3600 + 24 * 60 + 40, 1 * 3600 + 24 * 60 + 55),
]

# Reference crop measured on the full source frame (1728x992):
# streamer webcam in the upper-right of the original broadcast.
WEBCAM_REFERENCE = {"frame_w": 1728, "frame_h": 992,
                    "x": 1380, "y": 325, "w": 348, "h": 170}

FONT_DIR = "/usr/share/fonts/truetype/dejavu"
FONT_NAME = "DejaVu Sans"
SUBTITLE_STYLE = (
    "Style: Default,DejaVu Sans,62,&H00FFFFFF,&H0000FFFF,&H00101010,"
    "&H00000000,-1,0,0,0,100,100,0,0,1,5,2,2,70,70,410,1"
)

def run(args):
    print("$ " + " ".join(map(str, args)), flush=True)
    subprocess.run(args, check=True)

def find_media(stem):
    found = sorted(WORK.glob(stem + ".*"))
    found = [p for p in found if p.suffix.lower() in {".mp4", ".mkv", ".webm"}]
    if not found:
        raise RuntimeError(f"Downloaded segment not found: {stem}")
    return found[0]

def download(name, start, end):
    template = WORK / (name + ".%(ext)s")
    run([
        "yt-dlp", "--ffmpeg-location", FFMPEG, "--no-warnings", "--no-playlist",
        "--retries", "6", "--fragment-retries", "6", "--concurrent-fragments", "4",
        "--download-sections", f"*{start}-{end}", "--force-keyframes-at-cuts",
        "-f", "bv*+ba/b", "--merge-output-format", "mp4",
        "-o", str(template), URL
    ])
    return find_media(name)

def probe_dimensions(src):
    result = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(src), "-f", "null", "-"],
        capture_output=True, text=True
    )
    text = result.stderr
    matches = re.findall(r"Video:.*?(\d{3,5})x(\d{3,5})", text)
    if not matches:
        raise RuntimeError(f"Could not determine source video dimensions for {src}")
    return tuple(map(int, matches[-1]))

def webcam_crop(src):
    frame_w, frame_h = probe_dimensions(src)
    ref = WEBCAM_REFERENCE
    sx, sy = frame_w / ref["frame_w"], frame_h / ref["frame_h"]
    x = round(ref["x"] * sx)
    y = round(ref["y"] * sy)
    w = round(ref["w"] * sx)
    h = round(ref["h"] * sy)
    x = max(0, min(frame_w - 2, x))
    y = max(0, min(frame_h - 2, y))
    w = max(2, min(frame_w - x, w))
    h = max(2, min(frame_h - y, h))
    return frame_w, frame_h, x, y, w, h

def word_text(words):
    result = ""
    for item in words:
        token = item["text"].strip()
        if not token:
            continue
        if not result or token[0] in ".,!?;:%)]}»":
            result += token
        else:
            result += " " + token
    return result.strip()

def correct_caption_text(text):
    corrections = [
        (r"\bтройгрышную\b", "проигрышную"),
        (r"\bбранан\b", "Братан"),
        (r"\bранан\b", "Братан"),
        (r"\bкто\s*-\s*то\b", "кто-то"),
        (r"\bНе поверишь\.", "Не поверишь?"),
        (r"\bзолупа\b", "залупа"),
    ]
    for pattern, replacement in corrections:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text

def make_caption_groups(words, clip_duration):
    groups = []
    current = []
    for item in words:
        if item["end"] <= 0 or item["start"] >= clip_duration:
            continue
        token = item["text"].strip()
        if not token:
            continue
        candidate = current + [item]
        candidate_text = word_text(candidate)
        gap = item["start"] - current[-1]["end"] if current else 0
        duration = item["end"] - current[0]["start"] if current else 0
        should_flush = bool(current) and (
            gap > 0.55 or len(candidate) > 7 or len(candidate_text) > 46
            or duration > 3.3
        )
        if should_flush:
            connector = current[-1]["text"].strip(" ,.!?:;").lower() if current else ""
            if len(current) > 1 and connector in {"и", "а", "но", "что", "как", "на", "в", "с", "по", "за", "из", "то", "к"}:
                carry = current.pop()
                groups.append(current)
                current = [carry, item]
            else:
                groups.append(current)
                current = [item]
        else:
            current = candidate
        if token.endswith((".", "!", "?", "…")) and len(current) >= 2:
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    captions = []
    for group in groups:
        text = correct_caption_text(word_text(group))
        if not text:
            continue
        start = max(0.0, group[0]["start"])
        end = min(float(clip_duration), group[-1]["end"])
        if end - start < 0.45:
            end = min(float(clip_duration), start + 0.65)
        if end > start:
            captions.append({"start": start, "end": end, "text": text})
    return captions

def transcribe_sources(raw):
    print("Loading faster-whisper small model (CPU int8)", flush=True)
    model = WhisperModel("small", device="cpu", compute_type="int8")
    all_captions = {}
    languages = {}
    for name, src in raw.items():
        print(f"Transcribing {name}", flush=True)
        segments, info = model.transcribe(
            str(src), language="ru", beam_size=5, word_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            no_speech_threshold=0.6, log_prob_threshold=-1.0,
            compression_ratio_threshold=2.4,
            condition_on_previous_text=False
        )
        words = []
        fallback = []
        for segment in segments:
            if getattr(segment, "no_speech_prob", 0.0) > 0.6:
                continue
            fallback.append({
                "start": float(segment.start),
                "end": float(segment.end),
                "text": segment.text.strip()
            })
            if segment.words:
                for word in segment.words:
                    if word.word.strip() and getattr(word, "probability", 1.0) >= 0.20:
                        words.append({
                            "start": float(word.start),
                            "end": float(word.end),
                            "text": word.word
                        })
        if not words:
            words = fallback
        duration = SECTIONS[[s[0] for s in SECTIONS].index(name)][2] - SECTIONS[[s[0] for s in SECTIONS].index(name)][1]
        captions = make_caption_groups(words, duration)
        all_captions[name] = captions
        languages[name] = getattr(info, "language", "unknown")
        print(
            f"{name}: language={languages[name]}, words={len(words)}, "
            f"caption blocks={len(captions)}",
            flush=True
        )
    return all_captions, languages

def ass_time(seconds):
    total_cs = max(0, int(round(seconds * 100)))
    hours, rem = divmod(total_cs, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"

def ass_escape(text):
    # Keep ASS control sequences such as \\N intact; only escape override braces.
    return text.replace("{", "\\{").replace("}", "\\}")

def write_ass(path, captions, clip_start, clip_end):
    lines = [
        "[Script Info]",
        "Title: Twitch Shorts captions",
        "ScriptType: v4.00+",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        SUBTITLE_STYLE,
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    ]
    for caption in captions:
        start = max(clip_start, caption["start"])
        end = min(clip_end, caption["end"])
        if end <= start:
            continue
        local_start = start - clip_start
        local_end = end - clip_start
        wrapped = textwrap.fill(caption["text"], width=28, break_long_words=False)
        wrapped = wrapped.replace("\n", r"\N")
        lines.append(
            f"Dialogue: 0,{ass_time(local_start)},{ass_time(local_end)},"
            f"Default,,0,0,0,,{ass_escape(wrapped)}"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

def write_srt(path, captions, clip_start, clip_end):
    def srt_time(seconds):
        ms = max(0, int(round(seconds * 1000)))
        hours, rem = divmod(ms, 3600000)
        minutes, rem = divmod(rem, 60000)
        secs, millis = divmod(rem, 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"
    out = []
    index = 1
    for caption in captions:
        start = max(clip_start, caption["start"])
        end = min(clip_end, caption["end"])
        if end <= start:
            continue
        out.extend([
            str(index),
            f"{srt_time(start - clip_start)} --> {srt_time(end - clip_start)}",
            textwrap.fill(caption["text"], width=36),
            ""
        ])
        index += 1
    path.write_text("\n".join(out), encoding="utf-8")

def ass_filter(path):
    safe = str(path.resolve()).replace("\\", "\\\\").replace(":", "\\:")
    return f"ass=filename='{safe}':fontsdir='{FONT_DIR}'"

def render_gameplay_with_webcam(src, dest, duration, ass_path, panel):
    frame_w, frame_h, cam_x, cam_y, cam_w, cam_h = panel
    # True 9:16 crop-to-fill for the game, plus a separate clean streamer webcam
    # inset. The streamer is no longer lost outside the center crop.
    game_crop_w = int(frame_h * 9 / 16) // 2 * 2
    game_x = max(0, min(frame_w - game_crop_w, (frame_w - game_crop_w) // 2))
    card_w = 720
    card_h = max(2, round(card_w * cam_h / cam_w))
    border = 8
    card_x = (1080 - (card_w + border * 2)) // 2
    card_y = 205
    graph = (
        f"[0:v]crop={game_crop_w}:{frame_h}:{game_x}:0,"
        "scale=1080:1920:flags=lanczos,setsar=1[game];"
        f"[0:v]crop={cam_w}:{cam_h}:{cam_x}:{cam_y},"
        f"scale={card_w}:{card_h}:flags=lanczos,"
        f"pad={card_w + border*2}:{card_h + border*2}:{border}:{border}:color=white[cam];"
        f"[game][cam]overlay={card_x}:{card_y}:shortest=1[composite];"
        f"[composite]{ass_filter(ass_path)}[v]"
    )
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(src), "-t", str(duration),
        "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-movflags", "+faststart", "-shortest", str(dest)
    ])

def render_webcam_focus(src, dest, ass_path, panel):
    _, _, cam_x, cam_y, cam_w, cam_h = panel
    # Show the complete webcam panel, preserving its original aspect ratio.
    # Dark canvas is intentional: no destructive portrait crop or stretching.
    graph = (
        f"[0:v]crop={cam_w}:{cam_h}:{cam_x}:{cam_y},"
        "scale=1080:-2:flags=lanczos,setsar=1,"
        "pad=1080:1920:0:(oh-ih)/2:color=0x101216[cam];"
        f"[cam]{ass_filter(ass_path)}[v]"
    )
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-ss", "10", "-i", str(src), "-t", "5",
        "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-af", "bass=g=12:f=75:w=0.8,alimiter=limit=0.94",
        "-movflags", "+faststart", "-shortest", str(dest)
    ])

def concat(files, dest):
    listing = WORK / (dest.stem + "_concat.txt")
    listing.write_text(
        "".join(f"file '{Path(f).resolve().as_posix()}'\n" for f in files),
        encoding="utf-8"
    )
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", str(dest)
    ])

def make_preview(src, dest, vf, seek):
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-ss", str(seek), "-i", str(src), "-frames:v", "1",
        "-vf", vf, str(dest)
    ])

def main():
    OUT.mkdir(exist_ok=True, parents=True)
    WORK.mkdir(exist_ok=True, parents=True)
    SUBS.mkdir(exist_ok=True, parents=True)
    previews = OUT / "previews"
    previews.mkdir(exist_ok=True)

    raw = {}
    for name, start, end in SECTIONS:
        print(f"Downloading {name}: {start}-{end}s", flush=True)
        raw[name] = download(name, start, end)

    captions, languages = transcribe_sources(raw)

    ass_files = {}
    for name, _, _ in SECTIONS:
        ass_files[name] = SUBS / f"{name}.ass"
        write_ass(ass_files[name], captions[name], 0, next(
            end - start for n, start, end in SECTIONS if n == name
        ))
        write_srt(SUBS / f"{name}.srt", captions[name], 0, next(
            end - start for n, start, end in SECTIONS if n == name
        ))

    clip1 = OUT / "01_1-23-00_to_1-23-15.mp4"
    clip2 = OUT / "02_1-23-40_to_1-23-45.mp4"
    clip3 = OUT / "03_1-24-40_to_1-24-55_webcam_bass.mp4"
    clip3a = WORK / "moment_03_first10_vertical.mp4"
    clip3b = WORK / "moment_03_last5_streamer_webcam_bass.mp4"

    panel = webcam_crop(raw["moment_01"])
    print(f"Streamer webcam panel: {panel}", flush=True)

    print("Rendering first clip: vertical gameplay + streamer webcam + subtitles", flush=True)
    render_gameplay_with_webcam(raw["moment_01"], clip1, 15, ass_files["moment_01"], panel)
    print("Rendering second clip: vertical gameplay + streamer webcam + subtitles", flush=True)
    render_gameplay_with_webcam(raw["moment_02"], clip2, 5, ass_files["moment_02"], panel)

    ass3_first = SUBS / "moment_03_first10.ass"
    ass3_last = SUBS / "moment_03_last5.ass"
    write_ass(ass3_first, captions["moment_03"], 0, 10)
    write_srt(SUBS / "moment_03_first10.srt", captions["moment_03"], 0, 10)
    write_ass(ass3_last, captions["moment_03"], 10, 15)
    write_srt(SUBS / "moment_03_last5.srt", captions["moment_03"], 10, 15)

    print("Rendering third clip first 10 seconds: gameplay + streamer inset + subtitles", flush=True)
    render_gameplay_with_webcam(raw["moment_03"], clip3a, 10, ass3_first, webcam_crop(raw["moment_03"]))
    print("Rendering final 5 seconds: full streamer webcam panel + bass + subtitles", flush=True)
    render_webcam_focus(raw["moment_03"], clip3b, ass3_last, webcam_crop(raw["moment_03"]))
    concat([clip3a, clip3b], clip3)

    montage = OUT / "04_combined_35s_montage.mp4"
    concat([clip1, clip2, clip3], montage)

    frame_w, frame_h, cam_x, cam_y, cam_w, cam_h = panel
    preview_vf = (
        f"crop={int(frame_h*9/16)//2*2}:{frame_h}:"
        f"{max(0,(frame_w-int(frame_h*9/16)//2*2)//2)}:0,"
        "scale=720:1280:flags=lanczos"
    )
    make_preview(raw["moment_01"], previews / "gameplay_base_crop.png", preview_vf, 5)
    make_preview(
        raw["moment_01"], previews / "streamer_webcam_panel.png",
        f"crop={cam_w}:{cam_h}:{cam_x}:{cam_y},scale=720:-2:flags=lanczos", 5
    )
    make_preview(clip1, previews / "clip1_with_subtitles_and_webcam.png", "scale=540:960", 5)
    make_preview(clip3, previews / "clip3_with_subtitles.png", "scale=540:960", 12)

    manifest = {
        "source": URL,
        "format": "1080x1920, 9:16, H.264/AAC, 30 fps",
        "framing": "vertical crop-to-fill gameplay with a separate streamer webcam inset",
        "webcam_panel_crop": {
            "reference_frame": [1728, 992],
            "source_crop": [cam_x, cam_y, cam_w, cam_h],
            "layout": "720px-wide inset centered near top of vertical frame"
        },
        "subtitles": {
            "engine": "faster-whisper small, automatic language detection",
            "language_by_clip": languages,
            "style": "bold white, dark outline, bottom-center safe zone, max two lines",
            "burned_in": True,
            "sidecar_files": "SRT and ASS included in out/subtitles/"
        },
        "audio_effect": "bass +12 dB at 75 Hz with limiter on 01:24:50-01:24:55 only",
        "files": [
            clip1.name, clip2.name, clip3.name, montage.name
        ]
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("DONE: Shorts rendered with streamer webcam and speech-synced subtitles", flush=True)

if __name__ == "__main__":
    main()
