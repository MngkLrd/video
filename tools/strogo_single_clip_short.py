#!/usr/bin/env python3
"""Create one high-quality vertical Strogo Short from a Twitch clip."""
import json
import math
import re
import subprocess
import textwrap
import unicodedata
import wave
from array import array
from pathlib import Path

import imageio_ffmpeg
from faster_whisper import WhisperModel

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
OUT = Path("out_single")
WORK = Path("work_single")
SUBS = OUT / "subtitles"
PREVIEWS = OUT / "previews"
CLIP_URL = "https://www.twitch.tv/strogo/clip/PopularUnsightlyNostrilRiPepperonis-qHDhyorDuHYEZkQK"
CLIP_NAME = "strogo_clip"
WEBCAM_REFERENCE = {"frame_w": 1728, "frame_h": 992, "x": 1380, "y": 325, "w": 348, "h": 170}
FONT_DIR = "/usr/share/fonts/truetype/dejavu"
SUBTITLE_STYLE = (
    "Style: Default,DejaVu Sans,62,&H00FFFFFF,&H0000FFFF,&H00101010,"
    "&H00000000,-1,0,0,0,100,100,0,0,1,5,2,2,70,70,560,1"
)
PROFANITY_PREFIXES = (
    "бляд", "блять", "бля", "хуй", "хуя", "хуе", "хуё", "хуи",
    "пизд", "еб", "ёб", "заеб", "наху", "нахуй", "сука", "суки",
    "суку", "суке", "сукой", "суч", "залуп", "золуп", "муд", "гандон",
    "говн", "дерьм", "срал", "срать", "сучар"
)
# Common Whisper spellings and clipped word fragments for Russian profanity.
PROFANITY_FORMS = {
    "блять", "блядь", "бляд", "блят", "бля", "хуй", "хуя", "хуе",
    "пизда", "пиздец", "пизд", "ебать", "ебал", "ебан", "ёбан",
    "сука", "суки", "залупа", "нахуй"
}

def run(args):
    print("$ " + " ".join(map(str, args)), flush=True)
    subprocess.run(args, check=True)

def find_media(stem):
    found = sorted(WORK.glob(stem + ".*"))
    found = [p for p in found if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
    if not found:
        raise RuntimeError(f"Downloaded Twitch clip not found: {stem}")
    return found[0]

def download_clip():
    template = WORK / (CLIP_NAME + ".%(ext)s")
    run([
        "yt-dlp", "--ffmpeg-location", FFMPEG, "--no-warnings", "--no-playlist",
        "--retries", "6", "--fragment-retries", "6", "--concurrent-fragments", "4",
        "-f", "bv*+ba/b", "--merge-output-format", "mp4",
        "-o", str(template), CLIP_URL
    ])
    src = find_media(CLIP_NAME)
    print(f"Downloaded source: {src.stat().st_size} bytes", flush=True)
    return src

def probe(src):
    result = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(src), "-f", "null", "-"],
        capture_output=True, text=True
    )
    info = result.stderr
    durations = re.findall(r"Duration: (\d+):(\d+):(\d+\.\d+)", info)
    dimensions = re.findall(r"Video:.*?(\d{3,5})x(\d{3,5})", info)
    fps_matches = re.findall(r"(\d+(?:\.\d+)?) fps", info)
    if not durations or not dimensions:
        raise RuntimeError(f"Could not probe downloaded clip: {src}")
    hh, mm, ss = durations[0]
    duration = int(hh) * 3600 + int(mm) * 60 + float(ss)
    width, height = map(int, dimensions[-1])
    reported_fps = float(fps_matches[-1]) if fps_matches else 30.0
    # Twitch VFR clips can expose a bogus timebase-derived value (e.g. 2919 fps).
    # Keep a sane Shorts frame rate instead of encoding thousands of frames/sec.
    fps = 60.0 if reported_fps > 120.0 or reported_fps < 1.0 else reported_fps
    if fps != reported_fps:
        print(f"Suspicious source FPS {reported_fps:.3f}; using {fps:.3f} fps output", flush=True)
    return duration, width, height, fps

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

def normalize_token(text):
    text = unicodedata.normalize("NFC", text.lower().replace("ё", "е"))
    return re.sub(r"[^а-я]", "", text)

def edit_distance(a, b):
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(
                current[-1] + 1,
                previous[j] + 1,
                previous[j - 1] + (ca != cb)
            ))
        previous = current
    return previous[-1]

def is_profanity(text):
    word = normalize_token(text)
    if not word:
        return False
    if any(word.startswith(root) for root in PROFANITY_PREFIXES):
        return True
    # Catch common one-character ASR mistakes such as блядт/блять.
    if len(word) >= 4 and any(edit_distance(word, form) <= 1 for form in PROFANITY_FORMS):
        return True
    # Catch inflected compounds such as "въебали", where the swear stem is
    # preceded by a Russian prefix and therefore is not at the token start.
    if any(form in word for form in PROFANITY_FORMS if len(form) >= 4):
        return True
    return False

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

def group_profanity(words, start_index):
    token = words[start_index].get("text", "")
    if is_profanity(token):
        return start_index
    combined = token
    for j in range(start_index + 1, min(start_index + 5, len(words))):
        gap = float(words[j]["start"]) - float(words[j - 1]["end"])
        next_token = words[j].get("text", "")
        # Join only contiguous subword fragments, not separate spoken words.
        if gap > 0.24 or next_token[:1].isspace():
            break
        combined += next_token
        if is_profanity(combined):
            return j
    return None

def censored_word_text(words):
    output = []
    i = 0
    while i < len(words):
        token = words[i].get("text", "").strip()
        if not token:
            i += 1
            continue
        end_index = group_profanity(words, i)
        if end_index is not None:
            last_token = words[end_index].get("text", "")
            punctuation = re.search(r"[.,!?;:…]+$", last_token)
            output.append("***" + (punctuation.group(0) if punctuation else ""))
            i = end_index + 1
        else:
            output.append(token)
            i += 1
    return join_tokens(output)

def profanity_intervals(words):
    intervals = []
    i = 0
    while i < len(words):
        end_index = group_profanity(words, i)
        if end_index is None:
            i += 1
            continue
        start = float(words[i]["start"])
        end = float(words[end_index]["end"])
        duration = max(0.0, end - start)
        if duration > 0:
            # Keep the beep centred on the word, with short fades to avoid clicks.
            beep_duration = min(0.22, max(0.12, duration * 0.52), duration)
            center = (start + end) / 2
            intervals.append({
                "detected_tokens": [w.get("text", "").strip() for w in words[i:end_index + 1]],
                "word_start": round(start, 3),
                "word_end": round(end, 3),
                "beep_start": round(max(start, center - beep_duration / 2), 3),
                "beep_end": round(min(end, center + beep_duration / 2), 3)
            })
        i = end_index + 1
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
        "[Script Info]", "Title: Strogo Twitch Short subtitles", "ScriptType: v4.00+",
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

def render_vertical(src, dest, duration, fps, ass_path, panel):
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
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-r", f"{fps:.3f}",
        "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-movflags", "+faststart", str(dest)
    ])

def write_beep_track(path, duration, intervals, sample_rate=48000):
    frame_count = max(1, int(math.ceil(duration * sample_rate)))
    samples = array("h", [0]) * (frame_count * 2)
    amplitude, frequency = 0.09, 1000.0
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
        print("No profanity beeps detected. Review transcript before publishing.", flush=True)
        return
    duration, _, _, _ = probe(video_path)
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
        "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(temp)
    ])
    temp.replace(video_path)

def make_preview(src, dest, seek):
    run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(seek),
         "-i", str(src), "-frames:v", "1", "-vf", "scale=540:960:flags=lanczos", str(dest)])

def main():
    OUT.mkdir(exist_ok=True, parents=True)
    WORK.mkdir(exist_ok=True, parents=True)
    SUBS.mkdir(exist_ok=True, parents=True)
    PREVIEWS.mkdir(exist_ok=True)

    src = download_clip()
    duration, width, height, fps = probe(src)
    crop = webcam_crop(width, height)
    panel = {"frame": (width, height), "crop": crop}
    print(f"Source: {width}x{height}, {duration:.3f}s, output={fps:.3f}fps, webcam crop={crop}", flush=True)

    print("Loading faster-whisper small (cached CPU int8)", flush=True)
    model = WhisperModel("small", device="cpu", compute_type="int8")
    print("Transcribing Russian speech; low-confidence word tokens are retained for profanity detection", flush=True)
    segments, info = model.transcribe(
        str(src), language="ru", beam_size=5, word_timestamps=True,
        vad_filter=False, no_speech_threshold=0.55, log_prob_threshold=-1.0,
        compression_ratio_threshold=2.4, condition_on_previous_text=False,
        initial_prompt=(
            "Русская разговорная речь со стрима. Точно распознавай разговорные слова, "
            "междометия и нецензурную лексику, не пропускай их. Возможные слова: "
            "блять, блядь, бля, хуй, пизда, ебать, сука."
        )
    )
    words, fallback = [], []
    for segment in segments:
        if getattr(segment, "no_speech_prob", 0.0) > 0.75:
            continue
        fallback.append({"start": float(segment.start), "end": float(segment.end), "text": segment.text.strip()})
        if segment.words:
            for word in segment.words:
                if word.word.strip():
                    # Do not discard low-confidence tokens: they are especially important
                    # for the profanity censor, even if the caption text is uncertain.
                    words.append({
                        "start": float(word.start), "end": float(word.end),
                        "text": word.word, "probability": float(getattr(word, "probability", 1.0))
                    })
    if not words:
        words = fallback

    captions = caption_groups(words, duration)
    intervals = profanity_intervals(words)
    print(f"Transcript language={getattr(info, 'language', 'unknown')}; words={len(words)}; caption_blocks={len(captions)}", flush=True)
    print("Profanity candidates and beep intervals: " + json.dumps(intervals, ensure_ascii=False), flush=True)

    ass_path = SUBS / "strogo_clip.ass"
    srt_path = SUBS / "strogo_clip.srt"
    write_ass(ass_path, captions)
    write_srt(srt_path, captions)

    output = OUT / "Strogo_Twitch_Clip_9x16.mp4"
    render_vertical(src, output, duration, fps, ass_path, panel)
    apply_beeps(output, intervals, WORK / "strogo_clip_beeps.wav")
    make_preview(output, PREVIEWS / "strogo_clip_preview.png", min(5.0, duration / 2))

    # Save the full recognized word timeline for manual verification of censor coverage.
    transcript = [
        {
            "start": round(float(w["start"]), 3),
            "end": round(float(w["end"]), 3),
            "text": w.get("text", "").strip(),
            "probability": round(float(w.get("probability", 1.0)), 3),
            "profanity_candidate": is_profanity(w.get("text", ""))
        }
        for w in words
    ]
    (OUT / "transcript_review.json").write_text(
        json.dumps({"language": getattr(info, "language", "unknown"), "words": transcript,
                    "beep_intervals": intervals}, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    manifest = {
        "source_url": CLIP_URL,
        "duration_seconds": round(duration, 3),
        "source_resolution": [width, height],
        "output_fps": fps,
        "output_format": "1080x1920, 9:16, H.264 High Profile, AAC 192 kbps",
        "video_quality": "libx264 veryfast preset CRF 16; output capped to sane source FPS (max 60)",
        "webcam_crop": list(crop),
        "subtitle_engine": "faster-whisper small Russian, word timestamps; low-confidence tokens retained",
        "profanity_detection": "all word tokens including low-confidence tokens; split-token joining; Russian profanity lexicon and edit-distance variants",
        "profanity_beeps": intervals,
        "files": [output.name, str(srt_path.relative_to(OUT)), str(ass_path.relative_to(OUT)),
                  "transcript_review.json", str((PREVIEWS / "strogo_clip_preview.png").relative_to(OUT))]
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE: {output} ({output.stat().st_size} bytes)", flush=True)

if __name__ == "__main__":
    main()
