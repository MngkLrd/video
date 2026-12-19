"""Fast batch cutting, portrait layouts and local subtitle helpers.

This module deliberately does not perform content discovery. It turns a known
source range into repeatable, reviewable deliverables using FFmpeg and optional
local faster-whisper transcription.
"""
from __future__ import annotations

import math
import textwrap
import hashlib
import json
from pathlib import Path

from .core import ASPECTS


LAYOUTS = {"original", "contain", "crop", "blur", "smart_crop"}
SUBTITLE_MODES = {"none", "sidecar", "burn"}
SUBTITLE_STYLES = {"clean", "bold", "boxed"}
WEBCAM_POSITIONS = {"top-left", "top-right", "bottom-left", "bottom-right", "top-center"}
LANGUAGES = {"auto", "ru", "en", "uk", "de", "es", "fr"}
MODELS = {"tiny", "base", "small", "medium"}
QUALITY = {"fast", "balanced", "high"}


def _finite(value, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: требуется число.") from None
    if not math.isfinite(result):
        raise ValueError(f"{name}: число должно быть конечным.")
    return result


def build_segment_ranges(duration: float, *, start: float = 0.0, end: float | None = None,
                         mode: str = "duration", segment_seconds: float = 300.0,
                         segment_count: int = 10, overlap_seconds: float = 0.0,
                         max_segments: int = 1200) -> list[dict]:
    """Build deterministic, gap-free source ranges; overlap is shared at joins."""
    duration = _finite(duration, "Длительность источника")
    start = _finite(start, "Начало")
    end = duration if end is None else _finite(end, "Конец")
    overlap = _finite(overlap_seconds, "Нахлёст")
    if duration < 1 or start < 0 or end > duration + 0.05 or end - start < 1:
        raise ValueError("Диапазон должен быть внутри видео и длиться не менее секунды.")
    end = min(duration, end)
    if overlap < 0 or overlap > 10:
        raise ValueError("Нахлёст должен быть от 0 до 10 секунд.")
    if mode == "count":
        if type(segment_count) is not int or isinstance(segment_count, bool) or not 1 <= segment_count <= max_segments:
            raise ValueError(f"Количество частей должно быть от 1 до {max_segments}.")
        if segment_count > int((end - start) // 1):
            raise ValueError("Количество частей слишком велико для выбранного диапазона.")
        length = (end - start) / segment_count
        base = [(start + i * length, start + (i + 1) * length) for i in range(segment_count)]
    elif mode == "duration":
        segment_seconds = _finite(segment_seconds, "Длительность части")
        if not 1 <= segment_seconds <= 14400:
            raise ValueError("Длительность одной части должна быть от 1 секунды до 4 часов.")
        count = int(math.ceil((end - start) / segment_seconds))
        if count > max_segments:
            raise ValueError(f"Получится {count} файлов. Максимум за один запуск: {max_segments}.")
        base = []
        cursor = start
        while cursor < end - 1e-6:
            nxt = min(end, cursor + segment_seconds)
            if nxt - cursor < 1 and base:
                base[-1] = (base[-1][0], end)
                break
            base.append((cursor, nxt))
            cursor = nxt
    else:
        raise ValueError("Режим деления должен быть duration или count.")

    if overlap and overlap >= min(b - a for a, b in base):
        raise ValueError("Нахлёст должен быть короче самой маленькой части.")
    result = []
    half = overlap / 2.0
    for index, (a, b) in enumerate(base):
        actual_a = max(start, a - (half if index else 0))
        actual_b = min(end, b + (half if index < len(base) - 1 else 0))
        if actual_b - actual_a < 1:
            raise ValueError("Один из получившихся сегментов короче секунды.")
        result.append({
            "index": index + 1,
            "start": round(actual_a, 3),
            "end": round(actual_b, 3),
            "duration": round(actual_b - actual_a, 3),
            "base_start": round(a, 3),
            "base_end": round(b, 3),
        })
    return result


def validate_creator_options(options: dict, width: int, height: int) -> dict:
    opts = dict(options or {})
    aspect = opts.get("aspect", "9:16")
    if aspect not in ASPECTS:
        raise ValueError("Недопустимый формат кадра.")
    layout = opts.get("layout", "blur" if aspect == "9:16" else "contain")
    if layout not in LAYOUTS:
        raise ValueError("Неизвестный шаблон кадрирования.")
    quality = opts.get("quality", "fast")
    if quality not in QUALITY:
        raise ValueError("Неизвестное качество экспорта.")
    subtitle_mode = opts.get("subtitle_mode", "none")
    if subtitle_mode not in SUBTITLE_MODES:
        raise ValueError("Неизвестный режим субтитров.")
    subtitle_style = opts.get("subtitle_style", "clean")
    if subtitle_style not in SUBTITLE_STYLES:
        raise ValueError("Неизвестный стиль субтитров.")
    model = opts.get("whisper_model", "tiny")
    language = opts.get("language", "auto")
    if model not in MODELS:
        raise ValueError("Неизвестная модель Whisper.")
    if language not in LANGUAGES:
        raise ValueError("Неизвестный язык субтитров.")

    webcam_raw = opts.get("webcam") or {}
    if not isinstance(webcam_raw, dict):
        raise ValueError("Настройки вебки имеют неверный формат.")
    webcam = {"enabled": bool(webcam_raw.get("enabled", False))}
    if webcam["enabled"]:
        if width < 64 or height < 64:
            raise ValueError("Не удалось определить разрешение исходника для выделения вебки.")
        crop = webcam_raw.get("crop")
        if not isinstance(crop, dict):
            raise ValueError("Выдели прямоугольник вебки на предпросмотре.")
        coords = {k: _finite(crop.get(k), f"Область вебки {k}") for k in ("x", "y", "w", "h")}
        if not (0 <= coords["x"] < 1 and 0 <= coords["y"] < 1 and
                0.02 <= coords["w"] <= 1 and 0.02 <= coords["h"] <= 1 and
                coords["x"] + coords["w"] <= 1.00001 and
                coords["y"] + coords["h"] <= 1.00001):
            raise ValueError("Область вебки должна находиться внутри исходного кадра.")
        position = webcam_raw.get("position", "bottom-right")
        if position not in WEBCAM_POSITIONS:
            raise ValueError("Неизвестное положение вебки.")
        split_screen = webcam_raw.get("split_screen", False)
        if type(split_screen) is not bool:
            raise ValueError("Некорректная настройка Split Screen.")
        if split_screen and (aspect != "9:16" or position != "top-center"):
            raise ValueError("Split Screen доступен только для вертикального кадра с камерой сверху.")
        size = 0.78 if split_screen else _finite(webcam_raw.get("size", 0.28), "Размер вебки")
        if not 0.12 <= size <= 0.90:
            raise ValueError("Размер вебки должен быть от 12% до 90% ширины холста.")
        webcam.update({"crop": coords, "position": position, "size": size,
                       "split_screen": split_screen,
                       "mask_original": bool(webcam_raw.get("mask_original", True))})
    if layout == "smart_crop" and webcam.get("enabled"):
        raise ValueError("Smart Crop предназначен для кадра с лицом. Для переноса вебки выбери «Центр + Blur».")
    smart_raw = opts.get("smart_reframe") or {}
    if not isinstance(smart_raw, dict):
        raise ValueError("Настройки Smart Reframing имеют неверный формат.")
    keyframes = smart_raw.get("keyframes") or []
    if layout == "smart_crop" and not 1 <= len(keyframes) <= 180:
        raise ValueError("Для Smart Crop сначала выполни локальный анализ лица.")
    clean_keyframes = []
    for row in keyframes[:180]:
        if not isinstance(row, dict):
            continue
        try:
            t = _finite(row.get("time"), "Время ключевого кадра")
            cx = _finite(row.get("cx"), "Координата лица X")
            cy = _finite(row.get("cy"), "Координата лица Y")
        except ValueError:
            continue
        if t < 0 or not 0 <= cx <= 1 or not 0 <= cy <= 1:
            continue
        clean_keyframes.append({"time": t, "cx": cx, "cy": cy})
    if layout == "smart_crop" and not clean_keyframes:
        raise ValueError("В Smart Reframing нет пригодных координат лица.")
    time_offset = _finite(smart_raw.get("time_offset", 0), "Смещение Smart Reframing")
    subtitle_position = opts.get("subtitle_position", "bottom")
    if subtitle_position not in {"bottom", "top", "center"}:
        raise ValueError("Неизвестное положение субтитров.")
    gray_tint = _finite(opts.get("gray_tint", 0), "Сила серой вуали")
    if not 0 <= gray_tint <= 10:
        raise ValueError("Серая вуаль должна быть в диапазоне от 0 до 10%.")
    mirror = opts.get("mirror", False)
    if not isinstance(mirror, bool):
        raise ValueError("Параметр зеркального отражения должен быть логическим.")
    return {
        "aspect": aspect, "layout": layout, "quality": quality,
        "subtitle_mode": subtitle_mode, "subtitle_style": subtitle_style,
        "subtitle_position": subtitle_position,
        "whisper_model": model, "language": language, "webcam": webcam,
        "mirror": mirror, "gray_tint": round(gray_tint, 2),
        "smart_reframe": {"keyframes": clean_keyframes, "time_offset": time_offset},
    }


def _even(value: float) -> int:
    return max(2, int(round(value / 2.0)) * 2)


def _ffmpeg_filter_path(path: str | Path) -> str:
    # Filtergraph parser escaping; subprocess is passed as an argv list (no shell).
    value = str(Path(path).resolve()).replace("\\", "/")
    value = value.replace(":", r"\:").replace("'", r"\'").replace(",", r"\,")
    return value


def _caption_scale(value=100) -> int:
    try:s=float(value)
    except (TypeError,ValueError):s=100
    return max(50,min(150,round(s))) if math.isfinite(s) else 100


def _caption_metrics(style, width, height, position, size=100):
    font=max(8,round(min(width,height)*.052*_caption_scale(size)/100))
    align={"bottom":2,"top":8,"center":5}.get(position,2)
    margin=round(height*(.12 if position=="bottom" else .07))
    edge=round(width*.08)
    return font,align,margin,edge


def subtitle_style(style: str, width: int, height: int, position: str = "bottom", size=100) -> str:
    # SRT's implicit libass PlayResY is 288, not the output height.
    font,align,margin,edge=_caption_metrics(style,width,height,position,size)
    factor=288/max(1,height)
    return (f"FontName=Arial,FontSize={font*factor:.3f},Bold={1 if style=='bold' else 0},"
            f"Outline={max(.4,font*.065*factor):.3f},Shadow=0,Alignment={align},MarginV={round(margin*factor)},"
            f"MarginL={round(edge*factor)},MarginR={round(edge*factor)},"
            f"BorderStyle={3 if style=='boxed' else 1},BackColour=&H90000000")


def subtitle_filter(path,width,height,style="clean",position="bottom",size=100,*,font_directory=None):
    escaped=_ffmpeg_filter_path(path)
    if Path(path).suffix.lower()=='.ass':
        return f"ass=filename='{escaped}'"+(f":fontsdir='{_ffmpeg_filter_path(font_directory)}'" if font_directory else "")
    return f"subtitles=filename='{escaped}':force_style='{subtitle_style(style,width,height,position,size)}'"


def write_caption_ass(cues, output, width, height, style="clean",position="bottom",size=100, *, design=None, font_root=None):
    """Explicit output coordinate system, so libass size and margin are predictable."""
    from .caption_design import normalize_design,font_record,ass_color,caption_events
    d=normalize_design(design,style=style,position=position,size=size)
    style,position,size=d['style'],d['position'],d['size']
    font,align,margin,edge=_caption_metrics(style,width,height,position,size)
    rec=font_record(d['font_id'],font_root)
    bold=1 if style=='bold' or rec['bold'] else 0
    color=ass_color(d['color']);outline_color=ass_color(d['outline_color'])
    outline=font*d['outline']/100;shadow=font*d['shadow']/100
    header=(
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        "\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{rec['family']},{font},{color},{color},{outline_color},&H90000000,{bold},0,0,0,100,100,0,0,{3 if style=='boxed' else 1},{outline:.3f},{shadow:.3f},{align},{edge},{edge},{margin},1\n"
        "\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    def stamp(sec):
        cs=max(0,round(float(sec)*100));h,cs=divmod(cs,360000);m,cs=divmod(cs,6000);seconds,cs=divmod(cs,100)
        return f"{h}:{m:02}:{seconds:02}.{cs:02}"
    lines=[]
    for cue in validate_subtitle_cues(cues,None):
        if stamp(cue['start'])==stamp(cue['end']):continue
        for start,end,caption in caption_events(cue,d):
            if stamp(start)!=stamp(end):
                lines.append(f"Dialogue: 0,{stamp(start)},{stamp(end)},Default,,0,0,0,,{caption}\n")
    Path(output).write_text(header+''.join(lines),encoding='utf-8-sig')
    return Path(output)


def build_creator_render_command(input_file: str | Path, output_file: str | Path,
                                 start: float, duration: float, source_meta: dict,
                                 options: dict, *, subtitles_file: str | Path | None = None,
                                 ffmpeg: str = "ffmpeg", resolution: int=720, production_picture: bool=False) -> list[str]:
    """Render one segment with portrait layouts, optional webcam relocation and burn-in."""
    start = _finite(start, "Начало сегмента")
    duration = _finite(duration, "Длительность сегмента")
    if start < 0 or not 1 <= duration <= 14400:
        raise ValueError("Недопустимые границы сегмента.")
    width_src, height_src = int(source_meta.get("width") or 0), int(source_meta.get("height") or 0)
    if width_src < 2 or height_src < 2:
        raise ValueError("Не удалось определить разрешение исходного видео.")
    opts = validate_creator_options(options, width_src, height_src)
    from .core import output_dimensions
    width, height = output_dimensions(opts["aspect"],resolution)
    webcam = opts["webcam"]
    from .production_picture import gray_filter, blur_background_filter
    foreground_gray=gray_filter(opts['gray_tint']) if production_picture else ''
    graph = []
    split_screen = bool(webcam.get("enabled") and webcam.get("split_screen"))

    if webcam.get("enabled"):
        from .webcam_geometry import pixel_crop,fit_camera
        x,y,cw,ch=pixel_crop(webcam["crop"],width_src,height_src)
        if not split_screen:
            cam_w,cam_h,margin=fit_camera(cw,ch,width,height,webcam['size'],
                .28 if webcam['position']=='top-center' and opts['aspect']=='9:16' else .34)
        if webcam["mask_original"]:
            # FFmpeg's chroma blur radius must stay below the crop's chroma plane
            # dimensions. Small webcam selections therefore use a smaller radius.
            mask_blur=max(1,min(18,min(cw,ch)//5))
            blur=f"boxblur={mask_blur}:2"
            if production_picture and opts['quality']=='balanced' and min(cw,ch)>=96:
                # Downsample only the hidden patch. The visible camera uses
                # the original source pixels with its original Lanczos scale.
                blur=(f"scale={cw//8*2}:{ch//8*2}:flags=bilinear,boxblur=5:2,"
                      f"scale={cw}:{ch}:flags=fast_bilinear")
            graph += [
                "[0:v]split=3[base][patchsrc][camsrc]",
                f"[patchsrc]crop={cw}:{ch}:{x}:{y},{blur}[patch]",
                f"[base][patch]overlay={x}:{y}[clean]",
            ]
        else:
            graph.append("[0:v]split=2[clean][camsrc]")
    else:
        graph.append("[0:v]null[clean]")

    if split_screen:
        # A dedicated, edge-to-edge top region. Fill by cropping inside the
        # source camera rectangle only; never stretch it or reveal the game.
        top=_even(height/3);lower=height-top
        graph.append(f"[camsrc]crop={cw}:{ch}:{x}:{y},"
                     f"scale={width}:{top}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,"
                     f"crop={width}:{top},setsar=1,format=yuv420p[camtop]")
        if opts["layout"]=="crop":
            graph.append(f"[clean]scale={width}:{lower}:force_original_aspect_ratio=increase:force_divisible_by=2,"
                         f"crop={width}:{lower}{foreground_gray},setsar=1,format=yuv420p[gamebottom]")
        else:
            # Contain preserves the entire game frame, with its own lower
            # background. No backdrop or decorative border on the camera.
            graph += ["[clean]split=2[bgsrc][fgsrc]",
                      f"[bgsrc]{blur_background_filter(width,lower)}[lowerbg]",
                      f"[fgsrc]scale={width}:{lower}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1{foreground_gray}[lowerfg]",
                      "[lowerbg][lowerfg]overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1,format=yuv420p[gamebottom]"]
        graph.append("[camtop][gamebottom]vstack=inputs=2:shortest=1[canvas]")
    elif webcam.get("enabled") and webcam.get("position")=="top-center" and opts["aspect"]=="9:16":
        top=_even(max(height*.12,cam_h+2*margin)); lower=height-top
        scaler="flags=bilinear:" if production_picture and opts['quality']=='balanced' and width_src>width else ""
        game=(f"[fgsrc]scale={width}:{lower}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={width}:{lower}{foreground_gray}[game]"
              if opts["layout"]=="crop" else f"[fgsrc]scale={width}:{lower}:{scaler}force_original_aspect_ratio=decrease:force_divisible_by=2{foreground_gray}[game]")
        graph += ["[clean]split=2[bgsrc][fgsrc]",
                  f"[bgsrc]{blur_background_filter(width,height)}[bg]" if production_picture else f"[bgsrc]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},boxblur=24:3[bg]",
                  game,f"[bg][game]overlay=(W-w)/2:{top}+(H-{top}-h)/2:shortest=1[canvas]"]
    elif opts["layout"] == "blur":
        graph += [
            "[clean]split=2[bgsrc][fgsrc]",
            f"[bgsrc]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},boxblur=26:3[bg]",
            f"[fgsrc]scale={width}:{height}:force_original_aspect_ratio=decrease[fg]",
            "[bg][fg]overlay=(W-w)/2:(H-h)/2[canvas]",
        ]
    elif opts["layout"] == "crop":
        graph.append(
            f"[clean]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}[canvas]"
        )
    elif opts["layout"] == "smart_crop":
        from .smart_reframe import smart_crop_filter
        smart = opts["smart_reframe"]
        crop_filter = smart_crop_filter(width_src, height_src, width, height,
            smart["keyframes"], time_offset=smart["time_offset"] if smart["time_offset"] else start)
        graph.append(f"[clean]{crop_filter}[canvas]")
    else:  # contain and original both preserve all source pixels; original uses the selected canvas.
        graph.append(
            f"[clean]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black[canvas]"
        )

    current = "canvas"
    if webcam.get("enabled") and not split_screen:
        crop_x,crop_y,crop_w,crop_h=x,y,cw,ch
        positions = {
            "top-center": ((width-cam_w)//2, margin),
            "top-left": (margin, margin),
            "top-right": (width - cam_w - margin, margin),
            "bottom-left": (margin, height - cam_h - margin),
            "bottom-right": (width - cam_w - margin, height - cam_h - margin),
        }
        px, py = positions[webcam["position"]]
        graph += [
            f"[camsrc]crop={crop_w}:{crop_h}:{crop_x}:{crop_y},"
            f"scale={cam_w}:{cam_h}:flags=lanczos,setsar=1,drawbox=x=0:y=0:w=iw:h=ih:color=white@0.9:t=3[cam]",
            f"[canvas][cam]overlay={px}:{py}:shortest=1[withcam]",
        ]
        current = "withcam"

    # Mirror the finished picture composition so a relocated webcam is mirrored
    # together with gameplay. Subtitles are added afterwards and remain readable.
    if opts["mirror"]:
        graph.append(f"[{current}]hflip[mirrored]")
        current = "mirrored"
    if opts["gray_tint"] > 0 and not production_picture:
        opacity = opts["gray_tint"] / 100.0
        graph.append(
            f"[{current}]drawbox=x=0:y=0:w=iw:h=ih:"
            f"color=0x808080@{opacity:.3f}:t=fill[graytint]"
        )
        current = "graytint"

    if production_picture:
        graph.append(f"[{current}]scale=iw:ih:out_range=tv,format=yuv420p[studio_range]")
        current = "studio_range"

    if opts["subtitle_mode"] == "burn" and subtitles_file:
        filt=subtitle_filter(subtitles_file,width,height,opts["subtitle_style"],opts.get("subtitle_position","bottom"))
        graph.append(f"[{current}]{filt},setsar=1[v]")
    else:
        graph.append(f"[{current}]setsar=1[v]")

    preset, crf = {"fast": ("veryfast", "24"),
                   "balanced": ("medium", "21"),
                   "high": ("slow", "18")}[opts["quality"]]
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
           "-ss", f"{start:.3f}", "-i", str(input_file), "-t", f"{duration:.3f}",
           "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "0:a:0?"]
    if production_picture:cmd[cmd.index("-filter_complex"):cmd.index("-filter_complex")]=["-filter_complex_threads","2"]
    if source_meta.get("audio", True):
        cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
    else:
        cmd += ["-an"]
    cmd += ["-r", "30", "-c:v", "libx264", "-preset", preset, "-crf", crf,
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats", str(output_file)]
    return cmd


def _srt_time(seconds: float) -> str:
    ms = max(0, int(round(float(seconds) * 1000)))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def compact_caption_cues(rows, *, max_line=24, duration=None):
    """At most two lines, split on real word timestamps and silence where available."""
    out=[]
    def emit(start,end,text,timed=None):
        start=max(0.,float(start));end=float(end)
        if duration is not None:end=min(end,duration)
        if end<=start+.025 or not text.strip():return
        out.append({'start':round(start,3),'end':round(end,3),'text':text,**({'words':timed} if timed else {})})
    def wrap(text):
        return textwrap.wrap(text,width=max_line,break_long_words=True,break_on_hyphens=False)
    for row in rows or []:
        try:start,end=float(row['start']),float(row['end'])
        except (KeyError,TypeError,ValueError):continue
        if not math.isfinite(start+end) or end<=start:continue
        words=[]
        for w in row.get('words') or []:
            try:
                a,b=float(w['start']),float(w['end']);text=str(w.get('word') or w.get('text') or '').strip()
                if text and math.isfinite(a+b) and b>a:words.append((max(start,a),min(end,b),text))
            except (KeyError,TypeError,ValueError):continue
        if words:
            words.sort()
            group=[];timed=[];a=b=0.
            for x,y,t in words:
                if y<=x:continue
                proposed=' '.join(group+[t])
                if group and (x-b>.38 or y-a>3.0 or len(wrap(proposed))>2):
                    emit(a,b,'\n'.join(wrap(' '.join(group))),timed);group=[];timed=[]
                if not group:a=x
                group.append(t);timed.append({'start':x,'end':y,'text':t});b=y
                if t.endswith(('.', '!', '?')) or len(wrap(' '.join(group)))>=2 and len(' '.join(group))>=max_line*1.7:
                    emit(a,b,'\n'.join(wrap(' '.join(group))),timed);group=[];timed=[]
            if group:emit(a,b,'\n'.join(wrap(' '.join(group))),timed)
        else:
            # Cached coarse transcript: approximate timing within the original cue,
            # never extend beyond it or keep a single subtitle visible indefinitely.
            lines=wrap(' '.join(str(row.get('text') or '').split()))
            groups=['\n'.join(lines[i:i+2]) for i in range(0,len(lines),2)]
            if not groups:continue
            total=sum(len(g) for g in groups);cursor=start
            for g in groups:
                next_time=min(end,cursor+(end-start)*len(g)/max(1,total))
                emit(cursor,min(next_time,cursor+3.),g);cursor=next_time
    out.sort(key=lambda r:(r['start'],r['end']))
    clean=[]
    for i,r in enumerate(out):
        if i+1<len(out):r['end']=min(r['end'],out[i+1]['start'])
        if r['end']>r['start']+.025:clean.append(r)
    from .caption_design import check_words
    for cue in clean:
        words=check_words(cue)
        if words:cue['words']=words
        else:cue.pop('words',None)
    return clean


def build_srt(rows: list[dict], *, max_line: int = 42) -> str:
    return "".join(f"{i}\n{_srt_time(c['start'])} --> {_srt_time(c['end'])}\n{c['text']}\n\n"
                   for i,c in enumerate(compact_caption_cues(rows,max_line=max_line),1))


def extract_segment_audio_command(source: str | Path, output_wav: str | Path,
                                  start: float, duration: float, *, ffmpeg="ffmpeg") -> list[str]:
    return [ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
            "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{duration:.3f}",
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(output_wav)]



def asr_cache_key(source: dict, start: float, end: float, model: str, language: str) -> str:
    """Stable cache identity for an exact source interval and ASR configuration."""
    identity = {"source_id": str(source.get("id") or "")}
    local = Path(source.get("local_path") or "")
    if local.is_file():
        stat = local.stat()
        identity.update({"path": str(local.resolve()), "size": stat.st_size,
                         "mtime_ns": stat.st_mtime_ns})
    else:
        identity["original"] = str(source.get("original") or "")
    payload = {"identity": identity, "start": round(_finite(start, "Начало ASR"), 3),
               "end": round(_finite(end, "Конец ASR"), 3),
               "model": str(model), "language": str(language), "schema": 1}
    if payload["start"] < 0 or payload["end"] <= payload["start"]:
        raise ValueError("Неверный диапазон для ASR-кэша.")
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def parse_srt(text: str, *, max_cues: int = 10000) -> list[dict]:
    """Parse ordinary SRT timestamps while preserving multiline cue text."""
    import re
    raw = str(text or "").replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", raw.strip()) if raw.strip() else []
    if len(blocks) > max_cues:
        raise ValueError(f"Слишком много субтитров. Максимум: {max_cues}.")
    cues = []
    stamp = re.compile(r"^(\d{2,}:\d{2}:\d{2})[,.](\d{1,3})$")
    def seconds(value: str) -> float:
        m = stamp.fullmatch(value.strip())
        if not m: raise ValueError("Некорректный таймкод SRT.")
        hh, mm, ss = (int(x) for x in m.group(1).split(":"))
        ms = int(m.group(2).ljust(3, "0"))
        return hh*3600 + mm*60 + ss + ms/1000
    for block in blocks:
        lines = block.split("\n")
        time_line = next((i for i,line in enumerate(lines) if "-->" in line), -1)
        if time_line < 0: continue
        left, right = [part.strip().split()[0] for part in lines[time_line].split("-->",1)]
        start, end = seconds(left), seconds(right)
        caption = "\n".join(lines[time_line+1:]).strip()
        if not caption: continue
        cues.append({"start": round(start,3), "end": round(end,3), "text": caption[:500]})
    return validate_subtitle_cues(cues, None)


def validate_subtitle_cues(cues: list[dict], duration: float | None) -> list[dict]:
    if not isinstance(cues, list) or len(cues) > 10000:
        raise ValueError("Список субтитров должен содержать не более 10 000 строк.")
    clean=[]
    for row in cues:
        if not isinstance(row, dict): continue
        start=_finite(row.get("start"), "Начало субтитра")
        end=_finite(row.get("end"), "Конец субтитра")
        text=str(row.get("text") or "").replace("\x00", "").strip()
        if not text: continue
        if len(text)>500: raise ValueError("Одна строка субтитров не должна превышать 500 символов.")
        if start<0 or end<=start or end-start>120:
            raise ValueError("Проверь тайминг субтитров: длительность строки должна быть от 0 до 120 секунд.")
        if duration is not None and end>float(duration)+.05:
            raise ValueError("Субтитр выходит за пределы видео.")
        cue={"start":round(start,3),"end":round(end,3),"text":text}
        from .caption_design import check_words
        words=check_words({**cue,'words':row.get('words')})
        if words:cue['words']=words
        clean.append(cue)
    clean.sort(key=lambda x:(x["start"],x["end"]))
    return clean


def serialize_srt(cues: list[dict], duration: float | None = None) -> str:
    rows=validate_subtitle_cues(cues,duration)
    return "".join(f"{i}\n{_srt_time(row['start'])} --> {_srt_time(row['end'])}\n{row['text']}\n\n"
                   for i,row in enumerate(rows,1))


def build_subtitle_burn_command(input_file: str | Path, output_file: str | Path,
                                subtitles_file: str | Path, width: int, height: int,
                                style: str = "bold", position: str = "bottom",
                                quality: str = "balanced", ffmpeg: str = "ffmpeg", size=100, *, font_directory=None) -> list[str]:
    if style not in SUBTITLE_STYLES or position not in {"bottom", "top", "center"}:
        raise ValueError("Неверный стиль или положение субтитров.")
    if quality not in QUALITY: raise ValueError("Неизвестное качество экспорта.")
    filt=subtitle_filter(subtitles_file,width,height,style,position,size,font_directory=font_directory)
    preset,crf={"fast":("veryfast","24"),"balanced":("medium","21"),"high":("slow","18")}[quality]
    return [ffmpeg,"-hide_banner","-nostdin","-y","-loglevel","error","-i",str(input_file),
            "-vf",f"{filt},setsar=1",
            "-map","0:v:0","-map","0:a:0?","-c:v","libx264","-preset",preset,"-crf",crf,
            "-pix_fmt","yuv420p","-c:a","aac","-b:a","160k","-movflags","+faststart",
            "-progress","pipe:1","-nostats",str(output_file)]


def locate_subtitle_sidecar(video_file: str | Path) -> Path | None:
    """Find an export's SRT, including v0.20 batch manifests with legacy naming."""
    video=Path(video_file).resolve()
    direct=video.with_suffix('.srt')
    if direct.is_file():return direct
    for manifest_name in ('segments.json','exports.json'):
        manifest=video.parent/manifest_name
        if not manifest.is_file() or manifest.stat().st_size>8_000_000:continue
        try:data=json.loads(manifest.read_text(encoding='utf-8'))
        except (OSError,ValueError):continue
        rows=data.get('segments',[]) if isinstance(data,dict) else data
        if not isinstance(rows,list):continue
        for row in rows:
            if not isinstance(row,dict):continue
            exported=Path(str(row.get('path') or '')).resolve() if row.get('path') else None
            if exported!=video:continue
            raw=row.get('subtitle') or row.get('subtitle_file')
            if not raw:continue
            candidate=Path(str(raw)).resolve()
            try:candidate.relative_to(video.parent)
            except ValueError:continue
            if candidate.is_file():return candidate
    return None
