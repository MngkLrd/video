"""Long speech episode detection and honest, evidence-based human-review triage.

Distinguishes acoustic continuity from *one speaker* and from *editorial interest*.
No probabilities of correctness or speaker attribution are fabricated.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (ValueError, TypeError):
        return None


def clean_segments(rows: list[dict], total: float) -> list[dict]:
    """Clamp timestamps, remove scan-boundary duplicates and reject malformed input."""
    data=[]
    for r in rows:
        a,b = _num(r.get('start')), _num(r.get('end'))
        if a is None or b is None or b <= a or a >= total or b <= 0: continue
        a,b=max(0,a),min(total,b)
        if b-a > 3600: continue
        data.append({'start':round(a,3),'end':round(b,3),
                     'text':str(r.get('text') or '').strip(),
                     'speaker':str(r.get('speaker') or '').strip() or None})
    data.sort(key=lambda r:(r['start'],r['end']))
    unique=[]
    for r in data:
        # Separate transcription passes across adjacent preview chunks may overlap.
        if unique and r['text'] and r['text'].casefold() == unique[-1]['text'].casefold() and abs(r['start']-unique[-1]['start'])<=2.0 and abs(r['end']-unique[-1]['end'])<=2.0:
            continue
        unique.append(r)
    return unique


def merge_intervals(intervals: list[tuple[float,float]], gap:float=0) -> list[tuple[float,float]]:
    items=sorted((float(a),float(b)) for a,b in intervals if 0<=a<b)
    output=[]
    for a,b in items:
        if output and a<=output[-1][1]+gap:output[-1]=(output[-1][0],max(output[-1][1],b))
        else:output.append((a,b))
    return output


def coverage(intervals: list[tuple[float,float]], start:float,end:float) -> float:
    return sum(max(0.,min(b,end)-max(a,start)) for a,b in intervals)


def discover_monologues(transcripts: list[dict], duration: float, *, vad: list[dict] | None=None,
                        min_seconds: float=120., window: float=45., step:float=10.,
                        threshold:float=.55, max_pause:float=18., min_speech_seconds:float=65.) -> list[dict]:
    """Sliding speech-density detector with context-aware grouping and evidence metadata.

    VAD must be a list of real model intervals. When absent we derive an *approximate*
    speech timeline from ASR segments (not a VAD result). Monologue is NOT proof
    that only the streamer spoke; diarization must be supplied separately.
    """
    if not 60<=min_seconds<=7200 or not 15<=window<=180 or not 2<=step<=window or not .2<=threshold<=.98 or not 1<=max_pause<=60:
        raise ValueError('Неверные параметры обнаружения монологов.')
    total=_num(duration)
    if total is None or total<=0 or total>7*86400:raise ValueError('Неверная длительность записи.')
    words=clean_segments(transcripts,total)
    if vad is not None:
        speech=merge_intervals([(max(0.,_num(v.get('start')) or 0), min(total,_num(v.get('end')) or 0))
                                for v in vad if _num(v.get('start')) is not None and _num(v.get('end')) is not None])
        evidence='silero_vad'
    else:
        speech=merge_intervals([(v['start'],v['end']) for v in words if v['text']])
        evidence='asr_proxy'
    if not speech: return []
    # Detect continuous runs: short pauses tolerated, sustained silence splits.
    runs=merge_intervals(speech,max_pause)
    # Separate unrelated runs with an explicit long gap even when adjacent sliding windows could merge.
    discovered=[]
    for begin,finish in runs:
        if finish-begin < min_seconds:continue
        local=[(max(a,begin),min(b,finish)) for a,b in speech if a<finish and b>begin]
        if coverage(local,begin,finish)<min_speech_seconds:continue
        # Local density map, scored over all windows; a passage with long low-density patches
        # should be broken even when chains of short sentences connect across it.
        anchors=[]
        t=begin
        while t<finish:
            hi=min(finish,t+window)
            density=coverage(local,t,hi)/max(1.,hi-t)
            anchors.append((t,hi,density))
            t+=step
        dense=[(a,b) for a,b,p in anchors if p>=threshold and b-a>=min(window*.6,finish-begin)]
        # A whole run can be sustained without any window exceeding strict threshold,
        # but we do not silently lower the threshold.
        if not dense:continue
        dense_regions=merge_intervals(dense,step)
        for dense_start,dense_end in dense_regions:
            # Snap each region outward to real adjacent speech (bounded slack).
            relevant=[(a,b) for a,b in local if a<=dense_end+min(max_pause,8) and b>=dense_start-min(max_pause,8)]
            if not relevant:continue
            start=max(begin,min(a for a,b in relevant));end=min(finish,max(b for a,b in relevant))
            if end-start<min_seconds:continue
            spoken=coverage(local,start,end)
            density=spoken/(end-start)
            if density<max(.3,threshold*.75):continue
            paragraphs=[r for r in words if r['start']<end and r['end']>start]
            speech_by_speaker={}
            for r in paragraphs:
                if r['speaker']:
                    speech_by_speaker[r['speaker']]=speech_by_speaker.get(r['speaker'],0)+max(0,min(r['end'],end)-max(r['start'],start))
            speaker_coverage=sum(speech_by_speaker.values())
            dominant=max(speech_by_speaker.values(),default=0)/max(speaker_coverage,1) if speaker_coverage else None
            # 'speaker' means diarized speaker id only, never automatic claim 'streamer'.
            evidence_score=(min(1.,density/.75)*.55 + min(1.,(end-start)/300)*.20 +
                            (min(1.,len(paragraphs)/15)*.25 if paragraphs else 0))
            if evidence=='asr_proxy': evidence_score=min(evidence_score,.65)
            if dominant is None:evidence_score=min(evidence_score,.69)
            elif dominant<.7:evidence_score=min(evidence_score,.72)
            boundary_risk=(start<=1 or end>=total-1)
            if boundary_risk:evidence_score=min(evidence_score,.62)
            issues=[]
            if evidence=='asr_proxy':issues.append('Плотность оценена по ASR, без независимого VAD')
            if dominant is None:issues.append('Говорящий не определён: возможно интервью или чужое видео')
            elif dominant <.7:issues.append('В эпизоде заметно участие нескольких голосов')
            if boundary_risk:issues.append('Эпизод касается края записи')
            issues.append('Интересность содержания отдельно не оценивалась')
            text=' '.join(r['text'] for r in paragraphs if r['text'])
            uid=hashlib.sha256(f'{round(start)}:{round(end)}:{text[:130]}'.encode()).hexdigest()[:12]
            discovered.append({'id':uid,'start':round(start,2),'end':round(end,2),'duration':round(end-start,2),
                               'speech_seconds':round(spoken,2),'density':round(density,3),
                               'method':evidence,'transcript':text,
                               'confidence':{'activity':round(evidence_score,3),
                                             'speaker':round(dominant,3) if dominant is not None else None,
                                             'boundary':round(.55 if boundary_risk else min(.9,.65+density*.25),3),
                                             'context':None,'editorial':None},
                               'issues':issues,'needs_review':bool(issues),
                               'speaker_verified':dominant is not None and dominant>=.8})
    # Regions of one speech run may overlap from sliding windows.
    result=[]
    for c in sorted(discovered,key=lambda x:(x['start'],x['end'])):
        if result and c['start']<result[-1]['end'] and min(c['end'],result[-1]['end'])-max(c['start'],result[-1]['start'])>=.6*min(c['duration'],result[-1]['duration']):
            if c['duration']>result[-1]['duration']:result[-1]=c
        else:result.append(c)
    return result


def highlight_triage(scene:dict) -> dict:
    """Reason-coded uncertainty, not a calibrated success probability."""
    flags=[]
    mode=str(scene.get('mode',''))
    text=str(scene.get('transcript') or '').strip()
    score=float(scene.get('score') or 0)
    semantic=mode in {'ollama_reviewed','vision_reviewed'}
    if not text:flags.append('Нет распознанной речи, нельзя проверить контекст')
    elif len(text)<80:flags.append('Недостаточно речи для оценки самостоятельности')
    if not semantic:flags.append('Не было полноценной смысловой проверки')
    if not scene.get('take_aligned'):flags.append('Границы истории приблизительные')
    return {'activity':None,'speaker':None,'boundary':.75 if scene.get('take_aligned') else .4,
            'context':.65 if len(text)>=80 else .25 if text else None,
            'editorial':.65 if semantic else None,'issues':flags,'needs_review':bool(flags),
            'calibrated':False}


def silero_vad_segments(video:Path,is_cancelled,*,ffmpeg:str='ffmpeg',
                        duration:float|None=None,chunk_seconds:int=300)->list[dict]:
    from .local_worker import run_local_stage
    return run_local_stage('vad',{'path':str(video),'ffmpeg':ffmpeg,'duration':duration,
                           'chunk_seconds':chunk_seconds},cancelled=is_cancelled)


def _silero_vad_native(video:Path, is_cancelled, *, ffmpeg:str='ffmpeg',
                        duration:float | None=None, chunk_seconds:int=300,progress=None,status=None) -> list[dict]:
    """Actual Silero ONNX detection in bounded 5-minute segments.

    Requires optional silero-vad, onnxruntime and torch for its audio utilities.
    Unlike decoding an entire 6-hour audio track, memory usage stays bounded.
    """
    import subprocess, tempfile, wave, array
    try:
        import torch
        from silero_vad import load_silero_vad, get_speech_timestamps
    except ImportError as ex:
        raise RuntimeError('Для VAD установите optional silero-vad, onnxruntime, torch либо выберите ASR-режим.') from ex
    if duration is None:
        from .core import probe_video
        duration=probe_video(video)['duration']
    model=load_silero_vad(onnx=True)
    outputs=[]
    for offset in range(0,int(math.ceil(duration)),chunk_seconds):
        if status:status(f'Silero VAD · блок от {offset} сек')
        if is_cancelled():raise InterruptedError('Отменено')
        with tempfile.TemporaryDirectory(prefix='clipper_vad_') as directory:
            target=Path(directory)/'audio.wav'
            cmd=[ffmpeg,'-hide_banner','-nostdin','-loglevel','error','-y',
                 '-ss',str(offset),'-t',str(min(chunk_seconds,duration-offset)),
                 '-i',str(video),'-vn','-ac','1','-ar','16000','-acodec','pcm_s16le',str(target)]
            result=subprocess.run(cmd,capture_output=True,timeout=max(90,chunk_seconds*2))
            if result.returncode:raise RuntimeError('Не удалось извлечь аудио для VAD: '+result.stderr.decode('utf-8','replace')[-300:])
            if is_cancelled():raise InterruptedError('Отменено')
            with wave.open(str(target),'rb') as audio:
                samples_raw=audio.readframes(audio.getnframes())
            values=array.array('h');values.frombytes(samples_raw)
            samples=torch.tensor(list(values),dtype=torch.float32)/32768.
            if hasattr(model,'reset_states'):model.reset_states()
            stamps=get_speech_timestamps(samples,model,sampling_rate=16000,return_seconds=True,
                                         min_speech_duration_ms=250,min_silence_duration_ms=500)
            outputs.extend({'start':float(r['start'])+offset,'end':min(duration,float(r['end'])+offset)} for r in stamps)
            if progress:progress(min(duration,offset+chunk_seconds))
    return [{'start':round(a,3),'end':round(b,3)} for a,b in merge_intervals([(r['start'],r['end']) for r in outputs],.2)]
