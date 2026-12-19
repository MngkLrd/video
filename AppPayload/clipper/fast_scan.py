"""Single-pass, bounded-memory, audio-first VOD discovery.

One FFmpeg process decodes a low-bandwidth VOD HLS variant to PCM, passed as
numpy arrays to faster-whisper. No temporary preview MP4s and no PyAV.decode.
The stream still requires network transfer; the entire audio timeline is scanned.
"""
from __future__ import annotations

import importlib
import math
import re
import array
import sys
import queue
import threading
import tempfile
import os
import shutil
import time
from dataclasses import dataclass,replace
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit


from . import process as subprocess

from .analysis import create_candidates, transcribe_input
from .core import validate_twitch_vod
from .timing import TimebaseLedger

SAMPLE_RATE = 16000

@dataclass(frozen=True)
class StreamSource:
    url: str
    duration: float
    name: str
    headers: dict[str, str]
    bitrate_kbps: float | None
    quality: str
    media_info: dict | None = None


def select_stream_formats(formats: list[dict]) -> dict:
    """Prefer actual audio-only HLS, else the least expensive HLS video stream.

    Do not choose thumbnails, DRM-protected tracks, or duplicate non-HLS URLs.
    """
    matches=[]
    for item in formats or []:
        url=str(item.get('url',''))
        scheme=urlsplit(url).scheme.lower()
        if scheme not in {'http','https'}:continue
        if item.get('has_drm'):continue
        protocol=str(item.get('protocol',''))
        if 'm3u8' not in protocol and '.m3u8' not in urlsplit(url).path.lower():continue
        if item.get('acodec') in {'none',None}:continue
        audio_only=item.get('vcodec')=='none'
        bitrate=item.get('tbr')
        try: bitrate=float(bitrate) if bitrate is not None else None
        except (TypeError,ValueError):bitrate=None
        height=item.get('height')
        try: height=int(height) if height is not None else 9999
        except (TypeError,ValueError):height=9999
        # Don't prefer bogus 0 kbps over an explicitly low actual variant.
        key=(0 if audio_only else 1, bitrate if bitrate and bitrate>0 else 100000, height)
        matches.append((key,item))
    if not matches:raise RuntimeError('Не удалось найти пригодный HLS-поток Twitch. Попробуйте прежний режим по временным блокам.')
    return min(matches,key=lambda x:x[0])[1]


def resolve_twitch_stream(vod_url: str, **kwargs) -> StreamSource:
    url=validate_twitch_vod(vod_url)
    from .remote import bounded_twitch_info
    info=bounded_twitch_info(url,mode='media',**kwargs)
    if not isinstance(info,dict) or info.get('is_live'):
        raise RuntimeError('Не удалось прочитать запись Twitch VOD (live не поддерживается).')
    duration=float(info.get('duration') or 0)
    if not math.isfinite(duration) or not 3<=duration<=7*86400:
        raise RuntimeError('Неизвестна длительность VOD.')
    return _media_source(info,select_stream_formats(info.get('formats') or []),duration)

def _media_source(info,stream,duration):
    headers={str(k):str(v) for k,v in {**(info.get('http_headers') or {}),
                                         **(stream.get('http_headers') or {})}.items()
             if str(k).lower() in {'user-agent','referer','origin','authorization'}
             and '\r' not in str(v) and '\n' not in str(v)}
    bitrate=stream.get('tbr')
    try: bitrate=float(bitrate) if bitrate else None
    except (TypeError,ValueError):bitrate=None
    return StreamSource(url=stream['url'],duration=duration,
                        name=str(info.get('title') or 'Twitch VOD')[:150],
                        headers=headers,bitrate_kbps=bitrate,
                        quality=str(stream.get('format_id','unknown')), media_info=info)


def _alternate_media_source(source):
    """Return a video variant carrying audio when the audio-only HLS fails."""
    if not source.media_info:
        return None
    alternatives=[f for f in source.media_info.get('formats',[]) if
                  f.get('url')!=source.url and f.get('vcodec') not in ('none',None)]
    try:
        return _media_source(source.media_info,select_stream_formats(alternatives),source.duration)
    except RuntimeError:
        return None

def pcm_command(source: StreamSource, offset_seconds=0., ffmpeg='ffmpeg', sample_rate=SAMPLE_RATE) -> list[str]:
    """FFmpeg may perform HLS seeking with -ss; output timelines are relative to offset."""
    if not shutil.which(ffmpeg):raise RuntimeError('FFmpeg не найден в PATH.')
    cmd=[ffmpeg,'-hide_banner','-nostdin','-loglevel','error']
    if urlsplit(source.url).scheme.lower() in {'http','https'}:
        cmd.extend(['-rw_timeout','20000000','-reconnect','1',
                    '-reconnect_streamed','1','-reconnect_delay_max','5'])
    if source.headers:
        if 'User-Agent' in source.headers:cmd.extend(['-user_agent',source.headers['User-Agent']])
        extra=''.join(f'{k}: {v}\r\n' for k,v in source.headers.items() if k.lower()!='user-agent')
        if extra:cmd.extend(['-headers',extra])
    if offset_seconds>0:cmd.extend(['-ss',f'{offset_seconds:.3f}'])
    cmd.extend(['-i',source.url,'-t',f'{max(0.01,source.duration-offset_seconds):.3f}',
                '-map','0:a:0','-vn','-ac','1','-ar',str(sample_rate),
                '-c:a','pcm_s16le','-f','s16le','pipe:1'])
    return cmd


def pcm_levels(audio: np.ndarray, interval=1.) -> list[float]:
    """Vectorized dBFS; avoids second FFmpeg pass and Python-per-sample loop."""
    import numpy as np
    n=max(1,int(SAMPLE_RATE*interval)); levels=[]
    for i in range(0,len(audio),n):
        part=audio[i:i+n]
        if len(part)==0:continue
        rms=float(np.sqrt(np.mean(np.square(part,dtype=np.float32))))
        levels.append(round(20*math.log10(max(1e-7,rms)),2))
    return levels


def pcm_levels_bytes(raw: bytes, interval=1., sample_rate=SAMPLE_RATE) -> list[float]:
    """Exact 16-bit RMS without NumPy/native DLLs, for audio-only discovery."""
    samples=array.array('h')
    samples.frombytes(raw)
    if sys.byteorder!='little':samples.byteswap()
    n=max(1,int(sample_rate*interval))
    levels=[]
    for i in range(0,len(samples),n):
        part=samples[i:i+n]
        if part:
            rms=math.sqrt(sum(x*x for x in part)/len(part))/32768.
            levels.append(round(20*math.log10(max(1e-7,rms)),2))
    return levels


def transcribe_pcm(audio: np.ndarray, model_name: str, language: str, cancelled: Callable[[],bool],
                   *,fast:bool=True,status=None,progress=None,word_timestamps=False) -> list[dict]:
    rows,_=transcribe_input(audio,model_name,language,cancelled,progress=progress,fast=fast,status=status,
                            word_timestamps=word_timestamps)
    return rows


def _speech_in_gap(samples):
    """Consult the bundled Whisper VAD only on a suspected decoder echo."""
    from faster_whisper.vad import get_speech_timestamps
    spans=get_speech_timestamps(samples,min_silence_duration_ms=300,speech_pad_ms=0)
    return sum(s['end']-s['start'] for s in spans)>=len(samples)*.5


def _repair_context_echo(rows,previous,samples,transcribe,cancelled,status=None):
    """Repair one bounded prefix when prior speech is repeated after a long ASR hole.

    All timings are relative to the current PCM chunk. Never append speculative
    text to the original echo or shift the untouched remainder of the chunk.
    """
    if not previous or not rows or rows[0]['start']<7:return rows
    gap,stop=rows[0]['start'],rows[0]['end']
    if stop>26 or stop<=gap or (len(rows)>1 and rows[1]['start']<stop):return rows
    def phrases(text):
        tokens=re.findall(r'\w+',text.casefold())
        return {tuple(tokens[i:i+4]) for i in range(len(tokens)-3)
                if len(set(tokens[i:i+4]))>=3}
    old=phrases(previous)
    if not old.intersection(phrases(rows[0]['text'])):return rows
    if cancelled():raise InterruptedError('Анализ остановлен.')
    try:
        if not _speech_in_gap(samples[:round(gap*SAMPLE_RATE)]):return rows
        if status:status(f'Whisper · перепроверяю пропуск речи ({stop:.0f} сек)')
        fresh=transcribe(samples[:round(stop*SAMPLE_RATE)])
    except InterruptedError:raise
    except (ImportError,RuntimeError,ValueError,OSError):
        # This optional recovery must not discard an otherwise usable chunk.
        return rows
    if cancelled():raise InterruptedError('Анализ остановлен.')
    if (len(fresh)<2 or fresh[0]['start']>2 or fresh[-1]['end']<gap or
            any(not 0<=r['start']<r['end']<=stop for r in fresh) or
            any(a['end']>b['start'] for a,b in zip(fresh,fresh[1:]))):return rows
    covered=sum(max(0.,min(gap,r['end'])-r['start']) for r in fresh)
    text=' '.join(r['text'] for r in fresh)
    if covered<gap*.45 or len(phrases(text)-old)<5 or old.intersection(phrases(fresh[-1]['text'])):
        return rows
    if status:status('Whisper · восстановлена речь на границе блоков')
    return fresh+rows[1:]


class StreamReadFailure(RuntimeError):
    """Recoverable FFmpeg stream EOF, timeout or decode failure."""


def _reader(proc, queue_out: queue.Queue, halt: threading.Event):
    """A single EOF marker, after all already received bytes are queued."""
    def send(block):
        while not halt.is_set():
            try:queue_out.put(block,timeout=.15);return
            except queue.Full:pass
    try:
        while not halt.is_set():
            block=proc.stdout.read(32768)
            if not block:break
            send(block)
    except (OSError,ValueError):pass
    finally:send(b'')


def _read_pcm_chunk(chunks: queue.Queue, expected: int, *, cancelled, proc,
                    stall_timeout: float, pending: bytearray, first_data=None, max_block_wait=None,
                    startup_timeout=None, on_warming=None, on_reading=None, final_block=False, sample_rate=SAMPLE_RATE) -> bytes:
    """Collect exactly expected bytes, without blocking indefinitely on stdout.read."""
    raw = bytearray()
    last_progress = time.monotonic()
    began=last_progress;last_note=began
    deadline=began+max_block_wait if max_block_wait else math.inf
    while len(raw) < expected:
        if cancelled():
            raise InterruptedError('Анализ отменён пользователем.')
        if time.monotonic()>deadline:
            raise StreamReadFailure("Twitch не передал полный аудиоблок вовремя.")
        if pending:
            length = min(len(pending), expected-len(raw))
            raw.extend(pending[:length]); del pending[:length]
            last_progress = time.monotonic()
            if on_reading and last_progress-last_note>=2:
                on_reading(len(raw)/(sample_rate*2),expected/(sample_rate*2),last_progress-began)
                last_note=last_progress
            continue
        try:
            part=chunks.get(timeout=.20)
        except queue.Empty:
            now=time.monotonic()
            waiting=startup_timeout if not raw and startup_timeout else stall_timeout
            if on_warming and not raw and now-last_note>=5:
                on_warming(now-began,waiting)
                last_note=now
            elif on_reading and raw and now-last_note>=3:
                on_reading(len(raw)/(sample_rate*2),expected/(sample_rate*2),now-began)
                last_note=now
            if now-last_progress > waiting:
                raise StreamReadFailure(f'FFmpeg не передаёт аудио {waiting:.0f} сек.')
            # The reader may still have buffered bytes after FFmpeg exits.
            # Only its EOF marker proves there are no more bytes.
            continue
        if not part:
            if len(raw) == expected:
                break
            # Real HLS/audio durations can differ by codec padding. Do not
            # retry an otherwise complete VOD for a sub-quarter-second tail.
            if final_block and raw and expected-len(raw)<=int(sample_rate*2*.2) and proc.poll() in (0,None):
                return bytes(raw[:len(raw)//2*2])
            raise StreamReadFailure('Аудиопоток завершился раньше ожидаемого времени.')
        if first_data is not None:
            first_data();first_data=None
        pending.extend(part)
    return bytes(raw)


def _ffmpeg_diagnostic(errfile):
    """Return only an error category, never the signed URL from FFmpeg stderr."""
    try:
        errfile.seek(0,2);size=errfile.tell()
        errfile.seek(max(0,size-8192))
        message=errfile.read().decode('utf-8','replace').lower()
    except (OSError,ValueError):return ''
    for terms,label in (
        (('403 forbidden','http error 403','server returned 403'),'HTTP 403: CDN отказал в доступе'),
        (('404 not found','http error 404','server returned 404'),'HTTP 404: сегмент не найден'),
        (('429 too many','http error 429'),'HTTP 429: слишком много запросов'),
        (('certificate','tls','ssl'),'TLS: ошибка защищённого соединения'),
        (('failed to resolve','getaddrinfo','name or service not known'),'DNS: не найден адрес CDN'),
        (('timed out','timeout','connection reset'),'сетевой тайм-аут/разрыв подключения'),
        (('matches no streams','stream map','does not contain any stream'),'аудиодорожка отсутствует'),
        (('option not found','unrecognized option'),'FFmpeg не поддерживает параметр'),
        (('invalid data','error when loading first segment'),'не удалось прочитать HLS-сегмент'),
    ):
        if any(x in message for x in terms):return label
    return ''


def scan_pcm_source(source: StreamSource, *, seconds_per_chunk: int=120,
                    model_name: str='base', language: str='auto', speech: bool=True,
                    cancelled: Callable[[],bool],
                    on_chunk: Callable[[int,float,list[dict],list[dict],dict],None],
                    start_seconds: float=0., genre='auto',
                    min_seconds: float=25, max_seconds:float=120,
                    transcriber=transcribe_pcm, executable='ffmpeg',
                    stall_timeout: float=35., max_retries: int=2,
                    on_process: Callable[[subprocess.Popen | None],None] | None=None,
                    context_seconds: float=8.,
                    refresh_source: Callable[[],StreamSource] | None=None,
                    prefetch_seconds: float=120., on_status=None, startup_timeout=None,
                    startup_chunk_seconds: int=15, transport='direct', temp_root=None,
                    build_scenes=True, fast_asr=True, digest_audio=False, word_timestamps=False,
                    analyze_voice=False) -> dict:
    """Stream PCM through bounded queue with restart at last committed checkpoint.

    Any incomplete chunk is discarded on retry. Checkpoint callback must commit
    atomically; no partial changes to the current chunk are retried or saved.
    """
    if on_status:on_status('Подготовка аудио · проверяю параметры')
    np=None
    sample_rate=SAMPLE_RATE if speech else 8000
    is_remote=urlsplit(source.url).scheme.lower() in ('http','https')
    source_label='Twitch' if is_remote else 'Локальный файл'
    if speech:
        if on_status:on_status('Подготовка Whisper · загрузка NumPy')
        try:import numpy as np
        except ImportError as exc:
            raise RuntimeError('Для распознавания речи нужен NumPy.') from exc
        if on_status:on_status('NumPy загружен · готовлю поток')
    elif on_status:on_status('Анализ звука · без запуска NumPy и Whisper')
    if transport not in {'direct','manifest'}:raise ValueError('Неверный путь подключения.')
    if seconds_per_chunk<30 or seconds_per_chunk>600:
        raise ValueError('Блок быстрого анализа должен быть 30–600 секунд.')
    if type(startup_chunk_seconds) is not int or not 5<=startup_chunk_seconds<=30:
        raise ValueError('Первый проверочный блок аудио должен длиться 5–30 секунд.')
    if start_seconds<0 or start_seconds>=source.duration:
        raise ValueError('Неверное начало аудиопотока.')
    if not 1<=stall_timeout<=600 or not 0<=max_retries<=10 or not 0<=context_seconds<=20 or not 0<=prefetch_seconds<=240:
        raise ValueError('Неверные параметры контроля аудиопотока.')
    offset=float(start_seconds)
    began=time.monotonic(); chunks_done=0; max_buffer=0; restarts=0; refreshes=0
    ledger=TimebaseLedger(float(start_seconds))
    decode_elapsed=0.;asr_elapsed=0.;prefetch_peak=0
    digest_totals={"asr_windows":0,"vad_speech_seconds":0.,"asr_skipped_seconds":0.,"unverified_vad_blocks":0,"batch_blocks":0}
    overlap=np.empty(0,dtype=np.float32) if speech else None
    previous_text=''
    while offset < source.duration-.25:
        if cancelled():raise InterruptedError('Анализ отменён пользователем.')
        flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
        if on_status:on_status(f'FFmpeg · подготовка декодера {source.quality}')
        errfile=tempfile.TemporaryFile(mode='w+b')
        proc=None; reader=None; halt=threading.Event(); local_tmp=None
        connection_chunks_done=0
        try:
            if on_status:on_status(f"{source_label} · открываю аудио · {source.quality}" if restarts==0 else f"Переподключение к аудио · {source.quality} · попытка {restarts+1}")
            if transport=='manifest':
                from .hls_fallback import local_manifest
                if on_status:on_status(f'HLS · получаю список сегментов {source.quality}')
                local_tmp=tempfile.TemporaryDirectory(prefix='clipper_hls_',dir=temp_root)
                manifest=Path(local_tmp.name)/'window.m3u8'
                try:origin=local_manifest(source,offset,manifest)
                except Exception as exc:
                    code=getattr(exc,'code',None)
                    label=f' (HTTP {code})' if type(code) is int else ''
                    raise StreamReadFailure('HLS: не удалось получить временную шкалу сегментов'+label+'.') from exc
                local_src=replace(source,url=str(manifest),duration=source.duration-origin)
                cmd=pcm_command(local_src,max(0.,offset-origin),executable,sample_rate)
                cmd[cmd.index('-i'):cmd.index('-i')]=['-protocol_whitelist','file,http,https,tcp,tls,crypto']
            else:
                cmd=pcm_command(source,offset,executable,sample_rate)
            if on_status:on_status(f"FFmpeg · запуск процесса · {source.quality}")
            proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=errfile,
                                  creationflags=flags,bufsize=0)
            if on_process:on_process(proc)
            if on_status:on_status(f"FFmpeg · PID {proc.pid} · ожидаю аудио")
            # Buffer up to the next audio chunk while ASR processes this one.
            # This turns the old 1.5-second socket buffer into actual network/ASR
            # overlap. Memory remains bounded (<= ~7.8MB of queued PCM).
            qmax=max(3,min(240,math.ceil(min(prefetch_seconds,seconds_per_chunk)*sample_rate*2/32768)))
            q=queue.Queue(maxsize=qmax)
            reader=threading.Thread(target=_reader,args=(proc,q,halt),daemon=True,name='ffmpeg-pcm-reader')
            reader.start()
            pending=bytearray()
            while offset < source.duration-.25:
                if cancelled():raise InterruptedError('Анализ отменён пользователем.')
                # Do not make the user wait for a full minute before the first
                # checkpoint. Validate the Twitch audio path with a short bootstrap
                # block, then return to the configured steady-state chunk size.
                chunk_target=min(seconds_per_chunk,startup_chunk_seconds) if connection_chunks_done==0 else seconds_per_chunk
                expected=int(min(chunk_target,source.duration-offset)*sample_rate)*2
                # A chunk has to be complete for reliable timestamps and a checkpoint.
                fetch_start=time.monotonic()
                opening=connection_chunks_done==0
                raw=_read_pcm_chunk(q,expected,cancelled=cancelled,proc=proc,
                                    stall_timeout=stall_timeout,pending=pending,
                                    max_block_wait=max(40,chunk_target*2,(startup_timeout or 0)+30),
                                    startup_timeout=startup_timeout if opening else None,
                                    on_warming=(lambda elapsed,limit:on_status(f'{source_label}: жду первые данные аудио · {source.quality} · {elapsed:.0f}/{limit:.0f} сек')) if opening and on_status else None,
                                    on_reading=(lambda got,total,elapsed:on_status(f'{source_label}: получено {got:.0f}/{total:.0f} сек аудио · {source.quality}')) if on_status else None,
                                    first_data=(lambda:on_status("Аудио поступает · проверяю первый блок")) if on_status and opening else None,
                                    final_block=source.duration-offset<=chunk_target+.001,sample_rate=sample_rate)
                decode_elapsed+=time.monotonic()-fetch_start
                prefetch_peak=max(prefetch_peak,q.qsize()*32768)
                max_buffer=max(max_buffer,len(raw)+len(pending)+q.qsize()*32768)
                sample_count=len(raw)//2
                seconds=sample_count/sample_rate
                voice_seconds=0.
                if speech:
                    samples=np.frombuffer(raw,dtype='<i2').astype(np.float32)/32768.
                    levels=pcm_levels(samples)
                else:
                    levels=pcm_levels_bytes(raw,sample_rate=sample_rate)
                if speech:
                    if on_status:on_status(f"Аудио получено · Whisper: блок {chunks_done+1} ({seconds:.0f} сек)")
                    context_len=len(overlap)/SAMPLE_RATE
                    prepared=np.concatenate((overlap,samples)) if len(overlap) else samples
                    asr_started=time.monotonic()
                    def speech_pass(samples):
                        if transcriber is transcribe_pcm:
                            return transcriber(samples,model_name,language,cancelled,fast=fast_asr,
                                word_timestamps=word_timestamps,
                                status=(lambda msg:on_status('Whisper: '+msg)) if on_status else None,
                                progress=(lambda sec:on_status(f'Whisper: блок {chunks_done+1} · распознано {sec:.0f} сек')) if on_status else None)
                        return transcriber(samples,model_name,language,cancelled)
                    if digest_audio and transcriber is transcribe_pcm:
                        from .digest_audio import digest_transcribe
                        raw_words,context_len,digest_stats=digest_transcribe(prepared,context_len,model_name,language,cancelled,
                            status=(lambda msg:on_status('Whisper: '+msg)) if on_status else None,
                            progress=(lambda sec:on_status(f'Whisper: пакетный блок {chunks_done+1} · {sec:.0f} сек')) if on_status else None)
                        for key in ('asr_windows','vad_speech_seconds','asr_skipped_seconds'):
                            digest_totals[key]+=digest_stats.get(key) or 0
                        digest_totals['unverified_vad_blocks']+=int(digest_stats.get('vad_speech_seconds') is None)
                        digest_totals['batch_blocks']+=int(digest_stats.get('asr_mode')=='vad_batch' and bool(raw_words))
                    else:
                        raw_words=speech_pass(prepared)
                    # Some short model outputs contain only the supplied context.
                    # In that case fall back to a fresh pass over the current chunk.
                    # An entirely silent/current low-level chunk is a normal VAD
                    # result; do not transcribe it twice just because context spoke.
                    if not digest_audio and context_len and levels and max(levels)>-46 and not any(float(w['end'])>context_len+.12 for w in raw_words):
                        raw_words=speech_pass(samples)
                        context_len=0.
                    asr_elapsed+=time.monotonic()-asr_started
                    # Snapshot actual producer lead after transcription: the
                    # decoder has been fetching *next* audio while ASR worked.
                    prefetch_peak=max(prefetch_peak,q.qsize()*32768)
                    max_buffer=max(max_buffer,len(raw)+len(pending)+q.qsize()*32768)
                    words=[]
                    for row in raw_words:
                        a=float(row['start'])-context_len;b=float(row['end'])-context_len
                        if b<=.12 or a>=seconds:continue
                        segment={'start':round(max(0.,a),3),'end':round(min(seconds,b),3),'text':row['text']}
                        if word_timestamps and row.get('words'):
                            aligned=[]
                            for w in row['words']:
                                x,y=w['start']-context_len,w['end']-context_len
                                if (x+y)*.5<0 or (x+y)*.5>=seconds:continue
                                aligned.append({**w,'start':round(max(0.,x),3),'end':round(min(seconds,y),3)})
                            if not aligned:continue
                            segment['words']=aligned
                            if len(aligned)!=len(row['words']):
                                segment['text']=' '.join(w['word'].strip() for w in aligned)
                        words.append(segment)
                    if context_len and not digest_audio and fast_asr and model_name=='tiny' and word_timestamps:
                        repair_start=time.monotonic()
                        words=_repair_context_echo(words,previous_text,samples,speech_pass,cancelled,on_status)
                        asr_elapsed+=time.monotonic()-repair_start
                    if analyze_voice and not digest_audio and words:
                        from .voice_activity import measure_voice
                        if cancelled():raise InterruptedError('Анализ остановлен.')
                        voice_start=time.monotonic()
                        try:
                            words=measure_voice(words,samples,sample_rate)
                        except (ImportError,ArithmeticError,ValueError):
                            # The optional measurements must not invalidate a
                            # completed transcription or restart a VOD download.
                            analyze_voice=False
                            if on_status:on_status('Анализ голоса недоступен. Продолжаю по речи и громкости.')
                        voice_seconds=time.monotonic()-voice_start
                else:words=[]
                scenes=create_candidates(seconds,levels,words,genre,min_seconds,max_seconds,20) if build_scenes else []
                from .remote import absolute_rows
                absolute_words=absolute_rows(words,offset)
                absolute_scenes=[{**s,'start':round(offset+s['start'],3),
                                  'end':round(offset+s['end'],3)} for s in scenes]
                end_offset=offset+seconds
                checkpoint_timing=ledger.record(offset,end_offset,sample_count,sample_rate)
                stats={'processed_seconds':round(end_offset,2),
                       'scan_elapsed_seconds':round(time.monotonic()-began,2),
                       'preview_bytes_saved':0,'pcm_max_buffer_bytes':max_buffer,
                       'chunk_audio_seconds':round(seconds,2),'stream_restarts':restarts,
                       'timebase':checkpoint_timing,
                       'fetch_wait_seconds':round(decode_elapsed,2),
                       'prefetch_peak_bytes':prefetch_peak,
                       'asr_seconds':round(asr_elapsed,2),
                       'voice_chunk_s':round(voice_seconds,5),
                       'speed_x':round((end_offset-start_seconds)/max(.01,time.monotonic()-began),2),
                       # One-second RMS bins are forwarded to the checkpoint owner;
                       # they are never retained by the streaming decoder itself.
                       'audio_levels_dbfs':levels}
                if digest_audio and speech and transcriber is transcribe_pcm:stats['digest_audio']=digest_stats
                on_chunk(chunks_done,end_offset,absolute_scenes,absolute_words,stats)
                chunks_done+=1
                connection_chunks_done+=1
                offset=end_offset
                length=int(context_seconds*SAMPLE_RATE)
                if speech:overlap=samples[-length:].copy() if length else np.empty(0,dtype=np.float32)
                if speech and length and model_name=='tiny' and word_timestamps:
                    previous_text=' '.join(r['text'] for r in words if r['end']>seconds-context_seconds)
            # FFmpeg is stopped in finally; avoid waiting for it to drain oversized tail.
        except StreamReadFailure as exc:
            diagnostic=_ffmpeg_diagnostic(errfile)
            if diagnostic and on_status:on_status('FFmpeg · '+diagnostic)
            if cancelled():raise InterruptedError('Анализ отменён пользователем.') from exc
            if 'HTTP 403' in (str(exc)+' '+diagnostic):
                raise RuntimeError('Twitch не дал доступ к аудиосегменту (HTTP 403). Проверьте доступ в Twitch.') from None
            if restarts>=max_retries and not is_remote:
                raise RuntimeError(f'Не удалось прочитать локальное аудио на {offset:.1f} сек: {exc}') from exc
            if restarts>=max_retries:
                raise RuntimeError(f'Аудиопоток не восстановился после {restarts} повторов на {offset:.1f} сек: {exc} '+(f'[{diagnostic}] ' if diagnostic else '')+
                                   'Проверьте доступ к VOD и повторите задачу; можно временно выбрать быстрый поиск по кадрам.') from exc
            restarts+=1
            previous=source
            # Stop the failed decoder before network recovery; no lingering
            # process may hold the stream/pipe while the next request is made.
            halt.set()
            if proc is not None:
                if proc.poll() is None:proc.kill()
                proc.wait(timeout=5)
            if on_status:on_status(f'Аудиопоток прерван · восстановление {restarts}/{max_retries}')
            # The alternate quality is already authorized. Try it first,
            # without another GraphQL roundtrip.
            candidate=_alternate_media_source(previous) if connection_chunks_done==0 and restarts==1 else None
            fresh=None
            if candidate is None and refresh_source is not None:
                try:
                    fresh=refresh_source()
                    if abs(float(fresh.duration)-float(previous.duration))>2:
                        raise RuntimeError('Длительность VOD изменилась; автоматическое восстановление небезопасно.')
                    refreshes+=1
                except InterruptedError:raise
                except Exception as error:
                    if isinstance(error,RuntimeError) and 'Длительность VOD изменилась' in str(error):
                        raise
            if candidate is None:
                candidate=fresh or previous
                if fresh is not None and fresh.url==previous.url:
                    candidate=_alternate_media_source(fresh) or candidate
            source=candidate
            if on_status:
                if source.quality!=previous.quality:
                    on_status(f"Аудио не ответило · переключаю источник на {source.quality} · попытка {restarts}/{max_retries}")
                elif fresh is not None and fresh.url!=previous.url:
                    on_status(f"Аудио не ответило · обновлён доступ Twitch · попытка {restarts}/{max_retries}")
                else:
                    on_status(f"Аудио не ответило · повторное подключение {restarts}/{max_retries}")
            overlap=np.empty(0,dtype=np.float32) if speech else None  # Never reuse unverified PCM after reconnect.
        finally:
            halt.set()
            if proc is not None:
                if proc.poll() is None:
                    proc.kill()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
                if on_process:on_process(None)
            if reader:reader.join(timeout=2)
            if proc is not None and proc.stdout and (not reader or not reader.is_alive()):proc.stdout.close()
            errfile.close()
            if local_tmp is not None:local_tmp.cleanup()
    return {'chunks':chunks_done,'elapsed_seconds':round(time.monotonic()-began,2),
            'pcm_max_buffer_bytes':max_buffer,'decoded_audio_seconds':round(offset-start_seconds,2),
            'stream_variant':source.quality,'estimated_stream_kbps':source.bitrate_kbps,
            'stream_restarts':restarts,'fetch_wait_seconds':round(decode_elapsed,2),
            'prefetch_peak_bytes':prefetch_peak,
            'asr_seconds':round(asr_elapsed,2),
            'speed_x':round((offset-start_seconds)/max(.01,time.monotonic()-began),2),
            'timebase_chunks':len(ledger.segments),'hls_url_refreshes':refreshes,**({'digest_audio':digest_totals} if digest_audio else {})}
