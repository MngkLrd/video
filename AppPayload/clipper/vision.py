"""Video-frame measurement and optional local Ollama vision inference.

Motion/cut measurements are *not* event understanding.  Images are only sent to
127.0.0.1 Ollama on explicit user request. No external services are contacted.
"""
from __future__ import annotations

import base64
import json
import math
import re
import shutil
import statistics
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

FRAME_W, FRAME_H = 96, 54
FRAME_BYTES = FRAME_W * FRAME_H
OLLAMA_URL = 'http://127.0.0.1:11434/api/generate'
from . import process as subprocess
from .supervision import capture as guarded_capture
from .supervision import launch,process_options,read_blocks
from .short_review import frame_layout
from .multimodal import motion_grid



def scan_frames(video: Path, is_cancelled, interval_s: float = 3, progress=None, *, start=0., end=None, keyframes=False, on_sample=None, background=False) -> list[dict]:
    """Sample video stream sequentially; constant memory independent of VOD length.

    Each signal is a normalized frame-to-frame luminance difference in [0, 1].
    Scene changes, camera movements and graphics can all raise the signal.
    """
    if not shutil.which('ffmpeg'):
        raise RuntimeError('Для визуального анализа нужен FFmpeg.')
    interval_s = float(interval_s)
    if not math.isfinite(interval_s) or not 1 <= interval_s <= 15:
        raise ValueError('Интервал видеокадров: 1–15 секунд.')
    seek=['-ss',str(start)] if start else []
    length=['-t',str(end-start)] if end is not None else []
    if keyframes:
        # Keep actual presentation timestamps; keyframe spacing is not constant.
        filters=f'scale={FRAME_W}:{FRAME_H},format=gray,showinfo'
    else:
        filters=f'fps=1/{interval_s},scale={FRAME_W}:{FRAME_H},format=gray'
    trace=tempfile.TemporaryFile(mode='w+b') if keyframes else None
    # One sample per second does not require decoding every disposable B
    # frame. Keep reference frames (including B refs), timestamps and fps.
    skip=['-skip_frame','nokey'] if keyframes else (['-skip_frame','noref'] if background else [])
    cmd = ['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'info' if keyframes else 'error',
           *(['-threads','2','-filter_threads','1'] if background else []),
           *seek,*skip,'-i',str(video),*length,
           '-an','-vf',filters,*(['-fps_mode','passthrough'] if keyframes else []),
           *(['-threads','1'] if background else []),
           '-f','rawvideo','-pix_fmt','gray','pipe:1']
    samples=[];previous=None;index=0;guard=None
    # Small (96 x 54) luma planes do not require starting a native math
    # runtime on the scan thread. Reuse an already loaded NumPy, if ready.
    import sys
    np = sys.modules.get("numpy")
    if np is not None and not all(hasattr(np, name) for name in
                                  ("abs","frombuffer","uint8","int16","count_nonzero")):
        np = None
    try:
        guard=launch(lambda:subprocess.Popen(cmd,stdout=subprocess.PIPE,
                      stderr=trace if trace is not None else subprocess.DEVNULL,
                      stdin=subprocess.DEVNULL,bufsize=0,**process_options()),cancelled=is_cancelled,timeout=25)
        for data in read_blocks(guard.proc,FRAME_BYTES,is_cancelled,idle=75):
            if len(data)!=FRAME_BYTES:raise RuntimeError('FFmpeg вернул неполный видеокадр.')
            motion=0.0;changed_ratio=0.0
            if previous is not None:
                if np is not None:
                    differences=np.abs(np.frombuffer(previous,dtype=np.uint8).astype(np.int16)-np.frombuffer(data,dtype=np.uint8))
                    motion=int(differences.sum())/(FRAME_BYTES*255)
                    changed_ratio=int(np.count_nonzero(differences>42))/FRAME_BYTES
                else:
                    differences=[abs(a-b) for a,b in zip(previous,data)]
                    motion=sum(differences)/(FRAME_BYTES*255)
                    changed_ratio=sum(v>42 for v in differences)/FRAME_BYTES
            samples.append({'time':round(index*interval_s,3),'motion':round(motion,4),
                            'changed':round(changed_ratio,4),'layout':frame_layout(data,FRAME_W,FRAME_H)})
            if previous is not None:
                samples[-1]['motion_grid'] = motion_grid(differences, FRAME_W)
            previous=data;index+=1
            if progress and not keyframes and index%25==0:progress(index*interval_s)
            if keyframes and on_sample and index%50==0:on_sample(index)
    finally:
        if guard:guard.close()
        if trace is not None:
            trace.seek(0);stamps=[]
            for row in trace:
                match=re.search(rb'\bpts_time:([-+0-9.eE]+)',row)
                if match:
                    try:
                        t=float(match[1])
                        if t>=-.001 and (end is None or t<end-start):stamps.append(max(0,t))
                    except ValueError:pass
            trace.close()
            if len(stamps)!=len(samples):samples=samples[:len(stamps)]
            for row,t in zip(samples,stamps):row['time']=round(t,3)
    # Adapt to the actual video: constant-motion gameplay is not identical to cuts.
    active = [r['motion'] for r in samples[1:]]
    baseline = statistics.median(active) if active else 0.0
    cut_threshold = max(0.14, baseline*3.5)
    for r in samples:
        r['cut'] = bool(r['motion'] >= cut_threshold and r['changed'] >= 0.45)
    return samples


def refine_sparse_frames(video,cancelled,samples,levels,start,duration,status=None):
    """Spend a bounded number of short seeks where the keyframes missed audio peaks."""
    from bisect import bisect_left
    from .analysis import _audio_events
    stamps=sorted(r['time'] for r in samples)
    if not stamps or not levels:return samples
    peaks=[]
    for t,strength in _audio_events(levels):
        i=bisect_left(stamps,t)
        prev=stamps[i-1] if i else 0.
        following=stamps[i] if i<len(stamps) else duration
        if strength>=.45 and following-prev>=5 and min(t-prev,following-t)>=1.5:
            peaks.append((strength,t))
    selected=[]
    for _,t in sorted(peaks,reverse=True):
        if all(abs(t-other)>=8 for other in selected):selected.append(t)
        if len(selected)>=min(10,1+int(duration/600)):break
    extra=[]
    for i,t in enumerate(sorted(selected)):
        if cancelled():raise InterruptedError('Анализ остановлен.')
        if status:status(f'Проверяю кадры у звуковых пиков · {i+1}/{len(selected)}')
        a,b=max(0.,t-3),min(duration,t+3)
        try:
            finer=scan_frames(video,cancelled,1,start=start+a,end=start+b)
        except InterruptedError:raise
        except (OSError,RuntimeError):continue
        extra.extend({**r,'time':round(a+r['time'],3)} for r in finer[1:])
    return sorted([*samples,*extra],key=lambda r:r['time'])


def visual_window(samples: list[dict], start: float, end: float) -> dict:
    """Summarize motion of an interval without asserting any game-specific event."""
    seq = [x for x in samples if start <= x['time'] < end]
    if not seq:
        return {'motion':0.0, 'changes':0, 'activity':0.0}
    motions = [x['motion'] for x in seq]
    change_count = sum(bool(x.get('cut')) for x in seq)
    # Adaptive activity score is a general clue, NOT probability of highlight.
    activity = min(1.0, .55 * max(motions)/.24 + .45 * (sum(motions)/len(motions))/.10)
    return {'motion':round(max(motions),4), 'changes':change_count,
            'activity':round(activity,4)}


def frame_jpeg(video: Path, seconds: float, is_cancelled) -> bytes:
    """Extract an actual image; use low resolution so vision review stays affordable."""
    if is_cancelled():
        raise InterruptedError('Проверка кадров отменена')
    cmd = ['ffmpeg','-hide_banner','-nostdin','-loglevel','error','-ss',str(max(0,seconds)),
           '-i',str(video),'-frames:v','1','-vf',
           'scale=480:270:force_original_aspect_ratio=decrease',
           '-q:v','5','-f','image2pipe','-vcodec','mjpeg','pipe:1']
    try:
        r = guarded_capture(cmd, capture_output=True, timeout=40, check=False)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError('Превышено время извлечения кадра.') from e
    if r.returncode or not r.stdout or len(r.stdout)>3_000_000:
        raise RuntimeError('Не удалось получить кадр из исходного видео.')
    return r.stdout


def _safe_model(name: str) -> str:
    if not re.fullmatch(r'[a-zA-Z0-9_.:/-]{1,90}', name):
        raise ValueError('Неверное имя визуальной модели Ollama.')
    return name


def vision_review(video: Path, candidates: list[dict], model: str, is_cancelled,
                  limit: int = 10, progress=None, endpoint: str = OLLAMA_URL, status=None) -> list[dict]:
    """Independent local image-and-text review of the top candidates.

    Each candidate uses 3 *still frames*, not a video understanding model.
    Unreviewed candidates retain their previous mode, and no score is fabricated.
    """
    if endpoint != OLLAMA_URL:
        raise ValueError('Доступна только локальная Ollama.')
    _safe_model(model)
    if type(limit) is not int or not 1<=limit<=30:
        raise ValueError('Количество ИИ-проверок должно быть от 1 до 30.')
    out = [dict(c) for c in candidates]
    ordered = sorted(range(len(out)), key=lambda n:out[n]['score'], reverse=True)[:limit]
    for number, index in enumerate(ordered, 1):
        if is_cancelled():
            raise InterruptedError('Анализ отменён')
        c = out[index]
        label=f'Визуальная проверка {number}/{len(ordered)}'
        if status:status(label+' · '+model)
        length = c['end']-c['start']
        stamps = [c['start']+min(2,length*.15), (c['start']+c['end'])/2,
                  c['end']-min(2,length*.15)]
        pictures = [base64.b64encode(frame_jpeg(video,t,is_cancelled)).decode('ascii') for t in stamps]
        prompt = ('Ты редактор видеонарезки. Это ровно три кадра из ОДНОЙ сцены: начало, середина, конец. '
                  'Расшифровка речи может отсутствовать. Не выдавай игровые достижения, эмоции, события '
                  'или факт целостности сюжета за доказанные, если три кадра этого не подтверждают. '
                  'Оцени ВИЗУАЛЬНУЮ интересность кадра от 0 до 100 (не итоговую пригодность клипа). '
                  'Если кадры статичны и нет достаточного контекста, ставь невысоко. '
                  'Верни СТРОГО JSON {"score": 35, "title": "...", "reason": "..."}. '
                  'Текст сцены (если известен): '+str(c.get('transcript',''))[:1400])
        payload = json.dumps({'model':model,'prompt':prompt,'images':pictures, 'stream':False,
                              'format':'json','options':{'temperature':0.1,'num_predict':280}}).encode()
        req=urllib.request.Request(endpoint,payload,
            headers={'Content-Type':'application/json'},method='POST')
        try:
            from .local_worker import ollama_json
            data=ollama_json(json.loads(payload),is_cancelled,180,status=(lambda msg:status(label+' · '+msg)) if status else None)
            value=json.loads(data.get('response','{}'))
            score=float(value['score'])
            if not math.isfinite(score):
                raise ValueError('Неизвестная оценка')
        except (urllib.error.URLError,TimeoutError,json.JSONDecodeError,ValueError,KeyError,TypeError) as ex:
            raise RuntimeError('Визуальная модель Ollama недоступна или вернула неверный JSON: '+str(ex)[:160]) from ex
        visual_score=max(0,min(100,score))
        current = c['score']
        # Score fusion preserves speech/audio relevance; 3 frames alone cannot validate a full clip.
        c['score']=round(.65*current+.35*visual_score,1)
        signals = dict(c.get('signals',{}))
        signals['vision_ai']=round(visual_score/100,3)
        c['signals']=signals
        c['reason']=(str(c.get('reason',''))+'; кадры: '+str(value.get('reason',''))[:240])[:550]
        c['title']=str(value.get('title') or c['title'])[:140]
        c['mode']='vision_reviewed'
        if progress:
            progress(number, len(ordered))
    return sorted(out,key=lambda x:x['score'],reverse=True)
