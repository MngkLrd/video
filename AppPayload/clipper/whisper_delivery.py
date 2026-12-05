"""Preinstalled offline Tiny and bounded, verified model downloads."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import http.client
import time
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
MODELS = ('tiny', 'base', 'small', 'medium')

@lru_cache(maxsize=1)
def model_catalog():
    return json.loads((APP_ROOT/'models'/'whisper_manifest.json').read_text(encoding='utf-8'))

def _sized(directory, files):
    try:
        return all((directory/key).stat().st_size==meta['size'] for key,meta in files.items())
    except OSError:
        return False

def cached_model_path(name, component_root=None):
    if name not in MODELS:
        return None
    catalog=model_catalog()[name]
    root=Path(component_root or os.environ.get('CLIPPER_COMPONENTS_DIR') or APP_ROOT/'user_data'/'components')
    managed=root/'whisper-models'/name
    marker=managed/'.ready'
    try:
        if marker.read_text(encoding='ascii').strip()==catalog['revision'] and _sized(managed,catalog['files']):
            return managed
    except (OSError,ValueError):
        pass
    bundled=APP_ROOT/'models'/'whisper'/name
    if _sized(bundled,catalog['files']):
        return bundled
    # Reuse an existing installation rather than pulling its weights again.
    cache=Path(os.environ.get('HF_HUB_CACHE') or os.environ.get('HUGGINGFACE_HUB_CACHE') or
               Path(os.environ.get('HF_HOME') or Path.home()/'.cache'/'huggingface')/'hub')
    for snapshot in cache.glob(f'models--Systran--faster-whisper-{name}/snapshots/*'):
        if _sized(snapshot,catalog['files']):
            return snapshot
    return None

def _verify(path, meta):
    if not path.is_file() or path.stat().st_size!=meta['size']:
        return False
    if 'sha256' in meta:
        with path.open('rb') as f:
            return hashlib.file_digest(f,'sha256').hexdigest()==meta['sha256']
    h=hashlib.sha1(f"blob {meta['size']}\0".encode('ascii'))
    with path.open('rb') as f:
        while block:=f.read(262144):
            h.update(block)
    return h.hexdigest()==meta['git_sha1']

def transfer(url, target, meta, progress, stop, *, timeout=30, attempts=4, max_seconds=7200):
    """Retry temporary failures and retain verified-length partial data for next attempt."""
    if _verify(target,meta):
        progress(meta['size'])
        return
    part=target.with_name(target.name+'.part')
    size=meta['size']
    deadline=time.monotonic()+max_seconds
    for attempt in range(attempts):
        if stop.is_set():
            raise InterruptedError('Загрузка Whisper прервана.')
        offset=part.stat().st_size if part.is_file() else 0
        if offset==size and _verify(part,meta):
            part.replace(target)
            progress(size)
            return
        if offset>=size:
            part.unlink(missing_ok=True)
            offset=0
        headers={'User-Agent':'Twitch-AI-Clipper','Accept-Encoding':'identity'}
        if offset:
            headers['Range']=f'bytes={offset}-'
        try:
            request=urllib.request.Request(url,headers=headers)
            with urllib.request.urlopen(request,timeout=timeout) as response:
                status=response.status
                if status==206:
                    content_range=response.headers.get('Content-Range','')
                    match=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',content_range)
                    if not match or int(match[1])!=offset or int(match[3])!=size:
                        part.unlink(missing_ok=True)
                        raise OSError('сервер прислал неверный диапазон')
                elif status==200:
                    offset=0
                else:
                    raise OSError(f'неожиданный HTTP {status}')
                received=offset
                with part.open('ab' if offset else 'wb') as out:
                    while received<size:
                        if stop.is_set():
                            raise InterruptedError('Загрузка Whisper прервана.')
                        if time.monotonic()>deadline:
                            raise TimeoutError('истёк лимит времени загрузки')
                        block=response.read1(min(256*1024,size-received)) if hasattr(response,'read1') else response.read(min(256*1024,size-received))
                        if not block:
                            break
                        out.write(block)
                        received+=len(block)
                        progress(received)
            if received!=size:
                raise OSError('соединение оборвалось до конца файла')
            if not _verify(part,meta):
                part.unlink(missing_ok=True)
                raise OSError('контрольная сумма файла не совпала')
            part.replace(target)
            progress(size)
            return
        except InterruptedError:
            raise
        except (OSError,EOFError,http.client.HTTPException) as exc:
            last=exc
            if isinstance(exc,urllib.error.HTTPError) and exc.code==416:
                part.unlink(missing_ok=True)
            if isinstance(exc,urllib.error.HTTPError) and exc.code in (401,403,404):
                break
            if time.monotonic()>=deadline:
                break
            if attempt<attempts-1 and stop.wait(min(4,attempt+1)):
                raise InterruptedError('Загрузка Whisper прервана.')
    detail=(f'HTTP {last.code}' if isinstance(last,urllib.error.HTTPError) else
            f'{last.reason}' if isinstance(last,urllib.error.URLError) else str(last))
    raise RuntimeError(f'Не удалось скачать {target.name} с Hugging Face: {detail[:170]}. '
                       'Проверьте доступ к сервису и повторите. Tiny уже есть в сборке.')

def prepare_model(name, component_root, update, stop):
    existing=cached_model_path(name,component_root)
    if existing is not None:
        return existing, None
    entry=model_catalog()[name]
    directory=Path(component_root)/'whisper-models'/name
    directory.mkdir(parents=True,exist_ok=True)
    total=sum(meta['size'] for meta in entry['files'].values())
    gap=sum(max(0,meta['size']-(directory/(file+'.part')).stat().st_size)
            if (directory/(file+'.part')).is_file() else meta['size']
            for file,meta in entry['files'].items() if not (directory/file).is_file()
            or (directory/file).stat().st_size!=meta['size'])
    if shutil.disk_usage(directory).free<gap+20*1024**2:
        raise RuntimeError(f'Не хватает места для Whisper {name}: освободите место в папке приложения.')
    complete=0
    last=0.
    for file,meta in entry['files'].items():
        def progress(amount):
            nonlocal last
            now=time.monotonic()
            if now-last>=.4 or amount==meta['size']:
                mb=(complete+amount)/1024**2
                update(f'Whisper {name}: {mb:.1f} / {total/1024**2:.1f} МБ · {file}',
                       min(98,(complete+amount)*98/total))
                last=now
        url=f"https://huggingface.co/Systran/faster-whisper-{name}/resolve/{entry['revision']}/{file}?download=true"
        update(f"Whisper {name}: подключение · {file}", min(98,complete*98/total))
        transfer(url,directory/file,meta,progress,stop)
        complete+=meta['size']
    return directory, entry['revision']
