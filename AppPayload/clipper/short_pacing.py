"""Experimental speech pacing for already selected Shorts, never long-form.

Cut only gaps between recognized timed words. Music/game audio is not mistaken
for speech merely because it is loud. This is not visual-action recognition:
speech-poor or explicitly gameplay-dominated clips are kept untouched.
"""
from __future__ import annotations
import math
import re

REVISION=2
MIN_GAP=2.5
PAD=.34
MAX_CUTS=24
_WORD=re.compile(r"[^\W_]+",re.UNICODE)


def _timed_words(rows,duration):
    words=[]
    for i,row in enumerate(rows):
        if not isinstance(row,dict):return None
        if not str(row.get('text') or '').strip():continue
        timed=row.get('words')
        # A partially timed transcript cannot prove that an apparent gap is empty.
        if not isinstance(timed,list) or not timed:return None
        valid=[]
        for w in timed:
            try:
                a,b=float(w['start']),float(w['end'])
                text=str(w.get('word') or w.get('text') or '').strip()
            except (KeyError,TypeError,ValueError,AttributeError):return None
            if not math.isfinite(a+b) or not text or b<a or a<-.25 or b>duration+.35:return None
            a=max(0.,min(duration,a));b=max(a,min(duration,b))
            # Zero-width timestamp on punctuation/short syllable still protects it.
            valid.append((a,b,text,i))
        # Check that the timed words actually cover the recognized lexical text.
        tokens=_WORD.findall(str(row['text']).casefold())
        mapped=_WORD.findall(' '.join(w[2] for w in valid).casefold())
        if not mapped or ''.join(mapped)!=''.join(tokens):return None
        words.extend(valid)
    words.sort(key=lambda w:(w[0],w[1],w[3]))
    return words


def _base(duration,status,reason):
    return {'revision':REVISION,'status':status,'reason':reason,'original_seconds':round(duration,3),
            'output_seconds':round(duration,3),'removed_seconds':0.,'cuts':0,
            'keep':[{'start':0.,'end':duration}],'removed':[]}


def plan_pacing(rows,duration,*,gameplay=False,fps=30):
    """Keep all detected words, leave natural short gaps, remove long gaps.
    Boundaries are rounded *outwards* to video frames to protect speech edges.
    The requested minimum candidate duration is intentionally not a post-cut floor.
    """
    duration=float(duration)
    if not math.isfinite(duration) or duration<=0:return _base(0.,'skipped','invalid_duration')
    if not isinstance(rows,list):return _base(duration,'skipped','incomplete_word_timing')
    words=_timed_words(rows,duration)
    if words is None:return _base(duration,'skipped','incomplete_word_timing')
    # Speech-centric guard: multiple substantive words, sustained speech; do not
    # remove game action around an isolated exclamation, music or silence.
    tokens=[t for _,_,w,_ in words for t in _WORD.findall(w.casefold())]
    unique={t for t in tokens if len(t)>=3 and not t.isdigit()}
    intervals=[]
    for a,b,_,_ in words:
        if intervals and a<=intervals[-1][1]+.08:intervals[-1][1]=max(intervals[-1][1],b)
        else:intervals.append([a,b])
    spoken=sum(b-a for a,b in intervals)
    if len(tokens)<16 or len(unique)<9 or spoken<5. or (gameplay and (len(tokens)<30 or spoken<10. or spoken/duration<.30)):
        return _base(duration,'skipped','insufficient_speech_evidence')
    # Find deletable interiors only, never cut into a word or its padding.
    gaps=[]
    for i,(a,b) in enumerate(intervals):
        if i==0 and a>=MIN_GAP:gaps.append((0.,a-PAD))
        if i and a-intervals[i-1][1]>=MIN_GAP:
            gaps.append((intervals[i-1][1]+PAD,a-PAD))
    if duration-intervals[-1][1]>=MIN_GAP:gaps.append((intervals[-1][1]+PAD,duration))
    gaps=sorted(sorted(gaps,key=lambda x:-(x[1]-x[0]))[:MAX_CUTS])
    removed=[]
    for a,b in gaps:
        # Snap inward for the deletion, outward for retained words.
        a=0. if a==0 else math.ceil((a-1e-9)*fps)/fps
        b=duration if b==duration else math.floor((b+1e-9)*fps)/fps
        if b-a>=1.5:removed.append({'start':a,'end':b})
    keep=[];cursor=0.
    for gap in removed:
        if gap['start']>cursor:keep.append({'start':cursor,'end':gap['start']})
        cursor=gap['end']
    if duration>cursor:keep.append({'start':cursor,'end':duration})
    kept=sum(x['end']-x['start'] for x in keep)
    if not removed or duration-kept<1.5:return _base(duration,'unchanged','no_long_gaps')
    # Reject unexpected timing pathology rather than publish a tiny broken clip.
    if kept<6 or any(s['end']-s['start']<.20 for s in keep):
        return _base(duration,'skipped','unsafe_short_result')
    return {'revision':REVISION,'status':'applied','reason':'speech_gaps','original_seconds':round(duration,3),
            'output_seconds':round(kept,6),'removed_seconds':round(duration-kept,3),
            'cuts':len(removed),'speech_seconds':round(spoken,3),'words':len(tokens),
            'keep':keep,'removed':removed}


def selected_alignment(rows,parts):
    """Reuse only complete word alignments belonging to this exact set of cuts."""
    if not rows:return None
    result=[]
    cursor=0.
    for part in parts:
        a,b=float(part['start']),float(part['end'])
        nearby=[r for r in rows if r['end']>a and r['start']<b]
        if not nearby or not _timed_words(nearby,max(b,max(r['end'] for r in nearby))):return None
        if any(w['start']+.001<t<w['end']-.001 for r in nearby for w in r['words'] for t in (a,b)):
            return None
        selected=remap_words(nearby,[{'start':a,'end':b}])
        if not selected:return None
        from .remote import absolute_rows
        result.extend(absolute_rows(selected,cursor))
        cursor+=b-a
    return result


def remap_words(rows,keep):
    """Preserve recognized words and original utterance grouping, on new timeline."""
    result=[];cursor=0.
    for part in keep:
        a,b=part['start'],part['end']
        for row in rows:
            selected=[]
            for w in row.get('words') or []:
                x,y=float(w['start']),float(w['end'])
                if x>=a-.001 and y<=b+.001:
                    selected.append({**w,'start':round(cursor+max(0.,x-a),3),'end':round(cursor+min(b-a,y-a),3)})
            if selected:
                result.append({'start':selected[0]['start'],'end':selected[-1]['end'],
                    'text':' '.join(str(w.get('word') or w.get('text') or '').strip() for w in selected),'words':selected})
        cursor+=b-a
    return sorted(result,key=lambda r:(r['start'],r['end']))


def remap_source_parts(parts,keep):
    """Map output-relative pacing edits back to the original VOD/local source."""
    original=[];cursor=0.
    for p in parts:
        n=float(p['length'])
        original.append((cursor,cursor+n,float(p['start'])))
        cursor+=n
    result=[]
    for s in keep:
        for a,b,src in original:
            l,r=max(a,s['start']),min(b,s['end'])
            if r-l>1e-6:
                result.append({'start':round(src+l-a,6),'length':round(r-l,6)})
    return result


def map_keep_to_parts(lengths,keep):
    """Map the planned clip-local timeline to retained offsets in original inputs.
    No split filter, frame fan-out, re-download or intermediate full video.
    """
    total=sum(lengths)
    if not lengths or any(not math.isfinite(n) or n<=0 for n in lengths):
        raise ValueError('Invalid source durations')
    result=[];previous=0.
    for span in keep:
        a,b=float(span['start']),float(span['end'])
        if not math.isfinite(a+b) or a<previous-1e-6 or b<=a or b>total+1e-6:
            raise ValueError('Invalid retained interval')
        cursor=0.
        for i,n in enumerate(lengths):
            lo=max(a,cursor);hi=min(b,cursor+n)
            if hi-lo>1e-6:
                result.append((i,lo-cursor,hi-cursor))
            cursor+=n
        previous=b
    if not result or abs(sum(b-a for _,a,b in result)-sum(s['end']-s['start'] for s in keep))>1e-4:
        raise ValueError('Retained interval mapping is incomplete')
    return result
