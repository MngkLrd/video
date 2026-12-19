"""Twitch VOD selective downloader. Never performs an unrestricted arbitrary-URL fetch.

Note: yt-dlp --download-sections needs FFmpeg and may re-encode. Temporary
files exist only for the lifetime of a processing job.
"""
from __future__ import annotations

import json
import math
import re
import shutil
from . import process as subprocess
from .supervision import launch,process_options
import sys
import threading
import time
import queue
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .core import validate_twitch_vod, probe_video


def validate_section(start, end, *, max_seconds=3600):
    try:
        a, b = float(start), float(end)
    except (TypeError, ValueError):
        raise ValueError('Неверные границы фрагмента.')
    if not math.isfinite(a) or not math.isfinite(b) or a < 0 or b-a < 3 or b-a > max_seconds:
        raise ValueError(f'Длительность фрагмента должна быть от 3 до {max_seconds} секунд.')
    if b > 86400 * 7:
        raise ValueError('Таймкод превышает допустимый диапазон.')
    return round(a, 3), round(b, 3)


def validate_scan_range(start, end, duration):
    """Validate an optional absolute VOD scan interval."""
    try:
        a, b, total = float(start), float(end), float(duration)
    except (TypeError, ValueError):
        raise ValueError('Неверные границы поиска.')
    if not all(math.isfinite(x) for x in (a, b, total)):
        raise ValueError('Границы поиска должны быть конечными числами.')
    if total < 3 or a < 0 or min(b,total)-a < 3 or b > total + .5:
        raise ValueError('Выбранный отрезок должен длиться не менее 3 секунд и находиться внутри VOD.')
    return round(a, 3), round(min(b, total), 3)


def scan_option_range(options, duration):
    start=options.get('range_start_seconds')
    end=options.get('range_end_seconds')
    return validate_scan_range(0 if start is None else start,duration if end is None else end,duration)

def clip_rows(rows,start,end,*,offset=0):
    result=[]
    for c in rows:
        if c['end']<=start or c['start']>=end:continue
        left=max(start,c['start']);right=min(end,c['end'])
        row={**c,'start':round(left-offset,3),'end':round(right-offset,3)}
        if c.get('words'):
            row['words']=clip_rows(c['words'],left,right,offset=offset)
            if row['words'] and len(row['words'])<len(c['words']) and 'text' in c:
                row['text']=' '.join(str(w.get('word') or w.get('text') or '').strip() for w in row['words'])
        if 'signals' in c and isinstance(c['signals'],dict):
            sig=dict(c['signals'])
            if left!=c['start']:
                from .short_review import move_points
                move_points(sig,c['start']-left)
            for key in ('anchor_offset','event_in','event_out'):
                if key in sig:
                    try:sig[key]=round(max(0.,min(right-left,float(c['start'])+float(sig[key])-left)),3)
                    except (ValueError,TypeError):sig.pop(key,None)
            for key in ('story_in','story_out'):
                if key in sig:
                    sig[key]=round(max(start,min(end,c['start']+float(sig[key])))-left,3)
            row['signals']=sig
        if 'seconds' in row:row['seconds']=round(right-left,3)
        result.append(row)
    return result

def absolute_rows(rows,start):
    return [{**row,'start':round(row['start']+start,3),'end':round(row['end']+start,3),
             **({'words':absolute_rows(row['words'],start)} if row.get('words') else {}),
             **({'parts':absolute_rows(row['parts'],start)} if 'parts' in row else {})}
            for row in rows]

def ranged_shorts(candidates,count,min_s,max_s,score,start,end,words,*,combine,review=True,metrics=None,cancelled=None):
    from .episode_engine import group_story_shorts
    scenes=group_story_shorts(clip_rows(candidates,start,end,offset=start),count,min_s,max_s,
                            score,end-start,clip_rows(words,start,end,offset=start),combine=combine,
                            review=review,metrics=metrics,cancelled=cancelled)
    return absolute_rows(scenes,start)

def ranged_mixed_shorts(candidates,count,min_s,max_s,score,start,end,words,*,
                        combine=False,review=True,metrics=None,cancelled=None):
    """One indexed pass over the existing scan. Mixed clips are always continuous."""
    from .episode_engine import select_shorts
    def eligible():
        for c in candidates:
            if cancelled and cancelled():raise InterruptedError('Отбор остановлен.')
            sig=c.get('signals') or {}
            if sig.get('micro_moment'):
                # clip_rows clamps offsets. Reject a partial exchange before
                # projecting onto the chosen range, even if padding still fits.
                a,b=sig.get('event_in'),sig.get('event_out')
                if a is None or b is None or not start-.001<=c['start']+a<=c['start']+b<=end+.001:continue
            if not c.get('parts'):yield c
    scenes=select_shorts(clip_rows(eligible(),start,end,offset=start),count,min_s,max_s,
                         score,end-start,clip_rows(words,start,end,offset=start),review=review,
                         metrics=metrics,cancelled=cancelled,mixed=True)
    return absolute_rows(scenes,start)


def ranged_plan(planner,candidates,words,start,end,*args,**kwargs):
    # Keep planning diversity and all timeline/utterance expansion inside the
    # requested time interval, not the complete VOD.
    plan=planner(clip_rows(candidates,start,end,offset=start),
                 clip_rows(words,start,end,offset=start),end-start,*args,**kwargs)
    return {**plan,'scenes':absolute_rows(plan['scenes'],start)}

def section_command(url: str, folder: Path, start: float, end: float,
                    quality: str='best', prefix: str='clip', *, info_file=None) -> list[str]:
    url = validate_twitch_vod(url)
    start, end = validate_section(start, end)
    if quality not in {'best', 'preview'}:
        raise ValueError('Неверное качество для загрузки.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', prefix):
        raise ValueError('Неверное имя фрагмента.')
    # -f is deliberately different for scouting and selected scene download.
    fmt = 'worst[height<=360]/worst' if quality == 'preview' else 'best[ext=mp4]/best'
    return [sys.executable,'-X','utf8','-u','-m','yt_dlp', '--no-playlist', '--newline','--progress',
            '--no-part', '--no-overwrites', '--merge-output-format', 'mp4',
            '--socket-timeout','9','--retries','1','--fragment-retries','1','--extractor-retries','0',
            '--download-sections', f'*{start:.3f}-{end:.3f}',
            *(['--force-keyframes-at-cuts'] if quality == 'best' else []), '-f', fmt,
            '--print', 'after_move:__FILE__:%(filepath)s',
            '-P', str(folder), '-o', f'{prefix}.%(ext)s',
            *(['--load-info-json',str(info_file)] if info_file is not None else [url])]


def find_section_file(folder: Path, prefix: str, reported: str | None) -> Path:
    folder = folder.resolve()
    if reported:
        p = Path(reported).resolve()
        if p.is_file() and p.parent == folder and p.suffix.lower() in {'.mp4','.mkv','.webm','.ts'}:
            return p
    matches = sorted([p for p in folder.glob(prefix + '*')
                      if p.is_file() and p.suffix.lower() in {'.mp4','.mkv','.webm','.ts'}],
                     key=lambda p:p.stat().st_mtime, reverse=True)
    if not matches:
        raise RuntimeError('yt-dlp не создал файл заданного фрагмента.')
    return matches[0]


TWITCH_STAGES = {
    'metadata': 'Twitch: получаю название и длительность записи',
    'access': 'Twitch: получаю доступ к воспроизведению',
    'retry_access': 'Twitch: повторяю запрос доступа к воспроизведению',
    'retry_metadata': 'Twitch: повторяю запрос метаданных',
    'timeline': 'Twitch: определяю длительность по медиаплейлисту',
    'timeline_parallel': 'Twitch: плейлист получен, уточняю длительность параллельно',
    'playlist': 'Twitch: загружаю плейлист с качествами',
    'retry_playlist': 'Twitch: повторяю загрузку плейлиста',
    'storyboard': 'Twitch: получаю данные кадров перемотки',
}
_ERRORS = {
    'access_denied': 'Twitch отказал в доступе к потоку. Проверьте авторизацию и предупреждение о контенте в Twitch; воспроизведение в плеере не передаёт разрешение фоновому загрузчику.',
    'missing_timeline': 'Плейлист получен, но ни метаданные, ни закрытые медиаплейлисты не дали проверяемую длительность записи.',
    'missing_metadata': 'На запрос метаданных Twitch не вернул запись. Это не обязательно означает, что ссылка удалена.',
    'missing_playback': 'Метаданные получены, но Twitch не выдал доступ к медиапотоку.',
    'transport': 'Сетевой запрос Twitch не завершился вовремя.',
    'invalid_metadata': 'Twitch вернул неожиданный ответ на запрос метаданных.',
}
def _probe_markers(stderr):
    lines=(stderr.decode('utf-8','replace') if isinstance(stderr,bytes) else stderr or '').splitlines()
    stage=next((line.partition(':')[2] for line in reversed(lines) if line.startswith('__CLIPPER_STAGE__:')),'metadata')
    code=next((line.partition(':')[2] for line in reversed(lines) if line.startswith('__CLIPPER_ERROR__:')),'unavailable')
    return TWITCH_STAGES.get(stage,TWITCH_STAGES['metadata']),code

def _probe_with_status(cmd,timeout,status,cancelled):
    # File-backed output avoids blocking Windows pipe shutdown or waiting
    # for a reader thread. Both streams are drained independently of the child.
    with tempfile.TemporaryDirectory(prefix='clipper_probe_',ignore_cleanup_errors=True) as scratch:
        stdout=Path(scratch)/'out'; stderr=Path(scratch)/'err'
        start=time.monotonic(); deadline=start+timeout
        def spawn():
            with stdout.open('wb') as out,stderr.open('wb') as err:
                return subprocess.Popen(cmd,stdout=out,stderr=err,stdin=subprocess.DEVNULL,**process_options())
        guard=launch(spawn,cancelled=cancelled or (lambda:False),status=status,timeout=min(25,timeout))
        proc=guard.proc
        stage='Twitch: запуск фонового загрузчика'
        previous='';last_note=start-4
        def report(force=False):
            nonlocal stage,previous,last_note
            try:log=stderr.read_text(encoding='utf-8',errors='replace')
            except OSError:log=''
            for line in log.splitlines():
                if line.startswith('__CLIPPER_STAGE__:'):
                    stage=TWITCH_STAGES.get(line.partition(':')[2].strip(),stage)
            now=time.monotonic()
            if stage!=previous:
                print(f'[Twitch] {stage} · {int(now-start)}/{timeout:g} сек',file=sys.stderr,flush=True)
            if force or stage!=previous or now-last_note>=3:
                if status:status(f'{stage} · {int(now-start)}/{timeout:g} сек')
                previous=stage; last_note=now
            return log
        try:
            while proc.poll() is None:
                if cancelled and cancelled():raise InterruptedError('Запрос Twitch отменён.')
                log=report()
                if time.monotonic()>=deadline:
                    raise subprocess.TimeoutExpired(cmd,timeout,stderr=log)
                time.sleep(.1)
            if cancelled and cancelled():raise InterruptedError('Запрос Twitch отменён.')
            log=report(True)
            return proc.returncode,stdout.read_text(encoding='utf-8',errors='replace'),log
        finally:
            guard.close()

def bounded_twitch_info(url: str, *, mode='media', timeout=None, status=None, cancelled=None, duration_hint=None) -> dict:
    url=validate_twitch_vod(url)
    timeout=timeout if timeout is not None else (35 if mode=='storyboard' else 65)
    cmd=[sys.executable,'-X','utf8','-u','-m','clipper.twitch_probe',url,mode]
    if mode=='media' and duration_hint is not None:
        length=float(duration_hint)
        if math.isfinite(length) and 3<=length<=7*86400:cmd.append(str(length))
    try:
        rc,out,err=_probe_with_status(cmd,timeout,status,cancelled)
    except subprocess.TimeoutExpired as e:
        stage,_=_probe_markers(e.stderr)
        raise RuntimeError(f'{stage}. Запрос не завершился за {timeout} сек. Предпросмотр не проверяет этот запрос.') from e
    except OSError as e:
        raise RuntimeError('Не удалось запустить фоновый загрузчик Twitch.') from e
    if rc:
        stage,code=_probe_markers(err)
        raise RuntimeError(f'{stage}. '+_ERRORS.get(code,'Фоновый запрос завершился ошибкой.'))
    try:data=json.loads(out)
    except (ValueError,TypeError) as e:raise RuntimeError('Twitch вернул некорректные данные записи.') from e
    if not isinstance(data,dict):raise RuntimeError('Twitch не вернул метаданные записи.')
    return data


def metadata(url: str, **kwargs) -> dict:
    data=bounded_twitch_info(url,mode='metadata',**kwargs)
    if not isinstance(data, dict) or data.get('is_live'):
        raise RuntimeError('Запись недоступна или это прямой эфир.')
    length = float(data.get('duration') or 0)
    if not math.isfinite(length) or length < 3 or length > 7*86400:
        raise RuntimeError('Не удалось определить длительность Twitch VOD.')
    raw_timestamp = data.get('timestamp')
    try:
        vod_timestamp = float(raw_timestamp) if raw_timestamp is not None else None
        if vod_timestamp is not None and (not math.isfinite(vod_timestamp) or vod_timestamp <= 0):
            vod_timestamp = None
    except (TypeError, ValueError):
        vod_timestamp = None
    timestamp_iso = (datetime.fromtimestamp(vod_timestamp, timezone.utc).isoformat(timespec='seconds')
                     if vod_timestamp is not None else '')
    return {
        'id': str(data.get('id') or ''),
        'duration': length,
        'name': str(data.get('title') or f'VOD {data.get("id", "")}')[:150],
        'uploader_id': str(data.get('uploader_id') or ''),
        # Twitch's yt-dlp extractor maps this field from the VOD's recorded_at /
        # publishedAt metadata. It is an estimate of the archive start, not a
        # frame-accurate synchronization anchor.
        'timestamp': vod_timestamp,
        'timestamp_iso': timestamp_iso,
        'timestamp_source': 'twitch_vod_metadata' if vod_timestamp is not None else '',
    }


def chunk_ranges(duration: float, seconds: int=600) -> list[tuple[float, float]]:
    if not 60 <= seconds <= 1800:
        raise ValueError('Временный блок анализа должен длиться 60–1800 секунд.')
    if not 3 <= duration <= 7*86400:
        raise ValueError('Некорректная продолжительность VOD.')
    return [(float(t), min(float(duration), float(t+seconds)))
            for t in range(0, math.ceil(duration), seconds)
            if min(float(duration),float(t+seconds))-t >= 3]
