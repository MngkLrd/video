"""Conversation take detection across VOD scan boundaries.

A take is a period of near-continuous transcribed speech separated by
sustained silence. This is acoustic continuity, NOT speaker diarization and
NOT proof of a complete topic/story.
"""
from __future__ import annotations
import math
import re


def speech_takes(words: list[dict], *, silence_gap: float = 2.8,
                 min_duration: float = 9., max_duration: float | None = None) -> list[dict]:
    if not .2 <= silence_gap <= 20: raise ValueError('Недопустимая речевая пауза')
    ordered = sorted((dict(x) for x in words if _valid(x)), key=lambda x:(x['start'],x['end']))
    takes=[]; group=[];group_end=0.
    def flush():
        nonlocal group,group_end
        if group:
            start=float(group[0]['start']); end=max(float(x['end']) for x in group)
            if end-start>=min_duration:
                takes.append({'start':round(start,3),'end':round(end,3),
                              'duration':round(end-start,3),
                              'transcript':' '.join(x['text'].strip() for x in group if x.get('text')).strip(),
                              'segments':len(group),'mode':'speech_take'})
        group=[];group_end=0.
    for word in ordered:
        start=float(word['start']);end=float(word['end'])
        if group and (start-group_end>silence_gap or
                      (max_duration is not None and end-float(group[0]['start'])>max_duration)):flush()
        group.append(word);group_end=max(group_end,end)
    flush()
    return takes


def _valid(word):
    try:
        a=float(word['start']);b=float(word['end'])
        return math.isfinite(a) and math.isfinite(b) and 0<=a<b and b-a<3600
    except (ValueError,TypeError,KeyError):return False


def correlate_takes(candidates: list[dict], words: list[dict], duration: float,
                    *, silence_gap: float=2.8, max_scene_s: float=600.) -> tuple[list[dict],list[dict]]:
    """Align candidate windows to actual uninterrupted speech intervals, then
    also propose well-covered standalone talk intervals. Global pass fixes
    context lost at boundaries between separately downloaded preview chunks.
    """
    from .analysis import _interesting_text
    takes=speech_takes(words,silence_gap=silence_gap,max_duration=None)
    result=[]
    for scene in candidates:
        s=dict(scene);start=float(s['start']);end=float(s['end']);length=end-start
        if length<3:continue
        best=None;cover=0.
        for t in takes:
            overlap=max(0,min(end,t['end'])-max(start,t['start']))
            if overlap>cover:best=t;cover=overlap
        # Extend to full take only if it covers most of the proposal,
        # and doesn't turn a short candidate into a 10-minute compilation chunk.
        if best and cover/max(1,length)>=.58 and best['duration']<=max_scene_s and best['duration']<=max(2.7*length,75):
            s['start']=best['start'];s['end']=min(duration,best['end'])
            s['transcript']=best['transcript'][:4000]
            text_quality,_hits=_interesting_text(s['transcript'])
            word_count=len(re.findall(r'\w+',s['transcript'],re.UNICODE))
            speech_rate=min(1.0,word_count/max(1.0,best['duration']*2.0))
            take_quality=.68*text_quality+.32*speech_rate
            s['score']=round(max(0.0,min(92.0,.70*float(s.get('score',0))+.30*(100*take_quality))),1)
            signals=dict(s.get('signals') or {})
            signals['text']=round(text_quality,3)
            signals['speech']=round(speech_rate,3)
            s['signals']=signals
            s['take_aligned']=True
            s['reason']=s.get('reason','')+'; речевой тейк оценён по тексту и плотности речи'
        result.append(s)
    # Only add substantial takes with enough linguistic content as separate candidates;
    # they are not assumed interesting just because someone talks continuously.
    for take in takes:
        if take['duration']<18 or take['duration']>max_scene_s or len(take['transcript'])<65:continue
        matches=[c for c in result if max(0,min(c['end'],take['end'])-max(c['start'],take['start'])) >= .4*min(c['end']-c['start'],take['duration'])]
        base=max((float(c.get('score',0)) for c in matches),default=18.)
        # A long monologue is not automatically interesting. Blend the best
        # overlapping signal score with actual transcript quality and speech rate.
        text_quality,_hits=_interesting_text(take['transcript'])
        word_count=len(re.findall(r'\\w+',take['transcript'],re.UNICODE))
        speech_rate=min(1.0,word_count/max(1.0,take['duration']*2.0))
        take_quality=.68*text_quality+.32*speech_rate
        score=max(0.0,min(92.0,.70*base+.30*(100*take_quality)))
        result.append({'start':take['start'],'end':take['end'],'score':round(score,1),
                       'title':'Непрерывный тейк · '+str(round(take['start']))+' c',
                       'reason':'Речь без долгой паузы; смысл не подтверждён',
                       'transcript':take['transcript'][:4000], 'mode':'speech_take_heuristic',
                       'signals':{'audio':0.,'speech':round(speech_rate,3),'visual':0.,'text':round(text_quality,3)},
                       'take_aligned':True})
    # Dedupe any intervals with nearly equal boundaries, keep best score
    unique={}
    for c in result:
        key=(round(c['start'],1),round(c['end'],1))
        if key not in unique or c.get('score',0)>unique[key].get('score',0):unique[key]=c
    # Aligning many candidate windows to the same speech take can create a
    # stack of near-identical cards. Keep the strongest representative only.
    ranked=sorted(unique.values(),key=lambda c:(-float(c.get('score',0)),float(c.get('start',0))))
    selected=[]
    for candidate in ranked:
        a,b=float(candidate['start']),float(candidate['end'])
        length=max(1.0,b-a)
        duplicate=False
        for kept in selected:
            ka,kb=float(kept['start']),float(kept['end'])
            overlap=max(0.0,min(b,kb)-max(a,ka))
            shorter=max(1.0,min(length,kb-ka))
            if overlap/shorter>=0.62:
                duplicate=True
                break
        if not duplicate:
            selected.append(candidate)
    return selected,takes


def short_candidates(candidates: list[dict], count: int, min_s: float=15,
                     max_s: float=90, min_score: float=0) -> list[dict]:
    """Shorts are independently ranked across ALL candidates, not long-plan order."""
    if not 0<=count<=20 or not 3<=min_s<=max_s<=600:
        raise ValueError('Некорректные параметры Shorts')
    if count == 0:return []
    pool=[]
    for c in candidates:
        start=float(c['start']);end=float(c['end'])
        if not math.isfinite(start+end) or end-start<min_s or float(c.get('score',0))<min_score:continue
        s=dict(c)
        if end-start>max_s and c.get('take_aligned'):
            continue  # do not chop a continuous speech take into an incoherent Short
        if end-start>max_s:
            # Long non-take candidates may be shortened as provisional Shorts.
            s['end']=round(start+max_s,3)
            s['reason']=s.get('reason','')+'; ограничение хронометража Shorts'
        pool.append(s)
    pool.sort(key=lambda c:(-float(c['score']),c['start']))
    chosen=[]
    for c in pool:
        if any(min(c['end'],p['end'])-max(c['start'],p['start'])>0 for p in chosen):continue
        chosen.append(c)
        if len(chosen)==count:break
    return chosen
