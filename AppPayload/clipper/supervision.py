"""Bounded subprocess lifecycle for media jobs, including Windows CreateProcess.
All callers keep ownership of their child, including a child launched after cancellation.
"""
from __future__ import annotations
import os
import queue
import signal
import threading
import time
from . import process as subprocess

def _windows_job(proc):
    """Windows kernel lifetime guard for the worker and all decoder children."""
    if os.name!='nt':return None
    try:
        import ctypes
        from ctypes import wintypes as w
        class Basic(ctypes.Structure):
            _fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),
                ('LimitFlags',w.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),
                ('ActiveProcessLimit',w.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
        class Counters(ctypes.Structure):
            _fields_=[(name,ctypes.c_ulonglong) for name in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
        class Extended(ctypes.Structure):
            _fields_=[('BasicLimitInformation',Basic),('IoInfo',Counters),('ProcessMemoryLimit',ctypes.c_size_t),
                ('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR]; k.CreateJobObjectW.restype=w.HANDLE
        k.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD];k.SetInformationJobObject.restype=w.BOOL
        k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];k.AssignProcessToJobObject.restype=w.BOOL
        k.CloseHandle.argtypes=[w.HANDLE];k.CloseHandle.restype=w.BOOL
        job=k.CreateJobObjectW(None,None)
        if not job:return None
        limits=Extended();limits.BasicLimitInformation.LimitFlags=0x2000
        if not(k.SetInformationJobObject(job,9,ctypes.byref(limits),ctypes.sizeof(limits)) and
               k.AssignProcessToJobObject(job,w.HANDLE(int(proc._handle)))):
            k.CloseHandle(job);return None
        return lambda:k.CloseHandle(job)
    except Exception:return None


def _kill_tree(proc):
    if proc is None:return
    try:
        if os.name=='nt':
            if proc.poll() is None:
                subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=4)
        else:
            os.killpg(proc.pid,signal.SIGKILL)
    except (OSError,subprocess.TimeoutExpired):pass
    try:
        if proc.poll() is None:proc.kill()
        proc.wait(timeout=4)
    except (OSError,subprocess.TimeoutExpired):pass


class Guard:
    def __init__(self, proc):
        self.proc=proc
        self.close_job=_windows_job(proc)
        self.closed=False

    def close(self):
        if self.closed:return
        self.closed=True
        if self.close_job:
            # KILL_ON_JOB_CLOSE terminates the entire Windows worker tree.
            # Usually there is no need to spawn taskkill (which itself may
            # block in CreateProcess under AV/EDR).
            try:
                self.close_job()
                self.proc.wait(timeout=3)
                return
            except (OSError,subprocess.TimeoutExpired):pass
        if os.name!='nt':
            _kill_tree(self.proc)
            return
        # Last-resort tree cleanup cannot block the main job worker during a
        # second Windows process launch. The daemon retains the process handle.
        cleaner=threading.Thread(target=_kill_tree,args=(self.proc,),daemon=True,
                                 name='bounded-tree-cleanup')
        cleaner.start()
        cleaner.join(timeout=5)
        if cleaner.is_alive():
            try:
                if self.proc.poll() is None:self.proc.kill()
            except OSError:pass


def launch(factory, *, cancelled=lambda:False, status=None, timeout=25):
    """Put CreateProcess (AV scans, blocked driver initialisation, etc.) outside
    the task thread. An abandoned launch cannot return an unowned process."""
    if cancelled():raise InterruptedError('Операция отменена.')
    ready=threading.Event(); lock=threading.Lock()
    state={'abandoned':False,'guard':None,'error':None}
    def begin():
        guard=None;error=None
        try:guard=Guard(factory())
        except Exception as exc:error=exc
        with lock:
            abandoned=state['abandoned']
            if not abandoned:
                state['guard']=guard;state['error']=error
                ready.set()
        if abandoned and guard:guard.close()
    threading.Thread(target=begin,name='bounded-process-launch',daemon=True).start()
    start=time.monotonic();note=start-3
    try:
        while not ready.wait(.15):
            now=time.monotonic()
            if cancelled():raise InterruptedError('Запуск процесса отменён.')
            if now-start>=timeout:raise RuntimeError(f'Windows не запустила процесс за {timeout:g} сек.')
            if status and now-note>=3:
                status(f'Запуск процесса · {now-start:.0f}/{timeout:g} сек')
                note=now
        if cancelled():raise InterruptedError('Запуск процесса отменён.')
        if state['error']:raise state['error']
        return state['guard']
    except BaseException:
        with lock:
            state['abandoned']=True
            guard=state['guard']
        if guard:guard.close()
        raise


def process_options():
    return {'start_new_session':True} if os.name!='nt' else {}


def file_lines(stream, *, max_bytes=262144):
    """Read only currently available bytes from a regular file, never a pipe.
    Keep partial rows across polls and handle FFmpeg's carriage returns."""
    pending=b''
    while True:
        raw=stream.read(max_bytes)
        if not raw:
            yield None
            continue
        pending+=raw
        lines=pending.replace(b'\r',b'\n').split(b'\n')
        pending=lines.pop()
        if len(pending)>1024*1024:
            pending=pending[-8192:]
        for line in lines:
            if line:
                yield line.decode('utf-8','replace')


def read_blocks(proc, block_size, cancelled, *, idle=60, end_wait=10):
    """Bounded queue decouples pipe reads; checks deadline/cancel even when
    FFmpeg never writes a byte. Yield whole blocks and at most one partial tail."""
    done=threading.Event(); q=queue.Queue(maxsize=8)
    def send(value):
        while not done.is_set():
            try:q.put(value,timeout=.2);return
            except queue.Full:pass
    def reader():
        try:
            while not done.is_set():
                chunk=proc.stdout.read(block_size)
                if not chunk:break
                send(chunk)
        except (OSError, ValueError) as exc:send(exc)
        finally:send(None)
    worker=threading.Thread(target=reader,daemon=True,name='bounded-media-pipe')
    worker.start()
    pending=bytearray();last=time.monotonic()
    try:
        while True:
            if cancelled():raise InterruptedError('Обработка отменена.')
            try:item=q.get(timeout=.2)
            except queue.Empty:
                if time.monotonic()-last>idle:
                    raise RuntimeError(f'FFmpeg не передаёт данные {idle:g} сек.')
                if proc.poll() is not None and not worker.is_alive():break
                continue
            if item is None:break
            if isinstance(item,Exception):raise RuntimeError('Не удалось прочитать данные FFmpeg.') from item
            last=time.monotonic()
            pending.extend(item)
            while len(pending)>=block_size:
                yield bytes(pending[:block_size]);del pending[:block_size]
        if pending:yield bytes(pending)
        try:rc=proc.wait(timeout=end_wait)
        except subprocess.TimeoutExpired:raise RuntimeError('FFmpeg не завершился после окончания данных.') from None
        if rc:raise RuntimeError(f'FFmpeg завершился с ошибкой (код {rc}).')
    finally:
        done.set()

def capture(cmd, *, timeout, text=False, encoding='utf-8', errors='replace',
            check=False, capture_output=True, cancelled=lambda:False):
    import subprocess as stdlib
    import tempfile
    from pathlib import Path
    began=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='clipper_capture_',ignore_cleanup_errors=True) as tmp:
        outpath=Path(tmp)/'out';errpath=Path(tmp)/'err'
        def factory():
            with outpath.open('wb') as out,errpath.open('wb') as err:
                return subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=out,stderr=err,
                                        **process_options())
        try:guard=launch(factory,cancelled=cancelled,timeout=min(25,timeout))
        except RuntimeError as exc:raise stdlib.TimeoutExpired(cmd,timeout) from exc
        proc=guard.proc
        try:
            while proc.poll() is None:
                if cancelled():raise InterruptedError('Операция отменена.')
                if time.monotonic()-began>=timeout:raise stdlib.TimeoutExpired(cmd,timeout)
                time.sleep(.1)
            out=outpath.read_bytes();err=errpath.read_bytes()
            if text:out=out.decode(encoding,errors);err=err.decode(encoding,errors)
            result=stdlib.CompletedProcess(cmd,proc.returncode,out,err)
            if check:result.check_returncode()
            return result
        finally:guard.close()
