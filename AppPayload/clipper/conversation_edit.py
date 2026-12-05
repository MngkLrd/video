"""Chronological semantic conversation editing; all cut points derive from ASR."""
from __future__ import annotations
import math
from collections import defaultdict
from .conversation_semantics import LABELS,EXCLUDE,SUBSTANTIVE,classify_heuristic,brief_kind,linked,significant


def chapters(transcripts,start,end):
    rows=[]
    for r in transcripts:
        try:a=max(start,float(r['start']));b=min(end,float(r['end']))
        except (KeyError,TypeError,ValueError):continue
        text=' '.join(str(r.get('text') or '').split())
        if not math.isfinite(a+b) or b-a<.12 or not text:continue
        row={'start':a,'end':b,'text':text}
        row['brief_kind']=brief_kind(row);rows.append(row)
    rows.sort(key=lambda r:(r['start'],r['end']))
    # Shorter semantic units allow calls/ads to be removed even inside a
    # long spoken passage. Avoid chopping continuous sentences for arbitrary length.
    groups=[];buf=[]
    for r in rows:
        if buf:
            gap=r['start']-max(x['end'] for x in buf)
            span=r['end']-buf[0]['start']
            prev=buf[-1]['brief_kind'];now=r['brief_kind']
            changed=prev!=now and (prev in {'advert','technical'} or now in {'advert','technical'} or
                        (gap>=.18 and (prev=='game_call' or now=='game_call')))
            if gap>3.5 or span>70 or (span>30 and gap>=.65) or (changed and max(x['end'] for x in buf)-buf[0]['start']>=1.7):
                groups.append(buf);buf=[]
        buf.append(r)
    if buf:groups.append(buf)
    result=[]
    for g in groups:
        a=max(start,g[0]['start']-.55);b=min(end,max(r['end'] for r in g)+.65)
        if b-a<1.:continue
        cls=classify_heuristic(g)
        text=' '.join(r['text'] for r in g)
        result.append({'start':round(a,3),'end':round(b,3),'seconds':round(b-a,3),
                       'score':cls['score'],'transcript':text[:12000],
                       'title':LABELS[cls['kind']],'reason':cls['reason'],
                       'mode':'conversation_heuristic','conversation':cls,
                       'cut_points':[round(min(b,r['end']+.35),3) for r in g if r['end']-a>=3]})
    # Never overlap padding, and keep short acknowledgements available for context.
    for prev,nxt in zip(result,result[1:]):
        if prev['end']>nxt['start']:
            edge=(prev['end']+nxt['start'])/2
            prev['end']=nxt['start']=round(edge,3)
            for item in (prev,nxt):item['seconds']=round(item['end']-item['start'],3)
    return [r for r in result if r['seconds']>=.8]


def _kind(row):
    return row.get('conversation',{}).get('kind','unknown')


def _eligible(row,focus):
    cls=row.get('conversation',{});kind=_kind(row)
    if kind in EXCLUDE:return False
    if kind in SUBSTANTIVE:return True
    if kind=='game_call':return focus=='talk_game'
    if kind=='reaction':
        return bool(cls.get('scope')=='ollama_transcript' and row['score']>=55 or
                    cls.get('features',{}).get('unique',0)>=5 and row['score']>=46)
    return row.get('score',0)>=55 and cls.get('features',{}).get('unique',0)>=5


def _contextual(items,focus):
    rows=[dict(x) for x in sorted(items,key=lambda c:c['start'])]
    chosen=[_eligible(c,focus) for c in rows]
    # Preserve a short answer/reaction between two connected substantive blocks.
    # Never re-include a clearly classified ad or technical segment.
    for i in range(1,len(rows)-1):
        c=rows[i];kind=_kind(c)
        if chosen[i] or kind in {'advert','technical','game_call'} or c['seconds']>8:continue
        if c.get('conversation',{}).get('scope')=='ollama_transcript' and kind=='filler':continue
        a,b=rows[i-1],rows[i+1]
        if (chosen[i-1] and chosen[i+1] and _kind(a) in SUBSTANTIVE and _kind(b) in SUBSTANTIVE
            and c['start']-a['end']<=3.5 and b['start']-c['end']<=3.5 and
            (linked(a,b) or (linked(a,c) and linked(c,b)))):
            chosen[i]=True;c['context_bridge']=True;c['score']=max(c['score'],min(a['score'],b['score'])-5)
    return rows,chosen


def select_chapters(items,start,end,percent,focus='talk'):
    if focus not in {'talk','talk_game'}:raise ValueError('Неизвестный профиль разговора.')
    target=(end-start)*percent/100
    rows,chosen=_contextual(items,focus)
    # Form coherent chains before selecting durations. Consecutive material must
    # have topic evidence, not simply happen to be next to each other.
    chains=[];chain=[]
    for row,keep in zip(rows,chosen):
        if not keep:
            if chain:chains.append(chain);chain=[]
            continue
        if chain and not (linked(chain[-1],row) or row.get('context_bridge') or chain[-1].get('context_bridge')):
            chains.append(chain);chain=[]
        chain.append(row)
    if chain:chains.append(chain)
    def priority(seq):
        length=sum(x['seconds'] for x in seq)
        return sum(x['score']*x['seconds'] for x in seq)/max(.01,length)+min(6.,len(seq)*1.3)
    selected=[];used=0.
    for seq in sorted(chains,key=lambda r:(-priority(r),r[0]['start'])):
        left=target-used
        if left<3:break
        # Choose a contiguous prefix of a discussion rather than cherry-picking
        # its closing sentence without the question or antecedent.
        for raw in seq:
            left=target-used
            if left<.8:break
            c=dict(raw)
            if c['seconds']>left+.001:
                cuts=[t for t in c.get('cut_points',[]) if c['start']+3<=t<=min(c['end'],c['start']+left)]
                if not cuts:break
                c['end']=max(cuts);c['seconds']=round(c['end']-c['start'],3)
            selected.append(c);used+=c['seconds']
    selected.sort(key=lambda c:c['start'])
    # Material under 3s cannot be downloaded independently by the existing
    # remote section pipeline. Merge touching selections first, otherwise drop it.
    merged=[]
    def section(c):
        meta=c.get('conversation') or {}
        return {'start':c['start'],'end':c['end'],'kind':_kind(c),'label':LABELS.get(_kind(c),'Речь'),
                'topic':meta.get('topic',''),'scope':meta.get('scope',''),'score':round(float(c.get('score',0)),1),
                'bridge':bool(c.get('context_bridge'))}
    for c in selected:
        meta=c.get('conversation') or {}
        c={**c,'title':LABELS.get(_kind(c),'Речь')+((' · '+meta['topic']) if meta.get('topic') else ''),
           'reason':('Связующая реплика. ' if c.get('context_bridge') else '')+meta.get('reason','Речевой фрагмент.')}
        if merged and c['start']<=merged[-1]['end']+.035 and c['end']-merged[-1]['start']<=600:
            p=merged[-1];p['end']=max(p['end'],c['end']);p['seconds']=round(p['end']-p['start'],3)
            p['sections'].append(section(c))
            p['transcript']=(p.get('transcript','')+' '+c.get('transcript',''))[:12000]
        else:merged.append({**{k:v for k,v in c.items() if k!='cut_points'},'sections':[section(c)]})
    merged=[r for r in merged if r['seconds']>=3]
    # Record what was actually retained, rather than counting dropped micro-clips.
    total_by_kind=defaultdict(float);kept_by_kind=defaultdict(float)
    for c in rows:total_by_kind[_kind(c)]+=c['seconds']
    for c in merged:
        for sec in c['sections']:kept_by_kind[sec['kind']]+=sec['end']-sec['start']
        if len(c['sections'])>1:
            parts=list(dict.fromkeys(sec['label'] for sec in c['sections']))
            c['title']='Связная глава · '+', '.join(parts[:3])
            c['reason']=f"{len(c['sections'])} соседних речевых блоков. Сохранён исходный порядок."
    used=sum(c['seconds'] for c in merged)
    warnings=['Типы речи определяются по тексту; личности говорящих и действия в игре не распознаются. Паузы без речи не заполняют хронометраж.']
    if used<target*.95:warnings.append('Подходящих глав меньше заданной цели; пустые участки не добавлены.')
    reviewed=sum(c.get('mode')=='ollama_reviewed' for c in rows)
    if reviewed<len(rows):warnings.append('Часть или все блоки классифицированы по речевым признакам без подтверждения Qwen.')
    return {'scenes':merged,'mode':'conversation_context_v2','order':'chronological','warnings':warnings,
            'metrics':{'duration_seconds':round(used,3),'target_seconds':round(target,3),'source_seconds':end-start,
                'retained_percent':round(100*used/max(.001,end-start),1),'selected_count':len(merged),
                'candidate_count':len(rows),'speech_seconds':round(sum(c['seconds'] for c in rows),3),
                'classified_model_count':reviewed,'heuristic_count':len(rows)-reviewed,
                'conversation_focus':focus,'context_bridges':sum(sec['bridge'] for c in merged for sec in c['sections']),
                'category_seconds':{k:round(v,2) for k,v in total_by_kind.items()},
                'selected_category_seconds':{k:round(v,2) for k,v in kept_by_kind.items()}}}
