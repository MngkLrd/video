"""Cut-aware captions: source-time transcript -> output-time SRT."""
from __future__ import annotations
from pathlib import Path
import math
from .creator_tools import build_srt

def remap_captions(words: list[dict], parts: list[dict]) -> list[dict]:
    rows=[]
    cursor=0.
    for part in parts:
        a=float(part['start']);length=float(part['length']);b=a+length
        for word in words:
            try:
                x,y=float(word['start']),float(word['end'])
                text=str(word.get('text') or '').strip()
            except (TypeError,ValueError,KeyError):continue
            if not text or not math.isfinite(x+y) or y<=a or x>=b:continue
            l=max(a,x);r=min(b,y)
            if r-l<.10:continue
            row={'start':round(cursor+l-a,3),'end':round(cursor+r-a,3),'text':text}
            if abs(l-x)<.001 and abs(r-y)<.001 and word.get('words'):
                row['words']=[{**w,'start':round(cursor+float(w['start'])-a,3),'end':round(cursor+float(w['end'])-a,3)} for w in word['words']]
            rows.append(row)
        cursor+=length
    return sorted(rows,key=lambda row:(row['start'],row['end']))

def editable_master(published: Path) -> Path:
    return published.parent/'.editor'/published.name

def captions_text(rows: list[dict]) -> str:
    return build_srt(rows,max_line=24).replace(r'\n','\n')
