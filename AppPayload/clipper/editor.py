"""Non-destructive clip editor: trim, output framing, mirror and tracked blur."""
from __future__ import annotations
import math
from pathlib import Path
from .core import ASPECTS, probe_video


def _finite_number(value, message='Некорректное числовое значение редактора.'):
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise ValueError(message)
    if not math.isfinite(result):
        raise ValueError('Числа должны быть конечными.')
    return result


def _validate_blur_rect(raw_blur):
    if not isinstance(raw_blur, dict):
        raise ValueError('Некорректная область размытия.')
    coords = {k: _finite_number(raw_blur.get(k)) for k in ('x', 'y', 'w', 'h')}
    if not (0 <= coords['x'] < 1 and 0 <= coords['y'] < 1 and
            .01 <= coords['w'] <= 1 and .01 <= coords['h'] <= 1 and
            coords['x'] + coords['w'] <= 1.00001 and
            coords['y'] + coords['h'] <= 1.00001):
        raise ValueError('Область размытия должна находиться внутри итогового кадра.')
    return coords


def validate_edit(opts: dict, input_duration: float) -> dict:
    start = _finite_number(opts.get('start', 0))
    end = _finite_number(opts.get('end', input_duration))
    clip_duration = end - start
    if start < 0 or clip_duration < 1 or clip_duration > 14400 or end > input_duration + .1:
        raise ValueError('Длительность монтажа от 1 секунды до 4 часов и внутри исходника.')

    aspect = opts.get('aspect', '16:9')
    if aspect not in ASPECTS:
        raise ValueError('Недопустимое соотношение сторон.')
    framing = opts.get('framing', 'contain')
    if framing not in {'contain', 'crop', 'blur_background'}:
        raise ValueError('Недопустимый способ заполнения кадра.')

    raw_blur = opts.get('blur')
    blur = _validate_blur_rect(raw_blur) if raw_blur is not None else None
    raw_keys = opts.get('blur_keyframes') or []
    if not isinstance(raw_keys, list) or len(raw_keys) > 100:
        raise ValueError('Трекинг размытия ограничен 100 ключевыми кадрами.')
    keyframes = []
    for item in raw_keys:
        if not isinstance(item, dict):
            raise ValueError('Некорректный ключевой кадр размытия.')
        t = _finite_number(item.get('t'), 'Укажи время ключевого кадра.')
        if t < 0 or t > clip_duration + .05:
            raise ValueError('Ключевой кадр размытия находится за пределами выбранного отрезка.')
        rect = _validate_blur_rect(item)
        keyframes.append({'t': round(t, 3), **rect})
    keyframes.sort(key=lambda item: item['t'])
    deduped = []
    for item in keyframes:
        if deduped and abs(item['t'] - deduped[-1]['t']) < .02:
            deduped[-1] = item
        else:
            deduped.append(item)
    keyframes = deduped
    if keyframes:
        first = keyframes[0]
        for item in keyframes[1:]:
            if abs(item['w'] - first['w']) > .015 or abs(item['h'] - first['h']) > .015:
                raise ValueError('Для трекинга размер рамки должен оставаться одинаковым. Меняй её положение между ключевыми кадрами.')
        blur = None
    elif blur is not None:
        keyframes = [{'t': 0.0, **blur}]

    from .project import _normalise_effect, fps_pair
    fps = fps_pair(opts.get('fps', '30'))
    raw_masks = opts.get('masks') or []
    if not isinstance(raw_masks, list) or len(raw_masks) > 16:
        raise ValueError('Для клипа допускается не более 16 масок.')
    masks = [_normalise_effect(item, clip_duration, fps) for item in raw_masks]
    if not masks and keyframes:
        first = keyframes[0]
        masks = [_normalise_effect({'effect':'blur','shape':'rect',**first,
            'strength':opts.get('blur_strength',18),'feather':0,
            'keyframes':[{'t':item['t'],'x':item['x'],'y':item['y'],'w':item['w'],'h':item['h']} for item in keyframes]}, clip_duration, fps)]
    elif not masks and blur is not None:
        masks = [_normalise_effect({'effect':'blur','shape':'rect',**blur,
            'strength':opts.get('blur_strength',18),'feather':0}, clip_duration, fps)]

    try:
        blur_strength = int(round(_finite_number(opts.get('blur_strength', 18))))
    except (TypeError, ValueError):
        blur_strength = 18
    blur_strength = max(1, min(40, blur_strength))
    scale = _finite_number(opts.get('scale', 1.0), 'Некорректный масштаб кадра.')
    position_x = _finite_number(opts.get('position_x', 0.0), 'Некорректное положение по горизонтали.')
    position_y = _finite_number(opts.get('position_y', 0.0), 'Некорректное положение по вертикали.')
    if not .5 <= scale <= 2.5:
        raise ValueError('Масштаб кадра должен быть от 50% до 250%.')
    if not -.5 <= position_x <= .5 or not -.5 <= position_y <= .5:
        raise ValueError('Смещение кадра должно находиться в диапазоне от -50% до +50%.')
    quality = opts.get('quality', 'balanced')
    if quality not in {'fast', 'balanced', 'high'}:
        quality = 'balanced'

    return {
        'start': round(start, 3), 'end': round(end, 3),
        'aspect': aspect, 'framing': framing,
        'blur': blur, 'blur_keyframes': keyframes,
        'blur_strength': blur_strength,
        'mirror': bool(opts.get('mirror', False)),
        'scale': scale, 'position_x': position_x, 'position_y': position_y,
        'quality': quality, 'masks': masks, 'fps': {'num':fps[0],'den':fps[1]},
    }


def _position_expression(keyframes, dimension, size, axis):
    """Build a frame-time expression for the top-left of a fixed-size blur box."""
    positions = []
    for item in keyframes:
        px = int(round(float(item[axis]) * dimension / 2) * 2)
        px = max(0, min(dimension - size, px))
        positions.append((float(item['t']), px))
    if len(positions) == 1:
        return str(positions[0][1])
    expr = str(positions[-1][1])
    for index in range(len(positions) - 2, -1, -1):
        t0, p0 = positions[index]
        t1, p1 = positions[index + 1]
        if t1 <= t0:
            continue
        interpolation = f"({p0}+({p1}-{p0})*(t-{t0:.3f})/{(t1-t0):.3f})"
        expr = f"if(lt(t,{t1:.3f}),{interpolation},{expr})"
    first_t, first_p = positions[0]
    if first_t > 0:
        expr = f"if(lt(t,{first_t:.3f}),{first_p},{expr})"
    return expr


def edit_command(source: Path, target: Path, opts: dict, *, ffmpeg='ffmpeg') -> list[str]:
    meta = probe_video(source)
    v = validate_edit(opts, meta['duration'])
    width, height = ASPECTS[v['aspect']]
    scale = float(v['scale'])
    fps_text = f"{v['fps']['num']}/{v['fps']['den']}"
    offset_x = float(v['position_x'])
    offset_y = float(v['position_y'])

    filters = []
    source_label = 'src'
    if v['mirror']:
        filters.append('[0:v]hflip[src]')
    else:
        filters.append('[0:v]null[src]')

    if v['framing'] == 'blur_background':
        filters.append(f'[{source_label}]split=2[bg][fg]')
        filters.append(
            f'[bg]scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2,'
            f'crop={width}:{height},boxblur=24:2,eq=brightness=-0.16:saturation=0.82[bgfill]'
        )
        filters.append(
            f'[fg]scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
            f"scale=trunc(iw*{scale:.5f}/2)*2:trunc(ih*{scale:.5f}/2)*2,format=rgba[fgfit]"
        )
        filters.append(
            f"[bgfill][fgfit]overlay=x='(W-w)/2+({offset_x:.5f})*W':"
            f"y='(H-h)/2+({offset_y:.5f})*H':shortest=1:format=auto,setsar=1[base]"
        )
    else:
        ratio_mode = 'increase' if v['framing'] == 'crop' else 'decrease'
        filters.append(
            f'[{source_label}]scale={width}:{height}:force_original_aspect_ratio={ratio_mode}:'
            f'force_divisible_by=2,scale=trunc(iw*{scale:.5f}/2)*2:trunc(ih*{scale:.5f}/2)*2,format=rgba[fgfit]'
        )
        filters.append(f'color=c=black:s={width}x{height}:r={fps_text}[canvas]')
        filters.append(
            f"[canvas][fgfit]overlay=x='(W-w)/2+({offset_x:.5f})*W':"
            f"y='(H-h)/2+({offset_y:.5f})*H':shortest=1,setsar=1[base]"
        )

    current = 'base'
    from .project_render import _append_mask
    clip_duration = v['end'] - v['start']
    mask_index = 0
    for mask in v.get('masks', []):
        current = _append_mask(filters, current, mask, width, height, fps_text, clip_duration, mask_index)
        mask_index += 1
    filters.append(f'[{current}]null[finalv]')
    current = 'finalv'

    cmd = [
        ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error',
        '-ss', str(v['start']), '-i', str(source), '-t', str(v['end'] - v['start']),
        '-filter_complex', ';'.join(filters), '-map', f'[{current}]'
    ]
    if meta['audio']:
        cmd += ['-map', '0:a:0', '-c:a', 'aac', '-b:a', '160k', '-ar', '48000']
    else:
        cmd += ['-an']
    preset, crf = {'fast': ('veryfast', '24'), 'balanced': ('medium', '21'), 'high': ('slow', '18')}[v['quality']]
    cmd += [
        '-r', fps_text, '-fps_mode', 'cfr', '-c:v', 'libx264', '-preset', preset, '-crf', crf, '-threads', '4',
        '-pix_fmt', 'yuv420p', '-video_track_timescale', '120000', '-movflags', '+faststart',
        '-progress', 'pipe:1', '-nostats', str(target)
    ]
    return cmd
