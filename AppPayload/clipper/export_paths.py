"""Portable export names; never replace a previously exported video."""
from __future__ import annotations
import re
from pathlib import Path

_RESERVED=re.compile(r'^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)',re.I)

def export_name(value,default='Монтаж'):
    if not isinstance(value,str):raise ValueError('Имя файла должно быть текстом.')
    stem=re.sub(r'\.mp4$','',value.strip(),flags=re.I).strip()
    if not stem:stem=default
    stem=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',stem).strip(' .')[:100].rstrip(' .')
    if not stem:stem='Монтаж'
    if _RESERVED.match(stem):stem='_'+stem
    return stem

def reserve_output(folder:Path,name:str)->Path:
    """Exclusive reservation. Existing MP4/SRT/report names are never overwritten."""
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    stem=export_name(name)
    existing={p.name.casefold() for p in folder.iterdir()}
    for i in range(1,10001):
        base=stem if i==1 else f'{stem} ({i})'
        if any((base+s).casefold() in existing for s in ('.mp4','.srt','.report.json','.censor.json')):continue
        p=folder/(base+'.mp4')
        try:
            with p.open('xb'):pass
            return p
        except FileExistsError:continue
    raise RuntimeError('Слишком много файлов с таким названием.')
