"""Reversible per-clip DSP. One validated filter builder for preview, ASR and export."""
from __future__ import annotations
import math

def normalize_audio_fx(raw=None):
    if raw is None:raw={}
    if not isinstance(raw,dict):raise ValueError('Некорректные настройки звука.')
    try:gain=float(raw.get('gain_db',0))
    except (ValueError,TypeError):raise ValueError('Неверное усиление звука.')
    if not math.isfinite(gain) or not -60<=gain<=12:raise ValueError('Усиление: от −60 до +12 дБ.')
    noise=raw.get('denoise','off')
    if noise not in ('off','light','medium','strong'):raise ValueError('Неизвестный режим шумоподавления.')
    flags={}
    for k in ('highpass','compress','normalize'):
        v=raw.get(k,False)
        if type(v) is not bool:raise ValueError('Некорректный флаг обработки.')
        flags[k]=v
    return {'gain_db':round(gain,2),'denoise':noise,**flags}

def audio_filters(raw=None,volume=1,*,track_db=0,envelope=None,span=None,source_start=0,offset=0):
    """Use fixed allowlisted filter expressions only; no arbitrary filter input."""
    d=normalize_audio_fx(raw)
    v=float(volume)
    if not math.isfinite(v) or not 0<=v<=2:raise ValueError('Неверная громкость.')
    out=[]
    if d['highpass']:out.append('highpass=f=80')
    if d['denoise']!='off':
        # Stationary microphone noise reduction; not source separation.
        nr={'light':6,'medium':12,'strong':20}[d['denoise']]
        out.append(f'afftdn=nr={nr}:nf=-45:tn=1')
    if d['compress']:out.append('acompressor=threshold=0.125:ratio=2.5:attack=15:release=180:makeup=1.3')
    if d['normalize']:out.append('dynaudnorm=f=250:g=7:p=0.9:m=3')
    base=v*10**((d['gain_db']+track_gain_db(track_db))/20)
    # Retain the legacy constant path; optional source-time automation and
    # boundary fades are evaluated after DSP, before timeline delay.
    e=normalize_envelope(envelope,span=span) if span is not None else None
    if e and (e['keyframes'] or e['fade_in'] or e['fade_out']):
        t=f'(max(0,t)+{offset:.8f})'
        db=automation_expression(e['keyframes'],f'({t}+{source_start:.8f})')
        expr=f'min(8,{base:.8f}*pow(10,({db})/20))'
        if e['fade_in']:expr+=f'*min(1,max(0,{t}/{e["fade_in"]:.8f}))'
        if e['fade_out']:expr+=f'*min(1,max(0,({span:.8f}-{t})/{e["fade_out"]:.8f}))'
        out.append("volume='"+expr+"':eval=frame")
    else:out.append(f'volume={min(8,base):.8f}')
    return ','.join(out)

AUTO_VOICE={'gain_db':0,'denoise':'medium','highpass':True,'compress':True,'normalize':True}

def _finite(v, name):
    if isinstance(v,bool):raise ValueError('Некорректный параметр: '+name)
    try:n=float(v)
    except (TypeError,ValueError):raise ValueError('Некорректный параметр: '+name)
    if not math.isfinite(n):raise ValueError('Некорректный параметр: '+name)
    return n

def track_gain_db(value=0):
    db=_finite(value,'громкость дорожки')
    if not -60<=db<=12:raise ValueError('Усиление дорожки: от −60 до +12 дБ.')
    return round(db,2)

def normalize_envelope(raw=None,*,span,source_duration=None):
    """Fade times are clip-local; automation keyframes follow absolute source time."""
    if raw is None:raw={}
    if not isinstance(raw,dict):raise ValueError('Некорректная огибающая громкости.')
    span=_finite(span,'длительность клипа')
    if span<=0:raise ValueError('Недопустимая длительность клипа.')
    fades=[]
    for name in ('fade_in','fade_out'):
        n=_finite(raw.get(name,0),name)
        if not 0<=n<=30:raise ValueError('Плавность: от 0 до 30 секунд.')
        fades.append(min(n,span))
    if sum(fades)>span:
        fades=[n*span/sum(fades) for n in fades]
    points=raw.get('keyframes',[])
    if not isinstance(points,list) or len(points)>32:raise ValueError('Допустимо до 32 ключевых кадров громкости.')
    checked={}
    for point in points:
        if not isinstance(point,dict):raise ValueError('Некорректный ключевой кадр громкости.')
        at=_finite(point.get('source_time'),'таймкод ключевого кадра')
        db=track_gain_db(point.get('db'))
        if at<0 or at>1_000_000 or (source_duration is not None and at>source_duration+.1):
            raise ValueError('Ключевой кадр выходит за пределы источника.')
        checked[round(at,6)]=db
    return {'fade_in':round(fades[0],6),'fade_out':round(fades[1],6),
            'keyframes':[{'source_time':t,'db':db} for t,db in sorted(checked.items())]}

def automation_db(points,source_time):
    if not points:return 0.
    if source_time<=points[0]['source_time']:return points[0]['db']
    for a,b in zip(points,points[1:]):
        if source_time<=b['source_time']:
            f=(source_time-a['source_time'])/(b['source_time']-a['source_time'])
            return a['db']+(b['db']-a['db'])*f
    return points[-1]['db']

def automation_expression(points,time):
    """Bounded expression using a balanced binary tree (max depth ~6)."""
    if not points:return '0'
    def f(n):return f'{n:.8f}'
    segments=[]
    for a,b in zip(points,points[1:]):
        x=a['source_time'];y=b['source_time'];slope=(b['db']-a['db'])/(y-x)
        segments.append((y,f'({f(a["db"])}+{f(slope)}*({time}-{f(x)}))'))
    if not segments:return f(points[0]['db'])
    # Constant before/after range, dB-linear interpolation in each segment.
    segments.insert(0,(points[0]['source_time'],f(points[0]['db'])))
    segments.append((float('inf'),f(points[-1]['db'])))
    def build(items):
        if len(items)==1:return items[0][1]
        k=len(items)//2
        return f'if(lt({time},{f(items[k-1][0])}),{build(items[:k])},{build(items[k:])})'
    return build(segments)

def envelope_gain(raw,span,source_start,local_time):
    d=normalize_envelope(raw,span=span)
    t=max(0,min(span,local_time))
    fade=min(1,t/d['fade_in']) if d['fade_in'] else 1
    if d['fade_out']:fade*=min(1,max(0,(span-t)/d['fade_out']))
    return fade,automation_db(d['keyframes'],source_start+t)
