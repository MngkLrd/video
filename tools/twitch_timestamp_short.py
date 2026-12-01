#!/usr/bin/env python3
"""Cut timestamped Twitch VOD moments into vertical MP4s and a combined montage."""
import json
import subprocess
from pathlib import Path

import cv2

URL = "https://www.twitch.tv/videos/2945953946"
OUT = Path("out")
WORK = Path("work")
SECTIONS = [
    ("moment_01", 1 * 3600 + 23 * 60, 1 * 3600 + 23 * 60 + 15),
    ("moment_02", 1 * 3600 + 23 * 60 + 40, 1 * 3600 + 23 * 60 + 45),
    ("moment_03", 1 * 3600 + 24 * 60 + 40, 1 * 3600 + 24 * 60 + 55),
]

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
        "yt-dlp", "--no-warnings", "--no-playlist", "--retries", "6",
        "--fragment-retries", "6", "--concurrent-fragments", "4",
        "--download-sections", f"*{start}-{end}", "--force-keyframes-at-cuts",
        "-f", "bv*+ba/b", "--merge-output-format", "mp4",
        "-o", str(template), URL
    ])
    return find_media(name)

def render_normal(src, dest, duration=None):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]
    if duration is not None:
        cmd += ["-t", str(duration)]
    filt = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=540:960:force_original_aspect_ratio=increase,"
        "crop=540:960,boxblur=20:8,scale=1080:1920,eq=brightness=-0.10:saturation=0.84[bgv];"
        "[fg]scale=1080:-2:flags=lanczos[fgv];"
        "[bgv][fgv]overlay=(W-w)/2:(H-h)/2:shortest=1[v]"
    )
    cmd += [
        "-filter_complex", filt, "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-movflags", "+faststart", "-shortest", str(dest)
    ]
    run(cmd)

def detect_webcam_portrait(src):
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise RuntimeError("Could not open the third segment for webcam detection")
    fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    detections = []
    # The webcam zoom is needed for the final five seconds of this 15-second segment.
    for sec in (10.0, 10.5, 11.0, 12.0, 13.0, 14.0):
        cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = cascade.detectMultiScale(
            gray, scaleFactor=1.06, minNeighbors=4,
            minSize=(max(28, fw // 45), max(28, fh // 45))
        )
        for (x, y, w, h) in faces:
            # Prefer a large, stable face; tiny in-game faces score poorly.
            area = w * h
            if area >= (fw * fh) * 0.0007:
                detections.append((area, x + w / 2, y + h / 2, w, h))
    cap.release()

    if not detections:
        raise RuntimeError("No webcam face detected in the final five seconds; refusing to guess the webcam crop")
    detections.sort(reverse=True)
    _, cx, cy, face_w, face_h = detections[0]

    # Estimate the horizontal webcam panel around the detected face.
    cam_h = int(max(120, min(fh * 0.38, face_h * 3.15)))
    cam_w = int(cam_h * 16 / 9)
    cam_w = min(cam_w, fw)
    cam_h = int(cam_w * 9 / 16)
    cam_x = int(max(0, min(fw - cam_w, cx - cam_w / 2)))
    cam_y = int(max(0, min(fh - cam_h, cy - cam_h / 2)))

    # Portrait crop centered on the face, bounded by the estimated webcam panel.
    portrait_w = int(cam_h * 9 / 16)
    portrait_h = cam_h
    px = int(max(cam_x, min(cam_x + cam_w - portrait_w, cx - portrait_w / 2)))
    py = cam_y

    # Keep a generous portrait crop if the detected face is unusually large.
    if portrait_w < face_w * 1.12:
        portrait_w = min(cam_w, int(face_w * 1.25))
        portrait_h = int(portrait_w * 16 / 9)
        py = int(max(0, min(fh - portrait_h, cy - portrait_h / 2)))
        px = int(max(0, min(fw - portrait_w, cx - portrait_w / 2)))

    return {
        "frame": [fw, fh], "face_box_center": [round(cx), round(cy)],
        "face_size": [int(face_w), int(face_h)],
        "webcam_panel_crop": [cam_x, cam_y, cam_w, cam_h],
        "portrait_crop": [px, py, portrait_w, portrait_h],
        "method": "OpenCV Haar face detection on frames 10-14s"
    }

def render_webcam_bass(src, dest, crop):
    x, y, w, h = crop
    filt = (
        f"[0:v]crop={w}:{h}:{x}:{y},split=2[bg][fg];"
        "[bg]scale=540:960:force_original_aspect_ratio=increase,"
        "crop=540:960,boxblur=22:9,scale=1080:1920,eq=brightness=-0.08:saturation=0.90[bgv];"
        "[fg]scale=1080:1920:flags=lanczos[fgv];"
        "[bgv][fgv]overlay=0:0[v]"
    )
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", "10", "-i", str(src), "-t", "5",
        "-filter_complex", filt, "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-af", "bass=g=15:f=72:w=0.8,alimiter=limit=0.94",
        "-movflags", "+faststart", "-shortest", str(dest)
    ])

def concat(files, dest):
    listing = WORK / (dest.stem + "_concat.txt")
    listing.write_text("".join(f"file '{Path(f).resolve().as_posix()}'\n" for f in files), encoding="utf-8")
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", str(dest)
    ])

def main():
    OUT.mkdir(exist_ok=True, parents=True)
    WORK.mkdir(exist_ok=True, parents=True)

    raw = {}
    for name, start, end in SECTIONS:
        print(f"Downloading {name}: {start}-{end}s", flush=True)
        raw[name] = download(name, start, end)

    clip1 = OUT / "01_1-23-00_to_1-23-15.mp4"
    clip2 = OUT / "02_1-23-40_to_1-23-45.mp4"
    clip3 = OUT / "03_1-24-40_to_1-24-55_webcam_bass.mp4"
    clip3a = WORK / "moment_03_first10_vertical.mp4"
    clip3b = WORK / "moment_03_last5_webcam_bass.mp4"

    print("Rendering first vertical moment", flush=True)
    render_normal(raw["moment_01"], clip1, 15)
    print("Rendering second vertical moment", flush=True)
    render_normal(raw["moment_02"], clip2, 5)

    print("Rendering third moment: first 10 seconds", flush=True)
    render_normal(raw["moment_03"], clip3a, 10)
    print("Detecting webcam for final 5-second close-up", flush=True)
    detection = detect_webcam_portrait(raw["moment_03"])
    print("Webcam crop:", json.dumps(detection), flush=True)
    render_webcam_bass(raw["moment_03"], clip3b, detection["portrait_crop"])
    concat([clip3a, clip3b], clip3)

    montage = OUT / "04_combined_35s_montage.mp4"
    concat([clip1, clip2, clip3], montage)

    manifest = {
        "source": URL,
        "interpretation": "three timestamped moments exported separately plus one combined montage",
        "segments": [
            {"file": clip1.name, "start": "01:23:00", "end": "01:23:15", "treatment": "vertical 9:16"},
            {"file": clip2.name, "start": "01:23:40", "end": "01:23:45", "treatment": "vertical 9:16 insert"},
            {"file": clip3.name, "start": "01:24:40", "end": "01:24:55", "treatment": "first 10s standard; final 5s webcam portrait zoom and bass boost"},
            {"file": montage.name, "start": "01:23:00", "end": "01:24:55", "treatment": "three moments joined in order"}
        ],
        "webcam_detection": detection,
        "audio_effect": "bass boost 15 dB at 72 Hz with limiter on the final 5 seconds only"
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE: all MP4 files rendered", flush=True)

if __name__ == "__main__":
    main()
