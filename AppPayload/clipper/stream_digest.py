"""Long-form editorial digest: full-source coverage before global ranking."""
from __future__ import annotations
import math,re
from bisect import bisect_left
from collections import defaultdict
from .conversation_edit import chapters
from .conversation_semantics import EXCLUDE,SUBSTANTIVE,significant,linked,LABELS
from .analysis import _audio_events,_visual_events

REVISION=1
MUSIC_MARKER=re.compile(r'^(?:\s*[\[(♪♫]+\s*(?:music|музыка|instrumental|аплодисменты|тишина|фонограмма|пение)\s*[\])♪♫]*\s*[.!…]*\s*)$',re.I)
SING_MARKER=re.compile(r'^[\s♪♫]+.*[♪♫][\s.!…]*$',re.S)

def build_units(words,start,end):
    kept=[];music=[]
    for w in words:
        text=str(w.get('text') or '').strip()
        if MUSIC_MARKER.fullmatch(text) or SING_MARKER.fullmatch(text):
            try:music.append((float(w['start']),float(w['end'])))
            except (KeyError,ValueError,TypeError):pass
        else:kept.append(w)
    return chapters(kept,start,end),music

def _bucket(t,start,span,count):
    return min(count-1,max(0,int((t-start)//span)))

def _layout(start,end,target):
    # At most 72 windows, with enough editorial budget for real representatives.
    count=max(1,min(72,math.ceil((end-start)/600),int(max(1,target/18))))
    return max(1.,(end-start)/count),count

def review_subset(units,start,end,target,budget=36):
    """Balanced Qwen budget: one best candidate per time window first."""
    if not units:return []
    span,count=_layout(start,end,target)
    groups=defaultdict(list)
    for i,c in enumerate(units):
        kind=c.get('conversation',{}).get('kind')
        if kind not in EXCLUDE:
            groups[_bucket((c['start']+c['end'])/2,start,span,count)].append(i)
    for indexes in groups.values():indexes.sort(key=lambda i:(-units[i]['score'],units[i]['start']))
    # If budget is smaller than the number of active windows, evenly space it.
    keys=sorted(groups); selected=[]
    if len(keys)>budget:
        keys=[keys[min(len(keys)-1,int((i+.5)*len(keys)/budget))] for i in range(budget)]
    for key in keys:selected.append(groups[key].pop(0))
    remaining=sorted((i for indexes in groups.values() for i in indexes),key=lambda i:(-units[i]['score'],units[i]['start']))
    return sorted((selected+remaining[:max(0,budget-len(selected))]))

def _overlap(a,b):return max(0.,min(a['end'],b['end'])-max(a['start'],b['start']))

def select_digest(units,words,levels,visual,start,end,target,genre='mixed',*,music=(),visual_warning='',vad_stats=None):
    """Select complete speech chapters and corroborated action, not arbitrary loud peaks.
    Coverage is an editorial time-window constraint, not detected game boundaries."""
    target=min(float(target),end-start)
    span,count=_layout(start,end,target)
    speech=sorted(({'start':max(start,float(w['start'])),'end':min(end,float(w['end']))} for w in words if w.get('text') and float(w['end'])>start and float(w['start'])<end),key=lambda w:w['start'])
    speech_starts=[w['start'] for w in speech];longest=max((w['end']-w['start'] for w in speech),default=0.)
    aud=_audio_events(levels or [])
    vis=_visual_events(sorted(visual or [],key=lambda x:x['time']))
    audio_times=[x[0] for x in aud];visual_times=[x[0] for x in vis]
    def signal(ts,events,a,b):return max((v for _,v in events[bisect_left(ts,a-start):bisect_left(ts,b-start)]),default=0.)
    def near_speech(a,b):
        return [x for x in speech[bisect_left(speech_starts,a-longest):bisect_left(speech_starts,b)] if x['end']>a]
    candidates=[];buffer=[]
    def flush():
        if not buffer:return
        a=buffer[0]['start'];b=max(x['end'] for x in buffer)
        if b-a<3:return
        scores=[x['score'] for x in buffer]
        text=' '.join(x.get('transcript','') for x in buffer)
        kinds=list(dict.fromkeys(x.get('conversation',{}).get('kind','unknown') for x in buffer))
        score=.65*max(scores)+.35*sum(scores)/len(scores)
        candidates.append({'start':a,'end':b,'seconds':b-a,'score':round(score,1),
            'title':'Речь · '+', '.join(LABELS.get(k,'Обсуждение') for k in kinds[:2]),'reason':'Связный речевой контекст; исходный порядок.',
            'transcript':text[:12000],'mode':'digest_speech','digest_kind':'speech',
            'sections':[{'start':x['start'],'end':x['end'],'kind':x.get('conversation',{}).get('kind','unknown'),'label':x.get('title','Речь'),'score':x['score']} for x in buffer],
            'cut_points':[x['end'] for x in buffer]+[t for x in buffer for t in x.get('cut_points',[])],
            'terms':significant(text)})
    for c in sorted(units,key=lambda x:x['start']):
        cls=c.get('conversation',{});kind=cls.get('kind','unknown')
        a,b=c['start'],c['end'];feat=cls.get('features',{})
        meaningful=kind in SUBSTANTIVE or kind=='game_call' and genre!='talk' or kind in {'unknown','reaction'} and feat.get('unique',0)>=3
        # Preserve short responses linked to a substantive chain, but not explicit ad/tech.
        if kind not in {'advert','technical'} and not meaningful and buffer and b-a<=5 and a-buffer[-1]['end']<=1.5 and kind!='filler':
            meaningful=True
        if kind in EXCLUDE or not meaningful:
            flush();buffer=[];continue
        if buffer and (a-buffer[-1]['end']>2.5 or b-buffer[0]['start']>105 or (a-buffer[-1]['end']>1.3 and not linked(buffer[-1],c))):
            flush();buffer=[]
        buffer.append(c)
    flush()
    # Require independent motion AND relative audio event for non-speech action.
    # A song alone, silent farm, and a static waiting screen do not fill the budget.
    if genre!='talk' and vis:
        for t,v in vis:
            if v<.40:continue
            anchor=start+t
            a=max(start,anchor-8);b=min(end,anchor+9)
            av=signal(audio_times,aud,anchor-4,anchor+4)
            if av<.34 or b-a<3 or near_speech(anchor-2,anchor+3):continue
            if any(m[0]<b and m[1]>a for m in music):continue
            # Do not cut through any neighbouring recognized utterance.
            near=near_speech(a,b)
            if near:continue
            candidates.append({'start':a,'end':b,'seconds':b-a,'score':round(42+18*av+17*v,1),
              'title':'Игровая активность · два сигнала','reason':'Одновременный всплеск звука и изменение кадра; тип события не подтверждён.',
              'transcript':'','mode':'digest_action','digest_kind':'action','terms':set(),'cut_points':[b]})
    # De-duplicate densely overlapping reactions through temporal occupancy.
    groups=defaultdict(list)
    for c in candidates:
        c['bucket']=_bucket((c['start']+c['end'])/2,start,span,count);groups[c['bucket']].append(c)
    for g in groups.values():g.sort(key=lambda c:(-c['score'],c['start']))
    selected=[];used=0.;action_used=0.;seen_terms=[];covered=set()
    def attempt(c,cap=None):
        nonlocal used,action_used
        if len(selected)>=200 or any(_overlap(x,c)>.05 for x in selected):return False
        remaining=min(target-used,cap if cap is not None else target)
        if remaining<3:return False
        if c['digest_kind']=='action' and action_used+c['seconds']>target*.30:return False
        candidate=dict(c)
        if candidate['seconds']>remaining+.001:
            if c['digest_kind']=='action':return False
            cuts=[t for t in c['cut_points'] if c['start']+3<=t<=c['start']+remaining]
            if not cuts:return False
            candidate['end']=max(cuts);candidate['seconds']=candidate['end']-candidate['start']
            candidate['sections']=[{**s,'end':min(s['end'],candidate['end'])} for s in candidate.get('sections',[]) if s['start']<candidate['end']]
            candidate['reason']+=' Окончание на границе распознанной реплики.'
        selected.append(candidate);used+=candidate['seconds'];covered.add(c['bucket'])
        if c['digest_kind']=='action':action_used+=candidate['seconds']
        if c['terms']:seen_terms.append(c['terms'])
        return True
    # Reserve a portion of the duration for coverage, in chronological order.
    active=sorted(groups);reserve=min(target*.55,max(0.,target-3));cap=reserve/max(1,len(active))
    for i,k in enumerate(active):
        # Allow a representative up to 30s even in tiny windows, while reserving
        # at least ~3s for each later eligible window.
        available=min(max(8.,cap),max(0.,reserve-used-(len(active)-i-1)*3))
        for c in groups[k]:
            if attempt(c,available):break
    # Give any not-yet-represented chapter a second chance with the remaining
    # budget before the high-score global fill. Long utterances can exceed the
    # initial even-share budget. Preserve whole chapters where possible.
    for k in active:
        if k in covered:continue
        for c in sorted(groups[k],key=lambda c:(c['seconds']>60,-c['score'],c['seconds'])):
            if attempt(c,min(target-used,max(30.,cap*2))):break
    # Fill remaining budget by quality, topic novelty and underrepresented windows.
    by_bucket=defaultdict(float)
    for c in selected:by_bucket[c['bucket']]+=c['seconds']
    remaining=sorted(candidates,key=lambda c:(-(c['score']+(7 if c['bucket'] not in covered else 0)-min(12,by_bucket[c['bucket']]/15)),c['start']))
    for c in remaining:
        if target-used<3:break
        # Near-identical long passages (e.g. repeated song/ads) are not repeated.
        terms=c['terms']
        if len(terms)>=8 and any(len(terms&s)/max(1,len(terms|s))>=.82 for s in seen_terms):continue
        attempt(c)
    selected.sort(key=lambda c:c['start'])
    scenes=[]
    for c in selected:
        clean={k:v for k,v in c.items() if k not in {'terms','cut_points','bucket','digest_kind'}}
        clean['start']=round(clean['start'],3);clean['end']=round(clean['end'],3);clean['seconds']=round(clean['end']-clean['start'],3)
        if scenes and clean['start']<=scenes[-1]['end']+.035 and clean['end']-scenes[-1]['start']<=240:
            p=scenes[-1];p['end']=max(p['end'],clean['end']);p['seconds']=round(p['end']-p['start'],3);p['sections']=p.get('sections',[])+clean.get('sections',[])
            p['transcript']=(p.get('transcript','')+' '+clean.get('transcript',''))[:12000]
        else:scenes.append(clean)
    duration=sum(c['seconds'] for c in scenes)
    warnings=['Границы условных временных глав не являются распознанными границами матчей. Речь поверх музыки учитывается; отдельные голоса и песни не разделяются из смешанной дорожки.']
    if visual_warning:warnings.append(visual_warning)
    if duration<target*.95:warnings.append('Подходящих глав меньше цели; пустые фрагменты не добавлены для хронометража.')
    if len(covered)<len(active):warnings.append('Не все главы удалось включить в заданную длительность.')
    return {'scenes':scenes,'mode':'stream_digest_v1','order':'chronological','warnings':warnings,
      'metrics':{'duration_seconds':round(duration,3),'target_seconds':round(target,3),'source_seconds':round(end-start,3),'candidate_count':len(candidates),
        'selected_count':len(scenes),'coverage_windows':count,'eligible_windows':len(active),'represented_windows':len(covered),
        'speech_selected_seconds':round(max(0.,duration-action_used),2),'action_selected_seconds':round(action_used,2),
        'music_marker_count':len(music),'visual_samples':len(visual or []),'reviewed_chapters':sum(c.get('mode')=='ollama_reviewed' for c in units),
        'asr':vad_stats or {}}}
