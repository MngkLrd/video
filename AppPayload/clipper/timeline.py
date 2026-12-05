"""Non-destructive editable timeline: ordered clips, precise trims, transitions.

A timeline edits one local video at a time (including completed clip exports).
For longer edits fade-through-black is available without expensive N-way xfade.
"""
from __future__ import annotations
import math
from pathlib import Path
from .core import ASPECTS

TRANSITIONS={'cut','fade','slideleft','wipeleft'}

def validate_timeline(options: dict, duration: float) -> dict:
    aspect=options.get('aspect','16:9')
    framing=options.get('framing','contain')
    quality=options.get('quality','fast')
    if aspect not in ASPECTS or framing not in {'contain','crop','blur_background'} or quality not in {'fast','balanced','high'}:
        raise ValueError('Недопустимый профиль таймлайна.')
    incoming=options.get('clips')
    if not isinstance(incoming,list) or not 1<=len(incoming)<=150:
        raise ValueError('Нужно добавить 1–150 фрагментов на таймлайн.')
    clips=[]
    for idx,item in enumerate(incoming):
        if not isinstance(item,dict):raise ValueError('Неверные данные сцены.')
        try: start=float(item['start']);end=float(item['end'])
        except (TypeError,KeyError,ValueError):raise ValueError('Укажите начало и конец каждой сцены.')
        if not math.isfinite(start+end) or start<0 or end-start<1 or end>duration+.15 or end-start>600:
            raise ValueError(f'Сцена {idx+1}: отрезок 1–600 секунд в пределах исходного файла.')
        transition=item.get('transition','cut') if idx else 'cut'
        if transition not in TRANSITIONS:raise ValueError('Неизвестный переход.')
        try: t=float(item.get('transition_seconds',.35))
        except (ValueError,TypeError):raise ValueError('Некорректная продолжительность перехода.')
        if not math.isfinite(t) or not .1<=t<=1.5:raise ValueError('Переход должен длиться 0.1–1.5 секунды.')
        if transition!='cut' and t>=.45*min(end-start,clips[-1]['end']-clips[-1]['start']):
            raise ValueError('Переход слишком длинный для соседних сцен.')
        blur=item.get('blur')
        if blur is not None:
            if not isinstance(blur,dict):raise ValueError('Некорректный блюр сцены.')
            try: b={k:float(blur[k]) for k in ('x','y','w','h')}
            except (ValueError,KeyError,TypeError):raise ValueError('Неверные координаты блюра.')
            if not all(math.isfinite(v) for v in b.values()) or not (0<=b['x']<1 and 0<=b['y']<1 and
                    .01<=b['w']<=1 and .01<=b['h']<=1 and b['x']+b['w']<=1.00001 and b['y']+b['h']<=1.00001):
                raise ValueError('Блюр вне кадра.')
            blur=b
        raw_keys=item.get('blur_keyframes') or []
        if not isinstance(raw_keys,list) or len(raw_keys)>100:
            raise ValueError('Трекинг размытия ограничен 100 ключевыми кадрами.')
        keys=[]
        for key in raw_keys:
            if not isinstance(key,dict):raise ValueError('Некорректный ключевой кадр размытия.')
            try:
                point={name:float(key[name]) for name in ('t','x','y','w','h')}
            except (TypeError,KeyError,ValueError):raise ValueError('Неверные данные ключевого кадра.')
            if not all(math.isfinite(v) for v in point.values()) or point['t']<0 or point['t']>end-start+.05:
                raise ValueError('Ключевой кадр размытия вне выбранной сцены.')
            if not (0<=point['x']<1 and 0<=point['y']<1 and .01<=point['w']<=1 and .01<=point['h']<=1
                    and point['x']+point['w']<=1.00001 and point['y']+point['h']<=1.00001):
                raise ValueError('Область размытия выходит за пределы кадра.')
            keys.append(point)
        keys.sort(key=lambda k:k['t'])
        if keys:
            first=keys[0]
            if any(abs(k['w']-first['w'])>.015 or abs(k['h']-first['h'])>.015 for k in keys[1:]):
                raise ValueError('Размер рамки трекинга должен оставаться одинаковым.')
            blur=None
        try:
            scale=float(item.get('scale',1.0));position_x=float(item.get('position_x',0.0));position_y=float(item.get('position_y',0.0))
            blur_strength=int(round(float(item.get('blur_strength',18))))
        except (TypeError,ValueError):raise ValueError('Некорректная трансформация или сила размытия сцены.')
        if not all(math.isfinite(v) for v in (scale,position_x,position_y)) or not .5<=scale<=2.5 or not -.5<=position_x<=.5 or not -.5<=position_y<=.5:
            raise ValueError('Масштаб сцены должен быть 50–250%, смещение — от -50% до +50%.')
        blur_strength=max(1,min(40,blur_strength))
        clips.append({'start':round(start,3),'end':round(end,3),'title':str(item.get('title','Сцена'))[:100],
                      'transition':transition,'transition_seconds':round(t,3),'blur':blur,
                      'blur_keyframes':keys,'mirror':bool(item.get('mirror',False)),
                      'scale':scale,'position_x':position_x,'position_y':position_y,'blur_strength':blur_strength})
    # xfade joins use simultaneous decoder graphs and are intentionally capped.
    if len(clips)>24 and any(c['transition'] in {'slideleft','wipeleft'} for c in clips):
        raise ValueError('Анимированные сдвиги/шторки поддерживаются до 24 сцен. Для длинного ролика используйте затемнение.')
    total=sum(c['end']-c['start'] for c in clips)
    if total>14400:raise ValueError('Монтаж ограничен 4 часами.')
    return {'clips':clips,'aspect':aspect,'framing':framing,'quality':quality,'mirror':bool(options.get('mirror',False)),'duration_before_transitions':round(total,3)}


def timeline_total(clips: list[dict]) -> float:
    return round(sum(c['end']-c['start'] for c in clips)-sum(
        c['transition_seconds'] for c in clips[1:] if c['transition']!='cut'),3)


def concat_manifest(parts: list[Path]) -> str:
    """Correct escaping for FFmpeg concat demuxer, including apostrophes."""
    lines=[]
    for p in parts:
        s=p.resolve().as_posix().replace("'", "'\\''")
        lines.append("file '"+s+"'\n")
    return ''.join(lines)


def xfade_command(parts: list[Path], clips: list[dict], output: Path,
                  durations: list[float], *, has_audio: bool, quality='fast') -> list[str]:
    """Join <=24 normalized CFR media with actual xfade animation and audio fades.

    'cut' inside mixed animated sequences uses a one-frame xfade rather than a
    hard concat, so that a single coherent filtergraph handles all boundaries.
    """
    if len(parts)!=len(clips) or len(parts)!=len(durations) or not 2<=len(parts)<=24:
        raise ValueError('Для анимированного перехода требуется 2–24 сцены.')
    filters=[]
    for i in range(len(parts)):
        filters.append(f'[{i}:v]fps=30,settb=AVTB,format=yuv420p[v{i}]')
        if has_audio:filters.append(f'[{i}:a]aresample=48000,asetpts=PTS-STARTPTS[a{i}]')
    current_v='v0';current_a='a0';cum=float(durations[0])
    for i in range(1,len(parts)):
        tr=clips[i]['transition'];length=clips[i]['transition_seconds'] if tr!='cut' else 1/30.
        name={'cut':'fade','fade':'fade','slideleft':'slideleft','wipeleft':'wipeleft'}[tr]
        off=max(0,cum-length)
        filters.append(f'[{current_v}][v{i}]xfade=transition={name}:duration={length:.5f}:offset={off:.5f}[x{i}]')
        current_v=f'x{i}'
        if has_audio:
            filters.append(f'[{current_a}][a{i}]acrossfade=d={length:.5f}:c1=tri:c2=tri[z{i}]')
            current_a=f'z{i}'
        cum=cum+durations[i]-length
    preset,crf={'fast':('veryfast','24'),'balanced':('medium','21'),'high':('slow','18')}[quality]
    command=['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error']
    for p in parts:command+=['-i',str(p)]
    command+=['-filter_complex',';'.join(filters),'-map',f'[{current_v}]']
    if has_audio:command+=['-map',f'[{current_a}]','-c:a','aac','-b:a','160k']
    else:command+=['-an']
    command+=['-c:v','libx264','-preset',preset,'-crf',crf,'-pix_fmt','yuv420p','-movflags','+faststart',str(output)]
    return command
