"""Explicit, fast release checks. No assertion that AI makes publishable clips."""
from __future__ import annotations
import importlib.util
import shutil
import os
from pathlib import Path
from .core import probe_video

MODES_WITH_SPEECH={'speech','ollama','multimodal','vision_ollama'}

def machine_status(output_dir: str) -> dict:
    home=Path(output_dir).expanduser().resolve()
    probe=home if home.exists() else next((p for p in home.parents if p.exists()),Path.home())
    try: disk=shutil.disk_usage(probe); free=disk.free
    except OSError:free=0
    return {'ffmpeg':bool(shutil.which('ffmpeg')),'ffprobe':bool(shutil.which('ffprobe')),
            'yt_dlp':importlib.util.find_spec('yt_dlp') is not None,
            'faster_whisper':importlib.util.find_spec('faster_whisper') is not None,
            'opencv':importlib.util.find_spec('cv2') is not None,
            'output_dir':str(home),'free_bytes':free,'writable_parent':os.access(probe,os.W_OK)}

def preflight(opts:dict, source:dict, output_dir:str) -> dict:
    status=machine_status(output_dir);blocks=[];warn=[]
    backend=opts.get('backend','multimodal')
    if backend not in {'audio','visual','speech','multimodal','ollama','vision_ollama'}:
        blocks.append('Неизвестный метод анализа.')
    if not status['ffmpeg'] or not status['ffprobe']:
        blocks.append('Требуются FFmpeg и FFprobe в PATH.')
    if backend in MODES_WITH_SPEECH and not status['faster_whisper'] and opts.get('transcript_mode')!='existing':
        blocks.append('Требуется faster-whisper (install_ai_windows.bat).')
    if not status['writable_parent']:blocks.append('Нет разрешения на запись в каталог экспорта.')
    if status['free_bytes'] < 500*1024**2:blocks.append('Менее 500 МБ свободно в каталоге экспорта.')
    elif status['free_bytes'] < 3*1024**3:warn.append('Для длинных роликов желательно не менее 3 ГБ свободного места.')
    if source.get('kind')!='file' and not source.get('local_path'):
        blocks.append('Этот сценарий предназначен для локального файла. Для Twitch используйте автоанализ VOD.')
    file=Path(source.get('local_path') or '')
    if not file.is_file():blocks.append('Исходный файл отсутствует.')
    elif status['ffprobe']:
        try:
            info=probe_video(file)
            if info['duration']<3:blocks.append('Видео слишком короткое.')
            if not info['audio'] and backend in {'speech','ollama'}:blocks.append('Нет аудиодорожки для распознавания речи.')
            if not info['audio'] and backend=='multimodal':warn.append('Нет аудио: будет анализ только видеоряда.')
        except Exception as e:blocks.append('Видео не читается: '+str(e)[:200])
    wants_text_model = opts.get('review_ollama',False) or backend == 'ollama'
    wants_vision_model = backend == 'vision_ollama'
    if opts.get('review_ollama',False) and backend not in MODES_WITH_SPEECH and opts.get('transcript_mode')!='existing':
        blocks.append('Смысловая оценка требует режим с распознаванием речи.')
    if wants_text_model or wants_vision_model:
        for requested in ([opts.get('ollama_model','qwen2.5:3b')] if wants_text_model else []) + ([opts.get('vision_model','llava:7b')] if wants_vision_model else []):
            try:check_text_model(requested)
            except ValueError as exc:blocks.append(str(exc))
    return {'ready':not blocks,'blockers':blocks,'warnings':warn,'machine':status}


def check_text_model(model: str):
    from .components import ollama_models, installed_ollama_models, ollama_executable
    running=ollama_models()
    names=sorted(set((running or [])+installed_ollama_models()))
    if model in names or model+':latest' in names:return
    if running is None and ollama_executable() and not names:
        # Custom service account/cache may not be visible offline; validate in job after start.
        return
    if not ollama_executable() and running is None:raise ValueError('Ollama не установлена. Откройте AI-компоненты.')
    raise ValueError(f'Модель {model} не установлена. Выберите уже скачанную модель.')
