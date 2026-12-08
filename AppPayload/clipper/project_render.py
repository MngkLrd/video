"""Deterministic FFmpeg renderer for the v2 multi-track project model."""
from __future__ import annotations

from pathlib import Path
import math
import re

from .project import ticks_to_seconds, fps_pair
from .project_transitions import transition_plan,fade_color,DIPS


def _fps_text(project: dict) -> str:
    fps = project['fps']
    return f"{int(fps['num'])}/{int(fps['den'])}"


def _ff_color(value: str) -> str:
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', str(value)):
        return '0x111111'
    return '0x' + value[1:]


def _expr_keyframes(mask: dict, key: str, duration: float) -> str:
    base = float(mask[key])
    keys = sorted(mask.get('keyframes') or [], key=lambda k: k['t'])
    if not keys:
        return f'{base:.8f}'
    values = [(float(k['t']), float(k[key])) for k in keys]
    expression = f'{values[-1][1]:.8f}'
    for i in range(len(values) - 2, -1, -1):
        t0, v0 = values[i]
        t1, v1 = values[i + 1]
        if t1 <= t0:
            continue
        interp = f'({v0:.8f}+({v1-v0:.8f})*(T-{t0:.8f})/{(t1-t0):.8f})'
        expression = f'if(lt(T,{t1:.8f}),{interp},{expression})'
    first_t, first_v = values[0]
    if first_t > 0:
        expression = f'if(lt(T,{first_t:.8f}),{first_v:.8f},{expression})'
    return expression


def _mask_expression(mask: dict, width: int, height: int, global_offset: float | None = None) -> str:
    # geq's T is seconds on the current clip's local timeline.
    x = f'(({_expr_keyframes(mask, "x", 0)}))*{width:.1f}'
    y = f'(({_expr_keyframes(mask, "y", 0)}))*{height:.1f}'
    w = f'(({_expr_keyframes(mask, "w", 0)}))*{width:.1f}'
    h = f'(({_expr_keyframes(mask, "h", 0)}))*{height:.1f}'
    if global_offset is not None:
        # For an adjustment/effects track, convert project T to clip-local T.
        x = x.replace('T', f'(T-{global_offset:.8f})')
        y = y.replace('T', f'(T-{global_offset:.8f})')
        w = w.replace('T', f'(T-{global_offset:.8f})')
        h = h.replace('T', f'(T-{global_offset:.8f})')
    feather = max(0.0, float(mask.get('feather', 0))) * min(width, height)
    if mask.get('shape') == 'ellipse':
        cx = f'({x}+{w}/2)'
        cy = f'({y}+{h}/2)'
        rx = f'max(1,{w}/2)'
        ry = f'max(1,{h}/2)'
        distance = f'sqrt(pow((X-{cx})/{rx},2)+pow((Y-{cy})/{ry},2))'
        if feather > .5:
            alpha = f'clip((1-({distance}))*min({rx},{ry})/{feather:.4f},0,1)'
        else:
            alpha = f'if(lt({distance},1),1,0)'
    elif feather > .5:
        alpha = (f'clip(min(min((X-{x})/{feather:.4f},({x}+{w}-X)/{feather:.4f}),'
                 f'min((Y-{y})/{feather:.4f},({y}+{h}-Y)/{feather:.4f})),0,1)')
    else:
        alpha = f'between(X,{x},{x}+{w})*between(Y,{y},{y}+{h})'
    # Effect tracks are active only inside their timeline interval.
    if global_offset is not None:
        alpha = f'if(between(T,{global_offset:.8f},{global_offset + float(mask.get("_duration", 0)):.8f}),{alpha},0)'
    return f'{255 * float(mask.get("opacity", 1)):.6f}*({alpha})'


def _append_mask(filters: list[str], current: str, mask: dict, width: int, height: int,
                 fps: str, duration: float, index: int, global_offset: float | None = None) -> str:
    if not mask.get('enabled', True):
        return current
    base, source, effect, mask_label, out = (f'm{index}_{x}' for x in ('base', 'src', 'fx', 'alpha', 'out'))
    kind = mask.get('effect', 'blur')
    if kind in {'solid', 'tint'}:
        filters.append(f'[{current}]null[{base}]')
        color = _ff_color(mask.get('color', '#111111'))
        filters.append(f'color=c={color}:s={width}x{height}:r={fps}:d={duration:.8f},format=yuv444p[{effect}]')
    else:
        filters.append(f'[{current}]split=2[{base}][{source}]')
        if kind == 'blur':
            strength = max(1, min(64, int(round(float(mask.get('strength', 18))))))
            filters.append(f'[{source}]boxblur={strength}:2,format=yuv444p[{effect}]')
        else:
            cell = max(3, min(96, int(round(float(mask.get('strength', 18))))))
            low_w=max(1, width//cell); low_h=max(1, height//cell)
            filters.append(f'[{source}]scale={low_w}:{low_h}:flags=neighbor,scale={width}:{height}:flags=neighbor,format=yuv444p[{effect}]')
    # maskedmerge expects matching planar formats; keep chroma in 4:4:4 until
    # all masks on this layer have been applied.
    filters.append(f'[{base}]format=yuv444p[{base}_444]')
    # Generate the alpha mask at quarter resolution, then upscale it with
    # bilinear filtering. The mask is only a matte, so this preserves soft
    # edges while reducing expensive per-pixel geq work by roughly 16x.
    mask_w=max(180,width//4);mask_h=max(180,height//4)
    expression = _mask_expression(mask, mask_w, mask_h, global_offset)
    filters.append(f'color=c=black:s={mask_w}x{mask_h}:r={fps}:d={duration:.8f},format=gray,geq=lum=\'{expression}\'[m{index}_alpha_low]')
    filters.append(f'[m{index}_alpha_low]scale={width}:{height}:flags=bilinear[{mask_label}]')
    filters.append(f'[{base}_444][{effect}][{mask_label}]maskedmerge=planes=15[{out}]')
    return out



def project_audio_range(project: dict, source_meta: dict[str, dict]) -> tuple[float, float] | None:
    """Return the expected audible interval after mute/solo rules are applied."""
    tracks=project.get('tracks',[])
    solo_video=any(t.get('type')=='video' and t.get('solo') and not t.get('muted') for t in tracks)
    solo_audio=any(t.get('type')=='audio' and t.get('solo') and not t.get('muted') for t in tracks)
    intervals=[]
    for track in tracks:
        if track.get('muted'):
            continue
        kind=track.get('type')
        if kind=='video':
            allowed=not (solo_video or solo_audio) or (solo_video and track.get('solo'))
            if not allowed:
                continue
            for clip in track.get('clips',[]):
                if clip.get('muted') or not clip.get('audio_enabled'):
                    continue
                if not source_meta.get(clip.get('source_id'),{}).get('audio'):
                    continue
                start=float(clip.get('timeline_start',0));end=start+float(clip.get('duration',0))
                intervals.append((start,end))
        elif kind=='audio':
            allowed=not (solo_video or solo_audio) or (solo_audio and track.get('solo'))
            if not allowed:
                continue
            for clip in track.get('clips',[]):
                if clip.get('muted') or clip.get('audio_enabled', True) is False:
                    continue
                if not source_meta.get(clip.get('source_id'),{}).get('audio'):
                    continue
                start=float(clip.get('timeline_start',0));end=start+float(clip.get('duration',0))
                intervals.append((start,end))
    if not intervals:
        return None
    return min(a for a,_ in intervals),max(b for _,b in intervals)

def build_project_command(project: dict, source_paths: dict[str, Path], output: Path,
                          source_meta: dict[str, dict], *, ffmpeg: str = 'ffmpeg', subtitles_file: Path | None = None, text_overlay_files: list[dict] | None = None, censor_file: Path | None = None, font_directory: Path | None = None) -> list[str]:
    """Build a real multi-input/multi-track render graph.

    Video tracks are composited bottom-to-top. Audio clips are mixed at their
    independent timeline positions. Each clip retains its own source in/out,
    transform, opacity, masks and gain.
    """
    fps = _fps_text(project)
    width, height = {'9:16': (720, 1280), '16:9': (1280, 720), '1:1': (720, 720)}[project['aspect']]
    duration = ticks_to_seconds(project['duration_ticks'])
    fps_num=int(project['fps']['num']);fps_den=int(project['fps']['den'])
    frame_duration=fps_den/fps_num
    total_frames=int(project.get('duration_frames') or max(1,round(duration/frame_duration)))
    tracks = project['tracks']
    video_entries = []
    audio_entries = []
    effect_entries = []
    solo_video = any(track['type'] == 'video' and track.get('solo') and not track.get('muted') for track in tracks)
    solo_audio = any(track['type'] == 'audio' and track.get('solo') and not track.get('muted') for track in tracks)
    solo_effects = any(track['type'] == 'effects' and track.get('solo') and not track.get('muted') for track in tracks)
    for track_index, track in enumerate(tracks):
        if track.get('muted'):
            continue
        ordered_clips = sorted(track.get('clips', []),
                               key=lambda item: (int(item.get('timeline_start_ticks', 0)),
                                                 float(item.get('timeline_start', 0)),
                                                 str(item.get('id', ''))))
        for clip in ordered_clips:
            if track['type'] == 'video' and not clip.get('muted'):
                if not solo_video or track.get('solo'):
                    video_entries.append((track_index, track, clip))
                video_audio_allowed = (not (solo_video or solo_audio) or (solo_video and track.get('solo')))
                if clip.get('audio_enabled') and video_audio_allowed:
                    audio_entries.append((track_index, track, clip))
            elif track['type'] == 'audio' and not clip.get('muted'):
                audio_allowed = not (solo_video or solo_audio) or (solo_audio and track.get('solo'))
                if audio_allowed and clip.get('audio_enabled', True):
                    audio_entries.append((track_index, track, clip))
            elif track['type'] == 'effects' and not clip.get('muted'):
                if not solo_effects or track.get('solo'):
                    effect_entries.append((track_index, track, clip))
    if not video_entries:
        raise ValueError('На проекте нет активных видеоклипов.')
    source_ids = sorted({clip['source_id'] for _, _, clip in video_entries + audio_entries if clip.get('source_id')})
    if not source_ids:
        raise ValueError('Не выбраны медиаисточники для монтажа.')
    for source_id in source_ids:
        path = source_paths.get(source_id)
        if path is None or not Path(path).is_file():
            raise ValueError(f'Файл источника {source_id} не найден.')
    # Seek each short edit independently. A large project uses one bounded
    # input per source to avoid opening hundreds of decoder instances.
    unique = {clip['id']: clip for _, _, clip in video_entries + audio_entries}
    separate = len(unique) <= 16
    def input_key(clip):
        return clip['id'] if separate else clip['source_id']
    groups = {}
    for clip in unique.values():
        groups.setdefault(input_key(clip), []).append(clip)
    command = [ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error',
               '-filter_complex_threads', '2']
    video_labels, audio_labels, offsets = {}, {}, {}
    filters = []
    for idx, (key, clips) in enumerate(groups.items()):
        seek = min(float(c['source_in']) for c in clips)
        end = max(float(c['source_out']) for c in clips)
        offsets[key] = seek
        command += ['-ss', f'{seek:.8f}', '-t', f'{end-seek+0.25:.8f}', '-threads', '1',
                    '-i', str(source_paths[clips[0]['source_id']])]
        for stream, entries, labels, split, noop in [
            ('v', video_entries, video_labels, 'split', 'null'),
            ('a', audio_entries, audio_labels, 'asplit', 'anull')]:
            chosen = [c for _,_,c in entries if input_key(c)==key and
                      (stream=='v' or source_meta.get(c['source_id'],{}).get('audio'))]
            names = [f'src{stream}_{idx}_{n}' for n in range(len(chosen))]
            if names:
                filters.append(f'[{idx}:{stream}:0]' + (noop if len(names)==1 else f'{split}={len(names)}') +
                               ''.join(f'[{name}]' for name in names))
                labels.update({c['id']: name for c, name in zip(chosen,names)})

    incoming,holds,outgoing=transition_plan(video_entries,(project['fps']['num'],project['fps']['den']))
    contiguous = (not incoming and not holds and not outgoing and len({t['id'] for _,t,_ in video_entries})==1 and
        all(abs(float(c['timeline_start'])-sum(float(prev[2]['duration']) for prev in video_entries[:i]))<.001
            and float(c.get('opacity',1))==1
            for i,(_,_,c) in enumerate(video_entries)) and
        abs(sum(float(c['duration']) for _,_,c in video_entries)-duration)<.001)
    concat_labels = []
    if not contiguous:
        filters.append(f'color=c=black@0.0:s={width}x{height}:r={fps}:d={duration:.8f},format=rgba[base0]')
    current_base = 'base0'
    mask_index = 0
    for order, (track_index, track, clip) in enumerate(video_entries):
        source_id = clip['source_id']
        source_label = video_labels[clip['id']]
        source_in = float(clip['source_in']) - offsets[input_key(clip)]
        source_out = float(clip['source_out']) - offsets[input_key(clip)]
        clip_duration = float(clip['duration'])
        clip_frames=int(clip.get('duration_frames') or max(1,round(clip_duration/frame_duration)))
        start = float(clip['timeline_start'])
        scale = float(clip.get('scale', 1.0))
        px = float(clip.get('position_x', 0.0))
        py = float(clip.get('position_y', 0.0))
        mirror = ',hflip' if clip.get('mirror') else ''
        framing = clip.get('framing') or project['framing']
        raw = f'vraw_{order}'
        filters.append(f'[{source_label}]trim=start={source_in:.8f}:end={source_out:.8f},setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop_duration={2*frame_duration:.8f},trim=end_frame={clip_frames},setpts=PTS-STARTPTS[{raw}]')
        current = raw
        webcam=clip.get('webcam') or {}
        cam_label=None
        if webcam.get('enabled'):
            crop=webcam['crop']; x,y,w,h=(float(crop[k]) for k in ('x','y','w','h'))
            cam_src=f'cam_src{order}'; cam_label=f'cam{order}'; clean=f'cam_clean{order}'
            filters.append(f'[{current}]split=2[{cam_src}][{clean}]')
            # Normalized source coordinates; crop before mirroring and framing.
            cw=f'trunc(iw*{w:.8f}/2)*2';ch=f'trunc(ih*{h:.8f}/2)*2'
            cx=f'trunc(iw*{x:.8f}/2)*2';cy=f'trunc(ih*{y:.8f}/2)*2'
            max_w=max(2,int(width*webcam['size'])//2*2);max_h=int(height*.34)//2*2
            filters.append(f'[{cam_src}]crop={cw}:{ch}:{cx}:{cy},scale={max_w}:{max_h}:force_original_aspect_ratio=decrease:force_divisible_by=2{mirror}[{cam_label}]')
            current=clean
            if webcam.get('mask_original'):
                # Delogo fills the original webcam area from its surroundings.
                # Use a bounded blur of the source patch instead of delogo's
                # edge restrictions (webcams often touch the edge).
                base=f'cam_base{order}';patch=f'cam_patch{order}';blur=f'cam_blur{order}';out=f'cam_removed{order}'
                filters.append(f'[{clean}]split=2[{base}][{patch}]')
                filters.append(f'[{patch}]crop={cw}:{ch}:{cx}:{cy},scale=16:16,boxblur=3:2,scale=trunc(iw/2)*2:trunc(ih/2)*2[{blur}]')
                sw=max(2,int(source_meta[source_id].get('width',1920)*w)//2*2)
                sh=max(2,int(source_meta[source_id].get('height',1080)*h)//2*2)
                scaled=f'cam_scaled{order}'
                filters.append(f'[{blur}]scale={sw}:{sh}:flags=bilinear[{scaled}]')
                filters.append(f'[{base}][{scaled}]overlay=x=trunc(W*{x:.8f}/2)*2:y=trunc(H*{y:.8f}/2)*2:shortest=1[{out}]')
                current=out
        if framing == 'blur_background':
            bg, fg, bgfill, fgfit, full = (f'v{order}_{x}' for x in ('bg', 'fg', 'bgfill', 'fgfit', 'full'))
            filters.append(f'[{current}]split=2[{bg}][{fg}]')
            filters.append(f'[{bg}]scale={width//4}:{height//4}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={width//4}:{height//4}{mirror},boxblur=8:2,scale={width}:{height}:flags=bilinear,eq=brightness=-0.16:saturation=0.82[{bgfill}]')
            filters.append(f'[{fg}]scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,scale=trunc(iw*{scale:.6f}/2)*2:trunc(ih*{scale:.6f}/2)*2{mirror},format=rgba[{fgfit}]')
            filters.append(f'[{bgfill}][{fgfit}]overlay=x=\'(W-w)/2+({px:.6f})*W\':y=\'(H-h)/2+({py:.6f})*H\':shortest=1:format=auto[{full}]')
            current = full
        else:
            fit_mode = 'increase' if framing=='crop' else 'decrease'
            fitted, canvas, full = (f'v{order}_{x}' for x in ('fit', 'canvas', 'full'))
            filters.append(f'[{current}]scale={width}:{height}:force_original_aspect_ratio={fit_mode}:force_divisible_by=2,scale=trunc(iw*{scale:.6f}/2)*2:trunc(ih*{scale:.6f}/2)*2{mirror},format=rgba[{fitted}]')
            filters.append(f'color=c=black@0.0:s={width}x{height}:r={fps}:d={clip_duration:.8f},format=rgba[{canvas}]')
            filters.append(f'[{canvas}][{fitted}]overlay=x=\'(W-w)/2+({px:.6f})*W\':y=\'(H-h)/2+({py:.6f})*H\':shortest=1:format=auto[{full}]')
            current = full
        if cam_label:
            pos=webcam['position'];margin=max(8,round(width*.025))
            x='(W-w)/2' if pos=='top-center' else str(margin) if pos.endswith('left') else f'W-w-{margin}'
            y=str(margin) if pos.startswith('top') else f'H-h-{margin}'
            out=f'cam_placed{order}'
            filters.append(f'[{current}][{cam_label}]overlay=x={x}:y={y}:shortest=1:format=auto[{out}]')
            current=out
        for mask in clip.get('masks', []):
            current = _append_mask(filters, current, mask, width, height, fps, clip_duration, mask_index)
            mask_index += 1
        if contiguous:
            label = f'concat_{order}'
            filters.append(f'[{current}]format=yuv420p,setsar=1[{label}]')
            concat_labels.append(label)
            continue
        opacity = float(clip.get('opacity', 1.0))
        alpha_label = f'v{order}_alpha'
        info=incoming.get(clip['id'],{})
        kind=info.get('kind','cut');seconds=info.get('seconds',0.)
        outro=outgoing.get(clip['id'])
        chain='format=rgba'
        if kind in DIPS:
            chain+=f",fade=t=in:st=0:d={seconds:.8f}:color={fade_color(kind)}"
        if outro:
            length=outro['seconds']
            # last visible frame reaches the dip color, then the incoming
            # clip fades out of that same color without moving either clip.
            frame=project['fps']['den']/project['fps']['num']
            chain+=f",fade=t=out:st={max(0.,clip_duration-length-frame):.8f}:d={length:.8f}:color={fade_color(outro['kind'])}"
        chain+=f',colorchannelmixer=aa={opacity:.6f}'
        if kind in {'fade','dissolve'}:
            chain+=f",fade=t=in:st=0:d={seconds:.8f}:alpha=1"
        elif kind in {'wipeleft','wiperight'}:
            # Alpha-only reveal. Restrict per-pixel work to transition frames.
            if kind=='wipeleft':mask=f'gte(X,W*(1-clip(T/{seconds:.8f},0,1)))'
            else:mask=f'lt(X,W*clip(T/{seconds:.8f},0,1))'
            chain+=f",format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*{mask}':enable='lt(t,{seconds:.8f})',format=rgba"
        extension=holds.get(clip['id'],0.)
        if extension>0:chain+=f',tpad=stop_mode=clone:stop_duration={extension:.8f}'
        filters.append(f'[{current}]{chain},setpts=PTS+{start:.8f}/TB[{alpha_label}]')
        next_base = f'base{order+1}'
        xpos='0'
        if kind in {'slideleft','slideright'}:
            sign='' if kind=='slideleft' else '-'
            xpos=f"'{sign}W*(1-clip((t-{start:.8f})/{seconds:.8f},0,1))'"
        filters.append(f'[{current_base}][{alpha_label}]overlay=x={xpos}:y=0:shortest=0:eof_action=pass:repeatlast=0:format=auto[{next_base}]')
        current_base = next_base

    if contiguous:
        current_base = 'joined'
        filters.append(''.join(f'[{label}]' for label in concat_labels) +
                       f'concat=n={len(concat_labels)}:v=1:a=0[{current_base}]')

    # Adjustment/effects tracks operate on the finished composite and are
    # time-gated by their own independent timeline clip ranges.
    for track_index, track, clip in effect_entries:
        start = float(clip['timeline_start'])
        clip_duration = float(clip['duration'])
        for mask in clip.get('masks', []):
            global_mask = dict(mask)
            global_mask['_duration'] = clip_duration
            current = _append_mask(filters, current_base, global_mask, width, height,
                                   fps, duration, mask_index, global_offset=start)
            mask_index += 1
            next_base = f'adjust{mask_index}'
            # Keep only the effect result inside the clip's active time range;
            # mask expression is zero outside the interval.
            filters.append(f'[{current}]null[{next_base}]')
            current_base = next_base

    if subtitles_file:
        from .creator_tools import subtitle_filter
        opts=project.get('subtitles') or {}
        filt=subtitle_filter(subtitles_file,width,height,opts.get('style','clean'),opts.get('position','bottom'),opts.get('size',100),font_directory=font_directory)
        filters.append(f"[{current_base}]{filt}[captioned]")
        current_base='captioned'
    if text_overlay_files:
        from .creator_tools import subtitle_filter
        for index,item in enumerate(text_overlay_files):
            path=item['path'] if isinstance(item,dict) else item
            fonts=item.get('font_directory') if isinstance(item,dict) else font_directory
            filt=subtitle_filter(path,width,height,font_directory=fonts)
            label=f'textoverlay{index}'
            filters.append(f"[{current_base}]{filt}[{label}]")
            current_base=label
    filters.append(f'[{current_base}]fps={fps},tpad=stop_mode=clone:stop_duration={2*frame_duration:.8f},trim=end_frame={total_frames},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[vout]')

    audio_outputs = []
    audio_range = project_audio_range(project, source_meta)
    if audio_range:
        first, last = audio_range
        for _, track, clip in audio_entries:
            source_label = audio_labels.get(clip['id'])
            if not source_label:
                continue
            source_in = float(clip['source_in']) - offsets[input_key(clip)]
            span = float(clip['duration'])
            delay_samples = max(0, round((float(clip['timeline_start'])-first)*48000))
            from .editor_audio import audio_filters
            gain = audio_filters(clip.get('audio_fx'),clip.get('volume',1.0),track_db=track.get('gain_db',0),
                envelope=clip.get('audio_envelope'),span=span,source_start=float(clip['source_in']))
            label = f'aout_{len(audio_outputs)}'
            filters.append(f'[{source_label}]atrim=start={source_in:.8f}:duration={span:.8f},'
                           f'asetpts=PTS-STARTPTS,aresample=48000,apad=whole_dur={span:.8f},'
                           f'atrim=duration={span:.8f},{gain},adelay={delay_samples}S:all=1[{label}]')
            audio_outputs.append(label)
        if audio_outputs:
            inputs = ''.join(f'[{label}]' for label in audio_outputs)
            tail=f'asetpts=PTS-STARTPTS+{first:.8f}/TB'
            if censor_file:
                from .profanity import mute_filter
                tail='asetpts=PTS-STARTPTS,'+mute_filter(censor_file)+','+tail
            filters.append(f'{inputs}amix=inputs={len(audio_outputs)}:duration=longest:dropout_transition=0:normalize=0,'
                           f'alimiter=limit=0.95:latency=1,atrim=duration={last-first:.8f},{tail}[aout]')

    command += ['-filter_complex', ';'.join(filters), '-map', '[vout]']
    if audio_labels and audio_outputs:
        command += ['-map', '[aout]', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000']
    else:
        command += ['-an']
    preset, crf = {'fast': ('veryfast', '24'), 'balanced': ('veryfast', '21'), 'high': ('slow', '18')}[project['quality']]
    command += ['-t', f'{duration:.8f}', '-r', fps, '-fps_mode', 'cfr', '-frames:v', str(total_frames),
                '-c:v', 'libx264', '-preset', preset, '-crf', crf, '-threads', '3',
                '-pix_fmt', 'yuv420p', '-video_track_timescale', '120000', '-movflags', '+faststart',
                '-progress', 'pipe:1', '-nostats', str(output)]
    return command

def audible_project_clips(project: dict, source_meta: dict[str, dict]) -> list[dict]:
    tracks=project['tracks']
    solo={t['type'] for t in tracks if t.get('solo') and not t.get('muted') and t['type'] in {'video','audio'}}
    return [{**c,'_track_gain_db':t.get('gain_db',0)} for t in tracks if t['type'] in {'video','audio'} and not t.get('muted')
            and (not solo or (t['type'] in solo and t.get('solo')))
            for c in t['clips'] if c.get('audio_enabled',True) and not c.get('muted')
            and float(c.get('volume',1))>0 and source_meta.get(c.get('source_id'),{}).get('audio')]

def build_project_audio_command(project: dict, source_paths: dict[str, Path], output: Path,
                                source_meta: dict[str, dict], *, ffmpeg='ffmpeg') -> list[str]:
    """Mix the audible timeline, including embedded video audio, for ASR."""
    from .editor_audio import audio_filters
    clips=audible_project_clips(project,source_meta)
    if not clips:
        raise ValueError('В монтаже нет активного звука: проверьте аудио клипа, Mute/Solo и громкость.')
    command=[ffmpeg,'-hide_banner','-nostdin','-y','-loglevel','error','-filter_complex_threads','2']
    # Match export input grouping to prevent too many simultaneously open media files.
    groups={}
    for c in clips:groups.setdefault(c['id'] if len(clips)<=16 else c['source_id'],[]).append(c)
    filters=[];outputs=[]
    for index,group in enumerate(groups.values()):
        start=min(c['source_in'] for c in group);end=max(c['source_out'] for c in group)
        command+=['-ss',f'{start:.8f}','-t',f'{end-start+.25:.8f}','-threads','1','-i',str(source_paths[group[0]['source_id']])]
        labels=[f'a{index}_{i}' for i in range(len(group))]
        filters.append(f'[{index}:a:0]'+('anull' if len(group)==1 else f'asplit={len(group)}')+''.join(f'[{label}]' for label in labels))
        for c,label in zip(group,labels):
            dur=c['duration'];delay=round(c['timeline_start']*16000);out=f'mix{len(outputs)}'
            filters.append(f'[{label}]atrim=start={c["source_in"]-start:.8f}:duration={dur:.8f},asetpts=PTS-STARTPTS,'
                           f'aresample=16000,aformat=channel_layouts=mono,apad=whole_dur={dur:.8f},'
                           f'atrim=duration={dur:.8f},{audio_filters(c.get("audio_fx"),c.get("volume",1),track_db=c.get("_track_gain_db",0),envelope=c.get("audio_envelope"),span=dur,source_start=c["source_in"])},adelay={delay}S:all=1[{out}]')
            outputs.append(out)
    duration=project['duration']
    filters.append(''.join(f'[{o}]' for o in outputs)+f'amix=inputs={len(outputs)}:duration=longest:normalize=0:dropout_transition=0,'
                   f'alimiter=limit=0.95:latency=1,apad=whole_dur={duration:.8f},atrim=duration={duration:.8f}[audio]')
    return command+['-filter_complex',';'.join(filters),'-map','[audio]','-vn','-c:a','pcm_s16le','-ar','16000','-ac','1',
                    '-progress','pipe:1','-nostats',str(output)]
