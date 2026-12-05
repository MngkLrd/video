"""Provisional clip discovery during an in-flight VOD audio scan.

Nothing is published from this module. The full chronological ASR transcript
and all candidates remain the authority for final global alignment/ranking.
All previews are derived only from already committed scan chunks, so an HLS
retry cannot expose guesses from an incomplete chunk.
"""
from __future__ import annotations

import hashlib
import math
from .factory import _speech_units


def _relevance(scene: dict, speech: bool) -> float:
    """Use the same inexpensive normalized features as the final global pass.

    This is a provisional HEURISTIC only; it is never presented as an LLM score.
    """
    signals=scene.get('signals') or {}
    text=str(scene.get('transcript') or '')
    lexical=min(1.,len(set(text.casefold().split()))/65.) if text else 0.
    try:
        speech_signal=max(0.,min(1.,float(signals.get('speech') or 0)))
        audio=max(0.,min(1.,float(signals.get('audio') or 0)))
        visual=max(0.,min(1.,float(signals.get('visual') or 0)))
    except (TypeError, ValueError):
        return 0.
    if speech:
        score=100*(.52*lexical+.26*speech_signal+.12*audio+.10*visual)
    else:
        score=100*(.60*audio+.40*visual)
    return round(max(0.,min(100.,score)),1)


def _summary_scene(scene:dict) -> dict:
    start=round(float(scene['start']),3)
    end=round(float(scene['end']),3)
    digest=hashlib.sha1(f'{start:.3f}|{end:.3f}'.encode()).hexdigest()[:10]
    return {'id':digest,'start':start,'end':end,'score':float(scene.get('score') or 0),
            'title':str(scene.get('title') or 'Речевой эпизод')[:110],
            'mode':str(scene.get('mode') or 'heuristic')[:70],
            'text_preview':str(scene.get('transcript') or '')[:200]}


def _distinct_top(rows:list[dict], limit:int) -> list[dict]:
    result=[]
    for row in sorted(rows,key=lambda x:(-float(x.get('score') or 0),float(x['start']))):
        a,b=float(row['start']),float(row['end'])
        # Avoid showing ten almost identical overlapping windows as ten events.
        if any(max(0.,min(b,float(s['end']))-max(a,float(s['start']))) >=
               .65*min(b-a,float(s['end'])-float(s['start'])) for s in result):
            continue
        result.append(row)
        if len(result)>=limit:break
    return result


def progressive_snapshot(scenes:list[dict],words:list[dict],processed_seconds:float,
                         source_duration:float,*,target_seconds:float,
                         min_score:float,genre:str,speech:bool=True,
                         max_scenes:int=130,top_count:int=16)->dict:
    """Preview current factory selection before the remainder of the VOD arrives.

    Never includes times after the last committed byte of the audio stream.
    Does not replace final semantic review or persist a publishable edit plan.
    """
    processed=float(processed_seconds)
    if not math.isfinite(processed) or processed < 0 or processed > source_duration+.01:
        raise ValueError('Invalid committed scan time')
    eligible=[s for s in scenes if float(s['start'])>=0 and float(s['end'])<=processed+.005 and
              float(s['end'])>float(s['start'])]
    revised=[{**s,'score':_relevance(s,speech),'score_scope':'rolling_heuristic'} for s in eligible]
    transcript=[w for w in words if float(w['start'])>=0 and float(w['end'])<=processed+.005]
    # Lightweight streaming director: O(words + candidates log candidates),
    # avoiding expensive full scene/context reconciliation on every chunk.
    # Final build_factory_plan() still runs after the complete VOD scan.
    chapters=_speech_units(transcript,max(3.,processed))
    proposals=list(chapters)
    for scene in revised:
        if float(scene['score'])<max(8.,min_score*.35) and not str(scene.get('transcript') or '').strip():
            continue
        a,b=float(scene['start']),float(scene['end'])
        if any(max(0.,min(b,float(ch['end']))-max(a,float(ch['start']))) >
               .72*min(b-a,float(ch['end'])-float(ch['start'])) for ch in chapters):
            continue
        proposals.append(scene)
    def priority(item):
        return float(item.get('score') or 0)+(7 if item.get('mode')=='factory_speech' else 0)+min(10.,(item['end']-item['start'])/38.)
    proposals.sort(key=lambda x:(-priority(x),float(x['start'])))
    selected=[];used=0.
    for candidate in proposals:
        if len(selected)>=max_scenes or used>=target_seconds-1:break
        a,b=float(candidate['start']),float(candidate['end'])
        if any(max(0.,min(b,float(item['end']))-max(a,float(item['start'])))>.1 for item in selected):continue
        if b-a>target_seconds-used+.001:continue # no mid-phrase cuts in provisional plan
        selected.append(candidate);used+=b-a
    selected.sort(key=lambda x:float(x['start']))
    # Plan entries describe provisional chapters; final ranking may change as
    # future context becomes available. Do not allow a preview to be exported.
    return {
        'status':'provisional','processed_seconds':round(processed,3),
        'duration_seconds':round(float(source_duration),3),
        'candidate_count':len(eligible),'transcript_segments':len(transcript),
        'selected_seconds':round(used,2),
        'target_seconds':round(float(target_seconds),2),
        'target_fill_ratio':round(used/max(1.,target_seconds),3),
        'preliminary_scenes':[_summary_scene(s) for s in _distinct_top(revised,top_count)],
        'preliminary_plan':[_summary_scene(s) for s in selected[:min(max_scenes,30)]],
        'has_semantic_review':False,
        'explanation':'Промежуточный эвристический отбор; после окончания записи границы и рейтинг будут пересчитаны.'
    }
