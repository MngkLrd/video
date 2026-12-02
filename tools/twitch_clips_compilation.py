#!/usr/bin/env python3
"""Turn three public Twitch clips into one vertical Russian-subtitled Shorts compilation."""
import json
import math
import re
import subprocess
import textwrap
import wave
from array import array
from pathlib import Path

import imageio_ffmpeg
from faster_whisper import WhisperModel

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
OUT = Path("out_clips")
WORK = Path("work_clips")
SUBS = OUT / "subtitles"
PREVIEWS = OUT / "previews"

CLIPS = [
    ("clip_01", "https://www.twitch.tv/strogo/clip/PlayfulBoredPastaANELE-PTflMKKCjkGxb2oF"),
    ("clip_02", "https://www.twitch.tv/strogo/clip/AltruisticWildFlamingoNinjaGrumpy-E0DxVz4cnOafeSTs"),
    ("clip_03", "https://www.twitch.tv/strogo/clip/ZanyFlaccidTaroCoolCat-hChIj0YE9bIXQPwU"),
]

# Streamer webcam location from the previously approved Strogo VOD layout.
# Stored as proportions so it scales to the downloaded clip resolution.
WEBCAM_REFERENCE = {"frame_w": 1728, "frame_h": 992, "x": 1380, "y": 325, "w": 348, "h": 170}
FONT_DIR = "/usr/share/fonts/truetype/dejavu"
SUBTITLE_STYLE = (
    "Style: Default,DejaVu Sans,62,&H00FFFFFF,&H0000FFFF,&H00101010,"
    "&H00000000,-1,0,0,0,100,100,0,0,1,5,2,2,70,70,560,1"
)
PROFANITY_PREFIXES = (
    "бляд", "блять", "бля", "залуп", "золуп", "хуй", "хуя", "хуе", "хуё",
    "пизд", "еб", "ёб", "наху", "заеб", "сука", "суки", "суку", "суке",
    "сукой", "суч"
)

def run(args):
    print("$ " + " ".join(map(str, args)), flush=True)
    subprocess.run(args, check=True)

def find_media(stem):
    found = sorted(WORK.glob(stem + ".*"))
    found = [p for p in found if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
    if not found:
        raise RuntimeError(f"Downloaded Twitch clip not found: {stem}")
    return found[0]

def download_clip(name, url):
    template = WORK / (name + ".%(ext)s")
    run([
        "yt-dlp", "--ffmpeg-location", FFMPEG, "--no-warnings", "--no-playlist",
        "--retries", "6", "--fragment-retries", "6", "--concurrent-fragments", "4",
        "-f", "bv*+ba/b", "--merge-output-format", "mp4",
        "-o", str(template), url
    ])
    src = find_media(name)
    print(f"Downloaded {name}: {src.stat().st_size} bytes", flush=True)
    return src

def probe(src):
    result = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(src), "-f", "null", "-"],
        capture_output=True, text=True
    )
    text = result.stderr
    durations = re.findall(r"Duration: (\d+):(\d+):(\d+\.\d+)", text)
    dimensions = re.findall(r"Video:.*?(\d{3,5})x(\d{3,5})", text)
    if not durations or not dimensions:
        raise RuntimeError(f"Could not probe downloaded clip: {src}")
    hh, mm, ss = durations[0]
    duration = int(hh) * 3600 + int(mm) * 60 + float(ss)
    width, height = map(int, dimensions[-1])
    return duration, width, height

def webcam_crop(width, height):
    ref = WEBCAM_REFERENCE
    sx, sy = width / ref["frame_w"], height / ref["frame_h"]
    x, y = round(ref["x"] * sx), round(ref["y"] * sy)
    w, h = round(ref["w"] * sx), round(ref["h"] * sy)
    x = max(0, min(width - 2, x))
    y = max(0, min(height - 2, y))
    w = max(2, min(width - x, w))
    h = max(2, min(height - y, h))
    return x, y, w, h

def normalized_word(text):
    return re.sub(r"[^а-яё]", "", text.lower())

def is_profanity(text):
    word = normalized_word(text)
    return any(word.startswith(root) for root in PROFANITY_PREFIXES)

def join_tokens(tokens):
    result = ""
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if not result or token[0] in ".,!?;:%)]}»":
            result += token
        else:
            result += " " + token
    return result.strip()

def censored_word_text(words):
    output = []
    i = 0
    while i < len(words):
        token = words[i].get("text", "").strip()
        if not token:
            i += 1
            continue
        if is_profanity(token):
            punctuation = re.search(r"[.,!?;:…]+$", token)
            output.append("***" + (punctuation.group(0) if punctuation else ""))
            i += 1
            continue
        combined = token
        matched_end = None
        for j in range(i + 1, min(i + 4, len(words))):
            gap = float(words[j]["start"]) - float(words[j - 1]["end"])
            if gap > 0.18:
                break
            combined += words[j].get("text", "")
            if is_profanity(combined):
                matched_end = j
                break
        if matched_end is not None:
            last_token = words[matched_end].get("text", "")
            punctuation = re.search(r"[.,!?;:…]+$", last_token)
            output.append("***" + (punctuation.group(0) if punctuation else ""))
            i = matched_end + 1
        else:
            output.append(token)
            i += 1
    return join_tokens(output)

def profanity_intervals(words):
    intervals = []
    i = 0
    while i < len(words):
        token = words[i].get("text", "")
        end_index = i
        matched = is_profanity(token)
        if not matched:
            combined = token
            for j in range(i + 1, min(i + 4, len(words))):
                gap = float(words[j]["start"]) - float(words[j - 1]["end"])
                if gap > 0.18:
                    break
                combined += words[j].get("text", "")
                if is_profanity(combined):
                    matched = True
                    end_index = j
                    break
        if matched:
            start = float(words[i]["start"])
            end = float(words[end_index]["end"])
            duration = max(0.0, end - start)
            if duration > 0:
                beep_duration = min(0.16, max(0.08, duration * 0.42), duration)
                center = (start + end) / 2
                intervals.append({
                    "word_start": round(start, 3),
                    "word_end": round(end, 3),
                    "beep_start": round(max(start, center - beep_duration / 2), 3),
                    "beep_end": round(min(end, center + beep_duration / 2), 3)
                })
            i = end_index + 1
        else:
            i += 1
    return intervals

def caption_groups(words, duration):
    groups, current = [], []
    for item in words:
        if item["end"] <= 0 or item["start"] >= duration or not item["text"].strip():
            continue
        candidate = current + [item]
        text = censored_word_text(candidate)
        gap = item["start"] - current[-1]["end"] if current else 0
        span = item["end"] - current[0]["start"] if current else 0
        flush = bool(current) and (gap > 0.55 or len(candidate) > 7 or len(text) > 46 or span > 3.3)
        if flush:
            connector = current[-1]["text"].strip(" ,.!?:;").lower()
            if len(current) > 1 and connector in {"и", "а", "но", "что", "как", "на", "в", "с", "по", "за", "из", "то", "к"}:
                carry = current.pop()
                groups.append(current)
                current = [carry, item]
            else:
                groups.append(current)
                current = [item]
        else:
            current = candidate
        if item["text"].strip().endswith((".", "!", "?", "…")) and len(current) >= 2:
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    captions = []
    for group in groups:
        text = censored_word_text(group)
        if not text:
            continue
        start = max(0.0, float(group[0]["start"]))
        end = min(float(duration), float(group[-1]["end"]))
        if end - start < 0.45:
            end = min(float(duration), start + 0.65)
        if end > start:
            captions.append({"start": start, "end": end, "text": text})
    return captions

def ass_time(seconds):
    total_cs = max(0, int(round(seconds * 100)))
    hours, rem = divmod(total_cs, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"

def write_ass(path, captions):
    lines = [
        "[Script Info]", "Title: Strogo Twitch compilation subtitles", "ScriptType: v4.00+",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "PlayResX: 1080", "PlayResY: 1920", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        SUBTITLE_STYLE, "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    ]
    for item in captions:
        wrapped = textwrap.fill(item["text"], width=28, break_long_words=False).replace("\n", r"\N")
        safe = wrapped.replace("{", r"\{").replace("}", r"\}")
        lines.append(
            f"Dialogue: 0,{ass_time(item['start'])},{ass_time(item['end'])},"
            f"Default,,0,0,0,,{safe}"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

def write_srt(path, captions):
    def stamp(seconds):
        ms = max(0, int(round(seconds * 1000)))
        hh, rem = divmod(ms, 3600000)
        mm, rem = divmod(rem, 60000)
        ss, millis = divmod(rem, 1000)
        return f"{hh:02d}:{mm:02d}:{ss:02d},{millis:03d}"
    out = []
    for index, item in enumerate(captions, 1):
        out.extend([str(index), f"{stamp(item['start'])} --> {stamp(item['end'])}",
                    textwrap.fill(item["text"], width=36), ""])
    path.write_text("\n".join(out), encoding="utf-8")

def render_vertical(src, dest, duration, ass_path, panel):
    frame_w, frame_h = panel["frame"]
    cam_x, cam_y, cam_w, cam_h = panel["crop"]
    game_w = int(frame_h * 9 / 16) // 2 * 2
    game_x = max(0, min(frame_w - game_w, (frame_w - game_w) // 2))
    card_w, border = 720, 8
    card_h = max(2, round(card_w * cam_h / cam_w))
    card_x = (1080 - (card_w + border * 2)) // 2
    card_y = 205
    ass = str(ass_path.resolve()).replace("\\", "\\\\").replace(":", "\\:")
    graph = (
        f"[0:v]crop={game_w}:{frame_h}:{game_x}:0,scale=1080:1920:flags=lanczos,setsar=1[game];"
        f"[0:v]crop={cam_w}:{cam_h}:{cam_x}:{cam_y},scale={card_w}:{card_h}:flags=lanczos,"
        f"pad={card_w + border*2}:{card_h + border*2}:{border}:{border}:color=white[cam];"
        f"[game][cam]overlay={card_x}:{card_y}:shortest=1[composite];"
        f"[composite]ass=filename='{ass}':fontsdir='{FONT_DIR}'[v]"
    )
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
        "-t", f"{duration:.3f}", "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", "30",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-movflags", "+faststart", str(dest)
    ])

def write_beep_track(path, duration, intervals, sample_rate=48000):
    frame_count = max(1, int(math.ceil(duration * sample_rate)))
    samples = array("h", [0]) * (frame_count * 2)
    amplitude, frequency = 0.08, 1000.0
    fade_samples = max(1, int(sample_rate * 0.008))
    for interval in intervals:
        first = max(0, int(interval["beep_start"] * sample_rate))
        last = min(frame_count, int(interval["beep_end"] * sample_rate))
        span = max(1, last - first)
        for index in range(first, last):
            pos = index - first
            envelope = min(1.0, pos / fade_samples, (span - 1 - pos) / fade_samples)
            value = int(32767 * amplitude * max(0.0, envelope) *
                        math.sin(2 * math.pi * frequency * pos / sample_rate))
            offset = index * 2
            samples[offset] = max(-32768, min(32767, samples[offset] + value))
            samples[offset + 1] = max(-32768, min(32767, samples[offset + 1] + value))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(samples.tobytes())

def apply_beeps(video_path, intervals, beep_path):
    if not intervals:
        print(f"No profanity beep needed for {video_path.name}", flush=True)
        return
    duration, _, _ = probe(video_path)
    write_beep_track(beep_path, duration, intervals)
    temp = video_path.with_name(video_path.stem + "_beeped.mp4")
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(video_path), "-i", str(beep_path),
        "-filter_complex",
        "[0:a]aresample=48000[base];[1:a]aresample=48000[beep];"
        "[base][beep]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        "alimiter=limit=0.98[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(temp)
    ])
    temp.replace(video_path)

def concat(files, dest):
    listing = WORK / "compilation_concat.txt"
    listing.write_text("".join(f"file '{Path(f).resolve().as_posix()}'\n" for f in files), encoding="utf-8")
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", "30",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(dest)
    ])

def make_preview(src, dest, seek):
    run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(seek),
         "-i", str(src), "-frames:v", "1", "-vf", "scale=540:960:flags=lanczos", str(dest)])

def main():
    OUT.mkdir(exist_ok=True, parents=True)
    WORK.mkdir(exist_ok=True, parents=True)
    SUBS.mkdir(exist_ok=True, parents=True)
    PREVIEWS.mkdir(exist_ok=True)

    raw, durations, panels = {}, {}, {}
    for name, url in CLIPS:
        print(f"Downloading {name}: {url}", flush=True)
        raw[name] = download_clip(name, url)
        duration, width, height = probe(raw[name])
        durations[name] = duration
        crop = webcam_crop(width, height)
        panels[name] = {"frame": (width, height), "crop": crop}
        print(f"{name}: {width}x{height}, {duration:.2f}s, webcam crop={crop}", flush=True)

    total_duration = sum(durations.values())
    if total_duration > 180:
        raise RuntimeError(f"Combined clip duration is {total_duration:.1f}s, above 180s Shorts limit")
    print(f"Total compilation duration: {total_duration:.2f}s", flush=True)

    print("Loading faster-whisper small model (CPU int8)", flush=True)
    model = WhisperModel("small", device="cpu", compute_type="int8")
    rendered, combined_captions, manifest_clips = [], [], []
    timeline_offset = 0.0
    all_beep_intervals = {}

    for index, (name, url) in enumerate(CLIPS, 1):
        src = raw[name]
        duration = durations[name]
        print(f"Transcribing {name}", flush=True)
        segments, info = model.transcribe(
            str(src), language="ru", beam_size=5, word_timestamps=True,
            vad_filter=True, vad_parameters={"min_silence_duration_ms": 300},
            no_speech_threshold=0.6, log_prob_threshold=-1.0,
            compression_ratio_threshold=2.4, condition_on_previous_text=False
        )
        words, fallback = [], []
        for segment in segments:
            if getattr(segment, "no_speech_prob", 0.0) > 0.6:
                continue
            fallback.append({"start": float(segment.start), "end": float(segment.end), "text": segment.text.strip()})
            if segment.words:
                for word in segment.words:
                    if word.word.strip() and getattr(word, "probability", 1.0) >= 0.20:
                        words.append({"start": float(word.start), "end": float(word.end), "text": word.word})
        if not words:
            words = fallback
        captions = caption_groups(words, duration)
        intervals = profanity_intervals(words)
        all_beep_intervals[name] = intervals
        print(f"{name}: language={getattr(info, 'language', 'unknown')}, words={len(words)}, captions={len(captions)}, profanity_beeps={len(intervals)}", flush=True)

        ass_path = SUBS / f"{name}.ass"
        srt_path = SUBS / f"{name}.srt"
        write_ass(ass_path, captions)
        write_srt(srt_path, captions)

        output = OUT / f"{index:02d}_{name}_vertical.mp4"
        render_vertical(src, output, duration, ass_path, panels[name])
        apply_beeps(output, intervals, WORK / f"{name}_beeps.wav")
        rendered.append(output)

        for caption in captions:
            combined_captions.append({
                "start": caption["start"] + timeline_offset,
                "end": caption["end"] + timeline_offset,
                "text": caption["text"]
            })
        manifest_clips.append({
            "name": name, "source_url": url, "duration_seconds": round(duration, 3),
            "resolution": list(panels[name]["frame"]),
            "webcam_crop": list(panels[name]["crop"]),
            "language": getattr(info, "language", "unknown"),
            "subtitle_blocks": len(captions),
            "profanity_beeps": len(intervals)
        })
        make_preview(output, PREVIEWS / f"{index:02d}_{name}_preview.png", min(5.0, duration / 2))
        timeline_offset += duration

    final = OUT / "Strogo_3_Twitch_Clips_Compilation_9x16.mp4"
    concat(rendered, final)
    write_srt(SUBS / "compilation.srt", combined_captions)
    write_ass(SUBS / "compilation.ass", combined_captions)
    make_preview(final, PREVIEWS / "compilation_preview.png", min(8.0, total_duration / 2))

    manifest = {
        "title": "Strogo Twitch Clips Compilation",
        "format": "1080x1920, 9:16, H.264/AAC, 30 fps",
        "total_duration_seconds": round(total_duration, 3),
        "assembly": "three supplied Twitch clips, kept in supplied order, hard cuts",
        "framing": "center-cropped gameplay with a separate streamer webcam inset near top",
        "subtitles": "Russian Whisper word-timed subtitles, burned in; SRT and ASS sidecars included",
        "profanity_censor": "quiet 1 kHz beep over center of detected profanity words; captions replaced with ***",
        "audio": "normalized to YouTube-friendly loudness; original game/stream audio retained",
        "clips": manifest_clips,
        "profanity_beep_intervals": all_beep_intervals,
        "files": [final.name] + [p.name for p in rendered]
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE: {final} ({final.stat().st_size} bytes)", flush=True)

if __name__ == "__main__":
    main()
