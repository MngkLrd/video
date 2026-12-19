"""Public production workflow: a single request for either independent output."""
from __future__ import annotations

from pathlib import Path
import math
import re
from .remote import scan_option_range

from .core import GENRES, dependency_status, validate_twitch_vod
from .diagnostics import preflight, machine_status
from .episode_engine import REVISION, MAX_SHORTS


def _int(obj, key, default, low, high):
    n = obj.get(key, default)
    if type(n) is not int or not low <= n <= high:
        raise ValueError(f'{key}: допустимый диапазон {low}–{high}.')
    return n


def production_options(obj, *, remote=False, audio=True, deps=None, text_available=False):
    deps = dependency_status() if deps is None else deps
    output = obj.get('output', 'long')
    if output not in {'long', 'shorts', 'both'}:
        raise ValueError('Выберите тип результата.')
    long_mode=obj.get('long_mode','highlights')
    if long_mode not in {'highlights','conversation','digest'}:raise ValueError('Неизвестный режим длинного монтажа.')
    if long_mode in {'conversation','digest'} and output!='long':raise ValueError('Этот режим доступен для длинного видео.')
    retain=_int(obj,'retain_percent',70,10,100)
    focus=obj.get('conversation_focus','talk')
    if focus not in {'talk','talk_game'}:raise ValueError('Неизвестный профиль разговора.')
    genre = obj.get('genre', 'mixed')
    if genre not in GENRES:
        raise ValueError('Неизвестный тип контента.')
    analysis = obj.get('analysis', 'auto')
    requested_analysis=analysis
    mixed=obj.get('mixed_shorts',False)
    if type(mixed) is not bool:raise ValueError('Некорректный режим подбора Shorts.')
    if mixed and (output=='long' or analysis!='auto'):
        raise ValueError('Для реакций и историй выберите Shorts и автоматический анализ.')
    if analysis=='auto':
        from .components import cached_whisper_models
        analysis='speech' if deps.get('faster_whisper') and cached_whisper_models() and (remote or audio) else ('fast' if remote else 'balanced')
    # Auto must not throw away speech just to save a storyboard pass.
    adaptive_local=bool(not remote and requested_analysis=='auto')
    if analysis not in {'fast', 'balanced', 'speech', 'semantic', 'sparse'}:
        raise ValueError('Неизвестный метод отбора.')
    quality = obj.get('quality', 'balanced')
    if quality not in {'fast', 'balanced', 'high'}:
        raise ValueError('Неизвестное качество экспорта.')
    from .production_picture import visual_options
    picture=visual_options(obj)
    strength=obj.get('gray_strength',picture['gray_tint'] or 2)
    if type(strength) not in (int,float) or not math.isfinite(strength) or not .1<=strength<=10:raise ValueError('Сила серого эффекта: 0,1–10%.')
    picture['gray_strength']=round(float(strength),2)
    long_framing=obj.get('long_framing','contain')
    if long_framing not in {'crop','contain'}:raise ValueError('Выберите кадрирование длинного видео.')
    framing = obj.get('short_framing', 'contain')
    if framing not in {'crop', 'contain'}:
        raise ValueError('Выберите кадрирование Shorts.')
    from .hardware import PREFERENCES
    encoder=obj.get('encoder','auto')
    if encoder not in PREFERENCES:raise ValueError('Неизвестный кодировщик.')
    from .components import cached_whisper_models
    cached=cached_whisper_models()
    model = obj.get('whisper_model') or next((x for x in ('medium','small','base','tiny') if x in cached),'base')
    if model not in {'tiny', 'base', 'small', 'medium'}:
        raise ValueError('Неизвестная модель распознавания.')
    from .components import installed_ollama_models
    available=installed_ollama_models() if analysis=='semantic' else []
    qwen = obj.get('ollama_model') or next((x for x in ('qwen3.5:4b','qwen2.5:7b','qwen2.5:3b') if x in available),'qwen2.5:3b')
    if not isinstance(qwen,str) or not re.fullmatch(r'qwen[a-zA-Z0-9_.:-]{0,80}',qwen,re.I):
        raise ValueError('Неизвестная модель Qwen.')
    minutes = _int(obj, 'target_minutes', 20, 1, 240) if output != 'shorts' else 1
    count = _int(obj, 'short_count', 5, 1, MAX_SHORTS) if output != 'long' else 0
    short_min = _int(obj, 'short_min_seconds', 10, 3, 600) if count else 15
    short_max = _int(obj, 'short_max_seconds', 120, short_min, 600) if count else 60
    pacing=obj.get('short_pacing',False)
    if type(pacing) is not bool:raise ValueError('Некорректная настройка уплотнения Shorts.')
    pacing=bool(pacing and count and not mixed)
    if pacing and (remote or audio) and (not deps.get('faster_whisper') or model not in cached):
        raise ValueError('Для уплотнения речевых Shorts нужен Faster Whisper и выбранная установленная модель.')
    subtitles=obj.get('short_subtitles',False)
    if type(subtitles) is not bool:raise ValueError('Некорректная настройка субтитров.')
    subtitles=bool(subtitles and count)
    from .caption_design import normalize_design
    caption_design=normalize_design(obj.get('caption_design'))
    caption_censor=obj.get('caption_censor',True)
    if type(caption_censor) is not bool:raise ValueError('Неверный параметр автоцензуры текста.')
    censor=obj.get('censor_profanity',False)
    if type(censor) is not bool:raise ValueError('Некорректная настройка удаления мата.')
    if censor and not deps.get('faster_whisper'):
        raise ValueError('Для запикивания мата нужен Faster Whisper. Установите его в AI.')
    if censor and model not in cached:
        raise ValueError(f'Для запикивания скачайте Whisper {model} или выберите установленную модель.')
    if censor and not remote and not audio:
        raise ValueError('В исходнике нет аудиодорожки для запикивания.')
    if subtitles and not deps.get('faster_whisper') and not text_available:
        raise ValueError('Для Shorts с субтитрами установите Faster Whisper или используйте локальное видео с готовым SRT.')
    if long_mode in {'conversation','digest'}:
        # Speech-first full-source ASR, not top-N highlight analysis.
        analysis='semantic' if requested_analysis=='semantic' else 'speech'
        if not deps.get('faster_whisper') or model not in cached:
            raise ValueError('Умная выжимка и разговорный монтаж требуют установленный Faster Whisper и скачанную модель.')
    speech = analysis in {'speech','semantic'}
    existing_text=analysis=='semantic' and text_available and not remote and long_mode not in {'conversation','digest'}
    if speech and not deps.get('faster_whisper') and not existing_text:
        raise ValueError('Для Qwen нужен текст: Faster Whisper или готовые субтитры .srt рядом с локальным видео. Для обычного отбора выберите Play.')
    if (speech and not existing_text or (subtitles and not text_available)) and model not in cached:
        raise ValueError(f'Whisper {model} не скачан. Выберите готовую модель ({", ".join(cached) or "нет установленных"}) или скачайте её в AI.')
    if speech and not remote and not audio and not existing_text:
        raise ValueError('В исходнике нет аудиодорожки. Выберите анализ звука и кадра.')
    # Keep discovery independent of output format to reuse the VOD checkpoint
    # when generating Shorts and several compilations from the same stream.
    backend = ('multimodal' if speech and not existing_text else 'visual') if analysis != 'fast' else ('audio' if remote or audio else 'visual')
    # An audio-first scan is much lighter; for speech content use the full
    # transcript, and for gameplay/mixed sources inspect actual frames.
    if speech and ((remote and requested_analysis=='auto') or genre=='talk' or long_mode in {'conversation','digest'}) and not existing_text:
        backend = 'speech'
    # Auto short-form gaming discovery can use lightweight visual evidence
    # instead of transferring hours of audio. Manual audio/speech modes remain.
    adaptive=False
    hybrid_visual=bool(requested_analysis=='auto' and long_mode!='conversation')
    scan = 'storyboard' if adaptive or remote and analysis=='sparse' else 'fast_audio' if remote and backend in {'audio','speech'} else 'legacy_chunks'
    bounds={}
    for key in ('range_start_seconds','range_end_seconds'):
        v=obj.get(key)
        if v is not None:
            if type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=604800:raise ValueError('Некорректный таймкод поиска.')
            bounds[key]=round(v,3)
    if bounds.get('range_end_seconds',604800)-bounds.get('range_start_seconds',0)<3:
        raise ValueError('Отрезок поиска должен длиться не менее 3 секунд.')
    brief=str(obj.get('editorial_brief') or '').strip()
    if len(brief)>500:raise ValueError('Описание интересных моментов: до 500 знаков.')
    if brief and analysis!='semantic':raise ValueError('Редакторское задание использует Qwen. Выберите смысловой анализ.')
    refresh_analysis=obj.get('refresh_analysis',False)
    if type(refresh_analysis) is not bool:raise ValueError('Некорректный запрос повторного анализа.')
    combine=obj.get('combine_shorts',False)
    if type(combine) is not bool:raise ValueError('Некорректная настройка объединения Shorts.')
    if mixed:combine=False
    webcam=obj.get('webcam_mode','off')
    if webcam not in {'off','auto','top-left','top-right','bottom-left','bottom-right','middle-left','middle-right','top-center','bottom-center'}:raise ValueError('Неизвестное положение вебки.')
    split_screen=obj.get('webcam_split_screen',False)
    if type(split_screen) is not bool:raise ValueError('Некорректная настройка Split Screen.')
    split_screen=split_screen and output!='long'
    if split_screen and webcam=='off':webcam='auto'
    webcam_crop=obj.get('webcam_crop') if webcam!='off' else None
    if webcam_crop is not None:
        if not isinstance(webcam_crop,dict):raise ValueError('Некорректная область вебки.')
        values=[webcam_crop.get(k) for k in ('x','y','w','h')]
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in values):raise ValueError('Некорректная область вебки.')
        x,y,w,h=values
        if x<0 or y<0 or w<.02 or h<.02 or x+w>1.000001 or y+h>1.000001:raise ValueError('Область вебки выходит за исходный кадр.')
        webcam_crop=dict(zip(('x','y','w','h'),values))
    if webcam!='off' and webcam_crop is None and not deps.get('opencv'):raise ValueError('Для поиска границ вебки нужен OpenCV. Установите его в AI.')
    webcam_trim=obj.get('webcam_trim_borders',True)
    if type(webcam_trim) is not bool:raise ValueError('Некорректная настройка пустых полос вебки.')
    size=obj.get('webcam_size',78)
    if type(size) is not int or not 15<=size<=90:
        if split_screen:size=78
        else:raise ValueError('Размер вебки: 15–90% ширины.')
    resolution=obj.get('resolution',720)
    if type(resolution) is not int or resolution not in (720,1080):raise ValueError('Разрешение: 720p или 1080p.')
    return {**bounds,**picture,'long_framing':long_framing,'sparse_visual':analysis=='sparse' or (adaptive_local and hybrid_visual),'sparse_with_audio':adaptive_local,'hybrid_visual':hybrid_visual,'production':True,'episode_revision':REVISION,'requested_analysis':requested_analysis,
            'editorial_brief':brief,'refresh_analysis':refresh_analysis,'resolution':resolution,
            'encoder':encoder,'webcam_layout_revision':4,'webcam_split_screen':split_screen,'webcam_trim_borders':webcam_trim,'short_subtitles':subtitles,'short_pacing':pacing,'caption_censor':caption_censor,'caption_design':caption_design,'censor_profanity':censor,
            'transcript_mode':'existing' if existing_text else 'recognize','captions_existing_only':bool(text_available and model not in cached),'combine_shorts':combine,'mixed_shorts':mixed,'webcam_mode':webcam,'webcam_size':size/100,'webcam_crop':webcam_crop, 'production_output':output, 'genre':genre, 'backend':backend,
            'scan_mode':scan, 'adaptive_storyboard':adaptive, 'fast_chunk_seconds':180 if long_mode=='digest' else 120, 'fast_startup_chunk_seconds':15, 'chunk_seconds':600,
            'language':'auto', 'whisper_model':model, 'review_ollama':analysis=='semantic',
            'ollama_model':qwen, 'ollama_review':analysis=='semantic',
            'min_seconds':3, 'max_seconds':120, 'limit':200, 'max_scenes':200,
            'frame_interval':3, 'min_score':_int(obj,'min_score',15,0,100),
            'target_minutes':minutes,'long_mode':long_mode,'retain_percent':retain,'conversation_focus':focus, 'short_count':count, 'short_min_seconds':short_min,
            'short_max_seconds':short_max, 'include_long':output!='shorts',
            'aspect':'16:9', 'short_aspect':'9:16', 'framing':long_framing,
            'short_framing':framing, 'quality':quality, 'factory_mode':'classic',
            'assembly_mode':'auto', 'order':'chronological', 'discovery_only':False,
            'llm_candidate_budget':min(MAX_SHORTS,max(80,minutes*6+count*3)) if output!='shorts' else min(MAX_SHORTS,max(20,count*6))}


def local_text(repo,source):
    """Use a timed SRT beside a local file, or its previously saved transcript."""
    from .creator_tools import parse_srt
    path=Path(source.get('local_path') or '').with_suffix('.srt')
    if path.is_file() and path.stat().st_size<=8_000_000:
        try:
            rows=parse_srt(path.read_text(encoding='utf-8-sig'))
            return [r for r in rows if r['end']<=source['duration']+.05]
        except (OSError,UnicodeError,ValueError):pass
    return repo.transcripts(source['id'])


def submit_production(app, obj):
    url = str(obj.get('url') or '').strip()
    sid = str(obj.get('source_id') or '').strip()
    folder=str(obj.get('folder_path') or '').strip().strip('"')
    if folder:
        if url or sid:raise ValueError('Выберите один тип источника.')
        return submit_folder(app,obj,folder)
    if bool(url) == bool(sid):
        raise ValueError('Вставьте ссылку Twitch VOD или выберите один источник из медиатеки.')
    deps = dependency_status()
    if not deps['ffmpeg'] or not deps['ffprobe']:
        raise ValueError('FFmpeg и FFprobe недоступны. Проверьте AI-компоненты.')
    source = app.repo.get('sources',sid) if sid else None
    if sid and not source:
        raise ValueError('Источник не найден.')
    cleaned = validate_twitch_vod(url) if url else ''
    if cleaned:
        source = next((s for s in app.repo.all('sources') if s['kind']=='vod' and s['original']==cleaned), None)
    local = bool(source and source.get('local_path') and Path(source['local_path']).is_file())
    remote = not local
    if remote and not (cleaned or source and source['kind']=='vod'):
        raise ValueError('Локальный исходник недоступен.')
    if remote and not deps['yt_dlp']:
        raise ValueError('Для Twitch VOD требуется yt-dlp.')
    text_available=bool(local_text(app.repo,source)) if local and (obj.get('analysis')=='semantic' or obj.get('short_subtitles')) else False
    opts = production_options(obj,remote=remote,audio=bool(source.get('audio')) if source else True,deps=deps,text_available=text_available)
    if opts.get('short_subtitles'):
        from .caption_design import validate_font
        opts['caption_design']=validate_font(opts.get('caption_design'),app.repo.root)
    machine = machine_status(app.repo.settings['output_dir'])
    if not machine['writable_parent'] or machine['free_bytes'] < 500*1024**2:
        raise ValueError('Недостаточно места или нет доступа к папке экспорта.')
    if opts['review_ollama'] and remote:
        from .diagnostics import check_text_model
        check_text_model(opts['ollama_model'])
    if local:
        checked = preflight(opts,source,app.repo.settings['output_dir'])
        if not checked['ready']:
            raise ValueError('Предпроверка: '+'; '.join(checked['blockers']))
        a,b=scan_option_range(opts,source['duration'])
        if opts['short_count'] and not opts['include_long'] and b-a < (5 if opts.get('mixed_shorts') else opts['short_min_seconds']):
            raise ValueError('Исходник короче минимальной длительности Shorts.')
    if not source:
        source=app.add_vod(cleaned,opts['genre'])
    job_id = app.jobs.submit(source['id'],'local_auto' if local else 'remote_auto',opts)
    return {'source':source,'id':job_id,'mode':'local' if local else 'remote'}


def submit_folder(app,obj,folder):
    from .core import SUPPORTED_EXTENSIONS
    root=Path(folder).expanduser().resolve()
    if not root.is_dir():raise ValueError('Папка не найдена.')
    def natural(p):
        return tuple((0,int(t)) if t.isdigit() else (1,t.casefold()) for t in re.split(r'(\d+)',p.name))
    paths=sorted((p for p in root.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS),key=natural)
    if not paths:raise ValueError('В папке нет поддерживаемых видео.')
    if len(paths)>40:raise ValueError('За один выпуск выберите папку не более чем с 40 видео.')
    deps=dependency_status()
    if not deps.get('ffmpeg') or not deps.get('ffprobe'):raise ValueError('Нужны FFmpeg и FFprobe.')
    opts=production_options({**obj,'output':'long','long_mode':'conversation','range_start_seconds':None,'range_end_seconds':None},
                            remote=False,audio=True,deps=deps)
    if not machine_status(app.repo.settings['output_dir'])['writable_parent']:raise ValueError('Нет доступа к папке экспорта.')
    catalog={str(Path(s['local_path']).resolve()):s for s in app.repo.all('sources') if s.get('local_path')}
    sources=[]
    for path in paths:
        src=catalog.get(str(path.resolve())) or app.add_local(str(path),opts['genre'])
        if not src.get('audio'):raise ValueError(f'Нет звука в {path.name}. Уберите файл из папки.')
        sources.append(src)
    opts['source_ids']=[s['id'] for s in sources]
    opts['folder_label']=root.name
    job_id=app.jobs.submit(sources[0]['id'],'local_auto',opts)
    return {'source':sources[0],'id':job_id,'mode':'folder','count':len(sources)}
