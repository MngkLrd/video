"""Temporary HQ segment cache shared by long videos and Shorts.

Combine overlapping time ranges before downloading; reuse the downloaded file
for every export. No long-term disk accumulation: parent tempdir owns files.
"""
from __future__ import annotations
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class SegmentRange:
    start: float
    end: float

    @property
    def seconds(self):return self.end-self.start


def merged_ranges(scenes: list[dict], max_seconds: float = 600.) -> list[SegmentRange]:
    intervals=[]
    for s in scenes:
        a=float(s['start']);b=float(s['end'])
        if not all(isfinite(t) for t in (a,b)) or a<0 or b-a<3 or b-a>max_seconds:
            raise ValueError('Invalid HQ time range')
        intervals.append((a,b))
    if not intervals:return []
    result=[]
    for start,end in sorted(intervals):
        if result and start <= result[-1][1]+.05 and end-result[-1][0]<=max_seconds:
            result[-1]=(result[-1][0],max(end,result[-1][1]))
        else:result.append((start,end))
    return [SegmentRange(round(a,3),round(b,3)) for a,b in result]


def covering_range(ranges: list[SegmentRange], start: float, end: float) -> tuple[int,SegmentRange]:
    for i,r in enumerate(ranges):
        if r.start-.02<=start and end<=r.end+.02:return i,r
    raise ValueError('No HQ source covers the selected scene')
