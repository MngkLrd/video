"""Small, cached audio peak extraction for timeline waveforms.

The waveform is a visual aid, not a loudness meter. FFmpeg decodes mono PCM at
1 kHz and each output bin stores its absolute peak in the source interval.
"""
from __future__ import annotations

from array import array
import math
import shutil
from pathlib import Path
from . import process as subprocess



def pcm_peaks(raw: bytes, bins: int, *, sample_rate: int = 1000) -> list[float]:
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        raise TypeError('PCM must be bytes-like')
    if bins < 1 or bins > 10_000 or sample_rate < 1:
        raise ValueError('Invalid waveform dimensions')
    usable = len(raw) - (len(raw) % 4)
    samples = array('f')
    samples.frombytes(bytes(raw[:usable]))
    if samples.itemsize != 4:
        raise RuntimeError('Unsupported float32 representation')
    if not samples:
        return [0.0] * bins
    count = len(samples)
    result: list[float] = []
    for index in range(bins):
        start = index * count // bins
        end = max(start + 1, (index + 1) * count // bins)
        peak = 0.0
        for value in samples[start:min(count, end)]:
            if math.isfinite(value):
                peak = max(peak, abs(float(value)))
        result.append(round(min(1.0, peak), 4))
    return result


def decode_waveform(path: Path, bins: int = 1600, *, ffmpeg: str = 'ffmpeg',
                    timeout: int = 240) -> dict:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError('Audio source is missing')
    if not 128 <= int(bins) <= 5000:
        raise ValueError('Waveform bins must be between 128 and 5000')
    executable = shutil.which(ffmpeg) if '/' not in ffmpeg else ffmpeg
    if not executable:
        raise RuntimeError('FFmpeg is required to build the audio waveform')
    command = [executable, '-hide_banner', '-nostdin', '-v', 'error', '-i', str(path),
               '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '1000', '-f', 'f32le', 'pipe:1']
    result = subprocess.run(command, capture_output=True, timeout=timeout)
    if result.returncode:
        detail = result.stderr.decode('utf-8', 'replace')[-500:]
        if b'Stream map' in result.stderr or b'matches no streams' in result.stderr:
            return {'sample_rate': 1000, 'bins': [], 'duration': 0.0, 'has_audio': False}
        raise RuntimeError('FFmpeg waveform decode failed: ' + detail)
    peaks = pcm_peaks(result.stdout, int(bins), sample_rate=100)
    samples = len(result.stdout) // 4
    return {'sample_rate': 1000, 'bins': peaks, 'duration': round(samples / 1000.0, 4),
            'has_audio': samples > 0}
