"""Explainable editorial hints, not a substitute for an actual visual model."""
from __future__ import annotations
import re
from collections import Counter
from functools import lru_cache

_STOP=set("""это этот эта эти того тут там здесь тогда сейчас потом такой такая просто очень
короче вообще реально значит который которая которые вроде потому чтобы когда если
может можно надо будет было были тоже только даже уже хотя типа слово меня тебе
мне твой свой с вами вас они такой такой же так ну вот как блин ребят ребята
this that these those with from there about just really gonna kinda then have been
what when were where your they them some like would could should will yeah okay""".split())
_AD=re.compile(r'\bпромо[\s-]*ко[дт]\b|промокод[ауеом]|рекламная интеграц|по моей ссылке|спонсор (?:ролика|стрима)|партн[её]рск\w+ ссылк|sponsored by|promo code|affiliate link',re.I)
_OFFER=re.compile(r'\b(?:ссылк[еауи]|промокод\w*)\b[^.!?]{0,48}\b(?:с\s*кидк\w*|бонус\w*|кешбэк\w*)\b',re.I)
_PAUSE=re.compile(r'стрим (?:сейчас|скоро) начн|техническ\w+ перерыв|провер(?:ка|яем|ю) (?:микрофона?|звука?)|сейчас (?:перезапущу|перезагружу) стрим|be right back|stream starting soon|technical difficulties',re.I)
_HOOK=re.compile(r'представля|прикин|вдруг|впервые|вот что|неожидан|guess what|imagine|suddenly|never expected',re.I)
_PAYOFF=re.compile(r'в итоге|в результате|оказал[ао]сь|выяснил|побед|выиграл|поэтому|в конце концов|turned out|in the end|finally|won|that is why',re.I)

@lru_cache(maxsize=2048)
def meaningful_tokens(text: str) -> frozenset[str]:
    return frozenset(x for x in re.findall(r'[^\W_]{4,}',text.casefold()) if x not in _STOP and not x.isdigit())

def story_profile(text: str) -> dict:
    text=str(text or '').strip()
    words=re.findall(r'[^\W_]+',text.casefold())
    count=Counter(words);n=len(words)
    repeat=max(count.values(),default=0)/max(1,n)
    ads=bool(_AD.search(text) or _OFFER.search(text));technical=bool(_PAUSE.search(text))
    hook=bool(_HOOK.search(text));payoff=bool(_PAYOFF.search(text))
    filler=n>=12 and (len(count)/n<.28 or repeat>.45)
    return {'hook_hint':hook,'payoff_hint':payoff,
            'complete_hint':bool(text and text[-1] in '.!?…'),
            'ad_hint':ads,'technical_hint':technical,'repetitive_hint':filler,
            'token_count':n}

def same_story(a:dict,b:dict) -> bool:
    x=meaningful_tokens(str(a.get('transcript') or ''))
    y=meaningful_tokens(str(b.get('transcript') or ''))
    return min(len(x),len(y))>=5 and len(x&y)/max(1,len(x|y))>=.78

def model_topic(c:dict) -> str:
    value=(c.get('signals') or {}).get('editorial') or {}
    return str(value.get('topic') or '').casefold().strip() if isinstance(value,dict) else ''

def approved_story(c:dict) -> bool:
    e=(c.get('signals') or {}).get('editorial') or {}
    return not (isinstance(e,dict) and (e.get('keep') is False or e.get('kind') in {'ad','break','filler'}))
