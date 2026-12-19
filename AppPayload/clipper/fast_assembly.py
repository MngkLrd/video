"""One-pass long-form assembly using ffconcat inpoint/outpoint selections.

Unlike `-c copy` for arbitrary ASR cuts, concatdec_select filters discard
pre-roll packets from non-keyframe seeks; video is encoded ONCE for the edit.
Failure or duration mismatch must trigger the conservative legacy pipeline.
"""
from __future__ import annotations
from pathlib import Path
import math
from .core import ASPECTS, output_dimensions


def manifest_text(items:list[tuple[Path,float,float]]) -> str:
    if not items:raise ValueError('Нет отрезков для монтажа.')
    out=['ffconcat version 1.0\n']
    for path,start,end in items:
        if not all(math.isfinite(v) for v in (start,end)) or start<0 or end-start<1 or end-start>600:
            raise ValueError('Длительность фрагмента: 1–600 секунд.')
        if not Path(path).is_file():raise ValueError('Файл исходной сцены недоступен.')
        quoted=Path(path).resolve().as_posix().replace("'", "'\\''")
        out.extend([f"file '{quoted}'\n",f'inpoint {start:.6f}\n',f'outpoint {end:.6f}\n',
                    f'duration {end-start:.6f}\n'])
    return ''.join(out)


def onepass_command(manifest:Path, dest:Path, aspect:str, framing:str, quality:str,
                    has_audio:bool=True, *, resolution:int=720,picture=None,source_size=None,duration=None)->list[str]:
    if aspect not in ASPECTS or framing not in {'contain','crop'} or quality not in {'fast','balanced','high'}:
        raise ValueError('Недопустимый профиль монтажа.')
    w,h=output_dimensions(aspect,resolution)
    if framing=='contain':
        frame=f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2'
    else:
        frame=f'scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={w}:{h}'
    vf=f'select=concatdec_select,fps=30,setpts=N/(30*TB),{frame},setsar=1,format=yuv420p'
    preset,crf={'fast':('veryfast','24'),'balanced':('medium','21'),'high':('slow','18')}[quality]
    cmd=['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error',
         '-copyts','-f','concat','-safe','0','-segment_time_metadata','1','-i',str(manifest),
         '-map','0:v:0','-vf',vf,'-c:v','libx264','-preset',preset,'-crf',crf,'-pix_fmt','yuv420p',
         '-r','30']
    if picture is not None:
        from .production_picture import picture_graph
        graph=picture_graph(w,h,framing,picture,source_size=source_size,prefix='select=concatdec_select,fps=30,setpts=N/(30*TB)')
        i=cmd.index('-vf');cmd[i:i+2]=['-filter_complex_threads','2','-filter_complex',graph]
        cmd[cmd.index('0:v:0')]='[v]'
    if has_audio:
        # Some AAC decoders lose the concat segment metadata. Trim negative
        # pre-roll and overlapping timestamps before flattening the clock.
        cmd+=['-map','0:a:0','-af','aselect=concatdec_select,aresample=48000:async=1:first_pts=0:min_hard_comp=0.001,asetpts=N/SR/TB,loudnorm=I=-16:TP=-1.5:LRA=11',
              '-c:a','aac','-b:a','160k','-ar','48000']
    else:cmd+=['-an']
    if duration is not None:
        if not math.isfinite(duration) or duration<=0:raise ValueError('Некорректная длина сборки.')
        cmd+=['-t',f'{duration:.6f}']
    cmd+=['-movflags','+faststart','-progress','pipe:1','-nostats',str(dest)]
    return cmd
