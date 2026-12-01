#!/usr/bin/env python3
"""Correct the final five seconds using the streamer's actual bottom-center webcam panel."""
import json
import subprocess
from pathlib import Path

URL = "https://www.twitch.tv/videos/2945953946"
OUT = Path("camfix_out")
WORK = Path("camfix_work")
# Verified against the VOD frame at 01:24:45, source resolution 1920x1080.
WEBCAM_CROP = (724, 846, 320, 174)

def run(args):
    print("$ " + " ".join(map(str, args)), flush=True)
    subprocess.run(args, check=True)

def main():
    OUT.mkdir(exist_ok=True, parents=True)
    WORK.mkdir(exist_ok=True, parents=True)
    raw_template = WORK / "webcam_last5.%(ext)s"
    run([
        "yt-dlp", "--no-warnings", "--no-playlist", "--retries", "6",
        "--fragment-retries", "6", "--concurrent-fragments", "4",
        "--download-sections", "*5090-5095", "--force-keyframes-at-cuts",
        "-f", "best", "--merge-output-format", "mp4",
        "-o", str(raw_template), URL
    ])
    raw_files = [p for p in WORK.glob("webcam_last5.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm"}]
    if not raw_files:
        raise RuntimeError("The final five-second VOD segment was not downloaded")
    raw = raw_files[0]
    x, y, w, h = WEBCAM_CROP
    filt = (
        f"[0:v]crop={w}:{h}:{x}:{y},split=2[bg][fg];"
        "[bg]scale=540:960:force_original_aspect_ratio=increase,"
        "crop=540:960,boxblur=22:9,scale=1080:1920,"
        "eq=brightness=-0.08:saturation=0.90[bgv];"
        "[fg]scale=1080:-2:flags=lanczos[fgv];"
        "[bgv][fgv]overlay=(W-w)/2:(H-h)/2[v]"
    )
    dest = OUT / "webcam_zoom_bass_last5.mp4"
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw),
        "-filter_complex", filt, "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-af", "bass=g=15:f=72:w=0.8,alimiter=limit=0.94",
        "-movflags", "+faststart", "-shortest", str(dest)
    ])
    (OUT / "camfix_manifest.json").write_text(json.dumps({
        "source": URL, "time_range": "01:24:50-01:24:55",
        "source_resolution": "1920x1080",
        "webcam_crop": {"x": x, "y": y, "width": w, "height": h},
        "webcam_location": "bottom-center streamer webcam",
        "audio": "bass boost 15 dB at 72 Hz with limiter",
        "output": dest.name
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE: corrected webcam zoom segment rendered", flush=True)

if __name__ == "__main__":
    main()
