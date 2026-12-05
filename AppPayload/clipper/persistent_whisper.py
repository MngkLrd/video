"""One killable Whisper worker per job, serial requests, bounded idle/result waits."""
from __future__ import annotations
import contextvars,json,sys,tempfile,time
from pathlib import Path
from . import process as subprocess
from .supervision import launch,process_options
from .core import atomic_write_json

CURRENT=contextvars.ContextVar('clipper_job_whisper_session',default=None)

class WhisperSession:
    def __init__(self):
        self.guard=None;self.tmp=None;self.root=None;self.next_id=0
        self.starts=0;self.requests=0

    def close(self):
        guard,tmp=self.guard,self.tmp
        self.guard=self.tmp=self.root=None;self.next_id=0
        try:
            if guard:guard.close()
        finally:
            if tmp:tmp.cleanup()

    def _start(self,cancelled,status):
        self.close()
        self.tmp=tempfile.TemporaryDirectory(prefix='clipper_whisper_job_',ignore_cleanup_errors=True)
        self.root=Path(self.tmp.name)
        try:
            def spawn():
                with (self.root/'worker.log').open('wb') as log:
                    return subprocess.Popen([sys.executable,'-X','utf8','-u','-m','clipper.local_worker','--whisper-session',str(self.root)],
                        stdin=subprocess.DEVNULL,stdout=log,stderr=log,**process_options())
            self.guard=launch(spawn,cancelled=cancelled,status=status,timeout=25)
            self.starts+=1
        except BaseException:
            self.close();raise

    def run(self,options,*,cancelled,progress=None,status=None):
        if cancelled():self.close();raise InterruptedError('Whisper отменён.')
        if self.guard is None or self.guard.proc.poll() is not None:self._start(cancelled,status)
        i=self.next_id;self.next_id+=1;self.requests+=1
        root=self.root;req=root/f'request_{i}.json';events=root/f'events_{i}.jsonl';result=root/f'result_{i}.json'
        stage='Whisper · подготовка' if i==0 else 'Whisper · повторно использую загруженную модель'
        if status:status(stage)
        events.touch();atomic_write_json(req,options,compact=True)
        began=last=time.monotonic();note=began;idle=90.;hard=8*3600
        try:
            with events.open('rb') as fp:
                while True:
                    if cancelled():raise InterruptedError('Whisper отменён.')
                    now=time.monotonic()
                    if now-began>hard or now-last>idle:
                        raise RuntimeError(f'{stage}: превышено время ожидания ({now-began:.0f} с).')
                    pos=fp.tell();raw=fp.readline(1024*1024)
                    if raw and raw.endswith(b'\n'):
                        event=json.loads(raw);typ=event.get('kind');last=now
                        if typ=='status':
                            stage=str(event['text']);idle=max(10.,min(900.,float(event.get('idle',90))))
                            if status:status(stage)
                            note=now
                        elif typ=='progress':
                            if progress:progress(*event['args'])
                            note=now
                        elif typ=='ready':
                            value=json.loads(result.read_text(encoding='utf-8'))
                            if not isinstance(value,list) or len(value)!=2:raise RuntimeError('Некорректный ответ Whisper.')
                            req.unlink(missing_ok=True);result.unlink(missing_ok=True)
                            return tuple(value)
                        elif typ=='error':raise RuntimeError(str(event.get('message','Ошибка Whisper'))[:600])
                        continue
                    if raw:fp.seek(pos)
                    if self.guard.proc.poll() is not None:raise RuntimeError(f'{stage}: рабочий процесс завершился.')
                    if status and now-note>=3:
                        status(f'{stage} · {now-began:.0f} сек · контроль {max(0,idle-(now-last)):.0f} сек');note=now
                    time.sleep(.12)
        except BaseException:
            self.close();raise
        finally:
            try:events.unlink(missing_ok=True)
            except OSError:pass

def worker(root):
    from .components import activate_installed_components
    from .local_worker import whisper_stage
    root=Path(root)
    activate_installed_components()
    i=0
    # The parent owns a process guard, kills on cancellation/app exit; idle
    # expiry is a second safety net in case the application disappears.
    while root.is_dir():
        req=root/f'request_{i}.json';deadline=time.monotonic()+600
        while not req.is_file():
            if not root.is_dir() or time.monotonic()>deadline:return 0
            time.sleep(.10)
        events=root/f'events_{i}.jsonl'
        with events.open('a',encoding='utf-8',buffering=1) as fp:
            def emit(kind,**payload):
                fp.write(json.dumps({'kind':kind,**payload},ensure_ascii=True)+'\n');fp.flush()
            try:
                options=json.loads(req.read_text(encoding='utf-8'))
                value=whisper_stage(options,emit)
                atomic_write_json(root/f'result_{i}.json',value,compact=True)
                emit('ready')
            except Exception as exc:
                emit('error',message=str(exc)[:600]);return 2
        i+=1
    return 0
