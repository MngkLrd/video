"""Timed local speech censorship. Audio stays on the original timeline."""
from __future__ import annotations
import math
import re
from pathlib import Path

# Anchored roots and common inflections, rather than arbitrary substring matches.
# Excludes unrelated words such as хулиган, хлеб, страховка and assassin.
_RU=re.compile(
    r'^(?:б+л+я+(?:[дт][а-я]*)?|'
    r'(?:на|за|по|про|пере|вы|подъ|объ|отъ?|разъ?|до|при|съ|у|въ|недо|пиздо|оху)?'
    r'еб(?:[ауюиео]|л|н|ш|т)[а-я]*|'
    r'(?:на|за|по|про|пере|вы|под|об|от|раз|до|при|с|у|в|недо)?пизд[а-я]*|'
    r'(?:на|за|по|про|пере|вы|под|об|от|раз|до|при|с|у|в|о|ни|до)?'
    r'ху(?:й|я|е|ю|и|евый|йн)[а-я]*|'
    r'су(?:ка|ки|ку|кой|кою|чка|чки|чку)|'
    r'муда(?:к|ки|ка|ком|чь[а-я]*|чок)|гандон[а-я]*|долбо[её]б[а-я]*)$')
_EN=re.compile(r'^(?:fuck(?:s|ed|ing|er|ers|in|off|up)?|motherfuck(?:er|ers|ing)?|shit(?:s|ty|ting|head|heads)?|bullshit(?:s|ting)?|bitch(?:es|y|ing)?|asshole(?:s)?|cunt(?:s)?|dick(?:s|head|heads)?|bastard(?:s)?)$')
_TOKEN=re.compile(r"[A-Za-zА-Яа-яЁё]+")
_BLYA=re.compile(r'(?<!\w)(?:б+[\s*.\-–—]*л+[\s*.\-–—]*я+(?:[-–—]я+)*(?:[дт][а-яё]*)?|bl(?:y|i|j)a+(?:[dt]h?)?)(?!\w)',re.I)
_HOMO=str.maketrans({'a':'а','c':'с','e':'е','o':'о','p':'р','x':'х','y':'у','k':'к','b':'в','m':'м','t':'т','h':'н'})


def is_profanity(text: str) -> bool:
    if _BLYA.search(str(text)):return True
    for token in _TOKEN.findall(str(text).casefold()):
        token=token.replace('ё','е')
        if _EN.fullmatch(token):return True
        if re.search('[а-я]',token):
            token=token.translate(_HOMO)
            if _RU.fullmatch(token):return True
    return False


def mask_profanity(text: str) -> str:
    """Replace only profane tokens. Preserve spacing, capitalization of other words and punctuation."""
    text=_BLYA.sub(lambda m:_TOKEN.sub(lambda w:'*'*len(w[0]),m[0]),str(text))
    return _TOKEN.sub(lambda m:'*'*len(m.group(0)) if is_profanity(m.group(0)) else m.group(0),str(text))


def _word_text(word):
    return str(word.get('word') or word.get('text') or '').strip()


def _times(word):
    try:a,b=float(word['start']),float(word['end'])
    except (TypeError,KeyError,ValueError):return None
    return (a,b) if math.isfinite(a+b) and b>=a else None


def _hits(words):
    """Include adjacent ASR fragments, even across a segment or subtitle boundary."""
    for i,word in enumerate(words):
        text=_word_text(word)
        if is_profanity(text):
            if i+1<len(words) and re.fullmatch(r'б+л+я+[-–—]?',text,re.I):
                tail=words[i+1]
                a,b=_times(word),_times(tail)
                if a and b and -.04<=b[0]-a[1]<=.12 and re.fullmatch(r'[-–—]?[тд]ь[.!?…]*',_word_text(tail),re.I):
                    yield i,i+1
                    continue
            yield i,i
            continue
        if text.casefold().strip(' .,-–—*') not in ('б','бл','bl'):continue
        for j in range(i+1,min(i+3,len(words))):
            prev,nxt=_times(words[j-1]),_times(words[j])
            if prev and nxt and not -.08<=nxt[0]-prev[1]<=.18:break
            text+=_word_text(words[j])
            if _BLYA.fullmatch(text.strip(' .!?…,;:-–—*')):
                yield i,j
                break


def mask_cues(cues):
    result=[{**c,'text':mask_profanity(c.get('text','')),
             **({'words':[dict(w) for w in c['words']]} if c.get('words') else {})} for c in cues]
    tagged=[(c,i,w) for c in result for i,w in enumerate(c.get('words') or [])]
    for first,last in _hits([w for _,_,w in tagged]):
        for c,i,w in tagged[first:last+1]:
            mask=mask_profanity if first==last else lambda s:_TOKEN.sub(lambda m:'*'*len(m[0]),s)
            for key in ('text','word'):
                if key in w:w[key]=mask(w[key])
            # Only split tokens can still be visible in the cue itself.
            if first!=last:
                matches=list(re.finditer(r'\S+',c['text']))
                if len(matches)==len(c['words']):
                    m=matches[i]
                    c['text']=c['text'][:m.start()]+mask(m[0])+c['text'][m.end():]
    return result


def normalize_mute_ranges(ranges, duration: float) -> list[dict]:
    """Validate, clip to the timeline and merge touching/overlapping ranges."""
    if not isinstance(ranges,list) or len(ranges)>20000:
        raise ValueError('Допустимо не более 20 000 участков приглушения.')
    duration=float(duration)
    if not math.isfinite(duration) or duration<0:raise ValueError('Неверная длительность.')
    valid=[]
    for row in ranges:
        if not isinstance(row,dict):raise ValueError('Неверный участок приглушения.')
        try:a,b=float(row['start']),float(row['end'])
        except (TypeError,ValueError,KeyError):raise ValueError('Неверный таймкод приглушения.') from None
        if not math.isfinite(a+b):raise ValueError('Неверный таймкод приглушения.')
        a=max(0.,min(duration,a));b=max(0.,min(duration,b))
        if b-a>=.025:valid.append((a,b))
    valid.sort()
    merged=[]
    for a,b in valid:
        if merged and a<=merged[-1]['end']+.035:
            merged[-1]['end']=max(merged[-1]['end'],b)
        else:merged.append({'start':a,'end':b})
    return [{'start':round(r['start'],3),'end':round(r['end'],3)} for r in merged]


def _padded_hit(words,i,j):
    a,b=_times(words[i])[0],_times(words[j])[1]
    center=(a+b)*.5
    # Tiny may align the vowel and miss the initial consonants by 150 ms.
    # Extend into the gap, never over a neighbouring aligned word.
    exclamation=_BLYA.search(''.join(_word_text(w) for w in words[i:j+1]))
    left=min(a-(.19 if exclamation else .05),center-.20)
    right=max(b+(.12 if exclamation else .08),center+.20)
    if b>a:
        if i:left=min(a-.012,max(left,_times(words[i-1])[1]))
        if j+1<len(words):right=max(b+.012,min(right,_times(words[j+1])[0]))
    return left,right


def _recover_hits(reference,parts,words,spans):
    """A second ASR pass can skip a short exclamation found during discovery.

    Recover a precise source word or a narrow gap bounded by the same spoken
    neighbours. Never stretch a whole coarse sentence over a cropped Short.
    """
    cursor=0.
    for part in parts:
        start=part['start']
        end=start+part['length']
        for row in reference:
            bounds=_times(row)
            if not bounds or bounds[1]<=start or bounds[0]>=end:continue
            a,b=bounds
            timed=[w for w in row.get('words') or [] if _times(w)]
            hits=list(_hits(timed))
            if hits:
                for i,j in hits:
                    x,y=_times(timed[i])[0],_times(timed[j])[1]
                    if x>=end or y<=start:continue
                    if any(s['end']>cursor+x-start and s['start']<cursor+y-start for s in spans):continue
                    left,right=_padded_hit(timed,i,j)
                    spans.append({'start':cursor+max(start,left)-start,
                                  'end':cursor+min(end,right)-start})
            if a<start-.01 or b>end+.01:continue
            left,right=cursor+a-start,cursor+b-start
            tokens=_TOKEN.findall(_word_text(row).casefold())
            expected=list(_hits([{'text':t} for t in tokens]))
            if len(hits)>=len(expected):continue
            window=[(w,times) for w in words if (times:=_times(w))[1]>max(cursor,left-.25)
                    and times[0]<min(cursor+part['length'],right+.25)]
            nearby=[(t,times) for w,times in window
                    for t in _TOKEN.findall(_word_text(w).casefold())]
            for i,j in expected:
                prev=[t[1] for token,t in nearby if i and token==tokens[i-1]]
                following=[t[0] for token,t in nearby if j+1<len(tokens) and token==tokens[j+1]]
                if i==0:prev=[left]
                if j==len(tokens)-1:following=[right]
                if len(prev)!=1 or len(following)!=1:continue
                x,y=prev[0],following[0]
                # Another exclamation in this sentence may already be muted.
                # Recover only THIS gap, never a replacement word or a number.
                if not .06<=y-x<=1.2:continue
                if any(r['end']>x and r['start']<y for r in spans):continue
                if any(u<y and v>x for _,(u,v) in window):continue
                if y-x>.85:
                    # Longer pauses need two matching words on EACH side.
                    # A second recognizer often assigns the following word a
                    # late start. Leave both edges alone, even for an exclamation.
                    if i<2 or j+2>=len(tokens) or not _BLYA.fullmatch(''.join(tokens[i:j+1])):continue
                    before=[t for t,(_,end_t) in nearby if end_t<=x]
                    after=[t for t,(start_t,_) in nearby if start_t>=y]
                    if before[-2:]!=tokens[i-2:i] or after[:2]!=tokens[j+1:j+3]:continue
                    center=(x+y)/2
                    spans.append({'start':center-.31,'end':center+.31})
                    continue
                # One 10 ms FFmpeg frame of tolerance at each boundary.
                spans.append({'start':max(cursor,x-.012),
                              'end':min(cursor+part['length'],y+.012)})
        cursor+=part['length']


def detect_mute_ranges(rows, duration: float, *, reference=(), parts=()) -> list[dict]:
    """Cover the spoken word, padding into free space, never trimming long vowels."""
    words=[]
    for row in rows or []:
        timed=[w for w in row.get('words') or [] if _times(w) and _word_text(w)]
        words.extend(timed)
        text=_word_text(row)
        bounds=_times(row)
        if not bounds or not text:continue
        # A decoder sometimes drops a word from the alignment but retains
        # it in the segment. Estimate only missing hits, using adjacent anchors.
        tokens=_TOKEN.findall(text)
        if not tokens:continue
        if not timed:
            a,b=bounds
            words.extend({'word':t,'start':a+(b-a)*i/len(tokens),'end':a+(b-a)*(i+1)/len(tokens)}
                         for i,t in enumerate(tokens))
        elif is_profanity(text):
            from difflib import SequenceMatcher
            aligned=[(t.casefold(),_times(w)) for w in timed for t in _TOKEN.findall(_word_text(w))]
            matcher=SequenceMatcher(None,[t.casefold() for t in tokens],[t for t,_ in aligned],autojunk=False)
            for op,i,j,k,l in matcher.get_opcodes():
                if op=='equal' or i==j or any(is_profanity(t) for t,_ in aligned[k:l]):continue
                if not is_profanity(' '.join(tokens[i:j])):continue
                a=aligned[k-1][1][1] if k else bounds[0]
                b=aligned[l][1][0] if l<len(aligned) else bounds[1]
                if b<a:continue
                step=(b-a)/(j-i)
                for n in range(i,j):
                    x,y=a+step*(n-i),a+step*(n-i+1)
                    if y-x>1.2:
                        center=(x+y)/2
                        x,y=center-.5,center+.5
                    words.append({'word':tokens[n],'start':x,'end':y})
    words.sort(key=lambda w:_times(w)[0])
    spans=[]
    for i,j in _hits(words):
        left,right=_padded_hit(words,i,j)
        spans.append({'start':left,'end':right})
    if reference and parts:_recover_hits(reference,parts,words,spans)
    return normalize_mute_ranges(spans,duration)


def write_mute_commands(path: Path, ranges, duration: float, *, offset: float=0.) -> Path:
    """External command file avoids Windows argv length limits for long compilations."""
    # Offset is the start of the mixed audio stream in project time.
    rows=normalize_mute_ranges(ranges,duration)
    commands=[]
    for r in rows:
        if r['end']<=offset:continue
        a=max(0.,r['start']-offset);b=r['end']-offset
        commands.extend([f'{a:.6f} volume@clippermute volume 0;',f'{b:.6f} volume@clippermute volume 1;'])
    Path(path).write_text('\n'.join(commands)+'\n',encoding='ascii')
    return Path(path)


def mute_filter(path: Path) -> str:
    from .creator_tools import _ffmpeg_filter_path
    # asendcmd switches at frame boundaries. Cap that delay at 10 ms for
    # 48 kHz audio to cover the first syllable of very short words.
    return f"asetnsamples=n=480:p=0,asendcmd=filename='{_ffmpeg_filter_path(path)}',volume@clippermute=1"


def build_mute_command(source: Path, output: Path, command_file: Path) -> list[str]:
    # Copy the existing video bitstream verbatim; encode only the audio.
    return ['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error','-i',str(source),
            '-map','0:v:0','-map','0:a:0','-c:v','copy','-af',mute_filter(command_file),
            '-c:a','aac','-b:a','192k','-movflags','+faststart','-progress','pipe:1','-nostats',str(output)]
