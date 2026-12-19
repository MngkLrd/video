"""Isolated audio scan: native imports, decoder and recognizer never block the UI.

The temporary protocol contains only small JSON metadata/results, no VOD file.
The parent is the sole writer of analysis checkpoints.
"""
from __future__ import annotations

from dataclasses import asdict, replace
import json
import os
import re
import signal
import sys
import tempfile
import time
from pathlib import Path

from . import process as subprocess
from .supervision import launch,process_options,_windows_job,_kill_tree


class AudioWorkerError(RuntimeError):
    def __init__(self, message, *, stage='', network=False, committed=0):
        super().__init__(message)
        self.stage=stage
        self.network=network
        self.committed=committed


def _clean_error(message):
    # Do not expose signed CDN URLs or authorization tokens in job cards.
    return re.sub(r'https?://[^\s\'"]+', '[CDN]', str(message))[:650]


def _deadline(stage, speech, chunk_seconds):
    if 'NumPy' in stage and 'загрузка' in stage:
        return 30
    if 'Whisper:' in stage and ('Загрузка' in stage or 'проверка устройства' in stage):return 90
    if 'Whisper:' in stage:
        return max(90,min(300,chunk_seconds*4))
    if 'Подготовка' in stage or 'запуск' in stage:
        return 35
    return max(90,chunk_seconds*2+30)


def _run_worker(source, options, *, vod_url, full_duration, cancelled, on_chunk,
                on_status, on_process, on_media, startup_limit=115, command=None, transport='direct'):
    start=time.monotonic()
    stage='Запуск изолированного аудиодвижка'
    if on_status:on_status(stage)
    committed=0
    with tempfile.TemporaryDirectory(prefix='clipper_audio_',ignore_cleanup_errors=True) as tmp:
        root=Path(tmp)
        request=root/'request.json'
        request.write_text(json.dumps({'source':asdict(source),'options':options,
            'vod_url':vod_url,'full_duration':full_duration,'transport':transport}),encoding='utf-8')
        result=root/'events.jsonl'; errors=root/'engine.log'
        cmd=command or [sys.executable,'-X','utf8','-u','-m','clipper.audio_worker',str(request)]
        def spawn():
            with result.open('wb') as out, errors.open('wb') as err:
                # Let idle OpenMP workers sleep while the frame sampler is
                # active. Do not change the app environment or user overrides.
                child_env=os.environ.copy()
                child_env.setdefault('OMP_WAIT_POLICY','PASSIVE')
                return subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=out,stderr=err,
                                        env=child_env,**process_options())
        try:
            guard=launch(spawn,cancelled=cancelled,status=on_status,timeout=25)
        except InterruptedError:raise
        except (RuntimeError,OSError) as exc:
            raise AudioWorkerError(str(exc),stage=stage,network=False,committed=0) from exc
        proc=guard.proc
        if on_process:on_process(proc)
        last_event=time.monotonic();last_note=start-4
        final=None
        try:
            with result.open('rb') as events:
                while True:
                    if cancelled():raise InterruptedError('Анализ отменён пользователем.')
                    consumed=False
                    for _ in range(128):
                        point=events.tell()
                        raw=events.readline(8*1024*1024+1)
                        if not raw:break
                        if len(raw)>8*1024*1024:raise AudioWorkerError('Некорректный ответ аудиодвижка.',stage=stage,committed=committed)
                        if not raw.endswith(b'\n'):
                            events.seek(point)
                            break
                        consumed=True
                        if not raw.startswith(b'__AUDIO_EVENT__:'):continue
                        try:event=json.loads(raw[len(b'__AUDIO_EVENT__:'):])
                        except (ValueError,UnicodeError):raise AudioWorkerError('Повреждён ответ аудиодвижка.',stage=stage,committed=committed) from None
                        kind=event.get('kind')
                        last_event=time.monotonic()
                        if kind=='status':
                            stage=str(event['text'])[:350]
                            if on_status:on_status(f'{stage} · {time.monotonic()-start:.0f} сек')
                            print('[Audio] '+stage,flush=True)
                            last_note=time.monotonic()
                        elif kind=='media':
                            if on_media:on_media(event['info'])
                        elif kind=='chunk':
                            on_chunk(int(event['index']),float(event['end']),event['scenes'],event['words'],event['stats'])
                            committed+=1
                            last_event=time.monotonic()
                            # Chunk callback publishes measured percent and ETA.
                            stage=f'Получено аудиоблоков: {committed} · готовлю следующий'
                            last_note=time.monotonic()
                        elif kind=='end':
                            final=event['stats']
                        elif kind=='error':
                            raise AudioWorkerError(_clean_error(event.get('message','Ошибка аудиодвижка.')),
                                stage=stage,network=bool(event.get('network')),committed=committed)
                    if final is not None:
                        return final
                    now=time.monotonic()
                    limit=_deadline(stage,options.get('speech',False),options.get('seconds_per_chunk',60))
                    asr=('Whisper:' in stage or 'загрузка NumPy' in stage)
                    if now-last_event>limit or (not committed and not asr and now-start>startup_limit):
                        raise AudioWorkerError(f'{stage}. Аудиодвижок не завершил этап вовремя ({now-start:.0f} сек).',
                            stage=stage,network=not asr,committed=committed)
                    if proc.poll() is not None and not consumed:
                        raise AudioWorkerError(f'{stage}. Аудиодвижок завершился без результата (код {proc.returncode}).',
                            stage=stage,network=not asr,committed=committed)
                    if on_status and now-last_note>=3:
                        on_status(f'{stage} · {now-start:.0f} сек · контроль {max(0,limit-(now-last_event)):.0f} сек')
                        last_note=now
                    if not consumed:time.sleep(.15)
        finally:
            try:
                guard.close()
            finally:
                if on_process:on_process(None)


def scan_pcm_source_isolated(source, *, cancelled, on_chunk, on_status=None,
                             on_process=None, on_media=None, vod_url=None,
                             full_duration=None, startup_limit=100, **options):
    """Recover at the last committed block, not at the start of a long VOD.
    Far seeks use the local segment playlist first, then direct streaming."""
    from .fast_scan import _media_source,select_stream_formats
    start=float(options.get('start_seconds',0.))
    cursor=start;count=0;began=time.monotonic();current=source;peak=0;last_stats={}
    def media(info):
        nonlocal current
        if on_media:on_media(info)
        try:current=_media_source(info,select_stream_formats(info.get('formats') or []),source.duration)
        except (RuntimeError,ValueError,TypeError):pass
    def commit(index,end,scenes,words,stats):
        nonlocal cursor,count,peak,last_stats
        if cancelled():raise InterruptedError('Анализ отменён пользователем.')
        if not cursor<end<=source.duration+.25:
            raise RuntimeError('Неверная длительность блока аудио; сохранённые данные не изменены.')
        peak=max(peak,int(stats.get('pcm_max_buffer_bytes',0)))
        stats=dict(stats)
        stats['speed_x']=round((end-start)/max(.01,time.monotonic()-began),2)
        on_chunk(count,end,scenes,words,stats)
        cursor=end;count+=1;last_stats=dict(stats)
    transports=(('manifest','direct') if start>=120 else ('direct','manifest')) if vod_url else ('direct',)
    for attempt,transport in enumerate(transports):
        if attempt:
            message=f'Транспорт не ответил · резервный путь {"HLS по сегментам" if transport=="manifest" else "прямой поток"} · продолжаю с {cursor:.1f} сек'
            if on_status:on_status(message)
            print('[Audio] '+message,flush=True)
        try:
            result=_run_worker(current,{**options,'start_seconds':cursor,'max_retries':min(1,options.get('max_retries',2)) if attempt and vod_url and (count or startup_limit>60) else 0},
                vod_url=vod_url,full_duration=full_duration,cancelled=cancelled,on_chunk=commit,on_status=on_status,
                on_process=on_process,on_media=media,startup_limit=startup_limit,transport=transport)
        except AudioWorkerError as error:
            if cancelled():raise InterruptedError('Анализ отменён пользователем.') from error
            # A missing model/native timeout is NOT a CDN failure.
            if 'HTTP 403' in str(error):
                raise RuntimeError('Twitch не разрешил доступ к медиасегменту (HTTP 403). Проверьте доступ и предупреждение о контенте на Twitch.') from None
            if count and cursor>=source.duration-.25:
                # All audio was already committed durably; loss of only the
                # worker's final bookkeeping event must not fail the job.
                result={**last_stats,'stream_variant':current.quality,'estimated_stream_kbps':current.bitrate_kbps}
                result.update({'chunks':count,'decoded_audio_seconds':round(cursor-start,2),
                    'elapsed_seconds':round(time.monotonic()-began,2),'pcm_max_buffer_bytes':peak,
                    'transport':transport,'transport_restarts':attempt,'completion':'checkpoint'})
                return result
            if not vod_url or not error.network or attempt==len(transports)-1:raise
            continue
        result.update({'chunks':count,'decoded_audio_seconds':round(cursor-start,2),
                       'elapsed_seconds':round(time.monotonic()-began,2),'pcm_max_buffer_bytes':peak,
                       'speed_x':round((cursor-start)/max(.01,time.monotonic()-began),2),
                       'transport':transport,'transport_restarts':attempt})
        return result
    raise RuntimeError('Не удалось получить аудиопоток.')


def main():
    def emit(kind, **payload):
        print('__AUDIO_EVENT__:'+json.dumps({'kind':kind,**payload},ensure_ascii=True,allow_nan=False),flush=True)
    def status(message):emit('status',text=message)
    status('Изолированный аудиодвижок запущен · подготовка')
    try:
        from .components import activate_installed_components
        activate_installed_components()
        from .fast_scan import StreamSource,scan_pcm_source,resolve_twitch_stream
        request=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
        source=StreamSource(**request['source'])
        options=request['options']
        def refresh():
            status('Twitch · обновляю разрешение на поток')
            fresh=resolve_twitch_stream(request['vod_url'],duration_hint=request.get('full_duration'),
                                       timeout=40,status=status)
            if fresh.media_info:emit('media',info=fresh.media_info)
            return replace(fresh,duration=source.duration)
        def chunk(index,end,scenes,words,stats):
            emit('chunk',index=index,end=end,scenes=scenes,words=words,stats=stats)
        stats=scan_pcm_source(source,**options,cancelled=lambda:False,on_chunk=chunk,on_status=status,
                              refresh_source=refresh if request.get('vod_url') else None,
                              transport=request.get('transport','direct'),temp_root=Path(sys.argv[1]).parent)
        emit('end',stats=stats)
        return 0
    except Exception as exc:
        message=_clean_error(exc)
        network=('Аудиопоток не восстановился' in message or 'FFmpeg не передаёт' in message or 'HLS' in message
                 or 'Twitch не передал' in message)
        emit('error',message=message,network=network)
        return 2

if __name__=='__main__':raise SystemExit(main())
