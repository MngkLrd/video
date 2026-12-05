"""Monotonic timebase and MP4 concatenation boundary verification.

Timing ledgers catch missing/duplicated *logical* audio intervals; they cannot
prove exact seek alignment against an external HLS server. Actual alignment
requires comparison against timestamped reference media.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import math
import shutil
from pathlib import Path

@dataclass
class TimebaseLedger:
    last_end:float
    segments:list[dict]=field(default_factory=list)

    def record(self,start:float,end:float,actual_samples:int,sample_rate:int=16000)->dict:
        if not all(math.isfinite(v) for v in (start,end)) or abs(start-self.last_end)>.005:
            raise ValueError('Audio timeline has an overlap or gap')
        seconds=actual_samples/sample_rate
        if actual_samples<=0 or abs(seconds-(end-start))>.003:
            raise ValueError('Decoded audio duration differs from committed timeline')
        data={'start':round(start,4),'end':round(end,4),'samples':actual_samples}
        self.segments.append(data);self.last_end=end
        return data
from . import process as subprocess



def verify_join_decoding(video:Path,part_durations:list[float],*,max_checks:int=10,ffmpeg='ffmpeg')->dict:
    """Decode across join points. Detects corrupt concatenations, not semantic cuts.

    Only sampled joins tested; do not describe it as A/V offset verification.
    """
    if not shutil.which(ffmpeg):raise RuntimeError('FFmpeg missing')
    joins=[];at=0.
    for seconds in part_durations[:-1]:
        if seconds<=0 or not math.isfinite(seconds):raise ValueError('Invalid clip duration')
        at+=seconds;joins.append(at)
    if len(part_durations)>0 and (part_durations[-1]<=0 or not math.isfinite(part_durations[-1])):
        raise ValueError('Invalid clip duration')
    if len(joins)>max_checks:
        positions=sorted(set(round(i*(len(joins)-1)/max(1,max_checks-1)) for i in range(max_checks)))
        joins=[joins[i] for i in positions]
    for t in joins:
        command=[ffmpeg,'-nostdin','-hide_banner','-loglevel','error','-xerror',
                 '-ss',f'{max(0,t-.3):.3f}','-i',str(video),'-t','0.6','-f','null','-']
        result=subprocess.run(command,capture_output=True,text=True,timeout=45)
        if result.returncode:
            raise RuntimeError(f'Concatenation failed to decode near {t:.2f}s: {result.stderr[-250:]}')
    return {'joins_checked':len(joins),'total_joins':max(0,len(part_durations)-1),
            'method':'spot_decode_join_boundaries',
            'limitations':'Checks decode integrity only, not semantic continuity or absolute Twitch seek accuracy'}
