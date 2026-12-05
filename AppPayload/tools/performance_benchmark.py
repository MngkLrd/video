#!/usr/bin/env python3
"""Local FFmpeg throughput benchmark for Twitch AI Clipper.

This measures local-file audio decode and a short vertical H.264 render. It does
not measure Twitch HLS/network speed or faster-whisper inference.
"""
from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def run(cmd: list[str], timeout: int = 900) -> tuple[float, str]:
    start = time.perf_counter()
    p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    elapsed = max(0.001, time.perf_counter() - start)
    if p.returncode:
        raise RuntimeError((p.stderr or "FFmpeg failed")[-2500:])
    return elapsed, p.stderr


def probe_duration(path: Path, ffprobe: str) -> float:
    p = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if p.returncode:
        raise RuntimeError((p.stderr or "FFprobe failed")[-1500:])
    duration = float(p.stdout.strip())
    if duration < 15:
        raise ValueError("Для теста нужен видеофайл длительностью не менее 15 секунд.")
    return duration


def benchmark(path: Path, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> dict:
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    duration = probe_duration(path, ffprobe)
    audio_sample = min(20.0, max(5.0, duration / 8.0))
    starts = sorted({0.0, max(0.0, (duration - audio_sample) / 2.0), max(0.0, duration - audio_sample - 0.25)})
    audio_runs = []
    for offset in starts:
        elapsed, _ = run([
            ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-ss", f"{offset:.3f}", "-i", str(path), "-t", f"{audio_sample:.3f}",
            "-vn", "-ac", "1", "-ar", "16000", "-f", "null", "-"
        ])
        audio_runs.append({"offset_seconds": round(offset, 3), "sample_seconds": round(audio_sample, 3),
                           "elapsed_seconds": round(elapsed, 3),
                           "speed_x": round(audio_sample / elapsed, 3)})
    audio_speed = statistics.median(x["speed_x"] for x in audio_runs)

    render_sample = min(12.0, max(5.0, duration / 10.0))
    render_start = max(0.0, (duration - render_sample) / 2.0)
    with tempfile.TemporaryDirectory(prefix="clipper-benchmark-") as td:
        out = Path(td) / "vertical_benchmark.mp4"
        elapsed, _ = run([
            ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-ss", f"{render_start:.3f}", "-i", str(path), "-t", f"{render_sample:.3f}",
            "-vf", "scale=720:1280:force_original_aspect_ratio=increase:force_divisible_by=2,crop=720:1280,setsar=1",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "25",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)
        ])
        if not out.is_file() or out.stat().st_size < 1024:
            raise RuntimeError("FFmpeg не создал тестовый MP4.")
        render_speed = render_sample / elapsed
        render_bytes = out.stat().st_size

    def estimate(seconds: float, speed: float) -> dict:
        total = seconds / max(speed, 0.001)
        return {"seconds": round(total, 1), "human": format_duration(total)}

    return {
        "input": str(path), "input_duration_seconds": round(duration, 3),
        "input_size_bytes": path.stat().st_size,
        "audio_decode": {"sample_runs": audio_runs, "median_speed_x": round(audio_speed, 3),
                         "estimate_2h": estimate(2 * 3600, audio_speed),
                         "estimate_8h": estimate(8 * 3600, audio_speed)},
        "vertical_h264_render": {"sample_seconds": round(render_sample, 3),
                                 "elapsed_seconds": round(elapsed, 3),
                                 "speed_x": round(render_speed, 3),
                                 "sample_output_bytes": render_bytes,
                                 "estimate_2h": estimate(2 * 3600, render_speed),
                                 "estimate_8h": estimate(8 * 3600, render_speed)},
        "limitations": [
            "Локальный FFmpeg decode не измеряет Twitch HLS/сеть и не равен полной скорости Radar.",
            "Вертикальный экспорт оценён на коротком фрагменте; фактическое время зависит от эффектов и кодека.",
            "Whisper/Deep Scan и OCR в этом тесте не запускаются."
        ]
    }


def format_duration(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours} ч {minutes:02d} мин"
    if minutes:
        return f"{minutes} мин {secs:02d} с"
    return f"{secs} с"


def main() -> int:
    parser = argparse.ArgumentParser(description="Twitch AI Clipper local FFmpeg performance benchmark")
    parser.add_argument("--input", required=True, help="Local video file")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--output", default="", help="Optional JSON report path")
    args = parser.parse_args()
    try:
        report = benchmark(Path(args.input), args.ffmpeg, args.ffprobe)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
