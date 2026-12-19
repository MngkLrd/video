"""Event-anchored editorial selection for production jobs.

All intervals are derived from observable audio/motion/transcript evidence.
Scores are relative signals, not a claim that a clutch or joke was understood.
"""
from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from functools import lru_cache
from .analysis import _audio_events, _visual_events, _interesting_text, seconds_label

from .story_quality import story_profile, same_story, meaningful_tokens, model_topic, approved_story

from .editorial_signals import _LINK, attach, ranked, score_for, related_speech, evidence as editorial_evidence
from .conversation_semantics import classify_heuristic, LABELS as CONVERSATION_LABELS
from .voice_activity import reaction_points
from .short_review import (Neighbourhood,action_answer,closed_line,cues,different_subjects,
                           diverse,has_content,micro_moments,move_points,subject_change)

REVISION = 11
MAX_SHORTS = 200


def _bounds(row, duration):
    try:
        a, b = float(row["start"]), float(row["end"])
        if not math.isfinite(a+b) or a < 0 or b <= a or a >= duration:
            return None
        return a, min(duration,b)
    except (TypeError, ValueError, KeyError):
        return None


_NEW_OPENING=re.compile(r'^(?:представляете|прикиньте|вдруг|кстати|смотрите|сейчас|imagine|anyway)\b',re.I)
_GREETING=re.compile(r'^(?:всем привет|привет всем|добрый (?:день|вечер)|здравствуйте|hey everyone)\b',re.I)
_OFFER_LINK=re.compile(r'\b(?:ссылк\w*|реферал\w*|промо[\s-]*ко[дт]\w*|referral|link)\b',re.I)
_OFFER_REWARD=re.compile(r'\b(?:получ(?:ите|ишь|ат)|забер(?:ите|и)|активируйте|сэконом\w*|'
                         r'бесплатн\w*|подар[ок]\w*|бонус\w*|redeem|claim|discount|bonus)\b',re.I)


def _offer_tail(text):
    # Whisper can mangle the reward itself. A link plus a promised reward
    # within the same short clause is stronger evidence than a link alone.
    if not _OFFER_LINK.search(text):return False
    return any(_OFFER_REWARD.search(part,max(0,link.start()-64),link.end()+64)
               for part in re.split(r'[.!?…]',text) for link in _OFFER_LINK.finditer(part))


def _promotion(text):
    return story_profile(text)['ad_hint'] or _offer_tail(text)


_CHAT_RESET=r'(?:(?:ещ[её]|новый|другой) вопрос из чата|(?:а )?теперь вопрос (?:из чата|от зрител(?:я|ей))|next up in chat)'
_SWITCH=re.compile(
    r'\b(?:'+_CHAT_RESET+r'|сменим тему|другая тема|новая тема|следующий вопрос|(?:а )?теперь (?:про|о)|'
    r'кстати[, ]+(?:про|насч[её]т|о)|переходим к|верн[её]мся к|moving on(?: to)?|next question)\b',re.I)


def _switches(text):
    """Return explicit handovers within a turn, excluding common continuations."""
    for match in _SWITCH.finditer(text):
        left=text[:match.start()].rstrip()
        if not left:continue
        right=text[match.end():].lstrip(' ,:—-')
        if not right:continue
        # A step in a recipe or a walkthrough can start with "переходим к".
        explicit=(match[0].casefold() in ('сменим тему','следующий вопрос','next question')
                  or re.fullmatch(_CHAT_RESET,match[0],re.I))
        if explicit or different_subjects(left,right) or (
                left.endswith((',',':',';','—','.','!','?','…')) and
                not match[0].casefold().startswith(('переходим','верн','moving')) and
                len(meaningful_tokens(left))>=2 and len(meaningful_tokens(right))>=2 and
                _topic_terms(left).isdisjoint(_topic_terms(right))):
            yield match.start()


def _words(rows, duration):
    result=[]
    for r in rows:
        bounds=_bounds(r,duration)
        text=str(r.get("text") or "").strip()
        if not bounds or not text:continue
        # A Whisper segment can contain the sponsor read and the first line
        # of the story. Only split it if the alignment accounts for all words.
        timed=r.get('words') or ()
        tokens=[str(w.get('word') or w.get('text') or '').strip() for w in timed]
        if (timed and all(_bounds(w,duration) for w in timed) and
            re.sub(r'\W','',text.casefold())==re.sub(r'\W','',''.join(tokens).casefold())):
            # Use word boundaries only. In particular do not timestamp a topic
            # switch by dividing a coarse subtitle proportionally by word count.
            changes=set(_switches(' '.join(tokens)))
            first=0;offset=0
            for i,token in enumerate(tokens):
                offset+=len(token)+1
                if (i==len(tokens)-1 or token.endswith(('.','!','?','…')) or
                    offset in changes or
                    timed[i+1]['start']-timed[i]['end']>=1.2 or
                    ((token.endswith((',',':',';','—')) or timed[i+1]['start']-timed[i]['end']>=.18)
                     and _NEW_OPENING.match(tokens[i+1]) and _promotion(' '.join(tokens[first:i+1])))):
                    result.append({'start':timed[first]['start'],'end':timed[i]['end'],
                                   'text':' '.join(tokens[first:i+1])})
                    first=i+1
        else:
            row={"start":bounds[0],"end":bounds[1],"text":text}
            if any(_switches(text)):row['mixed_turn']=True
            result.append(row)
    return sorted(result,key=lambda r:(r["start"],r["end"]))


def _overlap(a,b):
    return max(0.,min(a["end"],b["end"])-max(a["start"],b["start"]))


def _duplicates(a,b):
    return _overlap(a,b)/max(.01,min(a["end"]-a["start"],b["end"]-b["start"])) >= .60


_TOPIC_CHANGE=re.compile(
    r"^(?:так[, ]+|ладно[, ]+|ну[, ]+)?(?:"+_CHAT_RESET+r"\b|другая тема|новая тема|сменим тему|теперь (?:про|о)\b|"
    r"следующий вопрос\b|а теперь (?:про|о)\b|переходим к\b|отдельная история|верн[её]мся к\b|"
    r"кстати[, ]+(?:про|насч[её]т|о)\b|ладно[, ]+забыли|moving on\b|next question\b)",re.I)


@lru_cache(maxsize=2048)
def _topic_terms(text):
    # Filler, reactions and swearing recur across unrelated conversations.
    from .profanity import is_profanity
    return frozenset(t for t in meaningful_tokens(str(text or ''))
            if t not in {'сегодня','вообще','смотрите','говорю','говорит','привет','спасибо',
                         'давайте','давай','конечно','блин','жесть','кстати','прямо',
                         'слушай','серьезно','ничего','вопрос','почему','очень','хорошо',
                         'зачем','сколько','какой','какие','какая','чате','чата','раньше','расскажи'}
            and not is_profanity(t))


def _topic_pivot(rows,terms,i):
    """Look for two independently sustained subjects over continuous background audio."""
    if i<2 or i+1>=len(rows) or not rows[i-1]['text'].endswith(('.','!','…')):return False
    if rows[i-1]['start']-rows[i-2]['end']>3 or rows[i+1]['start']-rows[i]['end']>3:return False
    a,b,c,d=terms[i-2:i+2]
    return bool(a & b and c & d and min(len(a|b),len(c|d))>=5 and (a|b).isdisjoint(c|d)
                and not related_speech(rows[i-1],rows[i]))


def _story_regions(speech,levels,duration):
    """Partition *before* scoring so an advert cannot tank the story after it.

    Time is relative to the scanned range. Keep silent gameplay available to
    motion detection, but do not bridge two conversations through it.
    """
    cuts={0.,duration}
    ads=[]
    quiet=[]
    if speech and any(db>-50 for db in levels):
        begin=None
        for i in range(len(levels)+1):
            if i<len(levels) and levels[i]<=-50:
                if begin is None:begin=i
            elif begin is not None:
                if min(i,duration)-begin>=2:
                    quiet.append((float(begin),min(float(i),duration)))
                begin=None
    previous=None
    terms=[_topic_terms(row['text']) for row in speech]
    for i,row in enumerate(speech):
        profile=story_profile(row['text'])
        if row.get('mixed_turn') or profile['ad_hint'] or profile['technical_hint'] or _offer_tail(row['text']):
            # A decoder timestamp may lag the first consonant. Leave room
            # for it in the gap without trimming the previous speaker.
            lead=max(0.,row['start']-previous['end']) if previous else 0.
            ads.append((row['start']-min(.2,lead*.5),row['end']))
            previous=None
            continue
        if previous:
            gap=max(0.,row['start']-previous['end'])
            last=previous['text']
            new_topic=(_TOPIC_CHANGE.search(row['text']) or
                       (gap>=.5 and _GREETING.match(row['text']) and
                        (story_profile(last)['payoff_hint'] or
                         (i+1<len(speech) and story_profile(speech[i+1]['text'])['technical_hint']))) or
                       subject_change(last,row['text'],gap,terms[i-1].isdisjoint(terms[i])))
            reset=profile['hook_hint'] and story_profile(last)['payoff_hint']
            # A promised move, activity in the intervening gameplay and a
            # matching answer can be one continuous clip. Silence still wins.
            between=levels[math.ceil(previous['end']):int(row['start'])]
            link=(not new_topic and gap<=18 and action_answer(last,row['text']) and
                  (gap<2.8 or (len(between)>1 and max(between)-min(between)>=6)))
            if link:
                row['action_answer']=True
            elif (new_topic or _topic_pivot(speech,terms,i) or gap>=5 or
                (reset and last.endswith(('.','!','…'))) or
                (gap>=2.8 and not related_speech(previous,row)) or
                (gap>=1.2 and last.endswith(('.','!','…')) and
                 min(len(meaningful_tokens(last)),len(meaningful_tokens(row['text'])))>=4
                 and not related_speech(previous,row))):
                cuts.add((min(previous['end'],row['start'])+row['start'])/2)
        previous=row
    for pair in ads+quiet:cuts.update(pair)
    edges=sorted(cuts)
    def region(t):
        idx=max(0,min(len(edges)-2,bisect_right(edges,t)-1))
        return edges[idx],edges[idx+1]
    def covered(intervals):
        return {edges[k] for a,b in intervals for k in range(bisect_left(edges,a),bisect_left(edges,b))}
    blocked=covered(ads)
    silent=covered(quiet)
    kept=[]
    for r in speech:
        lo,hi=region((r['start']+r['end'])/2)
        if lo in blocked or lo in silent:continue
        a,b=max(lo,r['start']),min(hi,r['end'])
        if b-a>=(r['end']-r['start'])*.5:
            kept.append({**r,'start':a,'end':b,'region':lo})
    return region,blocked,kept


def episode_candidates(duration, levels, words, genre="mixed", minimum=3, maximum=120,
                       limit=200, visual_samples=None, *, multimodal=None, time_origin=0.):
    """Find variable-length episodes rather than center-fixed clips.

    A burst of activity can contain multiple peaks. Preserve lead-in and
    reaction around the entire burst. For speech, respect utterance edges and
    merge short pauses, without calling every monologue interesting.
    """
    duration=float(duration)
    if duration<3 or limit<=0:return []
    maximum=min(120.,max(3.,float(maximum)));minimum=max(3.,min(maximum,float(minimum)))
    region,blocked,speech=_story_regions(_words(words,duration),levels,duration)
    reactions=reaction_points(words,levels)
    voice_times=[point[0] for point in reactions]
    def voice_between(a,b):
        return reactions[bisect_left(voice_times,a):bisect_left(voice_times,b)]
    for r in speech:
        points=voice_between(r['start'],r['end'])
        r['reaction']=max((p[1] for p in points),default=0.)
        r['voice_burst']=any(s>=.55 and 'pitch' in tags and 'pulses' in tags for _,s,tags in points)
    starts=[r["start"] for r in speech]
    max_utterance=max((r["end"]-r["start"] for r in speech),default=0.)
    visual=sorted(visual_samples or [],key=lambda r:r["time"])
    from .multimodal import ReactionEvidence
    feedback=ReactionEvidence(visual,multimodal,time_origin)
    frame_times=[r['time'] for r in visual]
    event_bins=defaultdict(lambda:[0.,0.])
    for t,v in _audio_events(levels):
        if 0<=t<duration:event_bins[int(t)][0]=max(event_bins[int(t)][0],v)
    for t,v in _visual_events(visual):
        if 0<=t<duration:event_bins[int(t)][1]=max(event_bins[int(t)][1],v)
    events=sorted((i+.5,a,v) for i,(a,v) in event_bins.items()
                  if max(a,v)>=.14 and region(i+.5)[0] not in blocked)
    times=[e[0] for e in events]
    # Corroborate audio/visual evidence within a few seconds, not only exact frame.
    def signal_at(t, radius=4):
        lo,hi=region(t)
        rows=events[bisect_left(times,max(lo,t-radius)):bisect_left(times,min(hi,t+radius))]
        return max((r[1] for r in rows),default=0.),max((r[2] for r in rows),default=0.)
    def nearby_speech(a,b):
        return [r for r in speech[bisect_left(starts,a-max_utterance):bisect_left(starts,b)] if r["end"]>a]
    proposed=[]
    def add(a,b,anchor,event_a,event_b,kind,micro=None):
        lo,hi=region(anchor)
        if lo in blocked:return
        if micro:
            left,right,reason=micro
            lo,hi=max(lo,left),min(hi,right)
            if hi-lo<minimum or event_b-event_a>maximum or lo>event_a or hi<event_b:return
            a=max(lo,event_b-maximum,min(a,hi-minimum))
            b=min(hi,max(b,a+minimum),a+maximum)
        a=max(lo,a);b=min(hi,b)
        if b-a<minimum:
            extra=minimum-(b-a)
            a=max(lo,a-extra/2);b=min(hi,a+minimum);a=max(lo,b-minimum)
        if b-a>maximum:
            # Center around evidence, with more lead-in for action than reaction.
            a=max(a,min(b-maximum,anchor-maximum*.58));b=a+maximum
        if b-a<3 or not a<=anchor<=b:return
        included=nearby_speech(a,b)
        # Extend through a partially intersected utterance only within sensible bounds.
        if included:
            start=min(a,included[0]["start"]) if a-included[0]["start"]<=5 else a
            end=max(b,included[-1]["end"]) if included[-1]["end"]-b<=5 else b
            if end-start<=maximum:a,b=max(lo,start),min(hi,end)
            if not micro and 0<hi-b<=2 and hi-a<=maximum:b=hi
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
        around=events[bisect_left(times,max(lo,event_a-1)):bisect_left(times,min(hi,event_b+2))]
        audio=max(audio,max((e[1] for e in around),default=0))
        vis=max(vis,max((e[2] for e in around),default=0))
        joint=min(audio,vis)
        voice=max((p[1] for p in voice_between(a,b)),default=0.) if included else 0.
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
        if micro:
            if profile['ad_hint'] or profile['technical_hint'] or profile['repetitive_hint']:return
            evidence.append(reason)
            score=min(1.,max(.47,score+.10)+.06*voice)
        if kind=='arc' and not (profile['ad_hint'] or profile['technical_hint'] or profile['repetitive_hint']):
            score=min(1.,score+.055)
            evidence.append('завязка и реакция в одном отрезке')
        if voice>=.45 and not (profile['ad_hint'] or profile['technical_hint'] or profile['repetitive_hint']):
            score=min(1.,score+.085*voice)
            evidence.append('выраженная голосовая реакция')
        support=feedback.near(a,b,anchor)
        if support and not (profile['ad_hint'] or profile['technical_hint'] or profile['repetitive_hint']):
            # Support an existing event, never infer laughter from motion/chat.
            if micro or voice>=.32 or max(audio,vis)>=.25:
                camera=support.get('camera_motion',0.)
                chat=support.get('chat_burst',0.)
                score=min(1.,score+.08*camera+.075*chat)
                if camera:evidence.append('движение в области веб-камеры')
                if chat:evidence.append('всплеск чата Live Scout')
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
               ("Речевой эпизод" if kind in {'speech','arc'} else "Активный эпизод"))
        signals={"audio":round(audio,3),"visual":round(vis,3),"speech":round(density,3),
                 "text":round(lexical,3),"event_revision":REVISION,
                 "voice":voice,
                 "story_in":round(lo-a,3),"story_out":round(hi-a,3),
                 "anchor_offset":round(anchor-a,3),"event_in":round(max(a,min(anchor,event_a))-a,3),
                 "event_out":round(min(b,max(anchor,event_b))-a,3),
                 "speech_context":bool(text),"story_profile":profile,
                 "conversation":conversation or {},
                 "visual_available":bool(visual),
                 "activity_persistence":round(persistence,3),
                 "visual_persistence":round(min(1.,sum(e[2]>=.14 for e in around)/3.),3)}
        # Whisper can omit a short closing remark before a sustained pause.
        # Keep the existing end inside the story, never extend into a new one.
        if included and abs(b-hi)<.001 and .6<=b-included[-1]['end']<=2.8:
            stop=round(b)
            if (abs(stop-b)<.001 and 0<stop<=len(levels)-2 and
                    levels[stop-1]>-45 and max(levels[stop:stop+2])<=-50):
                signals['audio_before_pause']=True
        signals.update(support)
        if micro:
            signals['micro_moment']=reason
            title='Короткое событие' if kind=='nonverbal' else 'Короткая реакция'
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
        if group and (region(t)!=region(group[-1][0]) or t-group[-1][0]>5.5 or t-group[0][0]>max(18.,maximum-20.)):
            flush();group=[]
        group.append((t,a,v))
    flush()
    # A short game event need not contain any words. Only propose the
    # nonverbal variant in a speech-free window, safe from either neighbour.
    for t,reason in feedback.nonverbal(events,region):
        lo,hi=region(t)
        left,right=max(lo,t-3.5),min(hi,t+3.)
        if right-left>=5 and not nearby_speech(left-.25,right+.25):
            add(left,right,t,max(t-1.5,left),min(t+1.5,right),'nonverbal',(left,right,reason))
    # Natural speech episodes, bounded at pauses or sentence endings.
    group=[]
    def flush_speech():
        if not group:return
        a=group[0]["start"];b=max(x["end"] for x in group)
        txt=" ".join(x["text"] for x in group)
        density=min(1.,sum(x["end"]-x["start"] for x in group)/max(1.,b-a))
        hints=editorial_evidence(txt,b-a,density,0,0)
        emotional=max(hints["rage"],hints["conflict"],hints["expression"],max(x['reaction'] for x in group))>=.47
        if emotional and not has_content(txt) and not any(x['voice_burst'] for x in group):return
        if (b-a<max(6.,minimum*.65) or len(txt.split())<7) and not emotional:return
        def emphasis(r):
            h=editorial_evidence(r["text"],r["end"]-r["start"],1,0,0)
            return max(r['reaction'],h["rage"],h["conflict"],h["expression"],_interesting_text(r["text"])[0])
        strongest=max(group,key=emphasis)
        anchor=(strongest["start"]+strongest["end"])/2
        if strongest['reaction']>=.47:
            anchor=max(voice_between(strongest['start'],strongest['end']),key=lambda p:p[1])[0]
        add(a-(2. if emotional else .35),b+(3. if emotional else .6),anchor,a,b,"speech")
    desired={"gaming":27.,"talk":52.}.get(genre,37.)
    for r in speech:
        if group:
            previous=group[-1]
            length=r["end"]-group[0]["start"]
            gap=r["start"]-previous["end"]
            terminal=previous["text"].endswith((".","!","?","…"))
            continuation=related_speech({"text":" ".join(x["text"] for x in group[-3:])},r)
            if (r['region']!=previous['region'] or length>maximum-2 or
                (not r.get('action_answer') and
                 (gap>(5. if continuation else 2.8) or (length>=desired and (terminal or gap>.5) and not continuation)))):
                flush_speech();group=[]
        group.append(r)
    flush_speech()
    # Limit padding to existing room, even if the next speaker starts at once.
    for first,last,reason in micro_moments(speech):
        if _TOPIC_CHANGE.search(speech[first]['text']):continue
        a,b=speech[first]['start'],speech[last]['end']
        left=max(a-1.25,speech[first-1]['end'] if first else 0.)
        right=min(b+1.75,speech[last+1]['start'] if last+1<len(speech) else duration)
        focus=(speech[last]['start']+b)/2
        add(a-.2,b+.45,focus,a,b,'micro',(left,right,reason))
    # A quiet setup can be more than the fixed action lead-in away from
    # the climax. Offer one complete arc before overlapping candidates compete.
    setup=None
    for i,r in enumerate(speech):
        hook,result,reaction=cues(r['text'])
        if setup and (setup['region']!=r['region'] or r['end']-setup['start']>min(55.,maximum)):
            setup=None
        if setup and (result or reaction or r['reaction']>=.55 or
                      (setup['text'].endswith('?') and r['text'].endswith(('.','!')))):
            left,right=setup['start'],r['end']
            if i+1<len(speech):
                tail=speech[i+1]
                if (tail['region']==r['region'] and tail['start']-right<1.6 and
                    (cues(tail['text'])[2] or tail['reaction']>.48) and tail['end']-left<=maximum):
                    right=tail['end']
            peaks=events[bisect_left(times,setup['end']):bisect_left(times,right)]
            peak=max(peaks,key=lambda p:max(p[1:])+.35*min(p[1:]),default=None)
            focus=peak[0] if peak and max(peak[1:])>=.4 else (r['start']+r['end'])/2
            if right-left>=3:add(left-.2,right+.35,focus,left,right,'arc')
            setup=None
        if hook and (setup is None or r['start']-setup['start']>12):setup=r
    # Give all time regions a fair chance before global ranking; still require evidence.
    proposed.sort(key=lambda c:(-c["score"],c["start"]))
    if not proposed:return []
    picked=[];seen_buckets=set()
    span=max(60.,duration/max(1,min(limit//3,48)))
    def accept(c):
        # Preserve a short peak nested in a substantially longer useful speech block.
        for p in picked:
            if not _duplicates(c,p):continue
            # Keep the full-length story available for long exports and for
            # users whose minimum exceeds the duration of the micro moment.
            if bool(c['signals'].get('micro_moment'))!=bool(p['signals'].get('micro_moment')):continue
            ratio=min(c["end"]-c["start"],p["end"]-p["start"])/max(.01,max(c["end"]-c["start"],p["end"]-p["start"]))
            if ratio>=.65 or (score_for(c,"short")<=score_for(p,"short") and score_for(c,"long")<=score_for(p,"long")):return False
        picked.append(c);return True
    # A long VOD can saturate the shared cache with just one length class.
    # Reserve the best examples of both before temporal and global ranking.
    if limit>=2 and len(proposed)>limit:
        reserve=max(1,limit//5)
        for reaction in (False,True):
            accepted=0
            for c in proposed:
                if bool(c['signals'].get('micro_moment'))!=reaction:continue
                # Speech-only copies of jokes also lack the micro marker.
                # Reserve story slots for actual longer takes first.
                if not reaction and c['end']-c['start']<15:continue
                if accept(c):
                    seen_buckets.add(int((c["start"]+c["end"])/2/span))
                    accepted+=1
                    if accepted>=reserve:break
    for c in proposed:
        if len(picked)>=limit:break
        bucket=int((c["start"]+c["end"])/2/span)
        if bucket not in seen_buckets and c["score"]>=12:
            if accept(c):seen_buckets.add(bucket)
    for c in proposed:
        if len(picked)>=limit:break
        accept(c)
    # Keep a compact neighbourhood for the second pass. Offsets survive
    # range changes and moving a downloaded VOD section onto its local clock.
    for c in picked:
        sig=c['signals']
        origin=c['start']
        left=origin+max(-18.,sig['story_in'])
        right=min(c['end']+12.,origin+sig['story_out'])
        sig['beats']=[[round(t-origin,3),round(a,2),round(v,2)]
                      for t,a,v in events[bisect_left(times,left):bisect_left(times,right)]]
        sig['reactions']=[[round(t-origin,3),s,tags] for t,s,tags in voice_between(left,right)]
        first,last=bisect_left(frame_times,left),bisect_left(frame_times,right)
        stride=max(1,math.ceil((last-first)/16))
        sig['layouts']=[[round(f['time']-origin,3),f['layout']]
                        for f in visual[first:last:stride] if f.get('layout')]
    return sorted(picked,key=lambda c:(-c["score"],c["start"]))


def _anchor(c):
    a,b=float(c["start"]),float(c["end"])
    signals=c.get("signals") or {}
    try:return min(b,max(a,a+float(signals.get("anchor_offset",(b-a)/2))))
    except (TypeError,ValueError):return (a+b)/2


class _Transcript:
    """Index the VOD once, then inspect only the actual neighbourhood of a cut."""
    def __init__(self,rows):
        self.rows=sorted(rows,key=lambda r:r['start'])
        self.starts=[r['start'] for r in self.rows]
        self.longest=max((r['end']-r['start'] for r in self.rows),default=0.)

    def within(self,a,b):
        left=bisect_left(self.starts,a-self.longest)
        return [r for r in self.rows[left:bisect_left(self.starts,b)] if r['end']>a]

    def __bool__(self):
        return bool(self.rows)


def _index(rows):
    return rows if isinstance(rows,_Transcript) else _Transcript(rows)


def _story_bounds(c,duration):
    sig=c.get('signals') or {}
    start=float(c['start'])
    return (max(0.,start+float(sig.get('story_in',-start))),
            min(duration,start+float(sig.get('story_out',duration-start))))


def _clip_speech(rows,lo,hi):
    for row in rows:
        a,b=max(lo,row['start']),min(hi,row['end'])
        aligned=row.get('words') or ()
        if not aligned and b-a<(row['end']-row['start'])*.5:continue
        for unit in aligned or (row,):
            x,y=max(a,unit['start']),min(b,unit['end'])
            if y>x:yield x,y,str(unit.get('word') or unit.get('text') or '').strip()


def _clean_fit(a,b,lo,hi,anchor,minimum,maximum,spoken):
    """Project both edges onto speech gaps, including the fixed-length case."""
    spans=[]
    for x,y,_ in sorted(spoken):
        if y-x<=.05:continue
        if spans and x<spans[-1][1]-.001:
            spans[-1]=(spans[-1][0],max(spans[-1][1],y))
        else:spans.append((x,y))
    starts=[x for x,_ in spans]
    def clean(t):
        k=bisect_right(starts,t-.025)-1
        return k<0 or t>=spans[k][1]-.025
    # When min == max a legal left cut can be implied only by the right
    # edge of a word minus the requested length (and conversely).
    edges={lo,hi,anchor,a,b}
    for x,y in spans:edges.update((x,y))
    lefts={x-d for x in edges for d in (0.,minimum,maximum)}
    rights=sorted({x+d for x in edges for d in (0.,minimum,maximum)
                   if anchor<=x+d<=hi and clean(x+d)})
    choices=[]
    for x in sorted(lefts):
        if not lo<=x<=anchor or not clean(x):continue
        lower=bisect_left(rights,x+minimum-.0001)
        upper=bisect_right(rights,x+maximum+.0001)
        if lower>=upper:continue
        near=bisect_left(rights,b,lower,upper)
        for k in (max(lower,near-1),min(near,upper-1)):
            y=rights[k]
            cost=abs(x-a)+abs(y-b)
            if x==anchor or y==anchor:cost+=2.
            choices.append((cost,x,y))
    return min(choices)[1:] if choices else None


def fit_episode(c, duration, minimum, maximum, transcripts=(), *, allow_expand=True, window=None):
    """Fit around real evidence. Never borrow speech from the next story."""
    bounds=_bounds(c,duration)
    if not bounds or minimum>maximum or maximum<3:return None
    a,b=window if window is not None else bounds
    anchor=_anchor(c)
    transcript=_index(transcripts)
    lo,hi=_story_bounds(c,duration)
    source=c.get('signals') or {}
    if source.get('micro_moment'):
        # A re-cut may adjust handles, never delete either side of the exchange.
        micro_start=bounds[0]+source['event_in']
        micro_end=bounds[0]+source['event_out']
        if micro_end-micro_start>maximum+.001:return None
        if b-a>maximum:
            a=max(micro_end-maximum,min(a,micro_start))
            b=a+maximum
    if b-a<minimum and transcript:
        # Saved candidates from older versions have no region metadata.
        # Also protect a short reaction next to unconnected speech in music.
        text=str(c.get('transcript') or '')
        for r in transcript.within(a-minimum,b+minimum):
            before,after=r['end']<=a,r['start']>=b
            if not (before or after):continue
            first,last=(r,{'text':text}) if before else ({'text':text},r)
            profile=story_profile(r.get('text'))
            unrelated=not related_speech(first,last) and _topic_terms(text).isdisjoint(_topic_terms(r.get('text')))
            if profile['ad_hint'] or profile['technical_hint'] or (unrelated and not str(first.get('text','')).endswith('?')):
                if before:lo=max(lo,r['end'])
                if after:hi=min(hi,r['start'])
    if not lo<=anchor<=hi or hi-lo<minimum-.001:return None
    if not allow_expand:lo,hi=max(lo,a),min(hi,b)
    if b-a<minimum:
        need=minimum-(b-a)
        if not allow_expand or need>min(35.,b-a):return None
        a=max(lo,min(hi-minimum,a-need*.6));b=a+minimum
    elif b-a>maximum:
        a=max(a,min(b-maximum,anchor-maximum*.62));b=a+maximum
    # Only the region within one clip length of the anchor is reachable.
    left,right=max(lo,anchor-maximum),min(hi,anchor+maximum)
    nearby=transcript.within(left,right)
    if not allow_expand and c.get('mode')=='episode_signals':
        # Arc candidates have short handles. In continuous speech these can
        # include the final syllable of one turn or the first of the next.
        # Remove handles only. A real cut inside a turn fails the story check.
        edges=(r for r in nearby if r['start']<a<r['end'] or r['start']<b<r['end'])
        for r in _words(edges,duration):
            if r['start']<a-.12 and a<r['end']<=a+.6:a=r['end']
            if r['end']>b+.12 and b-.6<=r['start']<b:b=r['start']
    spoken=list(_clip_speech(nearby,lo,hi))
    if spoken and any(x+.025<t<y-.025 for x,y,_ in spoken for t in (a,b)):
        cuts=_clean_fit(a,b,left,right,anchor,minimum,maximum,spoken)
        if cuts is None:return None
        a,b=cuts
    if not (lo-.001<=a<b<=hi+.001 and minimum-.001<=b-a<=maximum+.001 and a<=anchor<=b):return None
    if source.get('micro_moment') and (a>micro_start+.001 or b<micro_end-.001):return None
    result={**c,"start":round(a,3),"end":round(b,3),"seconds":round(b-a,3)}
    sig=dict(c.get('signals') or {})
    move_points(sig,bounds[0]-a)
    measured='beats' in sig and (abs(a-bounds[0])>.001 or abs(b-bounds[1])>.001)
    if measured:
        beats=[p for p in sig['beats'] if 0<=p[0]<b-a]
        sig.update(audio=max((p[1] for p in beats),default=0.),
                   visual=max((p[2] for p in beats),default=0.),
                   voice=max((s for t,s,_ in sig.get('reactions',()) if 0<=t<b-a),default=0.),
                   activity_persistence=round(min(1.,len(beats)/max(3.,b-a)),3),
                   visual_persistence=round(min(1.,sum(p[2]>=.14 for p in beats)/3.),3))
    for key in ('event_in','event_out','story_in','story_out'):
        if key in sig:
            offset=float(sig[key])+bounds[0]-a
            sig[key]=round(offset if key.startswith('story_') else max(0.,min(b-a,offset)),3)
    sig['anchor_offset']=round(anchor-a,3)
    result['signals']=sig
    if transcript:
        included=[(x,y,s) for x,y,s in spoken if min(y,b)-max(x,a)>(y-x)*.5]
        text=' '.join(s for _,_,s in included)[:3600]
        if text!=c.get('transcript','') or measured:
            result['transcript']=text
            profile=story_profile(text)
            if profile['ad_hint'] or profile['technical_hint']:return None
            density=min(1.,sum(min(b,y)-max(a,x) for x,y,_ in included)/(b-a))
            conversation_rows=[r for r in _words(nearby,duration)
                               if min(b,r['end'])-max(a,r['start'])>(r['end']-r['start'])*.5]
            sig.update(story_profile=profile,speech=round(density,3),speech_context=bool(text),
                       conversation=classify_heuristic(conversation_rows) if conversation_rows else {})
    if measured or result.get('transcript')!=c.get('transcript'):
        previous=sig.pop('selection',{})
        if previous:
            base=previous.get('base_score',c['score'])
            if measured:
                # Do not keep full credit for a peak outside the final video.
                prior=c.get('signals') or {}
                drop=max(float(prior.get(k,0))-sig[k] for k in ('audio','visual','voice'))
                base=max(0.,base-16*max(0.,drop))
            result=attach({**result,'score':base})
            result=ranked(result,'short' if allow_expand else 'long')
    return result


def _finished_story(item,transcripts,duration):
    """Keep whole utterances in a mixed batch. Prefer fewer Shorts to half a reply."""
    a,b=item['start'],item['end']
    if not transcripts:return closed_line(item.get('transcript') or '')
    rows=[r for r in _words(transcripts.within(a,b),duration)
          if min(b,r['end'])-max(a,r['start'])>.05]
    if not rows:return closed_line(item.get('transcript') or '')
    if rows[0]['start']<a-.12 or rows[-1]['end']>b+.12:return False
    pause=b-rows[-1]['end']>=.5 or ((item.get('signals') or {}).get('audio_before_pause') is True)
    if not closed_line(rows[-1]['text'],pause=pause) or any(
            r.get('mixed_turn') or _promotion(r['text']) for r in rows):return False
    # Guard older cached candidates which may not carry all regional cuts.
    for left,right in zip(rows,rows[1:]):
        x,y=left['text'],right['text']
        if _TOPIC_CHANGE.search(y) or subject_change(
                x,y,right['start']-left['end'],_topic_terms(x).isdisjoint(_topic_terms(y))):
            return False
    return True


def _review_cut(c,base,transcripts,duration,min_s,max_s,metrics,*,whole=False):
    """Recheck the strongest ideas against context and rescore actual legal cuts."""
    lo,hi=_story_bounds(c,duration)
    if hi-lo<min_s-.001:return None
    lo=max(lo,c['start']-18.)
    hi=min(hi,c['end']+12.)
    nearby=transcripts.within(lo,hi)
    context=Neighbourhood(c,_anchor(c),lo,hi,_words(nearby,duration),nearby)
    options=[base] if base and context.permits(base['start'],base['end']) else []
    seen={(v['start'],v['end']) for v in options}
    for window in context.alternatives(base,min_s,max_s):
        if window in seen:continue
        variant=fit_episode(c,duration,min_s,max_s,transcripts,window=window)
        if not variant or variant['start']<lo-.001 or variant['end']>hi+.001:continue
        pair=(variant['start'],variant['end'])
        if pair not in seen and context.permits(*pair):
            options.append(variant)
            seen.add(pair)
    metrics['reviewed']+=1
    metrics['cuts_compared']+=len(options)
    best=None
    priority=-float('inf')
    for item in options:
        if whole and not _finished_story(item,transcripts,duration):continue
        detail=context.assess(item['start'],item['end'])
        if base is None and not (detail['setup'] and detail['payoff']):continue
        # A re-cut cannot replace a speech highlight with a wholly different line.
        if (item is not base and c.get('transcript') and
            _overlap(item,c)<min(2.,(c['end']-c['start'])*.45)):continue
        value=item['score']+detail['delta']
        if (base and (c.get('signals') or {}).get('audio_before_pause') and
                abs(base['end']-c['end'])<.001 and base['end']-item['end']>.45):
            # Do not let a small density gain erase audible final syllables.
            value-=2.
        if value<=priority:continue
        priority=value
        detail['alternatives']=len(options)
        detail['adjusted']=item is not base
        best={**item,'score':round(max(0.,min(100.,value)),1),'auto_review':detail}
    if best and best['auto_review']['adjusted']:metrics['adjusted']+=1
    if best:
        detail=best['auto_review']
        reasons=[]
        if detail['setup'] and detail['payoff']:reasons.append('завязка и развязка')
        if detail['answer']:reasons.append('вопрос с ответом')
        if detail['opening']>=.78:reasons.append('быстрое начало')
        if detail['voice']>=.48:reasons.append('голосовая реакция')
        if best.get('reason'):reasons.append(best['reason'])
        best['reason']=', '.join(reasons)[:500]
    return best


def _prefer_complete_reactions(fitted,transcripts):
    """Compare only legal Auto Shorts sharing a reaction, after re-cutting.

    A longer speech block can win on density despite clipping a reply or
    appending a different conversation. Keep extensions with shared context.
    """
    def local(c):
        return c.get('mode')=='episode_signals' and not (c.get('signals') or {}).get('editorial')
    cores=[]
    for c in fitted:
        sig=c.get('signals') or {}
        if local(c) and sig.get('micro_moment'):
            cores.append((c['start']+sig['event_in'],c['start']+sig['event_out'],c['transcript']))
    if not cores or not transcripts:return fitted
    cores.sort()
    starts=[a for a,_,_ in cores]
    span=max(b-a for a,b,_ in cores)
    def mixed(c):
        if not local(c) or (c.get('signals') or {}).get('micro_moment'):return False
        x,y=c['start'],c['end']
        for a,b,text in cores[bisect_left(starts,x-span):bisect_left(starts,y)]:
            if min(y,b)-max(x,a)<min(.65,(b-a)*.35):continue
            if x>a+.15 or y<b-.15:return True
            for left,right,before in ((x,a,True),(b,y,False)):
                if right-left<1.:continue
                rows=[r for r in transcripts.within(left,right)
                      if min(r['end'],right)-max(r['start'],left)>.15]
                if not rows:continue
                extra=' '.join(r['text'] for r in rows)
                l,r=(extra,text) if before else (text,extra)
                if _TOPIC_CHANGE.search(r) or different_subjects(l,r):return True
                gap=right-rows[-1]['end'] if before else rows[0]['start']-left
                # Only a leading connective can link two otherwise unrelated
                # topics. A new question can contain its own "because" clause.
                if (gap>=.45 and len(_topic_terms(extra))>=2 and not l.endswith('?')
                        and _topic_terms(extra).isdisjoint(_topic_terms(text))
                        and not _LINK.match(r.lstrip(' \t–—-«"'))):return True
        return False
    return [c for c in fitted if not mixed(c)]


def select_shorts(candidates,count,min_s,max_s,min_score,duration,transcripts=(),*,
                  review=True,budget=None,metrics=None,cancelled=None,mixed=False):
    if not 0<=count<=MAX_SHORTS:return []
    if count==0:return []
    transcripts=_index(transcripts)
    if metrics is None:metrics={}
    limit=min(120,max(12,count*4)) if budget is None else budget
    metrics.update(reviewed=0,cuts_compared=0,adjusted=0,review_limit=limit if review else 0)
    fitted=[]
    ordered=sorted(candidates,key=lambda r:(-score_for(r,'short'),r['start']))
    for candidate in ordered:
        if cancelled and cancelled():raise InterruptedError('Отбор остановлен.')
        c=ranked(candidate,'short')
        if float(c.get("score",0))<min_score or not approved_story(c):continue
        reaction=mixed and bool((c.get('signals') or {}).get('micro_moment'))
        low,high=(5,15) if reaction else (min_s,max_s)
        if mixed and not reaction:
            # Never turn a second copy of a short utterance into a long story
            # by adding unrelated context solely to reach the lower bound.
            if c['end']-c['start']<low-1.:continue
        item=fit_episode(c,duration,low,high,transcripts)
        if (review and metrics['reviewed']<limit and 'beats' in (c.get('signals') or {})
            and c.get('mode')!='ollama_reviewed'):
            item=_review_cut(c,item,transcripts,duration,low,high,metrics,whole=mixed and not reaction)
        elif mixed and not reaction and item and not _finished_story(item,transcripts,duration):
            continue
        if item and item['score']>=min_score:
            if mixed:
                item['selection_kind']='reaction' if reaction else 'story'
            fitted.append(item)
    fitted.sort(key=lambda x:(-float(x['score']),float(x['start'])))
    if mixed:
        chosen=diverse(_prefer_complete_reactions(fitted,transcripts),count,
                       cancelled=cancelled,mixed=True)
        reactions=sum(c['selection_kind']=='reaction' for c in chosen)
        metrics.update(reactions=reactions,stories=len(chosen)-reactions)
        return chosen
    if review:
        return diverse(_prefer_complete_reactions(fitted,transcripts),count,cancelled=cancelled)
    result=[]
    for item in fitted:
        if any(_overlap(item,r)>.05 or same_story(item,r) for r in result):continue
        result.append(item)
        if len(result)>=count:break
    return result


def build_episode_plan(candidates,transcripts,duration,target_seconds=1200,min_score=15,
                       order="chronological",genre="mixed",max_scenes=200):
    """Duration-aware, globally diverse selection of evidenced episodes.

    Retain full episodes first. Trim a final candidate around its actual anchor
    if needed, but never invent filler just to hit the requested duration.
    """
    transcripts=_index(transcripts)
    target=float(target_seconds)
    valid=[]
    for raw in candidates:
        if (raw.get('signals') or {}).get('micro_moment'):continue
        c=ranked(raw,"long")
        if float(c.get("score",0))>=min_score and approved_story(c):
            row=fit_episode(c,duration,3,min(120.,target),transcripts,allow_expand=False)
            if row and row.get('mode')=='episode_signals' and not _finished_story(row,transcripts,duration):
                continue
            if row and row['score']>=min_score:valid.append(row)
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
            if not c or c['score']<min_score or any(_overlap(c,s)>.05 for s in selected):continue
            # The last few seconds of budget are not worth half a sentence.
            if c.get('mode')=='episode_signals' and not _finished_story(c,transcripts,duration):continue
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


def group_story_shorts(candidates, count, min_s, max_s, min_score, duration, transcripts=(), *,
                       combine=False,review=True,metrics=None,cancelled=None):
    """Offer self-contained single episodes and coherent short highlight reels.

    Multiple parts are noncontiguous source intervals. Time proximity and
    transcript vocabulary support grouping; audio-only grouping requires a
    close same-signal event sequence. No fabricated semantic certainty.
    """
    if count<=0 or count>MAX_SHORTS:return []
    transcripts=_index(transcripts)
    extra=dict(review=review,budget=min(120,max(12,count*4)),metrics=metrics,cancelled=cancelled)
    if not combine:return select_shorts(candidates,count,min_s,max_s,min_score,duration,transcripts,**extra)
    pool=[ranked(c,"short") for c in candidates if score_for(c,"short")>=min_score and approved_story(c)]
    singles=select_shorts(pool,min(MAX_SHORTS,max(count*2,count)),min_s,max_s,min_score,duration,transcripts,**extra)
    micros=[]
    part_limit=min(max_s,max(16.,min_s))
    for c in pool:
        if cancelled and cancelled():raise InterruptedError('Отбор остановлен.')
        a,b=float(c['start']),float(c['end']);signals=c.get('signals') or {}
        if signals.get('micro_moment'):continue
        # Evidence span plus a short reaction/lead-in; never blindly chop all scenes.
        if (signals.get('selection') or {}).get('flags',{}).get('monologue',0)>=.55:
            continue
        if 'event_in' in signals and 'event_out' in signals:
            left=max(a,a+float(signals['event_in'])-2)
            right=min(b,a+float(signals['event_out'])+3)
        else:left,right=a,b
        if 3<=right-left<=part_limit:
            if c.get('transcript'):
                spoken=transcripts.within(left,right)
                if spoken:
                    left=max(a,min(left,float(spoken[0]['start'])))
                    right=min(b,max(right,float(spoken[-1]['end'])))
            if right-left>part_limit:continue
            scope=_story_bounds(c,duration)
            sig={**signals,'story_in':scope[0]-left,'story_out':scope[1]-left,
                 'anchor_offset':_anchor(c)-left}
            move_points(sig,a-left)
            for key in ('event_in','event_out'):
                if key in sig:sig[key]=a+signals[key]-left
            part=fit_episode({**c,'start':left,'end':right,'signals':sig},duration,3,
                             right-left,transcripts)
            if part and part['score']>=min_score:micros.append(part)
    micros.sort(key=lambda r:r['start'])
    def tokens(c):return _topic_terms(str(c.get('transcript') or ''))
    def related(a,b,adjacent):
        gap=b['start']-a['end']
        if gap<0 or (adjacent and gap>3.):return False
        if adjacent and gap>.05 and transcripts.within(a['end']+.025,b['start']-.025):return False
        if (_story_bounds(a,duration)[1]<b['end']-.001 or
            _story_bounds(b,duration)[0]>a['start']+.001):return False
        topic_a,topic_b=model_topic(a),model_topic(b)
        if topic_a and topic_b and topic_a!=topic_b:return False
        x,y=tokens(a),tokens(b)
        if x and y:
            if _TOPIC_CHANGE.search(str(b.get('transcript') or '')):return False
            if different_subjects(a['transcript'],b['transcript']):return False
            shared=len(x&y)
            if topic_a and topic_a==topic_b and shared>=2:return True
            return shared>=3 and shared/min(len(x),len(y))>=.5
        if a.get('transcript') or b.get('transcript'):return False
        sig_a=a.get('signals') or {};sig_b=b.get('signals') or {}
        if any(s.get('speech_context') or s.get('speech',0) for s in (sig_a,sig_b)):return False
        return (not adjacent or gap<=2) and all(float(sig_a.get(k,0))>=.22 and float(sig_b.get(k,0))>=.22 for k in ('audio','visual'))
    groups=[]
    for i,a in enumerate(micros):
        parts=[a];total=a['seconds']
        for b in micros[i+1:i+18]:
            if b['start']-parts[-1]['end']>3.:break
            if total+b['seconds']>max_s or not all(related(p,b,p is parts[-1]) for p in parts):continue
            parts.append(b);total+=b['seconds']
            if len(parts)>=5:break
        if len(parts)>=2 and min_s<=total<=max_s:
            score=sum(float(r['score'])*r['seconds'] for r in parts)/total
            groups.append({'start':parts[0]['start'],'end':parts[-1]['end'],'seconds':round(total,3),
                'score':round(min(100,score),1),'title':f'Связанные моменты · {len(parts)} фрагментов',
                'reason':'Связанные части с общим текстовым контекстом или близкими сигналами', 'mode':'grouped_episodes',
                'transcript':' '.join(str(r.get('transcript') or '') for r in parts),
                'signals':parts[0].get('signals') or {},'parts':parts})
    if not groups:return singles[:count]
    ranked_results=sorted([*singles,*groups],key=lambda r:(
        -float(r['score']),-int(bool(r.get('parts')) and all(p['seconds']<min_s for p in r['parts'])),r['start']))
    chosen=diverse(ranked_results,count,cancelled=cancelled)
    # Prefer the ranked reels when they meet the request. A reel must not
    # consume several independent, approved Shorts and leave the batch short.
    if len(chosen) < min(count, len(singles)):
        return singles[:count]
    return chosen
