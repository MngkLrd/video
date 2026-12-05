"""Low-bandwidth audio fingerprints for post-stream Live-to-VOD alignment.

Only normalized spectral descriptors are persisted. Raw capture audio is never stored.
"""
from __future__ import annotations

import math
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from typing import Callable, Iterable

SAMPLE_RATE = 16000
TICK_SECONDS = 0.5
BAND_MIN_HZ = 90.0
BAND_MAX_HZ = 7600.0
BAND_COUNT = 16
ANCHOR_SECONDS = 18.0
MIN_QUALITY = 0.002
from . import process as subprocess



def _numpy():
    try:
        import numpy as np
        return np
    except ImportError as exc:
        raise RuntimeError(
            "Для синхронизации аудиоотпечатков нужен NumPy. "
            "Запусти install_tools_windows.bat или установи requirements-optional.txt."
        ) from exc


def _band_edges() -> list[float]:
    ratio = (BAND_MAX_HZ / BAND_MIN_HZ) ** (1.0 / BAND_COUNT)
    return [BAND_MIN_HZ * ratio ** i for i in range(BAND_COUNT + 1)]


def _normalise(values):
    np = _numpy()
    vector = np.asarray(values, dtype=np.float64)
    if vector.shape != (BAND_COUNT,) or not np.all(np.isfinite(vector)):
        return None
    vector = vector - float(np.mean(vector))
    norm = float(np.linalg.norm(vector))
    if norm < 1e-8:
        return None
    vector /= norm
    return vector


def fingerprint_pcm(pcm: bytes, *, sample_rate: int = SAMPLE_RATE,
                    tick_seconds: float = TICK_SECONDS) -> list[dict]:
    """Convert mono signed-16 PCM into normalized 16-band descriptors."""
    np = _numpy()
    if sample_rate < 16000 or sample_rate > 96000:
        raise ValueError("Fingerprint PCM must be sampled at 16 kHz or higher.")
    if not math.isfinite(tick_seconds) or not 0.25 <= tick_seconds <= 2:
        raise ValueError("Fingerprint tick must be between 0.25 and 2 seconds.")
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    frame_size = int(round(sample_rate * tick_seconds))
    fft_size = 1 << (frame_size - 1).bit_length()
    if len(audio) < frame_size * 0.8:
        return []
    edges = _band_edges()
    freqs = np.fft.rfftfreq(fft_size, 1.0 / sample_rate)
    masks = [(freqs >= edges[i]) & (freqs < edges[i + 1]) for i in range(BAND_COUNT)]
    window = np.blackman(frame_size).astype(np.float32)
    rows = []
    for index, start in enumerate(range(0, len(audio), frame_size)):
        frame = audio[start:start + frame_size]
        if len(frame) < frame_size * 0.8:
            break
        rms = float(np.sqrt(np.mean(np.square(frame, dtype=np.float64))))
        spectrum = np.abs(np.fft.rfft(frame * window, n=fft_size)) ** 2
        bands = []
        for mask in masks:
            values = spectrum[mask]
            if values.size == 0:
                bands.append(-120.0)
            else:
                bands.append(10.0 * math.log10(float(np.mean(values)) + 1e-18))
        vector = _normalise(bands)
        if vector is None:
            vector = np.zeros(BAND_COUNT, dtype=np.float64)
        rows.append({
            "tick_index": index,
            "elapsed_seconds": round(index * tick_seconds, 3),
            "vector": [round(float(x), 7) for x in vector],
            "quality": round(rms, 7),
        })
    return rows


def select_anchor_windows(rows: Iterable[dict], *, window_seconds: float = ANCHOR_SECONDS,
                          max_anchors: int = 3, min_quality: float = MIN_QUALITY) -> list[dict]:
    """Select high-quality windows spread across the capture timeline."""
    np = _numpy()
    data = sorted(rows, key=lambda x: int(x["tick_index"]))
    ticks = max(1, int(round(window_seconds / TICK_SECONDS)))
    if len(data) < ticks:
        return []
    by_tick = {int(row["tick_index"]): row for row in data}
    first, last = int(data[0]["tick_index"]), int(data[-1]["tick_index"])
    candidates = []
    for start in range(first, last - ticks + 2, 4):
        window = [by_tick.get(start + i) for i in range(ticks)]
        if any(row is None for row in window):
            continue
        qualities = np.asarray([float(row.get("quality") or 0) for row in window])
        coverage = float(np.mean(qualities >= min_quality))
        if coverage < 0.80:
            continue
        vectors = np.asarray([row["vector"] for row in window], dtype=np.float64)
        if vectors.shape != (ticks, BAND_COUNT) or not np.all(np.isfinite(vectors)):
            continue
        variation = float(np.mean(np.linalg.norm(np.diff(vectors, axis=0), axis=1)))
        if variation < 0.06:
            continue
        score = 0.62 * coverage + 0.38 * min(1.0, variation / 0.75)
        elapsed = float(window[0]["elapsed_seconds"])
        candidates.append({
            "start_tick": start,
            "start_seconds": round(elapsed, 3),
            "end_seconds": round(elapsed + window_seconds, 3),
            "coverage": round(coverage, 3),
            "variation": round(variation, 4),
            "selection_score": round(score, 4),
            "rows": window,
        })
    if not candidates:
        return []

    duration = max(0.0, float(data[-1]["elapsed_seconds"]) - float(data[0]["elapsed_seconds"]))
    targets = ([duration * 0.12, duration * 0.50, duration * 0.88]
               if max_anchors >= 3 else [duration * (i + 1) / (max_anchors + 1)
                                         for i in range(max_anchors)])
    selected = []
    min_separation = max(30.0, window_seconds * 1.75)
    for target in targets:
        eligible = [c for c in candidates
                    if all(abs(c["start_seconds"] - s["start_seconds"]) >= min_separation
                           for s in selected)]
        if not eligible:
            continue
        # Prefer a window close to the target, but use signal quality to break ties.
        chosen = min(eligible, key=lambda c: (
            abs(c["start_seconds"] + window_seconds / 2 - target),
            -c["selection_score"]))
        selected.append(chosen)
    if not selected:
        selected = [max(candidates, key=lambda c: c["selection_score"])]
    selected.sort(key=lambda c: c["start_seconds"])
    return selected[:max_anchors]


def _row_normalize(matrix):
    np = _numpy()
    values = np.asarray(matrix, dtype=np.float64)
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    return values / np.maximum(norms, 1e-8)


def match_anchor(live_rows: Iterable[dict], vod_rows: Iterable[dict], *,
                 vod_window_start: float, min_quality: float = MIN_QUALITY,
                 min_score: float = 0.70, min_margin: float = 0.02) -> dict:
    """Find a live fingerprint sequence inside a bounded VOD search window."""
    np = _numpy()
    live = list(live_rows)
    vod = list(vod_rows)
    if len(live) < 24 or len(vod) < len(live):
        return {"matched": False, "reason": "Недостаточно аудиоданных для сравнения."}
    live_q = np.asarray([float(x.get("quality") or 0) for x in live])
    vod_q = np.asarray([float(x.get("quality") or 0) for x in vod])
    if float(np.mean(live_q >= min_quality)) < 0.80:
        return {"matched": False, "reason": "В live-отпечатке слишком много тишины."}
    live_vectors = np.asarray([x["vector"] for x in live], dtype=np.float64)
    vod_vectors = np.asarray([x["vector"] for x in vod], dtype=np.float64)
    if live_vectors.shape != (len(live), BAND_COUNT) or vod_vectors.shape != (len(vod), BAND_COUNT):
        return {"matched": False, "reason": "Некорректная размерность аудиоотпечатка."}
    if not np.all(np.isfinite(live_vectors)) or not np.all(np.isfinite(vod_vectors)):
        return {"matched": False, "reason": "Аудиоотпечаток содержит некорректные значения."}
    if float(np.mean(vod_q >= min_quality)) < 0.50:
        return {"matched": False, "reason": "В VOD недостаточно пригодного аудио."}

    live_change = _row_normalize(np.diff(live_vectors, axis=0))
    scores = []
    count = len(live)
    for start in range(0, len(vod) - count + 1):
        q = vod_q[start:start + count]
        if float(np.mean(q >= min_quality)) < 0.80:
            scores.append(-1.0)
            continue
        segment = vod_vectors[start:start + count]
        spectral = float(np.mean(np.sum(live_vectors * segment, axis=1)))
        vod_change = _row_normalize(np.diff(segment, axis=0))
        change = float(np.mean(np.sum(live_change * vod_change, axis=1)))
        scores.append(0.72 * spectral + 0.28 * change)
    if not scores:
        return {"matched": False, "reason": "Не найдено ни одного пригодного положения для сравнения."}
    best_index = int(np.argmax(scores))
    best_score = float(scores[best_index])
    exclusion = max(4, int(round(2.0 / TICK_SECONDS)))
    alternatives = [score for i, score in enumerate(scores)
                    if abs(i - best_index) > exclusion and score >= -0.5]
    second_score = max(alternatives) if alternatives else -1.0
    margin = best_score - second_score if alternatives else 1.0
    if best_score < min_score:
        return {"matched": False, "reason": "Совпадение недостаточно надёжное.",
                "score": round(best_score, 4), "margin": round(margin, 4)}
    if margin < min_margin:
        return {"matched": False, "reason": "Найдено несколько неоднозначных совпадений.",
                "score": round(best_score, 4), "margin": round(margin, 4)}
    variation = float(np.mean(np.linalg.norm(np.diff(live_vectors, axis=0), axis=1)))
    if variation < 0.06:
        return {"matched": False, "reason": "Аудио слишком однообразное для синхронизации.",
                "score": round(best_score, 4), "margin": round(margin, 4)}
    return {
        "matched": True,
        "lag_ticks": best_index,
        "vod_seconds": round(float(vod_window_start) + best_index * TICK_SECONDS, 3),
        "score": round(best_score, 4),
        "margin": round(margin, 4),
        "second_score": round(second_score, 4),
        "variation": round(variation, 4),
        "coverage": round(float(np.mean(vod_q[best_index:best_index + count] >= min_quality)), 3),
    }


def fit_time_map(matches: Iterable[dict]) -> dict:
    """Robustly fit VOD seconds = offset + slope * live seconds."""
    np = _numpy()
    accepted = [dict(x) for x in matches if x.get("matched")]
    if not accepted:
        raise ValueError("Нет надёжных аудиосовпадений. Исходная синхронизация сохранена.")
    accepted.sort(key=lambda x: float(x["live_seconds"]))
    if len(accepted) == 1:
        slope = 1.0
        offset = float(accepted[0]["vod_seconds"]) - float(accepted[0]["live_seconds"])
        residuals = [0.0]
    else:
        pairs = []
        for i, left in enumerate(accepted):
            for right in accepted[i + 1:]:
                delta_live = float(right["live_seconds"]) - float(left["live_seconds"])
                if delta_live < 30:
                    continue
                slope_value = (float(right["vod_seconds"]) - float(left["vod_seconds"])) / delta_live
                if 0.97 <= slope_value <= 1.03:
                    pairs.append(slope_value)
        if not pairs:
            raise ValueError("Опорные точки противоречат друг другу по временному дрейфу.")
        slope = float(np.median(np.asarray(pairs)))
        offsets = [float(x["vod_seconds"]) - slope * float(x["live_seconds"]) for x in accepted]
        offset = float(np.median(np.asarray(offsets)))
        residuals = [float(x["vod_seconds"]) - (offset + slope * float(x["live_seconds"]))
                     for x in accepted]
        deviations = np.abs(np.asarray(residuals))
        mad = float(np.median(deviations))
        threshold = max(1.5, 3.0 * mad + 0.5)
        keep = [i for i, residual in enumerate(residuals) if abs(residual) <= threshold]
        if len(keep) >= 2 and len(keep) < len(accepted):
            accepted = [accepted[i] for i in keep]
            pairs = []
            for i, left in enumerate(accepted):
                for right in accepted[i + 1:]:
                    delta_live = float(right["live_seconds"]) - float(left["live_seconds"])
                    if delta_live >= 30:
                        candidate = (float(right["vod_seconds"]) - float(left["vod_seconds"])) / delta_live
                        if 0.97 <= candidate <= 1.03:
                            pairs.append(candidate)
            if pairs:
                slope = float(np.median(np.asarray(pairs)))
                offset = float(np.median(np.asarray([
                    float(x["vod_seconds"]) - slope * float(x["live_seconds"])
                    for x in accepted])))
            residuals = [float(x["vod_seconds"]) - (offset + slope * float(x["live_seconds"]))
                         for x in accepted]
    abs_residuals = [abs(x) for x in residuals]
    uncertainty = max(0.5, float(np.median(abs_residuals)) + 0.25)
    for item in accepted:
        predicted = offset + slope * float(item["live_seconds"])
        item["residual_seconds"] = round(float(item["vod_seconds"]) - predicted, 3)
    return {
        "slope": round(slope, 8),
        "offset_seconds": round(offset, 3),
        "drift_ppm": round((slope - 1.0) * 1_000_000, 1),
        "uncertainty_seconds": round(uncertainty, 3),
        "anchors": accepted,
    }


def ffmpeg_window_command(source, start_seconds: float, duration_seconds: float,
                          ffmpeg: str = "ffmpeg", output_path: str = "pipe:1") -> list[str]:
    if not shutil.which(ffmpeg):
        raise RuntimeError("FFmpeg не найден в PATH.")
    start = max(0.0, float(start_seconds))
    duration = float(duration_seconds)
    if not math.isfinite(start) or not math.isfinite(duration) or duration < 1 or duration > 900:
        raise ValueError("Некорректное окно аудио для синхронизации.")
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error"]
    scheme = urlsplit(str(source.url)).scheme.lower()
    if scheme in {"http", "https"}:
        cmd.extend(["-rw_timeout", "20000000", "-reconnect", "1",
                    "-reconnect_streamed", "1", "-reconnect_delay_max", "5"])
    headers = getattr(source, "headers", {}) or {}
    if headers:
        user_agent = next((v for k, v in headers.items() if k.lower() == "user-agent"), None)
        if user_agent:
            cmd.extend(["-user_agent", user_agent])
        extra = "".join(f"{k}: {v}\r\n" for k, v in headers.items()
                        if k.lower() != "user-agent")
        if extra:
            cmd.extend(["-headers", extra])
    if start > 0:
        cmd.extend(["-ss", f"{start:.3f}"])
    cmd.extend(["-i", str(source.url), "-t", f"{duration:.3f}",
                "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
                "-c:a", "pcm_s16le", "-f", "s16le"])
    if output_path != "pipe:1":
        cmd.append("-y")
    cmd.append(str(output_path))
    return cmd


def decode_audio_window(source, start_seconds: float, duration_seconds: float, *,
                        cancelled: Callable[[], bool] | None = None,
                        on_process: Callable[[subprocess.Popen | None], None] | None = None,
                        on_progress: Callable[[float], None] | None = None,
                        ffmpeg: str = "ffmpeg") -> bytes:
    """Decode one bounded VOD audio window with progress and cooperative cancellation."""
    with tempfile.TemporaryDirectory(prefix="clipper-fingerprint-") as temp_dir:
        output_path = Path(temp_dir) / "window.s16le"
        cmd = ffmpeg_window_command(source, start_seconds, duration_seconds,
                                    ffmpeg, str(output_path))
        flags = subprocess.CREATE_NO_WINDOW if __import__("os").name == "nt" else 0
        process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   creationflags=flags)
        if on_process:
            on_process(process)
        try:
            expected_bytes = max(1, int(SAMPLE_RATE * 2 * float(duration_seconds)))
            while process.poll() is None:
                if cancelled and cancelled():
                    process.kill()
                    process.communicate()
                    raise InterruptedError("Синхронизация отменена.")
                if on_progress:
                    try:
                        written = output_path.stat().st_size
                    except OSError:
                        written = 0
                    on_progress(min(98.0, written * 100.0 / expected_bytes))
                time.sleep(0.25)
            _, error = process.communicate()
            if process.returncode != 0:
                detail = (error or b"").decode("utf-8", "replace")[-1200:]
                raise RuntimeError("FFmpeg не смог прочитать окно VOD: " + detail)
            output = output_path.read_bytes()
            if len(output) < SAMPLE_RATE * 2:
                raise RuntimeError("FFmpeg вернул слишком мало аудиоданных для синхронизации.")
            if on_progress:
                on_progress(100.0)
            return output
        finally:
            if on_process:
                on_process(None)
            if process.poll() is None:
                process.kill()
                process.communicate()
