"""Budgeted candidate sampling for expensive editorial AI analysis.

Heuristic scores are NOT editor ratings. Sampling preserves coverage across an
entire VOD and long quiet discussions, rather than just selecting loud peaks.
"""
from __future__ import annotations
import math

DEFAULT_SEMANTIC_BUDGET=12
MAX_SEMANTIC_BUDGET=24

def normalize_semantic_budget(value=None):
    try:requested=DEFAULT_SEMANTIC_BUDGET if value is None else int(value)
    except (TypeError,ValueError,OverflowError):requested=DEFAULT_SEMANTIC_BUDGET
    return max(8,min(MAX_SEMANTIC_BUDGET,requested))


def semantic_shortlist(scenes: list[dict], duration: float, budget: int = DEFAULT_SEMANTIC_BUDGET,
                       bins: int = 12, monologue_fraction: float = .25) -> list[dict]:
    budget=normalize_semantic_budget(budget)
    if not math.isfinite(duration) or duration <= 0: raise ValueError('Invalid duration')
    valid=[]
    for scene in scenes:
        try:
            a,b=float(scene['start']),float(scene['end'])
            score=float(scene.get('score',0))
        except (TypeError, ValueError, KeyError):continue
        if not (0<=a<b<=duration+1 and math.isfinite(score)):continue
        valid.append(scene)
    if len(valid)<=budget:return sorted(valid,key=lambda x:(float(x['start']),float(x['end'])))
    def rank(c):
        signals=c.get('signals') or {}
        transcript=str(c.get('transcript') or '')
        return float(c.get('score',0))+min(8,len(transcript.split())*.05)+min(5,float(signals.get('speech') or 0)*5)
    def overlap(a,b):
        left=max(float(a['start']),float(b['start']));right=min(float(a['end']),float(b['end']))
        denom=min(float(a['end'])-float(a['start']),float(b['end'])-float(b['start']))
        return max(0,right-left)/max(.01,denom)
    selected=[];selected_ids=set()
    def add(candidate):
        if id(candidate) in selected_ids:return False
        for old in selected:
            if overlap(candidate,old)<=.78:continue
            ratio=min(candidate['end']-candidate['start'],old['end']-old['start'])/max(.01,max(candidate['end']-candidate['start'],old['end']-old['start']))
            c=(candidate.get('signals') or {}).get('selection') or {};o=(old.get('signals') or {}).get('selection') or {}
            # Keep competing short-peak / long-context candidates within the same existing budget.
            if ratio>=.65 or not c or not o or (c.get('short_score',0)<=o.get('short_score',0) and c.get('long_score',0)<=o.get('long_score',0)):return False
        selected.append(candidate);selected_ids.add(id(candidate));return True
    # Every source period gets representation, including quiet segments.
    groups=[[] for _ in range(min(bins,budget))]
    for scene in valid:
        mid=(float(scene['start'])+float(scene['end']))/2
        group=min(len(groups)-1,int(mid/duration*len(groups)))
        groups[group].append(scene)
    for g in groups:
        if g:add(max(g,key=rank))
    # Long speech takes are not to be discarded simply for low activity.
    reserved=min(int(budget*monologue_fraction),budget-len(selected))
    monologues=[c for c in valid if ('take' in str(c.get('mode','')) or
                  (float(c['end'])-float(c['start'])>=100 and len(str(c.get('transcript') or '').split())>=25))]
    quiet=sorted(monologues,key=lambda c:(len(str(c.get('transcript') or '').split()),rank(c)),reverse=True)
    added=0
    for candidate in quiet:
        if added>=reserved:break
        if add(candidate):added+=1
    for scene in sorted(valid,key=rank,reverse=True):
        if len(selected)>=budget:break
        add(scene)
    # If many candidates are near-duplicates there may be fewer than budget.
    return sorted(selected,key=lambda x:(float(x['start']),float(x['end'])))


def attach_neighbor_context(candidates: list[dict], transcripts: list[dict],
                            surrounding_seconds: float=90., char_budget: int=400) -> list[dict]:
    """Give the language model compact before/after context without transcript truncation.

    Does not modify source candidates (may be held in a saved review collection).
    """
    from bisect import bisect_left,bisect_right
    rows=sorted(transcripts,key=lambda w:float(w['start']))
    starts=[float(w['start']) for w in rows]
    result=[]
    for candidate in candidates:
        start=float(candidate['start']);end=float(candidate['end'])
        before=[str(w['text']) for w in rows[bisect_left(starts,max(0,start-surrounding_seconds)):bisect_left(starts,start)]]
        after=[str(w['text']) for w in rows[bisect_left(starts,end):bisect_right(starts,end+surrounding_seconds)]]
        enriched=dict(candidate)
        enriched['context_before']=' '.join(before)[-char_budget:]
        enriched['context_after']=' '.join(after)[:char_budget]
        result.append(enriched)
    return result
