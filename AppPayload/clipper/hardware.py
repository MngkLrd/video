"""Select an H.264 hardware encoder only after a real driver/encode probe.

CPU filters remain CPU filters; this module accelerates the encoding stage
without changing the timeline, dimensions, frame rate or output container.
"""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path
from . import process as subprocess
from .supervision import capture as guarded_capture
import re
import shutil

ENCODERS = {'nvidia':'h264_nvenc','amd':'h264_amf','intel':'h264_qsv'}
PREFERENCES = {'auto','cpu',*ENCODERS}
LABELS = {'h264_nvenc':'NVIDIA NVENC','h264_amf':'AMD AMF','h264_qsv':'Intel Quick Sync','libx264':'CPU / x264'}

def encoder_args(encoder: str, crf: int=21) -> list[str]:
    q=max(15,min(35,int(crf)))
    if encoder=='h264_nvenc':
        return ['-c:v',encoder,'-preset','p3' if q>=24 else 'p4' if q>=21 else 'p5',
                '-rc','vbr','-cq',str(q),'-b:v','0']
    if encoder=='h264_amf':
        return ['-c:v',encoder,'-quality','speed' if q>=24 else 'balanced' if q>=21 else 'quality',
                '-rc','cqp','-qp_i',str(q),'-qp_p',str(q),'-qp_b',str(q+2)]
    if encoder=='h264_qsv':
        return ['-c:v',encoder,'-preset','veryfast' if q>=24 else 'fast' if q>=21 else 'medium',
                '-global_quality',str(q)]
    raise ValueError('Unknown hardware encoder')

def is_cpu_render(cmd: list[str]) -> bool:
    return bool(cmd and Path(cmd[0]).stem.lower()=='ffmpeg' and
                len(cmd)>4 and str(cmd[-1]).lower().endswith('.mp4') and
                any(cmd[i:i+2]==['-c:v','libx264'] for i in range(len(cmd)-1)))

def rewrite_encoder(cmd: list[str], encoder: str) -> list[str]:
    if not is_cpu_render(cmd) or encoder=='libx264':return cmd[:]
    idx=cmd.index('-c:v')
    if cmd[idx+1]!='libx264':return cmd[:]
    result=cmd[:idx]
    rest=cmd[idx+2:];q=21;kept=[];i=0
    while i<len(rest):
        flag=rest[i]
        if flag in ('-preset','-crf') and i+1<len(rest):
            if flag=='-crf':q=int(rest[i+1])
            i+=2;continue
        if flag=='-pix_fmt' and i+1<len(rest) and encoder=='h264_qsv':
            kept.extend(['-pix_fmt','nv12']);i+=2;continue
        kept.append(flag);i+=1
    return result+encoder_args(encoder,q)+kept

@lru_cache(maxsize=8)
def available_encoders(executable: str) -> tuple[str,...]:
    try:
        proc=guarded_capture([executable,'-hide_banner','-encoders'],capture_output=True,text=True,timeout=6)
        return tuple(name for name in ENCODERS.values()
                     if re.search(r'\b'+name+r'\b',proc.stdout or ''))
    except (OSError,subprocess.TimeoutExpired):return ()

@lru_cache(maxsize=24)
def probe_encoder(executable: str, encoder: str) -> bool:
    """The encoder list alone does not prove drivers or a usable GPU exist."""
    if encoder not in available_encoders(executable):return False
    try:
        cmd=[executable,'-hide_banner','-nostdin','-loglevel','error','-f','lavfi',
             '-i','color=c=black:s=320x180:r=30','-frames:v','12','-an',
             *encoder_args(encoder,21),'-pix_fmt','nv12' if encoder=='h264_qsv' else 'yuv420p',
             '-f','null','-']
        run=guarded_capture(cmd,capture_output=True,timeout=12)
        return run.returncode==0
    except (OSError,subprocess.TimeoutExpired):return False

def select_encoder(preference='auto', executable='ffmpeg') -> str:
    if preference not in PREFERENCES or preference=='cpu':return 'libx264'
    resolved=shutil.which(executable) or executable
    choices=list(ENCODERS.values()) if preference=='auto' else [ENCODERS[preference]]
    return next((name for name in choices if probe_encoder(resolved,name)),'libx264')


def decoder_args(cmd, decoder):
    """System-memory output: preserve the existing CPU filter graph."""
    if decoder!='d3d11va' or '-i' not in cmd:return list(cmd)
    out=list(cmd);i=out.index('-i')
    return out[:i]+['-hwaccel','d3d11va']+out[i:]


def choose_long_decoder(executable, media, start, cancelled, *, preference='auto'):
    """Try actual source frames; use D3D11VA only if it beats decoded CPU
    frames on this Windows device. Explicit CPU preference never probes GPU.
    No new driver, model, or installer dependency.
    """
    import os,time
    if os.name!='nt' or preference=='cpu':return {'decoder':'cpu','reason':'platform_or_cpu'}
    try:
        timings={}
        for name in ('cpu','d3d11va'):
            cmd=[executable,'-hide_banner','-nostdin','-loglevel','error','-xerror','-ss',str(max(0.,start)),
                 '-i',str(media),'-map','0:v:0','-an','-sn','-dn','-frames:v','90',
                 '-vf','scale=96:54,format=yuv420p','-f','null','-']
            began=time.monotonic()
            run=guarded_capture(decoder_args(cmd,name),capture_output=True,timeout=12,cancelled=cancelled)
            if run.returncode:return {'decoder':'cpu','reason':'probe_failed','probe_seconds':timings}
            timings[name]=round(time.monotonic()-began,3)
        # Includes launch and GPU->RAM transfers. Prefer proven CPU on ties.
        selected='d3d11va' if timings['d3d11va']<timings['cpu']*.80 else 'cpu'
        return {'decoder':selected,'reason':'source_probe','probe_seconds':timings}
    except InterruptedError:raise
    except (OSError,subprocess.TimeoutExpired):
        return {'decoder':'cpu','reason':'probe_timeout'}
