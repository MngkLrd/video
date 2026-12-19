"""Exact source rectangles and conservative black-edge cleanup for production Shorts.

Manual coordinates are an outer bound: never enlarge or shift outside the
selection. Output scale is independent of source cropping.
"""
from __future__ import annotations

import math
import statistics
import time

REVISION = 3


def pixel_crop(crop, width, height):
    """Round both *edges inward* to chroma-aligned coordinates, not width alone."""
    width,height=int(width),int(height)
    x,y,w,h=(float(crop[k]) for k in ('x','y','w','h'))
    if not all(map(math.isfinite,(x,y,w,h))) or min(x,y)<0 or min(w,h)<=0 or x+w>1.00001 or y+h>1.00001:
        raise ValueError('Вебка должна находиться внутри исходного кадра.')
    # Epsilon compensates only for the binary representation of an exact edge.
    left=max(0,math.ceil((x*width-1e-7)/2)*2)
    top=max(0,math.ceil((y*height-1e-7)/2)*2)
    right=min(width//2*2,math.floor(((x+w)*width+1e-7)/2)*2)
    bottom=min(height//2*2,math.floor(((y+h)*height+1e-7)/2)*2)
    if right-left<16 or bottom-top<16:raise ValueError('Выделенная область вебки слишком мала.')
    return left,top,right-left,bottom-top


def normalized_crop(box, width, height):
    x,y,w,h=box
    return {'x':x/width,'y':y/height,'w':w/width,'h':h/height}


def fit_camera(crop_width,crop_height,width,height,size,max_height_fraction=.28):
    """Preserve the true crop aspect ratio; size is solely a canvas-width cap."""
    margin=max(12,int(width*.025)//2*2)
    max_w=min(int(width*size)//2*2,width-2*margin)
    max_h=int(height*max_height_fraction)//2*2
    ratio=crop_width/max(1,crop_height)
    factor=min(max_w/crop_width,max_h/crop_height)
    cam_w=max(2,int(crop_width*factor)//2*2)
    cam_h=max(2,int(crop_height*factor)//2*2)
    return cam_w,cam_h,margin


def _line_values(frame,w,h,vertical,index):
    # Ignore thin side borders and rounded corners. Flat black bars must cover
    # virtually the entire interior row/column, not merely dark faces or objects.
    extent=h if vertical else w
    trim=max(1,int(extent*.035))
    if extent-2*trim<6:trim=0
    if vertical:return [frame[i*w+index] for i in range(trim,h-trim)]
    return frame[index*w+trim:(index+1)*w-trim]


def _edge_band(frame,w,h,edge):
    vertical=edge in ('left','right')
    n=w if vertical else h
    invert=edge in ('right','bottom')
    def line(i):
        return _line_values(frame,w,h,vertical,n-1-i if invert else i)
    def dark(values):
        if not values:return False
        # Dark and nearly uniform even after video compression and scaling.
        return sum(v<=28 for v in values)>=len(values)*.96 and sum(values)/len(values)<=25
    minimum=max(3,math.ceil(n*.025));maximum=int(n*.34)
    if maximum<minimum:return 0
    # A white decorative perimeter at most 1-2 samples thick is not the band.
    offset=0
    while offset<min(2,max(1,int(n*.015))) and not dark(line(offset)):offset+=1
    if not dark(line(offset)):return 0
    end=offset
    while end<=maximum and dark(line(end)):end+=1
    if not minimum<=end<=maximum or end-offset<minimum:return 0
    after=[line(i) for i in range(end,min(n,end+4))]
    flat=[v for row in after for v in row]
    if not flat or sum(v>=42 for v in flat)<len(flat)*.28:return 0
    return end


def detect_black_insets(frames,w,h):
    """Return consensus (left,top,right,bottom) in sample pixels.

    Require two independently sampled frames with the same near-black edge.
    A transient blank frame, scene fade, dark object or HUD by itself cannot
    shrink the selection. Nonblack HUDs must be excluded by the user, unless
    the underlying blank band is corroborated at other times.
    """
    valid=[f for f in frames if len(f)==w*h]
    if len(valid)<2:return (0,0,0,0)
    out=[]
    for edge,n in (('left',w),('top',h),('right',w),('bottom',h)):
        votes=[v for f in valid if (v:=_edge_band(f,w,h,edge))]
        tolerance=max(2,round(n*.025))
        teams=[[x for x in votes if abs(x-v)<=tolerance] for v in votes]
        group=max(teams,key=lambda x:(len(x),-statistics.median(x)),default=[])
        # Trim no more than the smallest corroborated depth, so a bright row
        # of the actual camera isn't included in the removal.
        out.append(min(group) if len(group)>=2 else 0)
    l,t,r,b=out
    if w-l-r<w*.58:l=r=0
    if h-t-b<h*.58:t=b=0
    return l,t,r,b


def cleanup_camera_crop(input_file, start, end, source_meta, crop, *, cancelled=lambda:False, status=None, ffmpeg='ffmpeg'):
    """Sample only the already selected clip, bounded by 16 seconds wall time.

    No original frame is written to disk; the capture helper stores only a
    small temporary grayscale sample. Failure retains the precise user crop.
    """
    from .supervision import capture
    import subprocess
    width,height=int(source_meta['width']),int(source_meta['height'])
    outer=pixel_crop(crop,width,height)
    x,y,cw,ch=outer
    scale=min(1.,256/cw,180/ch)
    sw=max(16,round(cw*scale));sh=max(16,round(ch*scale))
    length=max(0.,float(end)-float(start))
    samples=[];deadline=time.monotonic()+16
    times=sorted(set(round(float(start)+length*f,3) for f in (.10,.28,.50,.72,.90)))
    # One process, five input seeks. Stack the first grayscale frame from each
    # position vertically, so a failed seek cannot silently shift the sample IDs.
    # Avoid concurrent decoder buffers on very large sources.
    if len(times)>1 and width*height<=1920*1080:
        if cancelled():raise InterruptedError('Анализ вебки отменён.')
        if status:status('Вебка · проверяю границы на пяти кадрах')
        cmd=[ffmpeg,'-hide_banner','-loglevel','error','-nostdin','-filter_complex_threads','2']
        filters=[]
        for i,t in enumerate(times):
            cmd+=['-ss',str(t),'-threads','1','-i',str(input_file)]
            filters.append(f'[{i}:v:0]trim=end_frame=1,setpts=PTS-STARTPTS,crop={cw}:{ch}:{x}:{y},'
                           f'scale={sw}:{sh}:flags=area,format=gray[s{i}]')
        filters.append(''.join(f'[s{i}]' for i in range(len(times)))+f'vstack=inputs={len(times)}:shortest=1[out]')
        cmd+=['-filter_complex',';'.join(filters),'-map','[out]','-frames:v','1','-threads','1',
              '-f','rawvideo','-pix_fmt','gray','pipe:1']
        try:
            result=capture(cmd,timeout=6.,cancelled=cancelled)
            size=sw*sh
            if result.returncode==0 and len(result.stdout)==len(times)*size:
                samples=[result.stdout[i:i+size] for i in range(0,len(result.stdout),size)]
        except InterruptedError:raise
        except (OSError,RuntimeError,subprocess.SubprocessError):pass
    for i,t in enumerate([] if samples else times):
        if cancelled():raise InterruptedError('Анализ вебки отменён.')
        remaining=deadline-time.monotonic()
        if remaining<.8:break
        if status:status(f'Вебка: проверяю пустые полосы {i+1}/{len(times)}')
        try:
            cmd=[ffmpeg,'-hide_banner','-loglevel','error','-nostdin','-ss',str(t),'-i',str(input_file),
                 '-map','0:v:0','-frames:v','1','-an','-sn','-dn','-vf',
                 f'crop={cw}:{ch}:{x}:{y},scale={sw}:{sh}:flags=area,format=gray',
                 '-threads','1','-f','rawvideo','-pix_fmt','gray','pipe:1']
            result=capture(cmd,timeout=min(4.5,remaining),cancelled=cancelled)
            if result.returncode==0 and len(result.stdout)==sw*sh:samples.append(result.stdout)
        except InterruptedError:raise
        except (OSError,RuntimeError,subprocess.SubprocessError):break
    l,t,r,b=detect_black_insets(samples,sw,sh)
    # Round inner edges towards the selected area. No expansion on rounding.
    left=math.ceil(l*cw/sw/2)*2;right=math.ceil(r*cw/sw/2)*2
    top=math.ceil(t*ch/sh/2)*2;bottom=math.ceil(b*ch/sh/2)*2
    inner=(x+left,y+top,cw-left-right,ch-top-bottom)
    if inner[2]<16 or inner[3]<16 or min(inner[2]/cw,inner[3]/ch)<.55:
        inner=outer;left=top=right=bottom=0
    effective=normalized_crop(inner,width,height)
    return effective,{'outer_pixels':list(outer),'effective_pixels':list(inner),
        'trim_pixels':{'left':left,'top':top,'right':right,'bottom':bottom},
        'frames_sampled':len(samples),'trimmed':inner!=outer,'revision':REVISION}
