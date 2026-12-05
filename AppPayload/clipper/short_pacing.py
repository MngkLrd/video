"""Experimental speech pacing for already selected Shorts, never long-form.

Cut only gaps between recognized timed words. Music/game audio is not mistaken
for speech merely because it is loud. This is not visual-action recognition:
speech-poor or explicitly gameplay-dominated clips are kept untouched.
"""
from __future__ import annotations
import math
import re

REVISION=1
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


def build_pacing_command(source,target,keep,*,quality='balanced',ffmpeg='ffmpeg'):
    """One extra encode of the kept intervals, exact matching A/V trims."""
    if not 1<=len(keep)<=MAX_CUTS+1:raise ValueError('Invalid pacing interval count')
    n=len(keep);graph=[]
    if n>1:
        graph.append(f'[0:v]split={n}'+''.join(f'[vs{i}]' for i in range(n)))
        graph.append(f'[0:a:0]asplit={n}'+''.join(f'[as{i}]' for i in range(n)))
    for i,s in enumerate(keep):
        a,b=float(s['start']),float(s['end'])
        if not math.isfinite(a+b) or a<0 or b<=a:raise ValueError('Invalid pacing interval')
        v=f'vs{i}' if n>1 else '0:v';au=f'as{i}' if n>1 else '0:a:0'
        graph.append(f'[{v}]trim=start={a:.9f}:end={b:.9f},setpts=PTS-STARTPTS,setsar=1[v{i}]')
        # 12 ms de-click only; the actual words have much larger safety padding.
        d=min(.012,(b-a)/4)
        graph.append(f'[{au}]atrim=start={a:.9f}:end={b:.9f},asetpts=PTS-STARTPTS,afade=t=in:st=0:d={d:.6f},afade=t=out:st={b-a-d:.9f}:d={d:.6f}[a{i}]')
    graph.append(''.join(f'[v{i}][a{i}]' for i in range(n))+f'concat=n={n}:v=1:a=1[v][a]')
    preset,crf={'fast':('veryfast','21'),'balanced':('fast','19'),'high':('medium','17')}.get(quality,('fast','19'))
    return [ffmpeg,'-hide_banner','-nostdin','-y','-loglevel','error','-i',str(source),'-filter_complex_threads','2',
        '-filter_complex',';'.join(graph),'-map','[v]','-map','[a]','-r','30','-c:v','libx264','-preset',preset,
        '-crf',crf,'-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-ar','48000','-movflags','+faststart',str(target)]
