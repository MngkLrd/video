"""Shared quick-production picture composition.

Only the foreground receives the subtle gray veil. The background is a
zoomed, blurred copy and remains independent. Audio/subtitle stages are
outside the picture graph.
"""
from __future__ import annotations
import math


def visual_options(obj):
    mirror=obj.get('mirror',False)
    if type(mirror) is not bool:raise ValueError('Некорректная настройка отражения.')
    gray=obj.get('gray_tint',0)
    if type(gray) not in (int,float) or not math.isfinite(gray) or not 0<=gray<=10:
        raise ValueError('Серый эффект: от 0 до 10%.')
    return {'mirror':mirror,'gray_tint':round(float(gray),2)}


def gray_filter(value):
    """Suffix for the foreground only, not a grayscale conversion."""
    if value<=0:return ''
    # Blend each plane exactly once. A translucent drawbox on subsampled
    # chroma can apply opacity multiple times and visibly desaturate the image.
    a=value/100
    expr=f'val*{1-a:.6f}+128*{a:.6f}'
    return f",format=yuv420p,lutyuv=y='{expr}':u='{expr}':v='{expr}'" 


def blur_background_filter(w,h):
    # Render a small version of the background and upscale it after blurring.
    # The foreground stays at native output quality.
    bw,bh=max(32,w//16*2),max(32,h//16*2)
    radius=max(2,min(5,min(bw,bh)//12))
    return (f"crop='max(2,trunc(min(iw,ih*{w}/{h})/2)*2)':'max(2,trunc(min(ih,iw*{h}/{w})/2)*2)',"
            f'scale={bw}:{bh}:flags=bilinear,boxblur={radius}:2,scale={w}:{h}:flags=fast_bilinear,setsar=1')


def picture_graph(w,h,framing,opts,*,source_size=None,prefix=''):
    """FFmpeg labeled graph for production renders, optional concatdec prefix."""
    values=visual_options(opts)
    mirror=',hflip' if values['mirror'] else ''
    gray=gray_filter(values['gray_tint'])
    same=False
    if source_size:
        sw,sh=source_size
        same=bool(sw and sh and sw*h==sh*w)
    base='[0:v:0]'
    graph=[]
    if prefix:
        graph.append(f'{base}{prefix}[picture_source]')
        base='[picture_source]'
    if framing=='contain' and not same:
        graph.extend([f'{base}split=2[picture_bg][picture_fg]',
            f'[picture_bg]{blur_background_filter(w,h)}[picture_blur]',
            f'[picture_fg]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1{gray}[picture_main]',
            f'[picture_blur][picture_main]overlay=(W-w)/2:(H-h)/2:shortest=1{mirror},setsar=1,scale=iw:ih:out_range=tv,format=yuv420p[v]'])
    elif framing=='contain':
        # Same aspect: no extra background generation; no meaningful bands.
        graph.append(f'{base}scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2{gray},'
                     f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2{mirror},setsar=1,scale=iw:ih:out_range=tv,format=yuv420p[v]')
    elif framing=='crop':
        graph.append(f'{base}scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,'
                     f'crop={w}:{h}{gray}{mirror},setsar=1,scale=iw:ih:out_range=tv,format=yuv420p[v]')
    else:raise ValueError('Неизвестное кадрирование.')
    return ';'.join(graph)


def apply_picture_graph(cmd,w,h,framing,opts,source_size=None):
    graph=picture_graph(w,h,framing,opts,source_size=source_size)
    idx=cmd.index('-vf')
    cmd[idx:idx+2]=['-filter_complex_threads','2','-filter_complex',graph]
    cmd[cmd.index('0:v:0')]='[v]'
    return cmd
