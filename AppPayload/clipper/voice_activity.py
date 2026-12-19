"""Cheap speech-local measurements from the PCM already decoded for Whisper.

The soundtrack may contain gameplay and several voices. Periodicity is only
corroborating evidence. No speaker identity or emotion label is inferred.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from statistics import median

# Repeated syllables only. Avoid treating fragments of ordinary words as laughter.
_LAUGH=re.compile(r'(?:\b(?:а?ха(?:[ -]?ха)*х|а?ха(?:[ -]?ха)+|хе(?:[ -]?хе)+х?|хи(?:[ -]?хи)+х?|(?:he|ha){3,})\b|\[(?:смех|laughter)\])',re.I)
_SENTENCES=re.compile(r'(?<=[.!?…])\s+(?=[А-ЯЁA-Z0-9])')


def _pitch(np,frames,rate):
    """Estimate F0 on a few 40 ms frames per second, rejecting weak peaks."""
    # Average adjacent samples before downsampling 16 kHz to 8 kHz.
    frames=frames.reshape(len(frames),-1,2).mean(axis=2)
    frames-=frames.mean(axis=1,keepdims=True)
    size=frames.shape[1]
    rate=rate/2
    low,high=round(rate/420),round(rate/78)
    spec=np.fft.rfft(frames,n=2*size,axis=1)
    corr=np.fft.irfft(spec*spec.conjugate(),n=2*size,axis=1)[:,:high+2]
    corr/=np.maximum(corr[:,:1],1e-8)
    peaks=(corr[:,1:-1]>=corr[:,2:]) & (corr[:,1:-1]>corr[:,:-2])
    peaks[:,:low-1]=False
    strengths=np.where(peaks,corr[:,1:-1],0.)
    best=strengths.max(axis=1,keepdims=True)
    lags=(strengths>=np.maximum(.52,best*.86)).argmax(axis=1)+1
    return np.where(best[:,0]>=.52,rate/lags,0.)


def _phrases(row,energy):
    """Use a measured pause to separate sentences in a coarse ASR row.

    Only accept unambiguous two-sentence breaks inside the segment. Never
    synthesize per-word timings or override an existing alignment.
    """
    a,b=row['start'],row['end']
    if row.get('words') or b-a<3:return [row]
    parts=_SENTENCES.split(row['text'])
    if len(parts)!=2:return [row]
    first,last=math.ceil(a*25),min(len(energy),int(b*25))
    if last-first<30:return [row]
    threshold=min(-38.,float(energy[first:last].max())-18)
    runs=[]
    begin=None
    for k in range(first,last+1):
        if k<last and energy[k]<threshold:
            if begin is None:begin=k
        elif begin is not None:
            if k-begin>=8 and begin-first>=10 and last-k>=10:
                runs.append((begin/25,k/25))
            begin=None
    if len(runs)!=1:return [row]
    x,y=runs[0]
    fraction=len(parts[0])/max(1,len(row['text']))
    if abs(((x+y)/2-a)/(b-a)-fraction)>.18:return [row]
    return [{**row,'end':x,'text':parts[0]},{**row,'start':y,'text':parts[1]}]


def measure_voice(rows,samples,sample_rate):
    """Store five compact numbers per utterance. Do not retain decoded audio."""
    if not rows or sample_rate!=16000 or len(samples)<640:return rows
    import numpy as np
    width=sample_rate//25
    blocks=samples[:len(samples)//width*width].reshape(-1,width)
    energy=10*np.log10(np.maximum(1e-10,(blocks*blocks).mean(axis=1)))
    phrases=[piece for row in rows for piece in _phrases(row,energy)]
    positions=[]
    spans=[]
    for row in phrases:
        a=max(0,int(row['start']*25))
        b=min(len(blocks),math.ceil(row['end']*25))
        pos=len(positions)
        # Bound both work and memory even on malformed long segments.
        for i in range(a,b,max(5,math.ceil((b-a)/48))):
            if energy[i]>-48:positions.append(i)
        spans.append((a,b,pos,len(positions)))
    if not positions:return rows
    pitches=_pitch(np,blocks[positions],sample_rate)
    for row,(a,b,first,last) in zip(phrases,spans):
        if b-a<2:continue
        voiced=pitches[first:last]
        voiced=voiced[voiced>0]
        pitch=round(float(np.median(voiced))) if len(voiced)>=2 else 0
        span=energy[a:b]
        # A sustained crest is less sensitive to a single gunshot/click.
        loud=np.minimum(span[1:],span[:-1])
        peak=int(loud.argmax())
        level=round(float(loud[peak]))
        bursts=np.flatnonzero((span[1:]>level-8)&(span[:-1]<=level-8))
        pulses=int(np.count_nonzero((np.diff(bursts)>=2)&(np.diff(bursts)<=8)))
        # Offset is relative to the utterance, so VOD range shifts are free.
        offset=max(0.,(a+peak+1)/25-row['start'])
        row['prosody']=[level,pitch,min(9,pulses),round(offset,3),round(float(np.median(span)))]
    return phrases


def _unit(x):
    return max(0.,min(1.,x))


def reaction_points(rows,levels):
    """Compare speech with neighbouring minutes, not with one global dB threshold."""
    groups=defaultdict(list)
    measured=[]
    for row in rows:
        try:a,b=float(row['start']),float(row['end'])
        except (KeyError,TypeError,ValueError):continue
        text=str(row.get('text') or '')
        if not math.isfinite(a+b) or a<0 or b<=a or not text:continue
        tempo=len(re.findall(r'\w+',text))/max(1.,b-a)
        values=row.get('prosody')
        if values:
            level,pitch,pulses,peak,body=values
        else:
            # Older PCM caches have only RMS levels. Avoid another Whisper run.
            span=levels[max(0,int(a)):math.ceil(b)]
            level=max(span,default=-100.)
            pitch=pulses=0
            body=median(span) if span else -100.
            peak=(b-a)*.5
        section=int(a//60)
        groups[section].append((level,pitch,tempo))
        measured.append((a,b,section,level,pitch,tempo,pulses,peak,body,text))
    baseline={}
    for minute in list(groups):
        local=[v for m in (minute-1,minute,minute+1) for v in groups.get(m,())]
        db=[l for l,_,_ in local if l>-55]
        hz=[h for _,h,_ in local if h]
        pace=[p for _,_,p in local if p>0]
        baseline[minute]=(median(db) if len(db)>=4 else None,
                          median(hz) if len(hz)>=4 else None,
                          median(pace) if len(pace)>=4 else None)
    points=[]
    for i,(a,b,section,level,pitch,tempo,pulses,peak,body,text) in enumerate(measured):
        db,hz,pace=baseline[section]
        volume=_unit((level-db-3)/10) if db is not None and body>level-18 else 0.
        rise=_unit((12*math.log2(pitch/hz)-2)/6) if pitch and hz else 0.
        speed=_unit((tempo/pace-1.15)/.85) if pace and b-a>=.7 else 0.
        laugh=bool(_LAUGH.search(text))
        rhythm=_unit(pulses/4) if pulses>=2 and pitch and b-a<3.6 else 0.
        next_start=measured[i+1][0] if i+1<len(measured) else len(levels)
        silence=levels[math.ceil(b):min(int(next_start),math.ceil(b)+2)]
        stop=bool(silence and level>-40 and max(silence)<min(-36,level-15))
        voice=max(.78 if laugh else 0.,.37*volume+.36*rise+.23*speed+
                  .16*rhythm+.13*stop+.12*(rise>.4 and volume>.35))
        if voice<.24:continue
        tags=[name for flag,name in ((laugh,'laugh'),(volume>.5 and rise>.3,'shout'),
              (rise>.4,'pitch'),(speed>.4,'pace'),(stop,'pause'),(rhythm>.4,'pulses')) if flag]
        if tags:points.append((min(b,a+peak),round(_unit(voice),3),tags))
    return sorted(points,key=lambda p:p[0])
