"""Second-pass editorial scoring on bounded, already decoded neighbourhoods."""
from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from .story_quality import story_profile,meaningful_tokens,same_story
from .voice_activity import _LAUGH
from .profanity import is_profanity

_PROMISE=re.compile(
    r'\b(?:смотри(?:те)?|спорим|держи(?:те)? пари|вот сейчас|проверим|попробую|'
    r'с одной пули|одним выстрелом|если я сейчас|сейчас (?:я|мы)|что будет если|'
    r'watch this|i bet|what happens if|let.s see)\b',re.I)
_RESULT=re.compile(
    r'\b(?:получилось|забрал[аи]?|успел[аи]?|не вышло|попал[аи]?|промазал[аи]?|'
    r'затащил[аи]?|проиграл[аи]?|сработало|сделал это|есть(?=!)|вот так|побед[аы]|'
    r'clutch|did it|we lost|got him)\b',re.I)
_REACTION=re.compile(
    r'(?:ахах|ха[- ]?ха|хахах|смех\]|да ладно|не может быть|обалдеть|не ожидал|'
    r'вот это да|жесть|офигеть|нифига|что за|no way|haha|wow\b|oh my god)',re.I)
_FILLER=re.compile(r'^(?:(?:ну|вот|типа|короче|как бы|это самое|значит|э+|м+|так|um+|uh+|like)\b[\s,.…-]*){2,}',re.I)
_MID=re.compile(r'^(?:потому что|поэтому|и потом|а он|и он|а она|из-за этого|а я ему|'
                r'так что|по этой причине|and then|because|so he)\b',re.I)
_QUESTION=re.compile(r'^(?:как|почему|зачем|кто|что будет|вы знали|а если|когда|сколько|'
                     r'how|who|why|what if|did you)\b',re.I)
_FOLLOWUP=re.compile(r'\b(?:ты|тебе|это|этот|этом|тот же|такой|он[аои]?|его|ей|е[её]|им|они|их|там|тогда|it|that|they)\b',re.I)
_INCOMPLETE=re.compile(r'(?:[,;:–—-]|\b(?:и|но|если|чтобы|потому что|а затем|because|and|but))\s*$',re.I)
_CHANGE=re.compile(r'^(?:кстати\b|между прочим\b|вот ещё\b|совсем забыл\b|'
                   r'ладно[, ]+теперь\b|ещё одна история\b|by the way\b)',re.I)
_SUBJECTS=tuple(re.compile(r'\b(?:'+roots+r')\w*',re.I) for roots in (
    r'катк|матч|раунд|фраг|противни|тиммейт|игрок|вражеск|снайпер|патрон|выстрел|побед|кильнул|тимфайт',
    r'рецепт|готовить|ужин|завтрак|варил|макарон|жарить|картош|сковород|духовк|кухн',
    r'питом|кот(?:а|у|ом|ы|ов|ик)?\b|кошк|кот[её]н|собак|щен|ветеринар|лапк|мяук|хвост',
    r'самолёт|поездк|вокзал|поезд\b|отпуск|билет|путешеств|аэропорт|рейс',
    r'фильм|сериал|режисс[её]р|акт[её]р|сезон|эпизод|кино',
    r'универ|школ|классн|учител|студент|школьн|экзамен|лекци|диплом',
    r'донат|подписк|сабк|подписчик|алерт|рейд канала',
))


@lru_cache(maxsize=2048)
def _subjects(text):
    return frozenset(i for i,pattern in enumerate(_SUBJECTS) if pattern.search(text))


def different_subjects(left,right):
    """Conservative veto only. Shared subject categories never authorize a join."""
    a,b=_subjects(left),_subjects(right)
    return bool(a and b and a.isdisjoint(b))


_EXPLANATION=re.compile(r'^(?:вот почему|именно поэтому|потому что|поэтому|that.s why|because)\s+(?:он[аои]?|я|мы|ты|это|he|she|they|it|we|i)\b',re.I)


def closed_line(text,*,pause=False):
    """Whisper sometimes inserts a comma after a payoff at a long pause."""
    text=text.rstrip()
    if pause and text.endswith(',') and cues(text)[1]:return True
    return not (text.endswith('?') or _INCOMPLETE.search(text))


def subject_change(left,right,gap,unrelated):
    if not unrelated or not left.endswith(('.','!','…','?')):return False
    if gap<1.2 and _EXPLANATION.match(right):return False
    if _CHANGE.match(right):return True
    if (gap>=.4 and not left.endswith('?') and not _MID.match(right) and
        (cues(left)[2] or _LAUGH.search(left)) and
        (re.match(r'^(?:а )?теперь\b',right,re.I) or cues(right)[0])):return True
    # Word alignments may stretch the first syllable across the actual pause.
    # Independent questions and new bets still have distinct lexical cues.
    new_setup=(right.endswith('?') and _QUESTION.match(right)) or (gap>=.65 and _PROMISE.match(right))
    if (new_setup and not _FOLLOWUP.search(right) and len(meaningful_tokens(right))>=3 and
            (left.endswith('?') or len(meaningful_tokens(left))>=3) and
            (gap>=.5 or _subjects(left).isdisjoint(_subjects(right)))):return True
    # Questions from chat often arrive back-to-back over continuous music.
    # A question mark should not give the next, unrelated question a free pass.
    if left.endswith('?') and not right.endswith('?'):
        # Preserve direct replies, even if they introduce a new subject.
        return gap>=1.2 and len(right.split())>=5 and different_subjects(left,right)
    if right.endswith('?') and different_subjects(left,right):return True
    if min(len(left.split()),len(right.split()))<4:return False
    return (gap>=.35 or cues(left)[1] or cues(right)[0] or
            min(len(meaningful_tokens(left)),len(meaningful_tokens(right)))>=3) and different_subjects(left,right)


@lru_cache(maxsize=4)
def _sample_positions(width,height):
    return tuple(((2*y+1)*height//16)*width+((2*x+1)*width//16)
                 for y in range(8) for x in range(8))


def frame_layout(data,width,height):
    """64 relative brightness comparisons on an existing gray frame. No stored image."""
    values=[data[i] for i in _sample_positions(width,height)]
    if max(values)-min(values)<15:return ''
    mean=sum(values)/64
    bits=0
    for v in values:bits=(bits<<1)|(v>mean)
    return f'{bits:016x}'


@lru_cache(maxsize=2048)
def cues(text):
    p=story_profile(text)
    return (bool(p['hook_hint'] or _PROMISE.search(text) or '?' in text),
            bool(p['payoff_hint'] or _RESULT.search(text)),
            bool(_REACTION.search(text)))


def action_answer(left,right):
    """Strong cue pair for continuous gameplay between two spoken lines."""
    setup=bool(_PROMISE.search(left))
    _,result,reaction=cues(right)
    return setup and (result or reaction)


_FAILED=re.compile(r'\b(?:промазал[аи]?|не вышло|проиграл[аи]?|не попал[аи]?|упал[аи]?|умер(?:ла)?|missed|i died|we lost)\b',re.I)
_SURPRISE=re.compile(r'\b(?:да ладно|не может быть|обалдеть|не ожидал[аи]?|вот это да|офигеть|no way|oh my god)\b',re.I)


def has_content(text):
    """A laugh, filler or expletive cannot be the line that earns a reaction."""
    clean=_SURPRISE.sub(' ',_LAUGH.sub(' ',text))
    return any(len(t)>=3 and t not in {'вот','так','это','как','что','ага','ну','блин','типа','жесть'}
               and not is_profanity(t) for t in re.findall(r'[^\W\d_]+',clean.casefold()))


def micro_moments(rows):
    """Short exchanges inside continuous speech. Require a line AND a response."""
    def adjacent(i):
        if i<=0 or i>=len(rows):return False
        left,right=rows[i-1:i+1]
        return (left['region']==right['region'] and -.08<=right['start']-left['end']<=1.35 and
                not _CHANGE.match(right['text']) and not different_subjects(left['text'],right['text']))

    def beginning(i):
        # A decoder window may end in the middle of a sentence. Only walk
        # back through contiguous, unfinished turns, never across a reset.
        for _ in range(3):
            if not adjacent(i):break
            left,right=rows[i-1:i+1]
            if (left['text'].endswith(('.','!','?','…')) or right['start']-left['end']>.32
                    or cues(right['text'])[0]):break
            i-=1
        return i

    for i,r in enumerate(rows):
        text=r['text']
        laugh=_LAUGH.search(text)
        surprise=_SURPRISE.search(text)
        failure=_FAILED.search(text)
        if not (laugh or surprise or failure or r.get('voice_burst')):continue
        if r['end']-r['start']>5.5 or len(text)>200:continue
        if laugh:
            # Repeated transcript markers and adjacent laughter loops.
            if len(_LAUGH.findall(text))>2 or len(laugh[0])>18:continue
            if any(adjacent(j) and _LAUGH.search(rows[k]['text'])
                   for j,k in ((i,i-1),(i+1,i+1))):continue
        first=i
        if failure and (_PROMISE.search(text[:failure.start()]) or adjacent(i)):
            first=i if _PROMISE.search(text[:failure.start()]) else beginning(i-1)
            promise=' '.join(s['text'] for s in rows[first:i])+' '+text[:failure.start()]
            if not _PROMISE.search(promise):continue
            reason='обещание и неожиданный исход'
        elif laugh or surprise or r.get('voice_burst'):
            reason='реплика и смех' if laugh else 'реплика и резкая реакция'
            # Include the line before a standalone reaction, and its question
            # if present. A reaction at the start of a turn needs context.
            opening=laugh or surprise
            if not has_content(text) or (opening and opening.start()<3):
                if not adjacent(i) or not has_content(rows[i-1]['text']):continue
                first=beginning(i-1)
            elif not laugh and not adjacent(i):continue
            elif laugh:first=beginning(i)
            if adjacent(first) and cues(rows[first-1]['text'])[0]:
                first=beginning(first-1)
            if first==i and not laugh:continue
            if first==i and len(text[:laugh.start()].split())<2:continue
            if rows[first]['text'].endswith('?') and i==first+1 and not has_content(text):continue
        else:continue
        if r['end']-rows[first]['start']>11:continue
        excerpt=' '.join(s['text'] for s in rows[first:i+1])
        if _FILLER.match(excerpt) or story_profile(excerpt)['repetitive_hint']:continue
        yield first,i,reason


def move_points(sig,delta):
    """All stored times are relative to the candidate start, including context."""
    if not delta:return
    for key in ('beats','reactions','layouts'):
        if key in sig:
            sig[key]=[[round(t+delta,3),*data] for t,*data in sig[key]]


def _clamp(x):
    return max(0.,min(1.,x))


class Neighbourhood:
    """Inspect only the story containing the anchor. No media or model calls."""
    def __init__(self,c,anchor,lo,hi,rows,alignment=()):
        self.anchor=anchor
        self.lo,self.hi=lo,hi
        self.origin=c['start']
        self.end=c['end']
        self.rows=[]
        self.timed=[(w['start'],w['end'],str(w.get('word') or w.get('text') or '').strip())
                    for row in alignment for w in row.get('words') or ()]
        for r in rows:
            a,b=max(lo,r['start']),min(hi,r['end'])
            if b-a<(r['end']-r['start'])*.5:continue
            text=r['text'].strip()
            setup,result,reaction=cues(text)
            self.rows.append((a,b,text,setup,result,reaction))
        sig=c.get('signals') or {}
        self.beats=[(self.origin+t,a,v) for t,a,v in sig.get('beats',())]
        self.voices=[(self.origin+t,s,tags) for t,s,tags in sig.get('reactions',())]
        self.main=max((max(a,v) for t,a,v in self.beats if abs(t-anchor)<=4),default=0.)

    def permits(self,x,y):
        """Check each newly included turn, including across proposed padding."""
        relevant=[r for r in self.rows if min(y,r[1])-max(x,r[0])>(r[1]-r[0])*.5]
        for left,right in zip(relevant,relevant[1:]):
            if left[1]>self.origin and right[0]<self.end:continue
            a,b=left[2],right[2]
            gap=right[0]-left[1]
            shared=meaningful_tokens(a)&meaningful_tokens(b)
            if gap<1.2 and _EXPLANATION.match(b):continue
            if different_subjects(a,b) or _CHANGE.match(b):return False
            if action_answer(a,b):continue
            if gap>3:return False
            if shared or a.endswith('?') or right[5]:continue
            if gap>=.65 or (left[4] and len(b.split())>=4):return False
        return True

    def assess(self,x,y):
        """Credit setup, event and response only if they occur in this cut, in order."""
        spoken=[r for r in self.rows if min(y,r[1])-max(x,r[0])>(r[1]-r[0])*.5]
        beats=[(t,a,v) for t,a,v in self.beats if x<=t<y]
        voices=[(t,s,tags) for t,s,tags in self.voices if x<=t<y]
        voice=max((s for _,s,_ in voices),default=0.)
        peak=max(beats,key=lambda p:max(p[1:])+.35*min(p[1:]),default=None)
        impact=max(peak[1:]) if peak else 0.
        event=peak[0] if impact>=.38 else self.anchor
        early=max((max(v,.6*a) for t,a,v in beats if t<x+2.5),default=0.)
        opening=early
        setup=payoff=answer=False
        complete=.5
        clipped=False
        if spoken:
            first,last=spoken[0],spoken[-1]
            # Only the first 2.5 seconds count as the opening. Use the actual
            # words when available, otherwise estimate from the utterance rate.
            words=[s for a,b,s in self.timed if x<=a<x+2.5 and b>x]
            if not words and first[0]<x+2.5:
                parts=first[2].split()
                rate=len(parts)/max(.1,first[1]-first[0])
                begin=max(0,int((x-first[0])*rate))
                stop=max(begin+1,round((x+2.5-first[0])*rate))
                words=parts[begin:stop]
            head=' '.join(words)
            setup_times=[a for a,b,_,s,_,_ in spoken if s and a>=x-.15 and a<=event+.2]
            starts=setup_times or [event]
            payoff_times=[a for a,b,_,_,p,r in spoken if (p or r) and b<=y+.15
                          and a>=min(starts)-.1 and b>=event-3]
            answer=any('?' in row[2] and -.1<=following[0]-row[1]<=3. and following[1]<=y+.15
                       and not following[2].endswith('?') and not different_subjects(row[2],following[2])
                       for row,following in zip(spoken,spoken[1:]))
            setup=bool(setup_times)
            payoff=bool(payoff_times or answer or any(t>=event-.3 and s>=.48 for t,s,_ in voices))
            hook=bool(cues(head)[0] or _QUESTION.search(head))
            direct=bool(cues(head)[2] or '!' in head)
            lead=max(0.,first[0]-x)
            opening=max(early,.93 if hook else .70 if direct else .52 if head else 0.)
            if _FILLER.match(head):opening-=.52
            if _MID.match(head) or first[0]<x-.12:opening-=.35
            if early<.4:opening-=min(.65,max(0.,lead-.45)*.26)
            complete=.85 if last[2].endswith(('.','!','…')) else .55
            if last[2].endswith('?') or _INCOMPLETE.search(last[2]):complete=.08
            if last[1]>y+.12:complete=.04
            clipped=first[0]<x-.12 or last[1]>y+.12
            # A question without its response should not win on the hook alone.
            if setup and not payoff and any(r[0]>=y and r[0]-y<=4 and
                                           (r[4] or r[5] or last[2].endswith('?')) for r in self.rows):
                complete=0.
            if y-last[1]>2.5 and not any(t>last[1] for t,_,_ in beats):complete*=.5
        opening=_clamp(opening)
        # A peak after a promise can be the climax even if the answer is silent.
        arc=1. if setup and payoff else .68 if answer or (setup and impact>=.55) else .46 if payoff else 0.
        delta=0.
        if spoken:
            delta=10*(opening-.5)+9*(complete-.55)+8*arc+4*voice-7*clipped
        elif beats:
            delta=4*(opening-.35)
        if impact+.25<self.main:delta-=9
        if self.rows and not spoken and any(a<self.end and b>self.origin for a,b,*_ in self.rows):
            delta-=12
        return {'opening':round(opening,2),'closure':round(complete,2),'setup':setup,
                'payoff':payoff,'answer':answer,'voice':round(voice,2),'impact':round(impact,2),
                'voice_cues':sorted({name for _,_,tags in voices for name in tags}),
                'delta':round(delta,2)}

    def alternatives(self,base,minimum,maximum):
        """Try sentence starts, direct openings, reactions and legal fixed lengths."""
        if not self.rows:return []
        anchor=self.anchor
        x,y=(base['start'],base['end']) if base else (self.origin,self.end)
        before=[r for r in self.rows if r[0]<=anchor and r[0]>=anchor-maximum]
        after=[r for r in self.rows if r[1]>=anchor and r[1]<=anchor+maximum]
        starts=[x]
        ends=[y]
        if before:
            starts.append(min(before,key=lambda r:abs(r[0]-x))[0]-.18)
            hooks=[r for r in before if r[3]]
            if hooks:starts.append(hooks[-1][0]-.18)
            direct=[r for r in before if r[0]>=x-.05 and not _FILLER.match(r[2]) and not _MID.match(r[2])]
            if direct:starts.append(direct[0][0]-.12)
        if after:
            ends.append(min(after,key=lambda r:abs(r[1]-y))[1]+.28)
            finish=[r for r in after if r[4] or r[5]]
            if finish:
                ends.append(finish[0][1]+.35)
                if len(finish)>1 and finish[1][0]-finish[0][1]<=2:ends.append(finish[1][1]+.3)
            terminal=next((r for r in after if r[2].endswith(('.','!','…')) and r[1]>=x+minimum-.3),None)
            if terminal:ends.append(terminal[1]+.28)
        options=set()
        for start in starts:
            for end in ends:
                a,b=max(self.lo,start),min(self.hi,end)
                if b-a<minimum-.001 or b-a>maximum+.001:
                    length=min(maximum,max(minimum,b-a))
                    options.add((a,a+length))
                    options.add((b-length,b))
                else:options.add((a,b))
        choices=[]
        for a,b in sorted(options):
            if a<self.lo or b>self.hi or not a<=anchor<=b or (abs(a-x)<.05 and abs(b-y)<.05):continue
            if not minimum-.001<=b-a<=maximum+.001:continue
            if not self.permits(a,b):continue
            detail=self.assess(a,b)
            if base is None and not (detail['setup'] and detail['payoff']):continue
            cost=.08*(abs(a-x)+abs(b-y))
            choices.append((cost-detail['delta'],round(a,3),round(b,3)))
        return [(a,b) for _,a,b in sorted(choices)[:3]]


def _signature(item):
    """Compare the timing of reactions, sound and motion, without loading frames again."""
    parts=item.get('parts') or [item]
    duration=sum(p['end']-p['start'] for p in parts)
    if duration<=0:return frozenset(),frozenset(),'other',()
    tokens=meaningful_tokens(item.get('transcript') or '')
    profile=set()
    frames=[]
    offset=0.
    for p in parts:
        sig=p.get('signals') or {}
        length=p['end']-p['start']
        for t,a,v in sig.get('beats',()):
            if not 0<=t<length:continue
            k=int(8*(offset+t)/duration)
            if a>=.4:profile.add(('sound',k))
            if v>=.35:profile.add(('motion',k))
        for t,s,_ in sig.get('reactions',()):
            if 0<=t<length and s>=.4:profile.add(('voice',int(8*(offset+t)/duration)))
        for t,layout in sig.get('layouts',()):
            if 0<=t<length and layout:frames.append(int(layout,16))
        offset+=length
    flags=((item.get('signals') or {}).get('selection') or {}).get('flags') or {}
    review=item.get('auto_review') or {}
    if review.get('answer'):kind='dialogue'
    elif review.get('setup') and review.get('payoff'):kind='story'
    elif max(review.get('voice',0),flags.get('expression',0),flags.get('rage',0))>=.5:kind='reaction'
    elif flags.get('action',0)>=.4:kind='action'
    else:kind='speech' if tokens else 'other'
    views=tuple(frames[round((len(frames)-1)*fraction)] for fraction in (.2,.5,.8)) if len(frames)>=3 else ()
    return tokens,frozenset(profile),kind,views


def _similarity(left,right):
    x,a,_,frames=left
    y,b,_,other=right
    shared=len(x&y)
    text=shared/max(1,len(x|y)) if shared>=2 else 0.
    pattern=len(a&b)/max(1,len(a|b)) if min(len(a),len(b))>=3 else 0.
    view=0.
    if frames and other:
        distance=sum((x^y).bit_count() for x,y in zip(frames,other))/3.
        view=_clamp((20-distance)/14)
    # Treat a close replay as a duplicate only if independent signals agree.
    if frames and other and view>.9 and text>.55 and pattern>.66:return None
    # A static background or repeated game sound alone cannot veto a highlight.
    return max(16*text,7*pattern+10*text)+view*(2+3*max(pattern,text))


def _mixed_pair(items,signatures,conflict,cancelled):
    """Best compatible pair from a score-sorted pool, returned reaction first.

    The highest-scoring broad scene may contain the *only* reaction. Check
    alternatives before committing either member. Most cases visit one pair.
    """
    reactions=[i for i,c in enumerate(items) if c['selection_kind']=='reaction']
    stories=[i for i,c in enumerate(items) if c['selection_kind']=='story']
    if not reactions or not stories:return ()
    best=-float('inf')
    pair=()
    for i in reactions:
        if cancelled and cancelled():raise InterruptedError('Отбор остановлен.')
        if items[i]['score']+items[stories[0]]['score']<=best:break
        for j in stories:
            total=items[i]['score']+items[j]['score']
            if total<=best:break
            if conflict(items[i],items[j]):continue
            similarity=_similarity(signatures[i],signatures[j])
            if similarity is not None and total-similarity>best:
                pair=(i,j)
                best=total-similarity
    return pair


def diverse(items,count,*,cancelled=None,mixed=False):
    """Greedy, bounded reranking. Only time collisions and actual repeats are excluded."""
    if not items or not count:return []
    def parts(c):return c.get('parts') or (c,)
    def conflict(left,right):
        if mixed:
            # Tiny jokes often have fewer than the five distinct words used
            # by same_story. Do not select the same spoken replay twice.
            a,b=phrases[id(left)],phrases[id(right)]
            if len(a)>=4 and a==b:return True
        return any(min(p['end'],q['end'])-max(p['start'],q['start'])>.05 or same_story(p,q)
                   for p in parts(left) for q in parts(right))
    signatures=[_signature(c) for c in items]
    if mixed:
        phrases={id(c):re.findall(r'\w+',str(c.get('transcript') or '').casefold()) for c in items}
    pair=_mixed_pair(items,signatures,conflict,cancelled) if mixed and count>=2 else ()
    remaining=list(range(len(items)))
    repeats=[0.]*len(items)
    types=Counter()
    result=[]
    while remaining and len(result)<count:
        if cancelled and cancelled():raise InterruptedError('Отбор остановлен.')
        # A long speech block naturally collects more editorial cues than a
        # one-line punchline. Break close calls in favour of the rarer length
        # while still allowing a much stronger story to win.
        lengths=Counter(r['selection_kind'] for r in result) if pair else {}
        balance=bool(pair and len({items[i]['selection_kind'] for i in remaining})>1)
        def penalty(i):
            kind=signatures[i][2]
            extra=0.
            if balance and lengths[items[i]['selection_kind']]*2>len(result):extra=8.
            return repeats[i]+extra+(min(9.,3.*types[kind]) if kind!='other' else 0.)
        winner=(pair[len(result)] if len(result)<len(pair)
                else max(remaining,key=lambda i:(items[i]['score']-penalty(i),-i)))
        item=items[winner]
        result.append({**item,'diversity_penalty':round(penalty(winner),2)})
        if len(result)>=count:break
        types[signatures[winner][2]]+=1
        upcoming=[]
        for i in remaining:
            if i==winner or conflict(item,items[i]):continue
            similarity=_similarity(signatures[winner],signatures[i])
            if similarity is None:continue
            repeats[i]=max(repeats[i],similarity)
            upcoming.append(i)
        remaining=upcoming
    return result
