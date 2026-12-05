"""Real file-level render checks. Not a semantic guarantee of publishability."""
from __future__ import annotations

from fractions import Fraction
import json
import math
import shutil
from pathlib import Path

from . import process as subprocess
from .supervision import capture as guarded_capture

from .core import probe_video, ASPECTS, make_clip_command, output_dimensions


def render_command(source: str, output: str, scene: dict, aspect: str, framing: str,
                   quality: str, has_audio: bool = True, smart_audio: bool = True, *, resolution: int=720, picture=None, source_size=None) -> list[str]:
    duration = float(scene['end'])-float(scene['start'])
    cmd = make_clip_command(source,output,float(scene['start']),duration,aspect,framing,quality,resolution=resolution)
    if picture is not None:
        from .production_picture import apply_picture_graph
        cmd=apply_picture_graph(cmd,*output_dimensions(aspect,resolution),framing,picture,source_size)
    index = cmd.index('-movflags')
    # CFR and uniform audio parameters make the FFmpeg concat demuxer reliable.
    extras=['-r','30']
    if has_audio:
        extras += ['-ar','48000']
        if smart_audio:
            # Extremely short fades prevent clicks without swallowing the first/last syllable.
            fade=max(.0,duration-.015)
            extras += ['-af',f'loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=in:st=0:d=0.015,afade=t=out:st={fade:.3f}:d=0.015']
    return cmd[:index]+extras+cmd[index:]


def _stream_duration(stream: dict) -> float | None:
    try:
        value=float(stream.get('duration'))
        if math.isfinite(value) and value>=0:
            return value
    except (TypeError,ValueError):
        pass
    try:
        return float(stream['duration_ts'])*float(Fraction(stream['time_base']))
    except (KeyError,TypeError,ValueError,ZeroDivisionError):
        return None


def verify_mp4(path: Path, expected_seconds: float, aspect: str, has_audio: bool,
               duration_tolerance: float = 0.5, sample_decode: bool = False,
               expected_fps: tuple[int, int] | None = None,
               expected_audio_range: tuple[float, float] | None = None, *, resolution: int=720,strict_av: bool=False) -> dict:
    """Verify actual MP4 streams, not just file existence.

    Short exports are fully decoded. Longer exports are sampled at the head,
    middle and tail to avoid doubling render time for hour-long compilations.
    """
    if not path.is_file() or path.stat().st_size < 1000:
        raise RuntimeError('Контроль качества: видеофайл отсутствует или пуст.')
    info=probe_video(path,include_streams=True)
    if not math.isfinite(info['duration']) or info['duration'] <= 0:
        raise RuntimeError('Контроль качества: отсутствует корректная длительность.')
    allowed=max(float(duration_tolerance),expected_seconds*.005)
    if abs(info['duration']-expected_seconds) > allowed:
        raise RuntimeError(f'Контроль качества: фактическая длительность {info["duration"]} c, ожидается {expected_seconds:.3f} c (допуск {allowed:.3f} c).')
    if (info['width'],info['height']) != output_dimensions(aspect,resolution):
        raise RuntimeError('Контроль качества: неверное разрешение результата.')

    streams=info.pop('streams')
    video=next((stream for stream in streams if stream.get('codec_type')=='video'),None)
    audio=next((stream for stream in streams if stream.get('codec_type')=='audio'),None)
    if not video:
        raise RuntimeError('Контроль качества: видеопоток отсутствует.')
    if has_audio and not audio:
        raise RuntimeError('Контроль качества: потеряна звуковая дорожка.')
    if video.get('pix_fmt') not in (None,'yuv420p'):
        raise RuntimeError(f'Контроль качества: неожиданный pixel format {video.get("pix_fmt")} (ожидается yuv420p).')

    actual_rate=str(video.get('avg_frame_rate') or video.get('r_frame_rate') or '0/1')
    actual_fps=None
    try:
        actual_fps=Fraction(actual_rate)
    except (ValueError,ZeroDivisionError):
        pass
    if expected_fps:
        expected_rate=Fraction(int(expected_fps[0]),int(expected_fps[1]))
        if actual_fps is None or actual_fps != expected_rate:
            raise RuntimeError(f'Контроль качества: FPS результата {actual_rate}, ожидалось {expected_rate.numerator}/{expected_rate.denominator}.')

    video_duration=_stream_duration(video)
    if video_duration is not None and abs(video_duration-expected_seconds)>max(allowed,.08):
        raise RuntimeError(f'Контроль качества: длительность видеопотока {video_duration:.3f} c не совпадает с проектом {expected_seconds:.3f} c.')
    frame_count=None
    try:
        raw_frames=video.get('nb_frames')
        frame_count=int(raw_frames) if raw_frames not in (None,'N/A') else None
    except (TypeError,ValueError):
        frame_count=None
    expected_frames=None
    if expected_fps:
        expected_frames=round(expected_seconds*expected_fps[0]/expected_fps[1])
        if frame_count is not None and abs(frame_count-expected_frames)>1:
            raise RuntimeError(f'Контроль качества: в файле {frame_count} кадров, ожидалось около {expected_frames}.')

    audio_duration=_stream_duration(audio) if audio else None
    if audio and audio_duration is not None and audio_duration>expected_seconds+max(.25,allowed):
        raise RuntimeError('Контроль качества: звуковая дорожка длиннее монтажной последовательности.')
    if strict_av and has_audio:
        # Compare ends of actual A/V streams, not just the container duration.
        tolerance=max(.30,min(2.,expected_seconds*.0015))
        if audio_duration is None or video_duration is None or abs(audio_duration-video_duration)>tolerance:
            raise RuntimeError('Контроль длинного видео: аудио и видео различаются по длительности.')
    skew_ms=None
    expected_audio_skew_ms=None
    if audio:
        try:
            video_start=float(video.get('start_time') or 0)
            audio_start=float(audio.get('start_time') or 0)
            skew_ms=round((audio_start-video_start)*1000,1)
            if expected_audio_range is not None:
                expected_audio_skew_ms=round((audio_start-float(expected_audio_range[0]))*1000,1)
                sync_tolerance=max(45.0,(2*1000*expected_fps[1]/expected_fps[0]) if expected_fps else 80.0)
                if abs(expected_audio_skew_ms)>sync_tolerance:
                    raise RuntimeError(f'Контроль качества: начало аудио отклоняется от монтажного плана на {expected_audio_skew_ms:.0f} мс.')
                expected_audio_duration=max(0.0,float(expected_audio_range[1])-float(expected_audio_range[0]))
                if audio_duration is not None and abs(audio_duration-expected_audio_duration)>max(.12,allowed):
                    raise RuntimeError(f'Контроль качества: длительность аудио {audio_duration:.3f} c, по монтажному плану {expected_audio_duration:.3f} c.')
        except (TypeError,ValueError):
            pass

    decoded=[]
    decode_mode='not_requested'
    if sample_decode:
        if not shutil.which('ffmpeg'):
            raise RuntimeError('FFmpeg недоступен для проверки декодирования.')
        if info['duration']<=20:
            cmd=['ffmpeg','-nostdin','-hide_banner','-v','error','-xerror','-i',str(path),
                 '-map','0:v:0','-map','0:a?','-f','null','-']
            decode_mode='full_decode'
            try:
                result=guarded_capture(cmd,capture_output=True,text=True,timeout=90)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError('Контроль качества: полное декодирование короткого MP4 превысило 90 секунд.') from exc
            if result.returncode:
                raise RuntimeError('Контроль качества: ошибка полного декодирования: '+result.stderr[-400:])
            decoded=['full']
        else:
            decode_mode='head_middle_tail'
            for sec in sorted(set([0.0,max(0.,info['duration']*.5-.25),max(0.,info['duration']-.55)])):
                cmd=['ffmpeg','-nostdin','-hide_banner','-v','error','-xerror','-ss',f'{sec:.3f}',
                     '-i',str(path),'-t','0.45','-map','0:v:0','-map','0:a?','-f','null','-']
                try:
                    result=guarded_capture(cmd,capture_output=True,text=True,timeout=40)
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError('Контроль качества: выборочная проверка декодирования превысила лимит времени.') from exc
                if result.returncode:
                    raise RuntimeError('Контроль качества: ошибка декодирования фрагмента: '+result.stderr[-240:])
                decoded.append(round(sec,3))

    if strict_av and has_audio and skew_ms is not None and abs(skew_ms)>120:
        raise RuntimeError('Контроль длинного видео: начало звука смещено относительно кадра.')
    sync_warning_offset=expected_audio_skew_ms if expected_audio_skew_ms is not None else skew_ms
    return {
        'ok':True,'scope':'ffprobe_streams_and_'+decode_mode,
        'duration':info['duration'],'video_stream_duration':video_duration,
        'audio_stream_duration':audio_duration,'width':info['width'],'height':info['height'],
        'fps':actual_rate,'expected_fps':f'{expected_fps[0]}/{expected_fps[1]}' if expected_fps else None,
        'frame_count':frame_count,'expected_frames_approx':expected_frames,
        'audio':bool(audio),'audio_sample_rate':int(audio.get('sample_rate') or 0) if audio else None,
        'av_start_skew_ms':skew_ms,'av_start_skew_warning':abs(sync_warning_offset)>80 if sync_warning_offset is not None else None,
        'expected_audio_start_skew_ms':expected_audio_skew_ms,
        'expected_audio_interval':list(expected_audio_range) if expected_audio_range else None,
        'sample_decoded_at_s':decoded,'decode_mode':decode_mode,'size':info['size'],
        'limitations':'Проверены структура потоков, FPS, длительность, начало A/V и декодирование. Смысловая непрерывность и синхронность речи с движением губ требуют просмотра.'
    }
