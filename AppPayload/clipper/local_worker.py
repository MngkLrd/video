"""Killable, file-backed local native stages. No AI import in the main queue."""
from __future__ import annotations
import json
import sys
import tempfile
import time
from pathlib import Path
from . import process as subprocess
from .supervision import launch,process_options

PREFIX=b'__LOCAL_EVENT__:'

def run_local_stage(kind, options, *, cancelled, progress=None, status=None, on_process=None):
    stage='Подготовка '+{'whisper':'Whisper','faces':'OpenCV','ollama':'Ollama','vad':'Silero VAD','storyboard':'Twitch · сканер превью'}.get(kind,kind)
    if status:status(stage)
    with tempfile.TemporaryDirectory(prefix='clipper_native_',ignore_cleanup_errors=True) as tmp:
        root=Path(tmp);req=root/'request.json';result=root/'events.jsonl';report=root/'result.json';err=root/'stderr.log'
        req.write_text(json.dumps({'kind':kind,'options':options}),encoding='utf-8')
        def spawn():
            with result.open('wb') as out,err.open('wb') as errors:
                return subprocess.Popen([sys.executable,'-X','utf8','-u','-m','clipper.local_worker',str(req)],
                           stdin=subprocess.DEVNULL,stdout=out,stderr=errors,**process_options())
        guard=launch(spawn,cancelled=cancelled,status=status,timeout=20 if kind=='storyboard' else 25);proc=guard.proc
        if on_process:on_process(proc)
        began=last=time.monotonic();note=began-4
        idle=30 if kind in {'storyboard','ollama'} else 90
        hard=900 if kind=='storyboard' else min(600,max(60,int(options.get('timeout',240))*2)) if kind=='ollama' else 240 if kind=='faces' and options.get('webcam_focus') else 8*3600
        if kind=='storyboard' and options.get('hard_limit'):hard=min(hard,max(10,int(options['hard_limit'])))
        try:
            with result.open('rb') as f:
                while True:
                    if cancelled():raise InterruptedError('Обработка отменена.')
                    now=time.monotonic()
                    if now-began>hard:
                        raise RuntimeError(f'{stage}: превышено предельное время операции ({hard:.0f} сек). Процесс остановлен.')
                    if now-last>idle:
                        raise RuntimeError(f'{stage}: нет новых данных более {idle:.0f} сек. Процесс остановлен.')
                    pos=f.tell();raw=f.readline(1024*1024)
                    now=time.monotonic()
                    if raw and raw.endswith(b'\n'):
                        if not raw.startswith(PREFIX):continue
                        event=json.loads(raw[len(PREFIX):]);typ=event['kind'];last=now
                        if typ=='status':
                            stage=event['text']
                            # Decode/VAD may read an entire local file. Allow a longer
                            # bounded stage even if it contains complete silence.
                            idle=event.get('idle',90)
                            if status:status(stage)
                            note=now
                        elif typ=='progress':
                            if progress:progress(*event['args'])
                            if kind=='storyboard':
                                done,total,frames,received=event['args']
                                stage=f'Кадры Twitch: {done}/{total} листов · {frames} кадров · {received/1e6:.1f} МБ'
                            note=now
                        elif typ=='ready':
                            return json.loads(report.read_text(encoding='utf-8'))
                        elif typ=='error':
                            raise RuntimeError(str(event['message'])[:600])
                        continue
                    if raw:f.seek(pos)
                    if proc.poll() is not None:
                        raise RuntimeError(f'{stage}: фоновый процесс завершился без результата (код {proc.returncode}).')
                    if now-began>hard:
                        raise RuntimeError(f'{stage}: превышено предельное время операции ({hard:.0f} сек). Процесс остановлен.')
                    if now-last>idle:
                        raise RuntimeError(f'{stage}: нет новых данных более {idle:.0f} сек. Процесс остановлен.')
                    if status and now-note>=3:
                        status(f'{stage} · {now-began:.0f} сек · контроль {max(0,idle-(now-last)):.0f} сек')
                        note=now
                    time.sleep(.15)
        finally:
            try:guard.close()
            finally:
                if on_process:on_process(None)

def ollama_json(payload, cancelled, timeout, *, status=None):
    return run_local_stage('ollama',{'payload':payload,'timeout':timeout},cancelled=cancelled,status=status)


def whisper_stage(opts,emit):
    from .analysis import transcribe_input
    from .core import probe_video
    # Audio-only intermediates do not pass probe_video's video check.
    try:
        source=Path(opts['path'])
        if source.suffix.lower()=='.wav':
            import wave
            with wave.open(str(source),'rb') as pcm:
                duration=pcm.getnframes()/pcm.getframerate()
        else:duration=probe_video(source)['duration']
    except Exception:duration=600.
    def status(msg):
        limit=max(120,min(900,duration*.5+120)) if ('VAD' in msg or 'распознавание' in msg) else 90
        emit('status',text=msg,idle=limit)
    status('Подготовка Whisper')
    return transcribe_input(opts['path'],opts['model'],opts['language'],lambda:False,
                          progress=lambda s:emit('progress',args=[s]),status=status,word_timestamps=opts.get("word_timestamps",False),fast=bool(opts.get('fast',False)))

def main():
    if len(sys.argv)==3 and sys.argv[1]=='--whisper-session':
        from .persistent_whisper import worker
        return worker(sys.argv[2])
    def emit(kind,**payload):
        print(PREFIX.decode()+json.dumps({'kind':kind,**payload},ensure_ascii=True),flush=True)
    try:
        req=Path(sys.argv[1]);data=json.loads(req.read_text(encoding='utf-8'));opts=data['options']
        if data['kind'] not in {'storyboard','ollama'}:
            from .components import activate_installed_components
            activate_installed_components()
        if data['kind']=='storyboard':
            emit('status',text='Twitch · запускаю сканер превью без AI-библиотек',idle=30)
            from .storyboard import scout
            from .core import atomic_write_json
            checkpoint=Path(opts['checkpoint'])
            try:resume=json.loads(checkpoint.read_text(encoding='utf-8'))
            except (OSError,ValueError):resume=None
            emit('status',text='Twitch · открываю первый лист превью',idle=30)
            value=scout(opts['board'],opts['start'],opts['end'],lambda:False,
                        lambda *args:emit('progress',args=args),resume=resume,
                        on_commit=lambda state:atomic_write_json(checkpoint,state,compact=True))
        elif data['kind']=='whisper':
            value=whisper_stage(opts,emit)
        elif data['kind']=='ollama':
            import urllib.request
            limit=max(10,min(300,int(opts['timeout'])))
            payload=dict(opts['payload'])
            model=str(payload.get('model') or 'локальная модель')[:90]
            # Use Ollama's native NDJSON stream to observe actual inference
            # progress, while preserving the exact legacy final response shape.
            payload['stream']=True
            payload.setdefault('keep_alive','5m')
            emit('status',text=f'{model} · загрузка модели / ожидание первого ответа',idle=limit)
            request=urllib.request.Request('http://127.0.0.1:11434/api/generate',
                     json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='POST')
            fragments=[];chars=0;thinking=0;last_note=0.;final=None
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request,timeout=limit) as reply:
                while True:
                    line=reply.readline(2_000_001)
                    if not line:break
                    if len(line)>2_000_000:raise RuntimeError('Слишком большой ответ Ollama.')
                    if not line.strip():continue
                    item=json.loads(line)
                    if not isinstance(item,dict):raise RuntimeError('Некорректный ответ Ollama.')
                    if item.get('error'):raise RuntimeError(str(item['error'])[:500])
                    piece=item.get('response','')
                    if not isinstance(piece,str):raise RuntimeError('Некорректный текст ответа Ollama.')
                    if piece:fragments.append(piece);chars+=len(piece)
                    if isinstance(item.get('thinking'),str):thinking+=len(item['thinking'])
                    if chars+thinking>2_000_000:raise RuntimeError('Ответ модели превышает допустимый размер.')
                    now=time.monotonic()
                    if (piece or item.get('thinking')) and (not last_note or now-last_note>=2):
                        emit('status',text=f'{model} · генерация ответа · {chars} символов'+
                             (f' · рассуждение {thinking} символов' if thinking else ''),idle=min(90,limit))
                        last_note=now
                    if item.get('done') is True:
                        final={**item,'response':''.join(fragments)}
                        break
            if final is None:raise RuntimeError('Ollama прервала поток до завершения ответа.')
            value=final
        elif data['kind']=='vad':
            from .monologues import _silero_vad_native
            emit('status',text='Silero VAD · загрузка',idle=90)
            value=_silero_vad_native(Path(opts['path']),lambda:False,ffmpeg=opts['ffmpeg'],duration=opts['duration'],
                   chunk_seconds=opts['chunk_seconds'],progress=lambda *args:emit('progress',args=args),
                   status=lambda msg:emit('status',text=msg,idle=max(120,min(900,opts['chunk_seconds']*3))))
        elif data['kind']=='faces':
            emit('status',text='OpenCV · загрузка встроенного детектора',idle=75)
            from .smart_reframe import _analyze_faces_native
            value=_analyze_faces_native(opts['path'],start=opts['start'],end=opts['end'],
                   sample_interval=opts['sample_interval'],max_samples=opts['max_samples'],webcam_focus=opts.get('webcam_focus',False),webcam_hint=opts.get('webcam_hint','auto'),preferred_crop=opts.get('preferred_crop'),include_preview=opts.get('include_preview',False),
                   progress=lambda *args:emit('progress',args=args))
        else:raise ValueError('Неизвестная локальная операция.')
        (req.parent/'result.json').write_text(json.dumps(value,ensure_ascii=True),encoding='utf-8')
        emit('ready');return 0
    except Exception as exc:
        emit('error',message=str(exc)[:600]);return 2

if __name__=='__main__':raise SystemExit(main())
