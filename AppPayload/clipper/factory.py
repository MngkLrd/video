"""Clip Factory: conservative reverse editing and duration-first long-form plans.

Reverse editing means retaining *evidenced* material and identifying gaps; the
absence of ASR is never proof that gameplay is uninteresting. This module uses
existing analyses, no downloads, models, or destructive source editing.
"""
from __future__ import annotations

import math
import re
from .director import _scene_with_context


def _span(raw, duration):
    try:
        a, b = float(raw['start']), float(raw['end'])
    except (TypeError, ValueError, KeyError):
        return None
    if not all(math.isfinite(v) for v in (a, b)) or a < 0 or a >= duration or b <= a:
        return None
    return a, min(duration, b)


def _words(text):
    return re.findall(r'[^\W_]+', str(text).lower(), re.UNICODE)


def _speech_units(transcripts, duration, *, preferred=185., maximum=510., join_gap=5.):
    """Group neighbouring ASR utterances without cutting inside an utterance.

    ASR segments are approximate. Use a long-form friendly upper cap and split
    preferably at natural pauses; never fill a 6h movie with an arbitrary block.
    """
    entries=[]
    for t in transcripts:
        bounds=_span(t,duration)
        if bounds and str(t.get('text','')).strip():
            entries.append((bounds[0],bounds[1],str(t['text']).strip()))
    entries.sort()
    if not entries:return []
    groups=[];buf=[]
    def flush():
        if buf:
            groups.append(buf[:]);buf.clear()
    for entry in entries:
        if not buf:
            buf.append(entry);continue
        start=buf[0][0]; prev_end=max(w[1] for w in buf)
        gap=entry[0]-prev_end
        # If an utterance extends beyond the cap, it is handled as one unit and
        # clipped during output; don't invent a sentence boundary.
        if gap > join_gap or entry[1]-start>maximum or (prev_end-start>=preferred and gap>=1.1):
            flush()
        buf.append(entry)
    flush()
    result=[]
    for group in groups:
        a,b=group[0][0],max(s[1] for s in group)
        if b-a<9:continue
        content=' '.join(s[2] for s in group)
        tokens=_words(content)
        if not tokens:continue
        # Explicit low-information repeating utterances are demoted, not
        # categorically classified as bad based only on silence/volume.
        uniq=len(set(tokens));repeat=(len(tokens)>=16 and uniq/max(1,len(tokens))<.13)
        density=len(tokens)/max(1,b-a)
        result.append({'start':round(a,3),'end':round(b,3),'seconds':round(b-a,3),
                       'score':round(min(82,39+min(23,len(tokens)*.11)+min(11,density*8)- (25 if repeat else 0)),2),
                       'title':'Разговор / эпизод', 'transcript':content[:2500],
                       'mode':'factory_speech', 'repeated_low_information':repeat,
                       'speech_words':len(tokens)})
    return result


def _overlap(a,b):
    return max(0.,min(a['end'],b['end'])-max(a['start'],b['start']))


def _clip_to_available(candidate, selected, seconds_left, transcripts, minimum=12.):
    """Choose an ASR boundary rather than slicing midway through a phrase."""
    if seconds_left < minimum:return None
    a,b=candidate['start'],candidate['end']
    if b-a<=seconds_left+0.001:return dict(candidate)
    proposed=a+seconds_left
    endpoints=sorted({round(float(w['end']),3) for w in transcripts
                     if a+minimum<=float(w.get('end',-1))<=min(b,proposed)})
    if not endpoints:return None  # no trustworthy speech boundary
    end=endpoints[-1]
    result=dict(candidate);result['end']=end;result['seconds']=round(end-a,3)
    result['trimmed_at_asr_boundary']=True
    return result


def build_factory_plan(highlights:list[dict], transcripts:list[dict], source_duration:float,
                       target_seconds:float=2700, min_score:float=30,
                       order:str='chronological', genre:str='auto',max_scenes:int=130) -> dict:
    """Fill requested runtime from best available long-form material.

    - Build long contiguous spoken chapters (not only flashy highlights).
    - Use independently detected strong visual/audio highlights as supplements.
    - Penalise repeated low-information speech conservatively.
    - Never fabricate scenes to reach target, or discard silent gameplay solely
      because the ASR is empty.
    """
    duration=float(source_duration);target=float(target_seconds)
    if not math.isfinite(duration) or duration<3:raise ValueError('Некорректная длительность исходника.')
    if not math.isfinite(target) or not 3<=target<=14400:raise ValueError('Длительность подборки: 3–14400 секунд.')
    if not isinstance(max_scenes,int) or isinstance(max_scenes,bool) or not 1<=max_scenes<=200:
        raise ValueError('Число фрагментов: 1–200.')
    if not math.isfinite(float(min_score)) or not 0<=float(min_score)<=100:raise ValueError('Порог: 0–100.')
    if order not in {'chronological','ranked'} or genre not in {'talk','gaming','mixed','auto'}:
        raise ValueError('Неверный жанр или порядок.')
    speech=_speech_units(transcripts,duration)
    proposals=list(speech)
    ignored={'low_signal':0,'bad_bounds':0,'already_covered':0}
    for raw in highlights:
        bounds=_span(raw,duration)
        if not bounds:
            ignored['bad_bounds']+=1;continue
        score=float(raw.get('score') or 0)
        if not math.isfinite(score):continue
        signals=raw.get('signals') or {}
        # Do not decide that quiet gameplay is bad. Keep existing proposals
        # even if only audiovisual ranking is available, but reject zero-signal
        # microfragments and duplicates of complete speech chapters.
        if score<max(8.,min_score*.35) and not str(raw.get('transcript') or '').strip():
            ignored['low_signal']+=1;continue
        scene=_scene_with_context(raw,transcripts,duration)
        if not scene:continue
        if any(_overlap(scene,s)>min(scene['seconds'],s['seconds'])*.72 for s in speech):
            ignored['already_covered']+=1;continue
        scene=dict(scene);scene['score']=score
        scene['mode']='factory_'+str(scene.get('mode','candidate'))[:60]
        proposals.append(scene)
    proposals.sort(key=lambda s:(s['start'],s['end']))
    # Stable, deterministic scheduling: prefer information-rich full episodes,
    # not just ultra-short peaks. Avoid one early topic dominating the result.
    def priority(s):
        score=max(0.,min(100.,float(s.get('score',0))))
        length=s['end']-s['start']
        speech_bonus=7 if s.get('mode')=='factory_speech' else 0
        return score+speech_bonus+min(10.,length/38.)
    pool=sorted(proposals,key=lambda s:(-priority(s),s['start']))
    selected=[];used=0.;reject_overlap=0;reject_budget=0
    for item in pool:
        if len(selected)>=max_scenes or used>=target-1:break
        if any(_overlap(item,s)>.10 for s in selected):
            reject_overlap+=1;continue
        left=target-used
        scene=_clip_to_available(item,selected,left,transcripts) if item['seconds']>left+.001 else dict(item)
        if not scene:
            reject_budget+=1;continue
        selected.append(scene);used+=scene['seconds']
    if order=='chronological':selected.sort(key=lambda s:s['start'])
    # Gaps report is an observation of evidence, not a verdict that the video
    # contains nothing worthwhile. Keep this distinction explicit in UI/report.
    covered=sorted((s['start'],s['end']) for s in proposals)
    spans=[]
    for a,b in covered:
        if not spans or a>spans[-1][1]:spans.append([a,b])
        else:spans[-1][1]=max(spans[-1][1],b)
    gaps=[];cursor=0.
    for a,b in [*spans,[duration,duration]]:
        if a-cursor>=20:gaps.append({'start':round(cursor,2),'end':round(a,2),
                         'reason':'нет подтверждённых кандидатов; содержимое не проверено визуально'})
        cursor=max(cursor,b)
    # Retain availability information without huge report payloads.
    warning=['Reverse Editing не считает отсутствие речи доказательством отсутствия игровых событий.']
    if not transcripts:warning.append('Нет расшифровки: речевые главы недоступны, использован исходный список событий.')
    if used<target*.9:warning.append('Пригодного подтверждённого материала меньше цели: хронометраж не заполнялся случайными сценами.')
    warning.append('Границы ASR приближённые; автоматический план не гарантирует смысловую завершённость.')
    return {'scenes':selected,'mode':'clip_factory_reverse_duration_v1','order':order,
      'metrics':{'candidate_count':len(highlights),'eligible_count':len(proposals),
         'speech_chapters':len(speech),'selected_count':len(selected),
         'duration_seconds':round(used,3),'target_seconds':round(target,3),
         'target_fill_ratio':round(used/target,3), 'reviewed_before_plan':sum(s.get('mode')=='ollama_reviewed' for s in selected),
         'speech_scenes':sum(bool(s.get('transcript','').strip()) for s in selected),
         'uncertain_gap_count':len(gaps),'uncertain_gap_seconds':round(sum(g['end']-g['start'] for g in gaps),2),
         'rejected':{'overlap':reject_overlap,'budget':reject_budget,**ignored}},
      'gap_samples':gaps[:40],'warnings':warning}
