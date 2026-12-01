#!/usr/bin/env python3
"""Create Shorts using true 9:16 crop-to-fill and the streamer's top-right webcam."""
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

URL = "https://www.twitch.tv/videos/2945953946"
OUT = Path("out")
WORK = Path("work")
SECTIONS = [
    ("moment_01", 1 * 3600 + 23 * 60, 1 * 3600 + 23 * 60 + 15),
    ("moment_02", 1 * 3600 + 23 * 60 + 40, 1 * 3600 + 23 * 60 + 45),
    ("moment_03", 1 * 3600 + 24 * 60 + 40, 1 * 3600 + 24 * 60 + 55),
]

# Source VOD is 1920x1080. The streamer webcam is the small room-camera
# panel at the far upper-right of the broadcast frame, not the caster/player
# camera overlay near the bottom.
WEBCAM_PORTRAIT_CROP = (1671, 348, 94, 167)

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
        "yt-dlp", "--ffmpeg-location", FFMPEG, "--no-warnings", "--no-playlist", "--retries", "6",
        "--fragment-retries", "6", "--concurrent-fragments", "4",
        "--download-sections", f"*{start}-{end}", "--force-keyframes-at-cuts",
        "-f", "bv*+ba/b", "--merge-output-format", "mp4",
        "-o", str(template), URL
    ])
    return find_media(name)

def encode_video(src, dest, duration, audio_filter="loudnorm=I=-16:TP=-1.5:LRA=11"):
    # Standard Shorts framing: crop a real vertical 9:16 slice out of 16:9.
    # Preserve geometry; never stretch the landscape frame or use blurred bars.
    crop = "crop=trunc(ih*9/16/2)*2:ih:(iw-trunc(ih*9/16/2)*2)/2:0"
    vf = f"{crop},scale=1080:1920:flags=lanczos,setsar=1"
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(src), "-t", str(duration),
        "-vf", vf, "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-af", audio_filter, "-movflags", "+faststart", "-shortest", str(dest)
    ])

def render_streamer_webcam(src, dest):
    x, y, w, h = WEBCAM_PORTRAIT_CROP
    # The crop is a portrait window centered on the streamer inside his top-right
    # webcam. It fills the entire Short without distorting the webcam image.
    vf = f"crop={w}:{h}:{x}:{y},scale=1080:1920:flags=lanczos,setsar=1"
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", "10", "-i", str(src), "-t", "5",
        "-vf", vf, "-map", "0:v:0", "-map", "0:a?",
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
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", str(dest)
    ])

def make_preview(src, dest, vf, seek):
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", str(seek), "-i", str(src), "-frames:v", "1",
        "-vf", vf, str(dest)
    ])

def main():
    OUT.mkdir(exist_ok=True, parents=True)
    WORK.mkdir(exist_ok=True, parents=True)
    previews = OUT / "previews"
    previews.mkdir(exist_ok=True)

    raw = {}
    for name, start, end in SECTIONS:
        print(f"Downloading {name}: {start}-{end}s", flush=True)
        raw[name] = download(name, start, end)

    clip1 = OUT / "01_1-23-00_to_1-23-15.mp4"
    clip2 = OUT / "02_1-23-40_to_1-23-45.mp4"
    clip3 = OUT / "03_1-24-40_to_1-24-55_webcam_bass.mp4"
    clip3a = WORK / "moment_03_first10_vertical.mp4"
    clip3b = WORK / "moment_03_last5_streamer_webcam_bass.mp4"

    print("Rendering first clip as true crop-to-fill 9:16", flush=True)
    encode_video(raw["moment_01"], clip1, 15)
    print("Rendering second clip as true crop-to-fill 9:16", flush=True)
    encode_video(raw["moment_02"], clip2, 5)

    print("Rendering third clip first 10 seconds as true crop-to-fill 9:16", flush=True)
    encode_video(raw["moment_03"], clip3a, 10)
    print("Rendering final 5 seconds from the streamer's top-right webcam", flush=True)
    render_streamer_webcam(raw["moment_03"], clip3b)
    concat([clip3a, clip3b], clip3)

    montage = OUT / "04_combined_35s_montage.mp4"
    concat([clip1, clip2, clip3], montage)

    gameplay_vf = "crop=trunc(ih*9/16/2)*2:ih:(iw-trunc(ih*9/16/2)*2)/2:0,scale=720:1280:flags=lanczos"
    webcam_vf = f"crop={WEBCAM_PORTRAIT_CROP[2]}:{WEBCAM_PORTRAIT_CROP[3]}:{WEBCAM_PORTRAIT_CROP[0]}:{WEBCAM_PORTRAIT_CROP[1]},scale=720:1280:flags=lanczos"
    make_preview(raw["moment_01"], previews / "gameplay_crop_to_fill.png", gameplay_vf, 5)
    make_preview(raw["moment_03"], previews / "streamer_top_right_webcam_crop.png", webcam_vf, 12.5)

    manifest = {
        "source": URL,
        "format": "1080x1920, 9:16, H.264/AAC, 30 fps",
        "framing": "true crop-to-fill; no stretched landscape frame and no blurred background",
        "segments": [
            {"file": clip1.name, "start": "01:23:00", "end": "01:23:15", "treatment": "center crop-to-fill 9:16"},
            {"file": clip2.name, "start": "01:23:40", "end": "01:23:45", "treatment": "center crop-to-fill 9:16"},
            {"file": clip3.name, "start": "01:24:40", "end": "01:24:50", "treatment": "center crop-to-fill 9:16"},
            {"file": clip3.name, "start": "01:24:50", "end": "01:24:55", "treatment": "portrait crop from streamer's top-right webcam, bass boost"}
        ],
        "webcam_crop_source_1920x1080": list(WEBCAM_PORTRAIT_CROP),
        "audio_effect": "bass +12 dB at 75 Hz with limiter on 01:24:50-01:24:55 only",
        "combined_file": montage.name
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("DONE: true crop-to-fill Shorts rendered", flush=True)

if __name__ == "__main__":
    main()
