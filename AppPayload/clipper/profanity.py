"""Timed local speech censorship. Audio stays on the original timeline."""
from __future__ import annotations
import math
import re
from pathlib import Path

# Anchored roots and common inflections, rather than arbitrary substring matches.
# Excludes unrelated words such as хулиган, хлеб, страховка and assassin.
_RU=re.compile(
    r'^(?:бля(?:д[ьи]?[а-я]*|т[ьи]?[а-я]*|)|бляд[а-я]*|'
    r'(?:на|за|по|про|пере|вы|под|об|от|раз|до|при|с|у|в|недо|пиздо|оху)?'
    r'еб(?:[ауюиео]|л|н|ш|т)[а-я]*|'
    r'(?:на|за|по|про|пере|вы|под|об|от|раз|до|при|с|у|в|недо)?пизд[а-я]*|'
    r'(?:на|за|по|про|пере|вы|под|об|от|раз|до|при|с|у|в|о|ни|до)?'
    r'ху(?:й|я|е|ю|и|евый|йн)[а-я]*|'
    r'су(?:ка|ки|ку|кой|кою|чка|чки|чку)|'
    r'муда(?:к|ки|ка|ком|чь[а-я]*|чок)|гандон[а-я]*|долбо[её]б[а-я]*)$')
_EN=re.compile(r'^(?:fuck(?:s|ed|ing|er|ers|in|off|up)?|motherfuck(?:er|ers|ing)?|shit(?:s|ty|ting|head|heads)?|bullshit(?:s|ting)?|bitch(?:es|y|ing)?|asshole(?:s)?|cunt(?:s)?|dick(?:s|head|heads)?|bastard(?:s)?)$')
_TOKEN=re.compile(r"[A-Za-zА-Яа-яЁё]+")
_HOMO=str.maketrans({'a':'а','c':'с','e':'е','o':'о','p':'р','x':'х','y':'у','k':'к','b':'в','m':'м','t':'т','h':'н'})


def is_profanity(text: str) -> bool:
    for token in _TOKEN.findall(str(text).casefold()):
        token=token.replace('ё','е')
        if _EN.fullmatch(token):return True
        if re.search('[а-я]',token):
            token=token.translate(_HOMO)
            if _RU.fullmatch(token):return True
    return False


def mask_profanity(text: str) -> str:
    """Replace only profane tokens. Preserve spacing, capitalization of other words and punctuation."""
    return _TOKEN.sub(lambda m:'*'*len(m.group(0)) if is_profanity(m.group(0)) else m.group(0),str(text))

def mask_cues(cues):
    return [{**c,'text':mask_profanity(c.get('text','')),**({'words':[{**w,'text':mask_profanity(w.get('text',''))} for w in c['words']]} if c.get('words') else {})} for c in cues]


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


def detect_mute_ranges(rows, duration: float) -> list[dict]:
    """Mute a short 0.2-second slice at the recognized word midpoint."""
    spans=[]
    for row in rows or []:
        for word in row.get('words') or []:
            if not is_profanity(word.get('word') or word.get('text') or ''):continue
            try:a,b=float(word['start']),float(word['end'])
            except (TypeError,ValueError,KeyError):continue
            if not math.isfinite(a+b) or b<=a:continue
            center=(a+b)*.5
            spans.append({'start':center-.1,'end':center+.1})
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
    return f"asendcmd=filename='{_ffmpeg_filter_path(path)}',volume@clippermute=1"


def build_mute_command(source: Path, output: Path, command_file: Path) -> list[str]:
    # Copy the existing video bitstream verbatim; encode only the audio.
    return ['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error','-i',str(source),
            '-map','0:v:0','-map','0:a:0','-c:v','copy','-af',mute_filter(command_file),
            '-c:a','aac','-b:a','192k','-movflags','+faststart','-progress','pipe:1','-nostats',str(output)]
