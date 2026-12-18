"""Frame-accurate multi-track project model.

The project uses a fixed integer media timebase (1/120000 s) and rational
frame rates. Seconds are only a UI/API presentation; persisted edit positions
are integer ticks and frame indices.
"""
from __future__ import annotations

from fractions import Fraction
import math
import re
from typing import Any

TIMEBASE = 120_000
PROJECT_VERSION = 2
FPS_PRESETS: dict[str, tuple[int, int]] = {
    '23.976': (24_000, 1_001),
    '24': (24, 1),
    '25': (25, 1),
    '29.97': (30_000, 1_001),
    '30': (30, 1),
    '50': (50, 1),
    '59.94': (60_000, 1_001),
    '60': (60, 1),
}
TRACK_TYPES = {'video', 'audio', 'effects'}
EFFECT_TYPES = {'blur', 'pixelate', 'solid', 'tint'}
MASK_SHAPES = {'rect', 'ellipse'}


def _finite(value: Any, label: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f'{label}: ожидается число.')
    if not math.isfinite(result):
        raise ValueError(f'{label}: число должно быть конечным.')
    return result


def fps_pair(value: Any = '30') -> tuple[int, int]:
    """Return a supported exact rational frame rate."""
    if isinstance(value, dict):
        try:
            num, den = int(value.get('num')), int(value.get('den', 1))
        except (TypeError, ValueError):
            raise ValueError('Некорректная частота кадров проекта.')
        if den <= 0 or num <= 0:
            raise ValueError('Частота кадров должна быть положительной.')
        pair = (num, den)
    elif isinstance(value, str) and '/' in value:
        try:
            num, den = (int(part) for part in value.split('/', 1))
        except (TypeError, ValueError):
            raise ValueError('Некорректная частота кадров проекта.')
        pair = (num, den)
    else:
        key = str(value if value is not None else '30')
        if key not in FPS_PRESETS:
            try:
                as_float = float(key)
            except ValueError:
                raise ValueError('Поддерживаются 23.976, 24, 25, 29.97, 30, 50, 59.94 и 60 FPS.')
            match = next((label for label, candidate in FPS_PRESETS.items()
                          if abs(as_float - candidate[0] / candidate[1]) < .0005), None)
            if match is None:
                raise ValueError('Поддерживаются 23.976, 24, 25, 29.97, 30, 50, 59.94 и 60 FPS.')
            key = match
        pair = FPS_PRESETS[key]
    if pair not in FPS_PRESETS.values():
        raise ValueError('Поддерживаются 23.976, 24, 25, 29.97, 30, 50, 59.94 и 60 FPS.')
    return pair


def fps_label(pair: tuple[int, int]) -> str:
    for label, candidate in FPS_PRESETS.items():
        if candidate == pair:
            return label
    return f'{pair[0]}/{pair[1]}'


def frame_ticks(pair: tuple[int, int]) -> Fraction:
    return Fraction(TIMEBASE * pair[1], pair[0])


def seconds_to_ticks(seconds: Any) -> int:
    value = _finite(seconds, 'Время') * TIMEBASE
    return math.floor(value + 0.5) if value >= 0 else math.ceil(value - 0.5)


def ticks_to_seconds(ticks: Any) -> float:
    return int(ticks) / TIMEBASE


def _round_fraction(value: Fraction) -> int:
    # Round to nearest integer, with ties away from zero.
    if value < 0:
        return -_round_fraction(-value)
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def snap_ticks_to_frame(ticks: int, pair: tuple[int, int]) -> int:
    """Snap a timebase tick position to the nearest exact frame boundary."""
    step = frame_ticks(pair)
    index = _round_fraction(Fraction(int(ticks), 1) / step)
    return _round_fraction(index * step)


def ticks_to_frame(ticks: int, pair: tuple[int, int]) -> int:
    """Convert timebase ticks to a frame index without floating point drift."""
    return _round_fraction(Fraction(int(ticks), 1) / frame_ticks(pair))


def frame_to_ticks(frame: int, pair: tuple[int, int]) -> int:
    """Convert a frame index to the closest representable media tick."""
    return _round_fraction(int(frame) * frame_ticks(pair))


def _normalise_effect(raw: Any, duration_seconds: float, fps: tuple[int, int]) -> dict:
    if not isinstance(raw, dict):
        raise ValueError('Некорректная маска эффекта.')
    effect = str(raw.get('effect', raw.get('type', 'blur')))
    shape = str(raw.get('shape', 'rect'))
    if effect not in EFFECT_TYPES or shape not in MASK_SHAPES:
        raise ValueError('Тип эффекта или форма маски не поддерживаются.')
    rect = {key: _finite(raw.get(key, default), f'Маска {key}')
            for key, default in (('x', .25), ('y', .25), ('w', .25), ('h', .25))}
    if not (0 <= rect['x'] < 1 and 0 <= rect['y'] < 1 and
            .01 <= rect['w'] <= 1 and .01 <= rect['h'] <= 1 and
            rect['x'] + rect['w'] <= 1.00001 and rect['y'] + rect['h'] <= 1.00001):
        raise ValueError('Маска должна находиться внутри выходного кадра.')
    feather = _finite(raw.get('feather', .02), 'Растушёвка')
    strength = _finite(raw.get('strength', 18), 'Сила эффекта')
    if not 0 <= feather <= .25 or not 1 <= strength <= 64:
        raise ValueError('Растушёвка: 0–25%; сила эффекта: 1–64.')
    color = str(raw.get('color', '#111111'))
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
        raise ValueError('Цвет маски должен быть в формате #RRGGBB.')
    keys_in = raw.get('keyframes') or []
    if not isinstance(keys_in, list) or len(keys_in) > 200:
        raise ValueError('Одна маска может содержать не более 200 ключевых кадров.')
    keys = []
    for key in keys_in:
        if not isinstance(key, dict):
            raise ValueError('Некорректный ключ маски.')
        t = _finite(key.get('t'), 'Время ключа')
        if t < 0 or t > duration_seconds + .05:
            raise ValueError('Ключ маски находится за пределами клипа.')
        # Keyframes are evaluated on the project frame grid, never between
        # output frames. This keeps preview and FFmpeg mask interpolation aligned.
        t = ticks_to_seconds(snap_ticks_to_frame(seconds_to_ticks(t), fps))
        t = min(duration_seconds, max(0.0, t))
        pos = {k: _finite(key.get(k, rect[k]), f'Ключ {k}') for k in ('x', 'y', 'w', 'h')}
        if not (0 <= pos['x'] < 1 and 0 <= pos['y'] < 1 and .01 <= pos['w'] <= 1 and
                .01 <= pos['h'] <= 1 and pos['x'] + pos['w'] <= 1.00001 and pos['y'] + pos['h'] <= 1.00001):
            raise ValueError('Ключ маски выходит за границы кадра.')
        keys.append({'t': round(t, 6), **pos})
    keys.sort(key=lambda item: item['t'])
    deduped = []
    for item in keys:
        if deduped and abs(item['t'] - deduped[-1]['t']) < .0005:
            deduped[-1] = item
        else:
            deduped.append(item)
    return {
        'id': str(raw.get('id') or '')[:64],
        'name': str(raw.get('name') or effect.title())[:80],
        'effect': effect, 'shape': shape, **rect,
        'feather': feather, 'strength': strength, 'color': color.lower(),
        'opacity': max(0., min(1., _finite(raw.get('opacity', .08 if effect=='tint' else 1), 'Прозрачность маски'))) if effect in {'solid','tint'} else 1.,
        'enabled': bool(raw.get('enabled', True)), 'keyframes': deduped,
    }


def validate_project(raw: dict, sources: dict[str, dict], default_source_id: str = '') -> dict:
    """Validate and canonicalise a v2 multi-track project.

    ``sources`` maps source IDs to ffprobe metadata and local file information.
    All clip positions are returned as integer ticks plus derived seconds.
    """
    if not isinstance(raw, dict):
        raise ValueError('Проект монтажа должен быть объектом.')
    version = int(raw.get('version', PROJECT_VERSION))
    if version != PROJECT_VERSION:
        raise ValueError(f'Версия проекта {version} не поддерживается.')
    fps = fps_pair(raw.get('fps', '30'))
    fps_step = frame_ticks(fps)
    if fps_step.denominator != 1:
        raise ValueError('Внутренняя временная шкала не может точно представить выбранный FPS.')
    snap_enabled = bool(raw.get('snap', True))
    resolution=raw.get('resolution',720)
    if type(resolution) is not int or resolution not in (720,1080):
        raise ValueError('Выберите разрешение 720p или 1080p.')
    aspect = str(raw.get('aspect', '9:16'))
    if aspect not in {'9:16', '16:9', '1:1'}:
        raise ValueError('Недопустимый формат кадра.')
    framing = str(raw.get('framing', 'blur_background'))
    if framing not in {'contain', 'crop', 'blur_background'}:
        raise ValueError('Недопустимый режим кадрирования.')
    quality = str(raw.get('quality', 'balanced'))
    if quality not in {'fast', 'balanced', 'high'}:
        raise ValueError('Недопустимое качество экспорта.')
    tracks_in = raw.get('tracks')
    if not isinstance(tracks_in, list) or not 1 <= len(tracks_in) <= 32:
        raise ValueError('Проект должен содержать от 1 до 32 дорожек.')
    tracks = []
    track_ids: set[str] = set()
    clip_ids: set[str] = set()
    all_source_ids: set[str] = set()
    total_clips = 0
    max_end = 0
    video_count = audio_count = effect_count = 0
    for ti, track in enumerate(tracks_in):
        if not isinstance(track, dict):
            raise ValueError('Некорректная дорожка проекта.')
        track_id = str(track.get('id') or f'track-{ti+1}')[:64]
        if not track_id or track_id in track_ids:
            raise ValueError('ID дорожек должны быть уникальными.')
        track_ids.add(track_id)
        kind = str(track.get('type', track.get('kind', 'video')))
        if kind not in TRACK_TYPES:
            raise ValueError('Тип дорожки должен быть video, audio или effects.')
        video_count += kind == 'video'
        track_default_framing = framing if kind != 'video' or video_count == 1 else 'contain'
        audio_count += kind == 'audio'
        effect_count += kind == 'effects'
        if video_count > 16 or audio_count > 8 or effect_count > 8:
            raise ValueError('Лимит дорожек: 16 видео, 8 аудио и 8 эффектных.')
        raw_clips = track.get('clips', [])
        if not isinstance(raw_clips, list) or len(raw_clips) > 300:
            raise ValueError('На одной дорожке допускается не более 300 клипов.')
        clips = []
        cursor_ticks = 0
        for ci, clip in enumerate(raw_clips):
            total_clips += 1
            if total_clips > 600:
                raise ValueError('Проект ограничен 600 клипами.')
            if not isinstance(clip, dict):
                raise ValueError('Некорректный клип проекта.')
            clip_id = str(clip.get('id') or f'{track_id}-clip-{ci+1}')[:64]
            if not clip_id or clip_id in clip_ids:
                raise ValueError('ID клипов должны быть уникальными.')
            clip_ids.add(clip_id)
            source_id = str(clip.get('source_id') or default_source_id)
            source = sources.get(source_id) if kind != 'effects' else None
            if kind != 'effects':
                if source is None:
                    raise ValueError(f'Источник клипа {clip_id} не найден в медиатеке.')
                if not source.get('local_path'):
                    raise ValueError(f'Источник клипа {clip_id} ещё не загружен локально.')
                source_duration = _finite(source.get('duration', 0), 'Длительность источника')
                if source_duration <= 0:
                    raise ValueError(f'Не удалось определить длительность источника {source_id}.')
                src_fps = (int(source.get('fps_num') or 30), int(source.get('fps_den') or 1))
                if src_fps[0] <= 0 or src_fps[1] <= 0:
                    src_fps = (30, 1)
                src_in = clip.get('source_in_ticks')
                src_out = clip.get('source_out_ticks')
                if src_in is None:
                    src_in = seconds_to_ticks(clip.get('source_in', clip.get('start', 0)))
                else:
                    src_in = int(src_in)
                if src_out is None:
                    src_out = seconds_to_ticks(clip.get('source_out', clip.get('end', source_duration)))
                else:
                    src_out = int(src_out)
                src_in = snap_ticks_to_frame(max(0, src_in), src_fps)
                src_out = snap_ticks_to_frame(max(0, src_out), src_fps)
                if src_out <= src_in or ticks_to_seconds(src_out) > source_duration + .1:
                    raise ValueError(f'Клип {clip_id}: исходный диапазон выходит за пределы файла.')
                source_duration_ticks = src_out - src_in
            else:
                src_fps = fps
                src_in = 0
                requested_duration = clip.get('duration')
                if requested_duration is None and clip.get('duration_frames') is None:
                    raise ValueError('Эффектной дорожке нужна длительность клипа.')
                source_duration_ticks = seconds_to_ticks(requested_duration) if requested_duration is not None else 0
                src_out = source_duration_ticks
            if clip.get('duration_frames') is not None:
                duration_frames = int(clip['duration_frames'])
            else:
                duration_frames = max(1, _round_fraction(Fraction(source_duration_ticks, 1) / fps_step))
            if not 1 <= duration_frames <= int(14_400 * fps[0] / fps[1]):
                raise ValueError('Длительность клипа выходит за допустимые пределы.')
            duration_ticks = _round_fraction(duration_frames * fps_step)
            if kind != 'effects':
                # A clip must not claim a timeline duration that materially
                # differs from its source in/out range. Allow half an output
                # frame for conversion between source and project frame rates.
                if abs(duration_ticks - source_duration_ticks) > _round_fraction(fps_step / 2) + 1:
                    raise ValueError(f'Клип {clip_id}: длительность исходного диапазона не совпадает с количеством кадров проекта.')
            start_ticks = clip.get('timeline_start_ticks')
            if start_ticks is None:
                start_ticks = seconds_to_ticks(clip.get('timeline_start', ticks_to_seconds(cursor_ticks)))
            else:
                start_ticks = int(start_ticks)
            start_ticks = max(0, start_ticks)
            if snap_enabled:
                start_ticks = snap_ticks_to_frame(start_ticks, fps)
            end_ticks = start_ticks + duration_ticks
            if ticks_to_seconds(end_ticks) > 14_400:
                raise ValueError('Длительность проекта не может превышать 4 часа.')
            cursor_ticks = max(cursor_ticks, end_ticks)
            max_end = max(max_end, end_ticks)
            if kind == 'video' and source.get('kind')=='editor_audio':
                raise ValueError('Аудиофайл можно добавить только на аудиодорожку.')
            if kind == 'audio' and not source.get('audio', False):
                raise ValueError(f'В источнике {source_id} нет аудиодорожки.')
            if kind == 'effects':
                source_id = ''
                source = None
            scale = _finite(clip.get('scale', 1), 'Масштаб')
            px = _finite(clip.get('position_x', 0), 'Смещение X')
            py = _finite(clip.get('position_y', 0), 'Смещение Y')
            opacity = _finite(clip.get('opacity', 1), 'Непрозрачность')
            volume = _finite(clip.get('volume', 1), 'Громкость')
            from .editor_audio import normalize_audio_fx,normalize_envelope
            audio_fx=normalize_audio_fx(clip.get('audio_fx'))
            audio_envelope=normalize_envelope(clip.get('audio_envelope'),span=ticks_to_seconds(duration_ticks),
                source_duration=float(source['duration']) if source is not None else None)
            if not .1 <= scale <= 4 or not -.75 <= px <= .75 or not -.75 <= py <= .75:
                raise ValueError('Трансформация клипа выходит за диапазон.')
            if not 0 <= opacity <= 1 or not 0 <= volume <= 2:
                raise ValueError('Непрозрачность: 0–100%; громкость: 0–200%.')
            masks_in = clip.get('masks') or []
            effects_in = clip.get('effects') or []
            if not isinstance(masks_in, list) or not isinstance(effects_in, list):
                raise ValueError('Маски и эффекты должны быть списками.')
            if len(masks_in) + len(effects_in) > 16:
                raise ValueError('Для одного клипа допускается не более 16 масок и эффектов.')
            if kind == 'audio' and (masks_in or effects_in):
                raise ValueError('Видеомаски нельзя размещать на аудиодорожке. Используй видео- или эффектную дорожку.')
            clip_duration = ticks_to_seconds(duration_ticks)
            # The renderer and preview use one canonical effect representation.
            # Previously `effects` was accepted by validation but ignored by export.
            masks = [_normalise_effect(mask, clip_duration, fps) for mask in [*masks_in, *effects_in]]
            clip_framing = str(clip.get('framing') or track_default_framing)
            if clip_framing not in {'contain','crop','blur_background'}:
                raise ValueError('Некорректный режим кадрирования клипа.')
            transition = str(clip.get('transition','cut'))
            from .project_transitions import TRANSITIONS
            if transition not in TRANSITIONS:
                raise ValueError('Неизвестный переход проекта.')
            if kind!='video':transition='cut'
            transition_seconds = _finite(clip.get('transition_seconds',.35),'Длительность перехода')
            if not .1 <= transition_seconds <= 1.5:
                raise ValueError('Длительность перехода должна быть 0.1–1.5 секунды.')
            # All effect definitions have been normalised into `masks` above.
            effects = []
            if kind == 'effects' and not masks:
                raise ValueError('Эффектная дорожка должна содержать хотя бы один эффект.')
            all_source_ids.add(source_id) if source_id else None
            webcam = None
            if kind=='video' and isinstance(clip.get('webcam'),dict) and clip['webcam'].get('enabled'):
                cam=clip['webcam'];crop=cam.get('crop') or {}
                rect={k:_finite(crop.get(k,d),'Область вебки') for k,d in [('x',0),('y',0),('w',.25),('h',.25)]}
                if min(rect.values())<0 or min(rect['w'],rect['h'])<.01 or rect['x']+rect['w']>1.00001 or rect['y']+rect['h']>1.00001:
                    raise ValueError('Область вебки выходит за пределы исходника.')
                position=cam.get('position','top-right')
                if position not in {'top-left','top-right','bottom-left','bottom-right','top-center'}:raise ValueError('Неверное положение вебки.')
                webcam={'enabled':True,'crop':rect,'position':position,'size':max(.12,min(.90,_finite(cam.get('size',.28),'Размер вебки'))),'mask_original':bool(cam.get('mask_original',True))}
                # Position in the available travel area so the full overlay stays in frame.
                free = cam.get("free_pos")
                if free is not None:
                    if not isinstance(free, dict):
                        raise ValueError("Проверьте положение веб-камеры.")
                    webcam["free_pos"] = {k: max(0., min(1., _finite(free.get(k), "Положение веб-камеры")))
                                          for k in ("x", "y")}
            clips.append({
                'id': clip_id, 'source_id': source_id,
                'source_in_ticks': src_in, 'source_out_ticks': src_out,
                'source_in_frame': ticks_to_frame(src_in, src_fps),
                'source_out_frame': ticks_to_frame(src_out, src_fps),
                'source_in': ticks_to_seconds(src_in), 'source_out': ticks_to_seconds(src_out),
                'source_fps_num': src_fps[0], 'source_fps_den': src_fps[1],
                'timeline_start_ticks': start_ticks, 'timeline_start_frame': ticks_to_frame(start_ticks, fps),
                'timeline_end_ticks': end_ticks, 'timeline_end_frame': ticks_to_frame(end_ticks, fps),
                'timeline_start': ticks_to_seconds(start_ticks),
                'duration_frames': duration_frames, 'duration_ticks': duration_ticks,
                'duration': ticks_to_seconds(duration_ticks),
                'title': str(clip.get('title') or f'Клип {ci+1}')[:120],
                'scale': scale, 'position_x': px, 'position_y': py,
                'mirror': bool(clip.get('mirror', False)), 'opacity': opacity,
                'volume': volume, 'audio_fx':audio_fx,'audio_envelope':audio_envelope, 'audio_enabled': bool(clip.get('audio_enabled', kind in ('video', 'audio'))),
                'link_id': str(clip.get('link_id') or '')[:128],
                'muted': bool(clip.get('muted', False)),
                'framing': clip_framing, 'transition':transition, 'transition_seconds':transition_seconds,
                'transition_auto':kind=='video' and (clip.get('transition_auto') is True or ('transition_auto' not in clip and clip.get('transition','cut')=='cut')),
                'masks': masks, 'effects': effects, 'webcam': webcam,
            })
        from .editor_audio import track_gain_db
        tracks.append({
            'gain_db':track_gain_db(track.get('gain_db',0)) if kind!='effects' else 0,
            'id': track_id, 'type': kind,
            'name': str(track.get('name') or f'{kind.title()} {ti+1}')[:80],
            'muted': bool(track.get('muted', False)),
            'locked': bool(track.get('locked', False)),
            'solo': bool(track.get('solo', False)),
            'clips': clips,
        })
    if not any(track['type'] == 'video' and track['clips'] for track in tracks):
        raise ValueError('Добавь хотя бы один видеоклип на видеодорожку.')
    if max_end <= 0:
        raise ValueError('Пустой проект.')
    if ticks_to_seconds(max_end) > 14_400:
        raise ValueError('Проект ограничен четырьмя часами.')
    solo_types = {t['type'] for t in tracks if t['solo'] and not t['muted']}
    if solo_types:
        for track in tracks:
            if track['type'] in solo_types:
                track['muted'] = track['muted'] or not track['solo']
    from .creator_tools import validate_subtitle_cues, _caption_scale
    subtitles = raw.get('subtitles') or {}
    cues=validate_subtitle_cues(subtitles.get('cues',[]),ticks_to_seconds(max_end))
    style=subtitles.get('style','clean')
    if style not in {'clean','bold','boxed'}:style='clean'
    from .caption_design import normalize_design
    design=normalize_design(subtitles.get('design'),style=style,position=subtitles.get('position','bottom'),size=subtitles.get('size',100))
    raw_text_overlays=raw.get('text_overlays') or []
    if not isinstance(raw_text_overlays,list) or len(raw_text_overlays)>200:
        raise ValueError('Проект может содержать не более 200 текстовых надписей.')
    text_overlays=[];text_ids=set()
    for index,item in enumerate(raw_text_overlays):
        if not isinstance(item,dict):raise ValueError('Некорректная текстовая надпись.')
        rows=validate_subtitle_cues([item],ticks_to_seconds(max_end))
        if not rows:continue
        text_id=str(item.get('id') or f'text-{index+1}')[:64]
        if not text_id or text_id in text_ids:raise ValueError('ID текстовых надписей должны быть уникальными.')
        text_ids.add(text_id)
        text_overlays.append({'id':text_id,**rows[0],'design':normalize_design(item.get('design') or {'style':'bold','position':'center'})})
    from .profanity import normalize_mute_ranges
    muting=normalize_mute_ranges(raw.get('censor_ranges',[]),ticks_to_seconds(max_end))
    from .project_transitions import auto_transition_options,automatic_transitions
    auto=auto_transition_options(raw.get('auto_transitions'))
    automatic_transitions(tracks,fps,auto)
    return {
        'auto_transitions':auto,
        'censor_ranges':muting,
        'subtitles': {'cues':cues,'style':design['style'],'position':design['position'],'size':design['size'],'design':design,'censor_text':bool(subtitles.get('censor_text',False))},
        'text_overlays':text_overlays,
        'version': PROJECT_VERSION,
        'timebase': TIMEBASE,
        'fps': {'num': fps[0], 'den': fps[1], 'label': fps_label(fps)},
        'aspect': aspect, 'resolution': resolution, 'framing': framing, 'quality': quality, 'snap': snap_enabled,
        'duration_ticks': max_end, 'duration': ticks_to_seconds(max_end),
        'duration_frames': ticks_to_frame(max_end, fps),
        'tracks': tracks,
        'source_ids': sorted(all_source_ids),
    }


def legacy_to_project(options: dict, source_id: str, source_meta: dict) -> dict:
    """Migrate v0.25/v0.26 ordered clip arrays into a single video track."""
    clips = options.get('clips') or []
    cursor = 0.0
    migrated = []
    for index, old in enumerate(clips):
        start = _finite(old.get('start', 0), 'Начало старого клипа')
        end = _finite(old.get('end', 0), 'Конец старого клипа')
        migrated.append({
            'id': old.get('id') or f'legacy-{index+1}', 'source_id': source_id,
            'source_in': start, 'source_out': end,
            'timeline_start': cursor, 'title': old.get('title') or f'Сцена {index+1}',
            'mirror': old.get('mirror', False), 'scale': old.get('scale', 1),
            'position_x': old.get('position_x', 0), 'position_y': old.get('position_y', 0),
            'audio_enabled': index == 0,
            'masks': old.get('masks') or ([{
                'effect': 'blur', 'shape': 'rect', **old['blur'],
                'strength': old.get('blur_strength', 18),
            }] if old.get('blur') else []),
        })
        cursor += max(0, end - start)
    project = {
        'version': PROJECT_VERSION, 'fps': '30', 'aspect': options.get('aspect', '16:9'),
        'framing': options.get('framing', 'contain'), 'quality': options.get('quality', 'balanced'), 'snap': True,
        'tracks': [
            {'id': 'video-1', 'type': 'video', 'name': 'Видео 1', 'clips': migrated},
            {'id': 'audio-1', 'type': 'audio', 'name': 'Аудио 1', 'clips': []},
        ],
    }
    return validate_project(project, {source_id: source_meta}, source_id)
