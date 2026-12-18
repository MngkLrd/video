"""Event-anchored editorial selection for production jobs.

All intervals are derived from observable audio/motion/transcript evidence.
Scores are relative signals, not a claim that a clutch or joke was understood.
"""
from __future__ import annotations

import math
import re
from bisect import bisect_left
from collections import defaultdict
from .analysis import _audio_events, _visual_events, _interesting_text, seconds_label

from .story_quality import story_profile, same_story, meaningful_tokens, model_topic, approved_story

from .editorial_signals import attach, ranked, score_for, related_speech, evidence as editorial_evidence
from .conversation_semantics import classify_heuristic, LABELS as CONVERSATION_LABELS

REVISION = 5
MAX_SHORTS = 200


def _bounds(row, duration):
    try:
        a, b = float(row["start"]), float(row["end"])
        if not math.isfinite(a+b) or a < 0 or b <= a or a >= duration:
            return None
        return a, min(duration,b)
    except (TypeError, ValueError, KeyError):
        return None


def _words(rows, duration):
    result=[]
    for r in rows:
        bounds=_bounds(r,duration)
        text=str(r.get("text") or "").strip()
        if bounds and text:
            result.append({"start":bounds[0],"end":bounds[1],"text":text})
    return sorted(result,key=lambda r:(r["start"],r["end"]))


def _overlap(a,b):
    return max(0.,min(a["end"],b["end"])-max(a["start"],b["start"]))


def _duplicates(a,b):
    return _overlap(a,b)/max(.01,min(a["end"]-a["start"],b["end"]-b["start"])) >= .60


def episode_candidates(duration, levels, words, genre="mixed", minimum=3, maximum=120,
                       limit=200, visual_samples=None):
    """Find variable-length episodes rather than center-fixed clips.

    A burst of activity can contain multiple peaks. Preserve lead-in and
    reaction around the entire burst. For speech, respect utterance edges and
    merge short pauses, without calling every monologue interesting.
    """
    duration=float(duration)
    if duration<3 or limit<=0:return []
    maximum=min(120.,max(3.,float(maximum)));minimum=max(3.,min(maximum,float(minimum)))
    speech=_words(words,duration);starts=[r["start"] for r in speech]
    max_utterance=max((r["end"]-r["start"] for r in speech),default=0.)
    visual=sorted(visual_samples or [],key=lambda r:r["time"])
    event_bins=defaultdict(lambda:[0.,0.])
    for t,v in _audio_events(levels):
        if 0<=t<duration:event_bins[int(t)][0]=max(event_bins[int(t)][0],v)
    for t,v in _visual_events(visual):
        if 0<=t<duration:event_bins[int(t)][1]=max(event_bins[int(t)][1],v)
    events=sorted((i+.5,a,v) for i,(a,v) in event_bins.items() if max(a,v)>=.14)
    times=[e[0] for e in events]
    # Corroborate audio/visual evidence within a few seconds, not only exact frame.
    def signal_at(t, radius=4):
        rows=events[bisect_left(times,t-radius):bisect_left(times,t+radius)]
        return max((r[1] for r in rows),default=0.),max((r[2] for r in rows),default=0.)
    def nearby_speech(a,b):
        return [r for r in speech[bisect_left(starts,a-max_utterance):bisect_left(starts,b)] if r["end"]>a]
    proposed=[]
    def add(a,b,anchor,event_a,event_b,kind):
        a=max(0.,a);b=min(duration,b)
        if b-a<minimum:
            extra=minimum-(b-a)
            a=max(0.,a-extra/2);b=min(duration,a+minimum);a=max(0.,b-minimum)
        if b-a>maximum:
            # Center around evidence, with more lead-in for action than reaction.
            a=max(a,min(b-maximum,anchor-maximum*.58));b=a+maximum
        if b-a<3 or not a<=anchor<=b:return
        included=nearby_speech(a,b)
        # Extend through a partially intersected utterance only within sensible bounds.
        if included:
            start=min(a,included[0]["start"]) if a-included[0]["start"]<=5 else a
            end=max(b,included[-1]["end"]) if included[-1]["end"]-b<=5 else b
            if end-start<=maximum:a,b=max(0,start),min(duration,end)
        included=nearby_speech(a,b)
        text=" ".join(r["text"] for r in included)[:3600]
        # Transcript-only classification is cheap and never claims speaker identity.
        conversation=classify_heuristic(included) if included else None
        lexical,hits=_interesting_text(text)
        tokens=re.findall(r"\w+",text.casefold())
        diversity=len(set(tokens))/max(1,len(tokens))
        speech_seconds=sum(max(0,min(b,r["end"])-max(a,r["start"])) for r in included)
        density=min(1,speech_seconds/max(1,b-a))
        audio,vis=signal_at(anchor,5)
        around=events[bisect_left(times,event_a-1):bisect_left(times,event_b+2)]
        audio=max(audio,max((e[1] for e in around),default=0))
        vis=max(vis,max((e[2] for e in around),default=0))
        joint=min(audio,vis)
        persistence=min(1.,len(around)/max(3.,event_b-event_a+2))
        action=.59*max(audio,vis)+.25*joint+.12*persistence
        # A complete utterance can be more valuable than an isolated loud peak.
        if text:
            complete=1. if text.rstrip().endswith((".", "!", "?", "…")) else .6
            story=.50*lexical+.19*density+.15*min(1.,len(tokens)/38)+.1*diversity+.06*complete
            if len(tokens)>=14 and diversity<.22:story*=.55
            if conversation:
                conv_kind=conversation.get("kind")
                conv_score=max(0.,min(1.,float(conversation.get("score",0))/100.))
                if conv_kind in {"dialogue","monologue","mixed"}:
                    # Preserve quiet, coherent speech even when no loud/visual peak exists.
                    story=min(1.,.88*story+.12*conv_score)
                elif conv_kind=="game_call" and genre=="gaming" and max(audio,vis)>=.18:
                    story=min(1.,.94*story+.06*conv_score)
                elif conv_kind=="reaction" and max(audio,vis)>=.18:
                    story=min(1.,story+.025)
            if genre=="talk":score=.76*story+.24*action
            elif genre=="gaming":score=.32*story+.68*action
            else:score=.59*story+.41*action
        else:
            score=action
        # Give quiet stories with setup/payoff a chance, and discount clear
        # technical breaks or sponsored messages even if they are loud.
        profile=story_profile(text)
        if profile['ad_hint'] or profile['technical_hint']:score*=.18
        elif profile['repetitive_hint'] or (conversation and conversation.get("kind")=="filler" and action<.40):score*=.50
        else:
            if profile['hook_hint'] and profile['payoff_hint']:score=min(1.,score+.13)
            elif profile['payoff_hint'] and profile['complete_hint']:score=min(1.,score+.06)
        # Pure repeated/continuous loud music or motion is not an event:
        # baseline filtering creates no proposals for a uniform signal.
        evidence=[]
        if audio>=.18:evidence.append("реакция по звуку")
        if vis>=.12:evidence.append("изменение кадра")
        if text:evidence.append("речевой контекст")
        if joint>=.17:evidence.append("совпадение сигналов")
        if profile["hook_hint"] and profile["payoff_hint"]:evidence.append("признаки завязки и результата")
        if profile["ad_hint"] or profile["technical_hint"]:evidence.append("признаки рекламы или паузы")
        if conversation and conversation.get("kind") in {"dialogue","monologue","mixed","game_call"} and conversation.get("score",0)>=55:
            evidence.append(str(conversation.get("reason") or "")[:120])
        title=(CONVERSATION_LABELS.get(conversation.get("kind")) if conversation and
               conversation.get("kind") in {"dialogue","monologue","game_call","reaction","mixed"} else
               ("Речевой эпизод" if kind=="speech" else "Активный эпизод"))
        signals={"audio":round(audio,3),"visual":round(vis,3),"speech":round(density,3),
                 "text":round(lexical,3),"event_revision":REVISION,
                 "anchor_offset":round(anchor-a,3),"event_in":round(max(a,min(anchor,event_a))-a,3),
                 "event_out":round(min(b,max(anchor,event_b))-a,3),
                 "speech_context":bool(text),"story_profile":profile,
                 "conversation":conversation or {},
                 "visual_available":bool(visual),
                 "activity_persistence":round(persistence,3),
                 "visual_persistence":round(min(1.,sum(e[2]>=.14 for e in around)/3.),3)}
        candidate=attach({"start":round(a,3),"end":round(b,3),"score":round(100*min(1,score),1),
                        "title":title+" · "+seconds_label(anchor),
                        "reason":", ".join(evidence) or "изменение активности",
                        "transcript":text,"mode":"episode_signals","signals":signals})
        if candidate["score"]>=7.5:proposed.append(candidate)
    # Group adjacent active peaks into a single episode, while capping long runs.
    group=[]
    def flush():
        if not group:return
        start=group[0][0];end=group[-1][0]
        anchor=max(group,key=lambda e:max(e[1],e[2])+.35*min(e[1],e[2]))[0]
        lead={"gaming":10.,"talk":6.}.get(genre,9.)
        tail={"gaming":7.,"talk":8.}.get(genre,8.)
        add(start-lead,end+tail,anchor,start,end,"action")
    for t,a,v in events:
        if group and (t-group[-1][0]>5.5 or t-group[0][0]>max(18.,maximum-20.)):
            flush();group=[]
        group.append((t,a,v))
    flush()
    # Natural speech episodes, bounded at pauses or sentence endings.
    group=[]
    def flush_speech():
        if not group:return
        a=group[0]["start"];b=max(x["end"] for x in group)
        txt=" ".join(x["text"] for x in group)
        density=min(1.,sum(x["end"]-x["start"] for x in group)/max(1.,b-a))
        hints=editorial_evidence(txt,b-a,density,0,0)
        emotional=max(hints["rage"],hints["conflict"],hints["expression"])>=.47
        if (b-a<max(6.,minimum*.65) or len(txt.split())<7) and not emotional:return
        def emphasis(r):
            h=editorial_evidence(r["text"],r["end"]-r["start"],1,0,0)
            return max(h["rage"],h["conflict"],h["expression"],_interesting_text(r["text"])[0])
        strongest=max(group,key=emphasis)
        anchor=(strongest["start"]+strongest["end"])/2
        add(a-(2. if emotional else .35),b+(3. if emotional else .6),anchor,a,b,"speech")
    desired={"gaming":27.,"talk":52.}.get(genre,37.)
    for r in speech:
        if group:
            previous=group[-1]
            length=r["end"]-group[0]["start"]
            gap=r["start"]-previous["end"]
            terminal=previous["text"].endswith((".","!","?","…"))
            continuation=related_speech({"text":" ".join(x["text"] for x in group[-3:])},r)
            if gap>(5. if continuation else 2.8) or length>maximum-2 or (length>=desired and (terminal or gap>.5) and not continuation):
                flush_speech();group=[]
        group.append(r)
    flush_speech()
    # Give all time regions a fair chance before global ranking; still require evidence.
    proposed.sort(key=lambda c:(-c["score"],c["start"]))
    if not proposed:return []
    picked=[];seen_buckets=set()
    span=max(60.,duration/max(1,min(limit//3,48)))
    def accept(c):
        # Preserve a short peak nested in a substantially longer useful speech block.
        for p in picked:
            if not _duplicates(c,p):continue
            ratio=min(c["end"]-c["start"],p["end"]-p["start"])/max(.01,max(c["end"]-c["start"],p["end"]-p["start"]))
            if ratio>=.65 or (score_for(c,"short")<=score_for(p,"short") and score_for(c,"long")<=score_for(p,"long")):return False
        picked.append(c);return True
    for c in proposed:
        bucket=int((c["start"]+c["end"])/2/span)
        if bucket not in seen_buckets and c["score"]>=12:
            if accept(c):seen_buckets.add(bucket)
        if len(picked)>=limit:break
    for c in proposed:
        if len(picked)>=limit:break
        accept(c)
    return sorted(picked,key=lambda c:(-c["score"],c["start"]))


def _anchor(c):
    a,b=float(c["start"]),float(c["end"])
    signals=c.get("signals") or {}
    try:return min(b,max(a,a+float(signals.get("anchor_offset",(b-a)/2))))
    except (TypeError,ValueError):return (a+b)/2


def fit_episode(c, duration, minimum, maximum, transcripts=(), *, allow_expand=True):
    """Fit a real episode, retaining its anchor; avoid cutting spoken words.

    A 60-second setting is not a reason to add minutes of unrelated footage.
    """
    bounds=_bounds(c,duration)
    if not bounds or minimum>maximum:return None
    a,b=bounds;anchor=_anchor(c);length=b-a
    if length<minimum:
        if not allow_expand or minimum-length>min(35.,length):return None
        need=minimum-length;a=max(0.,a-need*.6);b=min(duration,a+minimum);a=max(0.,b-minimum)
        if b-a<minimum-.001:return None
    if b-a>maximum:
        if maximum<3:return None
        # Keep climax in the latter half; the old code retained just the first N seconds.
        a=max(a,min(b-maximum,anchor-maximum*.62));b=a+maximum
        signal=c.get("signals") or {}
        # For a long utterance, search nearby legal cuts rather than chop speech.
        spoken=[r for r in transcripts if float(r["end"])>a-7 and float(r["start"])<b+7]
        if spoken:
            lefts=[a]+[float(r["start"]) for r in spoken if abs(float(r["start"])-a)<=6]
            rights=[b]+[float(r["end"]) for r in spoken if abs(float(r["end"])-b)<=6]
            def clean(t):return not any(float(r["start"])+.06<t<float(r["end"])-.06 for r in spoken)
            choices=[(x,y) for x in lefts for y in rights if x<=anchor<=y and minimum<=y-x<=maximum+.001 and clean(x) and clean(y)]
            if not choices:return None
            a,b=min(choices,key=lambda ab:abs(ab[0]-a)+abs(ab[1]-b))
    # Expansion can land outside existing speech; keep legal cuts if possible.
    if not (0<=a<b<=duration+.001 and minimum-.001<=b-a<=maximum+.001 and a<=anchor<=b):return None
    result={**c,"start":round(a,3),"end":round(b,3),"seconds":round(b-a,3)}
    result["signals"]={**(c.get("signals") or {}),"anchor_offset":round(anchor-a,3)}
    if transcripts:
        result["transcript"]=" ".join(str(r.get("text") or "") for r in transcripts if float(r["end"])>a and float(r["start"])<b)[:3600]
    return result


def select_shorts(candidates,count,min_s,max_s,min_score,duration,transcripts=()):
    if not 0<=count<=MAX_SHORTS:return []
    if count==0:return []
    result=[]
    for c in sorted((ranked(x,"short") for x in candidates),key=lambda x:(-float(x.get("score",0)),float(x["start"]))):
        if float(c.get("score",0))<min_score or not approved_story(c):continue
        item=fit_episode(c,duration,min_s,max_s,transcripts)
        if not item or any(_overlap(item,r)>.05 or same_story(item,r) for r in result):continue
        result.append(item)
        if len(result)>=count:break
    return result


def build_episode_plan(candidates,transcripts,duration,target_seconds=1200,min_score=15,
                       order="chronological",genre="mixed",max_scenes=200):
    """Duration-aware, globally diverse selection of evidenced episodes.

    Retain full episodes first. Trim a final candidate around its actual anchor
    if needed, but never invent filler just to hit the requested duration.
    """
    target=float(target_seconds)
    valid=[]
    for raw in candidates:
        c=ranked(raw,"long")
        if float(c.get("score",0))>=min_score and approved_story(c):
            row=fit_episode(c,duration,3,min(120.,target),transcripts,allow_expand=False)
            if row:valid.append(row)
    selected=[];used=0.;regions=defaultdict(float)
    bins=max(1,min(24,math.ceil(duration/600)))
    def bucket(c):return min(bins-1,int((c["start"]+c["end"])/2/max(1,duration)*bins))
    # Long edits should represent the stream instead of clustering around
    # the loudest few minutes. Reserve only complete eligible episodes.
    if target>=1200:
        groups=defaultdict(list)
        for row in valid:groups[bucket(row)].append(row)
        reserve=target*.55
        keys=sorted(groups)
        for n,k in enumerate(keys):
            cap=min(target-used,max(18.,(reserve-used)/max(1,len(keys)-n)*1.6))
            for c in sorted(groups[k],key=lambda r:(-r["score"],r["start"])):
                if len(selected)>=max_scenes:break
                if c["seconds"]<=cap and not any(_overlap(c,x)>.05 or same_story(c,x) for x in selected):
                    selected.append(c);used+=c["seconds"];regions[k]+=c["seconds"];break
        selected_ids={id(x) for x in selected}
        valid=[c for c in valid if id(c) not in selected_ids]
    while valid and len(selected)<max_scenes and target-used>=3:
        # Penalize overrepresentation, not an absolute quota.
        idx=max(range(len(valid)),key=lambda i:float(valid[i]["score"])-min(13,regions[bucket(valid[i])]/max(1,target/bins)*5))
        c=valid.pop(idx)
        if any(_overlap(c,s)>.05 or same_story(c,s) for s in selected):continue
        remaining=target-used
        if c["seconds"]>remaining:
            if remaining<min(12.,c["seconds"]*.58):continue
            c=fit_episode(c,duration,max(3.,remaining*.8),remaining,transcripts,allow_expand=False)
            if not c or any(_overlap(c,s)>.05 for s in selected):continue
        selected.append(c);used+=c["seconds"];regions[bucket(c)]+=c["seconds"]
    if order=="chronological":selected.sort(key=lambda c:c["start"])
    warnings=[]
    if used<target*.9:warnings.append("Из пригодных эпизодов не набрался запрошенный хронометраж. Фоновый материал не добавлялся.")
    warnings.append("Рейтинг основан на доступных сигналах; интересность и смысл не гарантируются.")
    return {"scenes":selected,"metrics":{"candidate_count":len(candidates),"selected_count":len(selected),
            "duration_seconds":round(used,3),"target_seconds":target,"covered_regions":len(regions),
            "reviewed_before_plan":sum(c.get("mode")=="ollama_reviewed" for c in selected),
            "speech_scenes":sum(bool(c.get("transcript")) for c in selected)},
            "warnings":warnings,"mode":"episode_plan","order":order}


def group_story_shorts(candidates, count, min_s, max_s, min_score, duration, transcripts=(), *, combine=True):
    """Offer self-contained single episodes and coherent short highlight reels.

    Multiple parts are noncontiguous source intervals. Time proximity and
    transcript vocabulary support grouping; audio-only grouping requires a
    close same-signal event sequence. No fabricated semantic certainty.
    """
    if count<=0 or count>MAX_SHORTS:return []
    if not combine:return select_shorts(candidates,count,min_s,max_s,min_score,duration,transcripts)
    pool=[ranked(c,"short") for c in candidates if score_for(c,"short")>=min_score and approved_story(c)]
    singles=select_shorts(pool,min(MAX_SHORTS,max(count*2,count)),min_s,max_s,min_score,duration,transcripts)
    micros=[]
    part_limit=min(max_s,max(16.,min_s))
    for c in pool:
        a,b=float(c['start']),float(c['end']);signals=c.get('signals') or {}
        # Evidence span plus a short reaction/lead-in; never blindly chop all scenes.
        if (signals.get('selection') or {}).get('flags',{}).get('monologue',0)>=.55:
            continue
        if 'event_in' in signals and 'event_out' in signals:
            left=max(a,a+float(signals['event_in'])-2)
            right=min(b,a+float(signals['event_out'])+3)
        else:left,right=a,b
        if 3<=right-left<=part_limit:
            if c.get('transcript'):
                spoken=[r for r in transcripts if float(r['end'])>left and float(r['start'])<right]
                if spoken:
                    left=max(a,min(left,float(spoken[0]['start'])))
                    right=min(b,max(right,float(spoken[-1]['end'])))
            if right-left>part_limit:continue
            part_text=' '.join(str(r.get('text') or '') for r in transcripts if float(r['end'])>left and float(r['start'])<right) if transcripts else c.get('transcript','')
            micros.append({**c,'start':round(left,3),'end':round(right,3),'seconds':round(right-left,3),'transcript':part_text})
    micros.sort(key=lambda r:r['start'])
    def tokens(c):return meaningful_tokens(str(c.get('transcript') or ''))
    def related(a,b):
        gap=b['start']-a['end']
        if gap<0 or gap>900:return False
        if gap<=8 and a['seconds']<min_s and b['seconds']<min_s:return True
        if same_story(a,b):return gap<=180
        x,y=tokens(a),tokens(b)
        if x and y:
            topic_a,topic_b=model_topic(a),model_topic(b)
            if topic_a and topic_a==topic_b and len(x&y)>=1:return True
            return gap<=180 and len(x&y)>=2 and len(x&y)/max(1,min(len(x),len(y)))>=.26
        if x or y:return False
        sig_a=a.get('signals') or {};sig_b=b.get('signals') or {}
        return gap<=8 and all(float(sig_a.get(k,0))>=.22 and float(sig_b.get(k,0))>=.22 for k in ('audio','visual'))
    groups=[]
    for i,a in enumerate(micros):
        parts=[a];total=a['seconds']
        for b in micros[i+1:i+18]:
            if b['start']-parts[-1]['end']>900:break
            if not related(parts[-1],b) or total+b['seconds']>max_s:continue
            parts.append(b);total+=b['seconds']
            if len(parts)>=5:break
        if len(parts)>=2 and min_s<=total<=max_s:
            score=sum(float(r['score'])*r['seconds'] for r in parts)/total
            groups.append({'start':parts[0]['start'],'end':parts[-1]['end'],'seconds':round(total,3),
                'score':round(min(100,score+4),1),'title':f'Связанные моменты · {len(parts)} фрагментов',
                'reason':'Связанные части с общим текстовым контекстом или близкими сигналами', 'mode':'grouped_episodes',
                'transcript':' '.join(str(r.get('transcript') or '') for r in parts),
                'signals':parts[0].get('signals') or {},'parts':parts})
    ranked_results=sorted([*singles,*groups],key=lambda r:(
        -int(bool(r.get('parts')) and all(float(p['seconds'])<min_s for p in r['parts'])),
        -float(r['score']),-len(r.get('parts',[])),r['start']))
    chosen=[];used=[]
    for r in ranked_results:
        parts=r.get('parts') or [r]
        if any(_overlap(p,q)>.05 or same_story(p,q) for p in parts for q in used):continue
        chosen.append(r);used.extend(parts)
        if len(chosen)>=count:break
    # Prefer the ranked reels when they meet the request. A reel must not
    # consume several independent, approved Shorts and leave the batch short.
    if len(chosen) < min(count, len(singles)):
        return singles[:count]
    return chosen
