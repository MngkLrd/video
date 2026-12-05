"""Long-form editorial digest: full-source coverage before global ranking."""
from __future__ import annotations
import math,re
from bisect import bisect_left
from collections import defaultdict
from .conversation_edit import chapters
from .conversation_semantics import EXCLUDE,SUBSTANTIVE,significant,linked,LABELS
from .analysis import _audio_events,_visual_events

from .editorial_signals import related_speech

REVISION=3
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
    if not units or budget<=0:return []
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
    # Never choose a quota-truncated chapter in the coverage pass. A full,
    # connected thought is worth more than hitting a rigid time quota.
    context_bridges=0
    def flush():
        if not buffer:return
        a=buffer[0]['start'];b=max(x['end'] for x in buffer)
        if b-a<3:return
        scores=[x['score'] for x in buffer if not x.get('digest_bridge')] or [x['score'] for x in buffer]
        text=' '.join(x.get('transcript','') for x in buffer)
        kinds=list(dict.fromkeys(x.get('conversation',{}).get('kind','unknown') for x in buffer))
        score=.65*max(scores)+.35*sum(scores)/len(scores)
        visual_peak=signal(visual_times,vis,a,b)
        audio_peak=signal(audio_times,aud,a,b)
        score=min(100.,score+12*visual_peak+5*min(visual_peak,audio_peak))
        candidates.append({'start':a,'end':b,'seconds':b-a,'score':round(score,1),
            'title':'Речь · '+', '.join(LABELS.get(k,'Обсуждение') for k in kinds[:2]),'reason':'Связный речевой контекст; исходный порядок.',
            'transcript':text[:12000],'mode':'digest_speech','digest_kind':'speech',
            'sections':[{'start':x['start'],'end':x['end'],'kind':x.get('conversation',{}).get('kind','unknown'),'label':x.get('title','Речь'),'score':x['score']} for x in buffer],
            'cut_points':[x['end'] for x in buffer],
            'chapters':list(buffer), 'terms':significant(text)})
    ordered=sorted(units,key=lambda x:x['start'])
    for i,c in enumerate(ordered):
        cls=c.get('conversation',{});kind=cls.get('kind','unknown')
        a,b=c['start'],c['end'];feat=cls.get('features',{})
        meaningful=kind in SUBSTANTIVE or kind=='game_call' and genre!='talk' or kind in {'unknown','reaction'} and feat.get('unique',0)>=3
        # A short answer between two linked substantive chapters can be vital
        # even when the isolated heuristic calls it filler. Never override
        # explicit model exclusions, advertisements, or technical chatter.
        bridge=False
        if not meaningful and kind not in {'advert','technical','game_call'} and buffer and i+1<len(ordered) and b-a<=8:
            prev,nxt=buffer[-1],ordered[i+1]
            bridge=(cls.get('scope')!='ollama_transcript' and
                    nxt.get('conversation',{}).get('kind') in SUBSTANTIVE and
                    a-prev['end']<=3 and nxt['start']-b<=3 and linked(prev,nxt))
            if bridge:meaningful=True;context_bridges+=1
        if (kind in EXCLUDE and not bridge) or not meaningful:
            flush();buffer=[];continue
        continuity=bool(buffer and (linked(buffer[-1],c) or related_speech(buffer[-1],c) or bridge or buffer[-1].get('digest_bridge')))
        new_topic=cls.get('scope')=='ollama_transcript' and cls.get('continues_previous') is False and cls.get('topic') and not continuity
        if buffer and (new_topic or a-buffer[-1]['end']>(6. if continuity else 1.8) or b-buffer[0]['start']>150 or (a-buffer[-1]['end']>1.3 and not continuity)):
            flush();buffer=[]
        buffer.append({**c,'digest_bridge':bridge})
    flush()
    # Corroborate action by audio OR a sequence of strong changes in the frame.
    # No static screen / uniform loudness filler. These are activity cues, not game-event IDs.
    action=[]
    if vis:
        for t,v in vis:
            if v<.40:continue
            anchor=start+t
            a=max(start,anchor-8);b=min(end,anchor+9)
            av=signal(audio_times,aud,anchor-4,anchor+4)
            near_vis=vis[bisect_left(visual_times,t-12):bisect_left(visual_times,t+12.001)]
            persistent=sum(strength>=.40 for _,strength in near_vis)>=2
            if (av<.34 and not persistent) or b-a<3:continue
            if any(m[0]<b and m[1]>a for m in music) and not persistent:continue
            # Do not cut through neighbouring utterances; if substantial speech
            # already covers this event, its joint evidence has been scored above.
            near=near_speech(a,b)
            if near:
                if any(c['start']<=anchor<=c['end'] for c in candidates):continue
                # Expand instead of cutting words; limit extra context to 8s per edge.
                left=min(a,min(x['start'] for x in near));right=max(b,max(x['end'] for x in near))
                if a-left>8 or right-b>8:continue
                a,b=left,right
            if any(c.get('conversation',{}).get('kind') in {'advert','technical'} and _overlap(c,{'start':a,'end':b})>.05 for c in units):continue
            action.append({'start':a,'end':b,'seconds':b-a,'score':round(min(100.,42+18*av+24*v+8*persistent),1),
              'title':'Активность в кадре','reason':'Серия изменений кадра или совпадение изменения кадра со звуковым всплеском; тип события не подтверждён.',
              'transcript':'','mode':'digest_action','digest_kind':'action','terms':set(),'cut_points':[b]})
    for c in action:
        if candidates and candidates[-1].get('digest_kind')=='action':
            prev=candidates[-1]
            if c['start']<=prev['end'] and c['end']-prev['start']<=42:
                prev['end']=max(prev['end'],c['end'])
                prev['seconds']=prev['end']-prev['start']
                prev['score']=max(prev['score'],c['score'])
                continue
        candidates.append(c)
    groups=defaultdict(list)
    for c in candidates:
        c['bucket']=_bucket((c['start']+c['end'])/2,start,span,count)
        groups[c['bucket']].append(c)
    selected=[];used=0.;action_used=0.;seen_terms=[];covered=set()
    by_bucket=defaultdict(float)
    duplicate_count=0
    def duplicate(c):
        terms=c['terms']
        return len(terms)>=8 and any(len(terms&s)/max(1,len(terms|s))>=.88 for s in seen_terms)
    def attempt(c,cap=None,*,prefix=False):
        nonlocal used,action_used,duplicate_count
        if len(selected)>=max(200,min(600,int(target/6))) or any(_overlap(x,c)>.05 for x in selected):return False
        remaining=min(target-used,cap if cap is not None else target)
        if remaining<3:return False
        candidate=dict(c)
        if candidate['seconds']>remaining+.001:
            if not prefix or c['digest_kind']=='action':return False
            # Last-resort fit only at a complete chapter boundary. Keep metadata
            # consistent with the actual timeline; never report omitted words.
            chapters=[x for x in c.get('chapters',[]) if x['end']<=c['start']+remaining+.001]
            while chapters and chapters[-1].get('digest_bridge'):chapters.pop()
            if not chapters or chapters[-1]['end']-c['start']<3:return False
            candidate['end']=chapters[-1]['end'];candidate['seconds']=candidate['end']-candidate['start']
            candidate['sections']=[x for x in c.get('sections',[]) if x['end']<=candidate['end']+.001]
            candidate['transcript']=' '.join(x.get('transcript','') for x in chapters)[:12000]
            candidate['terms']=significant(candidate['transcript'])
            candidate['reason']+=' Окончание на границе целой главы.'
        if duplicate(candidate):duplicate_count+=1;return False
        selected.append(candidate);used+=candidate['seconds'];covered.add(c['bucket'])
        by_bucket[c['bucket']]+=candidate['seconds']
        if candidate['digest_kind']=='action':action_used+=candidate['seconds']
        if candidate['terms']:seen_terms.append(candidate['terms'])
        return True
    # Balanced chronological coverage with adaptive reserves. Never spend
    # this pass trimming a 60s answer down to an isolated 20s introduction.
    active=sorted(groups)
    reserve=target*.70
    for i,k in enumerate(active):
        left=len(active)-i
        share=max(3.,(reserve-used)/max(1,left))
        # Prefer an intact high-scoring chapter fitting an equitable allocation.
        cap=min(target-used,max(share*1.65,18.))
        group=sorted(groups[k],key=lambda c:(-(c['score']+min(5.,c['seconds']/12)) ,c['start']))
        for c in group:
            if attempt(c,cap):break
    # Give an unrepresented window a whole-chapter chance. Time left is
    # reserved across remaining windows, without false guarantees of coverage.
    missing=[k for k in active if k not in covered]
    for i,k in enumerate(missing):
        cap=min(target-used,max(45.,(target-used)/max(1,len(missing)-i)*1.7))
        for c in sorted(groups[k],key=lambda c:(-c['score'],c['seconds'])):
            if attempt(c,cap):break
    # Dynamically balance coverage instead of computing all penalties once.
    # Keep longer coherent blocks as a tie-breaker to reduce abrupt cuts.
    pool=[c for c in candidates if not any(_overlap(c,x)>.05 for x in selected)]
    while pool and target-used>=3:
        idx=max(range(len(pool)),key=lambda i:(pool[i]['score']+
            (8 if pool[i]['bucket'] not in covered else 0)-
            min(14.,by_bucket[pool[i]['bucket']]/max(15.,target/max(1,len(active)))*5)+
            min(5.,pool[i]['seconds']/12),-pool[i]['start']))
        c=pool.pop(idx)
        if attempt(c):
            pool=[x for x in pool if _overlap(x,c)<=.05]
        elif c['seconds']>target-used and c['digest_kind']=='speech':
            # Defer prefix fitting until all complete chapters were considered.
            continue
    if target-used>=3:
        for c in sorted(candidates,key=lambda c:(-c['score'],c['start'])):
            if target-used<3:break
            attempt(c,prefix=True)
    selected.sort(key=lambda c:c['start'])
    scenes=[]
    for c in selected:
        clean={k:v for k,v in c.items() if k not in {'terms','cut_points','bucket','digest_kind','chapters'}}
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
    return {'scenes':scenes,'mode':'stream_digest_v3','order':'chronological','warnings':warnings,
      'metrics':{'duration_seconds':round(duration,3),'target_seconds':round(target,3),'source_seconds':round(end-start,3),'candidate_count':len(candidates),
        'selected_count':len(scenes),'coverage_windows':count,'eligible_windows':len(active),'represented_windows':len(covered),
        'speech_selected_seconds':round(max(0.,duration-action_used),2),'action_selected_seconds':round(action_used,2),
        'music_marker_count':len(music),'visual_samples':len(visual or []),'context_bridges':context_bridges,'duplicate_attempts_skipped':duplicate_count,'selection_revision':REVISION,'reviewed_chapters':sum(c.get('mode')=='ollama_reviewed' for c in units),
        'asr':vad_stats or {}}}
