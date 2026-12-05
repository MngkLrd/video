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

def audio_filters(raw=None,volume=1):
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
    out.append(f'volume={v*10**(d["gain_db"]/20):.8f}')
    return ','.join(out)

AUTO_VOICE={'gain_db':0,'denoise':'medium','highpass':True,'compress':True,'normalize':True}
