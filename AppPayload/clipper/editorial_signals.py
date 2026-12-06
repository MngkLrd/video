"""Editorial flags from available signals, not certified emotion or event recognition."""
from __future__ import annotations
import math
import re
from .story_quality import story_profile, meaningful_tokens

REVISION=2
_RAGE=re.compile(r'\b(?:заебал\w*|достал\w*|бесит|ненавижу|тильт\w*|какого (?:хрена|ч[её]рта|хуя)|нахуй (?:ты|вы)|ты (?:совсем|серь[её]зно)|what the (?:fuck|hell)|are you kidding|fucking ridiculous|i hate this|tilted)\b',re.I)
_CONFLICT=re.compile(r'\b(?:не согласен|не согласна|ты не прав\w*|вы не прав\w*|ты вр[её]шь|не ври|давай спорить|это неправда|я тебе (?:говорил|сказал)|нет[,\s]+послушай|не перебивай|ты (?:вообще )?понимаешь|i disagree|you(?: are|.re) wrong|that.s not true|let me finish|listen to me)\b',re.I)
_EXPRESS=re.compile(r'\b(?:ахаха\w*|хахаха\w*|офиг\w*|охрен\w*|ебать|нихуя|жесть|не может быть|да ладно|серь[её]зно|не ожидал\w*|вот это|боже мой|невероят\w*|no way|oh my god|holy shit|unbelievable|insane|let.s go|wow)\b',re.I)
_LINK=re.compile(r'\b(?:потому что|поэтому|в итоге|сначала|затем|например|дело в том|смысл в том|но при этом|с другой стороны|и тогда|во-первых|во-вторых|because|therefore|for example|in the end|first of all|the point is|on the other hand)\b',re.I)
def unit(n):
    try:
        n=float(n)
        return min(1.,max(0.,n)) if math.isfinite(n) else 0.
    except (TypeError,ValueError):
        return 0.
def evidence(text,duration,density,audio,visual,persistence=0.,visual_persistence=0.):
    text=str(text or '')[:12000]
    duration=max(0.,float(duration))
    density,audio,visual,persistence,visual_persistence=map(unit,(density,audio,visual,persistence,visual_persistence))
    story=story_profile(text);tokens=story['token_count'];unique=len(meaningful_tokens(text))
    rw,cw,ew,links=(min(3,len(p.findall(text))) for p in (_RAGE,_CONFLICT,_EXPRESS,_LINK))
    # A loud noise or profanity alone is not evidence of anger.
    rage=unit(.46+.14*rw+.26*audio) if rw else 0.
    conflict=unit(.47+.13*cw+.17*audio+.09*(links>0)) if cw else 0.
    expression=unit(.34+.13*ew+.28*audio) if ew else unit(.48*audio if text and audio>=.4 else 0.)
    speech=unit(.35*min(1.,unique/24)+.23*density+.16*min(1.,tokens/65)+.16*min(1.,links/2)+.10*story['complete_hint']) if tokens>=5 else 0.
    mono=unit(.28*min(1.,duration/45)+.72*speech) if duration>=12 and tokens>=18 and unique>=6 and density>=.32 else 0.
    linked=unit(.73*speech+.12*min(1.,links/2)+.15*min(1.,duration/35)) if tokens>=9 and (links or duration>=20 and density>=.45) else 0.
    action=unit(.62*visual+.22*min(audio,visual)+.16*visual_persistence)
    if story['ad_hint'] or story['technical_hint']:
        rage=conflict=expression=mono=linked=speech=action=0.
    elif story['repetitive_hint']:
        mono*=.35;linked*=.4;speech*=.45
    return {k:round(v,3) for k,v in {'rage':rage,'conflict':conflict,'expression':expression,
        'monologue':mono,'linked_speech':linked,'substantive_speech':speech,'action':action,
        'audio_peak':audio,'visual_peak':visual,'visual_persistence':visual_persistence,'activity_persistence':persistence}.items()}
def scores(base,f,text,conversation=None):
    base=unit(base);emotion=max(f['rage'],f['conflict'],f['expression'])
    narrative=max(f['monologue'],f['linked_speech'],f['substantive_speech']);action=f['action']
    short=max(base,.77*emotion+.15*max(narrative,action)+.08*base,.82*narrative+.18*base,.80*action+.20*base)
    # Long edits value action OR speech, with a bonus for both.
    long=max(.83*base,.83*action+.17*base,.85*narrative+.15*base)+.15*min(action,narrative)
    # A lightweight transcript classifier contributes a small, explainable
    # boost to coherent dialogue/monologue; it never replaces audio/video evidence.
    if isinstance(conversation,dict):
        kind=str(conversation.get('kind') or '')
        try:conv=unit(float(conversation.get('score') or 0)/100.)
        except (TypeError,ValueError,OverflowError):conv=0.
        if kind=='monologue':
            short=max(short,.86*short+.14*conv);long=max(long,.88*long+.12*conv)
        elif kind=='dialogue':
            short=max(short,.90*short+.10*conv);long=max(long,.92*long+.08*conv)
        elif kind=='mixed':
            short=max(short,.92*short+.08*conv);long=max(long,.90*long+.10*conv)
        elif kind=='game_call' and action>=.35:
            short=max(short,.95*short+.05*conv);long=max(long,.97*long+.03*conv)
        elif kind=='reaction' and emotion>=.35:
            short=max(short,.94*short+.06*conv)
        elif kind=='filler' and emotion<.4 and action<.4:
            short*=.78;long*=.78
    p=story_profile(text)
    if p['ad_hint'] or p['technical_hint']:short=min(short,.08);long=min(long,.08)
    elif p['repetitive_hint'] and emotion<.55 and action<.5:short*=.7;long*=.7
    return round(100*unit(short),1),round(100*unit(long),1)
def attach(c):
    sig=dict(c.get('signals') or {})
    if (sig.get('selection') or {}).get('revision')==REVISION:return c
    text=str(c.get('transcript') or '');base=unit(float(c.get('score',0))/100.)
    f=evidence(text,float(c['end'])-float(c['start']),sig.get('speech',0),sig.get('audio',0),sig.get('visual',0),sig.get('activity_persistence',0),sig.get('visual_persistence',0))
    short,long=scores(base,f,text,sig.get('conversation'))
    if sig.get('visual_available') and f['visual_peak']<.18 and max(f['substantive_speech'],f['linked_speech'],f['monologue'])<.30:
        long=round(long*.65,1)  # audio peak alone is weak evidence when frames were actually sampled
    sig['selection']={'revision':REVISION,'base_score':round(100*base,1),'short_score':short,'long_score':long,'flags':f}
    names={'rage':'признаки рейджа','conflict':'признаки конфликта','expression':'экспрессивная реакция','monologue':'развёрнутая речь','linked_speech':'связанная речь','action':'активность в кадре'}
    labels=[label for k,label in names.items() if f[k]>=.47]
    return {**c,'score':max(short,long),'signals':sig,'reason':', '.join(dict.fromkeys(x for x in [str(c.get('reason') or ''),*labels] if x))[:500]}
def score_for(c,output):
    sig=c.get('signals') or {};m=sig.get('selection') or {}
    if m.get('revision')!=REVISION:return float(c.get('score',0))
    value=float(m['short_score' if output=='short' else 'long_score'])
    model=sig.get('editorial') or {}
    if (sig.get('story_profile') or {}).get('ad_hint') or (sig.get('story_profile') or {}).get('technical_hint'):
        return min(8.,value)
    if c.get('mode')=='ollama_reviewed' and model.get('model_score') is not None and str(c.get('transcript') or '').strip():
        rated=max(0.,min(100.,float(model['model_score'])))
        if output=='short':
            value=.62*value+.38*rated
            if model.get('kind') in {'debate','reaction','story','joke','explanation'} and rated>=60:value=min(100.,value+4.)
        else:value=.76*value+.24*rated
    return round(value,1)
def ranked(c,output):return {**c,'score':score_for(c,output)}
def related_speech(a,b):
    left=str(a.get('text') or a.get('transcript') or '');right=str(b.get('text') or b.get('transcript') or '')
    x,y=meaningful_tokens(left),meaningful_tokens(right)
    if min(len(x),len(y))>=2 and len(x&y)>=2 and len(x&y)/min(len(x),len(y))>=.22:return True
    return bool(x and y and _LINK.search(right[:100]))
