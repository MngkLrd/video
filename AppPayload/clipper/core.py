"""Dependency-free storage, input validation and FFmpeg integration."""
from __future__ import annotations

import importlib.util
import math
import json
import os
import re
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

SUPPORTED_EXTENSIONS = {'.mp4', '.mkv', '.mov', '.webm', '.avi', '.m4v', '.ts', '.flv'}
GENRES = {'auto', 'talk', 'gaming', 'mixed'}
ASPECTS = {'16:9': (1280, 720), '9:16': (720, 1280), '1:1': (720, 720)}
FRAMINGS = {'contain', 'crop'}

def output_dimensions(aspect: str, resolution: int=720) -> tuple[int,int]:
    if aspect not in ASPECTS or type(resolution) is not int or resolution not in (720,1080):
        raise ValueError('Формат кадра или разрешение недоступны.')
    w,h=ASPECTS[aspect]
    return w*resolution//720,h*resolution//720
DEFAULT_SETTINGS = {
    'theme': 'dark',
    'default_genre': 'auto', 'short_min_s': 30, 'short_max_s': 90,
    'long_target_min': 30, 'default_aspect': '16:9',
    'default_framing': 'contain', 'quality': 'balanced',
    'output_dir': str(Path.home() / 'Videos' / 'Twitch AI Clipper'), 'output_dir_mode':'portable',
}
from . import process as subprocess
from .supervision import capture as guarded_capture



def timestamp() -> str:
    return time.strftime('%Y-%m-%d %H:%M:%S')


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def validate_twitch_vod(url: str) -> str:
    """Only direct twitch VOD URLs; reject arbitrary sites and live streams."""
    u = urlparse(url.strip())
    if u.scheme != 'https' or (u.hostname or '').lower() not in {'twitch.tv', 'www.twitch.tv', 'm.twitch.tv'}:
        raise ValueError('Нужна HTTPS-ссылка на Twitch VOD вида https://www.twitch.tv/videos/123456789')
    if u.username or u.password or u.port or u.fragment:
        raise ValueError('Недопустимые параметры адреса Twitch.')
    path = u.path.rstrip('/')
    m = re.fullmatch(r'/videos/([0-9]+)', path, re.I)
    if not m:
        m = re.fullmatch(r'/[a-zA-Z0-9_]+/v/([0-9]+)', path)
    if not m:
        raise ValueError('Принимаются ссылки на запись Twitch VOD, не на прямой эфир или профиль.')
    return f'https://www.twitch.tv/videos/{m.group(1)}'


def validate_local_path(raw: str) -> Path:
    p = Path(raw.strip().strip('"')).expanduser().resolve()
    if not p.is_file():
        raise ValueError('Файл не найден. Проверьте указанный путь.')
    if p.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError('Неподдерживаемый формат. Выберите видео MP4, MKV, MOV, WebM, AVI, TS или FLV.')
    return p


def validate_settings(value: dict) -> dict:
    result = dict(DEFAULT_SETTINGS)
    result.update({k: v for k, v in value.items() if k in result})
    if result['theme'] not in ('dark', 'light'):
        raise ValueError('Неизвестная тема оформления.')
    if result['default_genre'] not in GENRES: raise ValueError('Неизвестный тип контента.')
    if result['default_aspect'] not in ASPECTS: raise ValueError('Недоступное соотношение сторон.')
    if result['default_framing'] not in FRAMINGS: raise ValueError('Недоступный вариант кадрирования.')
    if result['quality'] not in {'fast', 'balanced', 'high'}: raise ValueError('Неизвестное качество экспорта.')
    for key, low, high in [('short_min_s', 10, 600), ('short_max_s', 10, 600), ('long_target_min', 5, 240)]:
        x = result[key]
        if type(x) is not int or not low <= x <= high: raise ValueError(f'{key}: допустимый диапазон {low}–{high}.')
    if result['short_min_s'] > result['short_max_s']: raise ValueError('Минимум ролика больше максимума.')
    if result['output_dir_mode'] not in {'portable','custom'}:raise ValueError('Неизвестный режим папки экспорта.')
    p = Path(result['output_dir']).expanduser()
    if not p.is_absolute(): raise ValueError('Папка экспорта должна быть абсолютным путём.')
    result['output_dir'] = str(p.resolve())
    return result


def probe_video(path: Path, ffprobe: str = 'ffprobe', *, include_streams=False, cancelled=lambda:False) -> dict:
    p = validate_local_path(str(path))
    run = guarded_capture([ffprobe, '-v', 'error', '-show_format', '-show_streams',
                         '-of', 'json', str(p)], capture_output=True, text=True,
                         encoding='utf-8', errors='replace', timeout=45,cancelled=cancelled)
    if run.returncode:
        raise ValueError('FFprobe не смог прочитать видео: ' + (run.stderr or 'неизвестная ошибка')[-400:])
    data = json.loads(run.stdout)
    video = next((s for s in data.get('streams', []) if s.get('codec_type') == 'video'), None)
    if not video: raise ValueError('В файле отсутствует видеодорожка.')
    try: duration = float(data.get('format', {}).get('duration') or video.get('duration') or 0)
    except (TypeError, ValueError): duration = 0.0
    fps_raw = str(video.get('avg_frame_rate') or video.get('r_frame_rate') or '0/1')
    try:
        fps_parts = fps_raw.split('/', 1)
        fps_num, fps_den = int(fps_parts[0]), int(fps_parts[1]) if len(fps_parts) > 1 else 1
        if fps_num <= 0 or fps_den <= 0: raise ValueError('invalid fps')
        rate = round(fps_num / fps_den, 6)
    except (ValueError, IndexError, ZeroDivisionError):
        fps_num, fps_den, rate = 30, 1, 30.0
    return {
        'duration': round(duration, 6), 'codec_name':video.get('codec_name',''), 'pix_fmt':video.get('pix_fmt',''), 'profile':video.get('profile',''), 'width': int(video.get('width') or 0),
        'height': int(video.get('height') or 0), 'fps': rate,
        'fps_num': fps_num, 'fps_den': fps_den, 'fps_raw': f'{fps_num}/{fps_den}',
        'size': p.stat().st_size,
        'audio': any(s.get('codec_type') == 'audio' for s in data.get('streams', [])),
        **({'streams':data.get('streams',[])} if include_streams else {}),
    }


def make_sample_command(input_file: str, output_file: str, start: float, length: int,
                        aspect: str, framing: str, quality: str = 'balanced',
                        ffmpeg: str = 'ffmpeg', *, resolution: int=720) -> list[str]:
    if aspect not in ASPECTS or framing not in FRAMINGS:
        raise ValueError('Неизвестный формат видео или кадрирование.')
    if not (0 <= start <= 1_000_000) or not (3 <= length <= 180):
        raise ValueError('Для тестового экспорта: начало >= 0 и длительность 3–180 секунд.')
    if quality not in {'fast', 'balanced', 'high'}: raise ValueError('Недоступный профиль качества.')
    width, height = output_dimensions(aspect,resolution)
    if framing == 'contain':
        vf = f'scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1'
    else:
        vf = f'scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={width}:{height},setsar=1'
    preset, crf = {'fast': ('veryfast', '24'), 'balanced': ('medium', '21'), 'high': ('slow', '18')}[quality]
    # Input is passed as a single subprocess argument: no shell injection.
    return [ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error',
            '-ss', str(start), '-i', str(input_file), '-t', str(length),
            '-map', '0:v:0', '-map', '0:a:0?', '-vf', vf,
            '-c:v', 'libx264', '-preset', preset, '-crf', crf,
            '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k',
            '-movflags', '+faststart', '-progress', 'pipe:1', '-nostats', str(output_file)]


def dependency_status() -> dict:
    ffmpeg = shutil.which('ffmpeg')
    ffprobe = shutil.which('ffprobe')
    yt = importlib.util.find_spec('yt_dlp') is not None
    whisper = importlib.util.find_spec('faster_whisper') is not None
    opencv = importlib.util.find_spec('cv2') is not None
    return {'ffmpeg': bool(ffmpeg), 'ffprobe': bool(ffprobe), 'yt_dlp': yt, 'faster_whisper': whisper, 'opencv': opencv,
            'python': sys.version.split()[0], 'ffmpeg_path': ffmpeg or '',
            'ffprobe_path': ffprobe or ''}


def atomic_write_json(path: Path, value: dict, *, compact=False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', delete=False, dir=path.parent, suffix='.tmp') as f:
            temp=Path(f.name)
            json.dump(value, f, indent=None if compact else 2,
                      separators=(',',':') if compact else None, ensure_ascii=False)
        os.replace(temp,path)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)


def make_clip_command(input_file: str, output_file: str, start: float, length: float,
                      aspect: str, framing: str, quality: str='balanced', ffmpeg: str='ffmpeg', *, resolution: int=720) -> list[str]:
    """Longer dynamic-length export, same safe FFmpeg argument handling as sample."""
    if not (math.isfinite(float(start)) and math.isfinite(float(length))):
        raise ValueError('Длительность / начало должны быть конечными числами.')
    if not (0 <= float(start) <= 1_000_000 and 1 <= float(length) <= 600):
        raise ValueError('Недопустимые границы фрагмента (1–600 секунд).')
    cmd = make_sample_command(input_file, output_file, float(start), 30, aspect, framing, quality, ffmpeg,resolution=resolution)
    cmd[cmd.index('-t')+1] = str(round(float(length),3))
    return cmd
