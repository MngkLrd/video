"""Real audio/speech analysis, transparent scores and optional local Ollama editor.

No fabricated transcript, simulated AI inference, or downloads without user opting in.
Audio peaks are a *signal*, never a stand-in for video understanding.
"""
from __future__ import annotations

import array
from bisect import bisect_left
from functools import lru_cache
import json
import math
import os
import re
import shutil
import statistics
import sys
import urllib.error
import urllib.request
from pathlib import Path
from . import process as subprocess
from .supervision import launch,process_options,read_blocks


# Keywords are hints, not claims of intent or semantics.
HOOKS = {
    # Conversational fillers ("кстати", "короче", "я думаю") are deliberately
    # excluded: they are not evidence that a moment is interesting.
    'ru': ('ахах', 'смешно', 'прикол', 'впервые', 'невероят', 'представля', 'случил',
           'никогда', 'ужас', 'безум', 'внезап', 'прикин', 'офиг', 'выиграл', 'побед',
           'не ожидал', 'не может быть', 'да ладно', 'серьёзно', 'реально'),
    'en': ('laugh', 'funny', 'never', 'insane', 'unbelievable', 'imagine', 'no way',
           'story', 'happened', 'what if', 'seriously', 'clutch', 'crazy', 'amazing',
           'oh my god', 'let us go')
}


def seconds_label(t: float) -> str:
    t = max(0, int(round(t)))
    return f'{t//3600:02d}:{(t//60)%60:02d}:{t%60:02d}'


def audio_loudness(video: Path, is_cancelled, progress=None, sample_rate=8000, window_s=1.0, *, start=0., end=None) -> list[float]:
    """RMS intensity dBFS for contiguous windows of mono PCM, streamed from FFmpeg.

    Uses O(window) memory regardless of VOD length, requires an audio track.
    """
    if not shutil.which('ffmpeg'):
        raise RuntimeError('Не установлен FFmpeg.')
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', *(['-ss',str(start)] if start else []),'-i',str(video),
           *(['-t',str(end-start)] if end is not None else []),'-vn', '-ac', '1', '-ar', str(sample_rate), '-f', 's16le', '-acodec',
           'pcm_s16le', 'pipe:1']
    guard=launch(lambda:subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                      stdin=subprocess.DEVNULL,bufsize=0,**process_options()),cancelled=is_cancelled,timeout=25)
    p=guard.proc
    chunk_size=int(sample_rate*window_s)*2
    levels=[]
    try:
        for data in read_blocks(p,chunk_size,is_cancelled,idle=60):
            sample=array.array('h')
            sample.frombytes(data[:len(data)//2*2])
            if sys.byteorder!='little':sample.byteswap()
            if not sample:continue
            rms=math.sqrt(sum(int(v)*int(v) for v in sample)/len(sample))/32768.
            levels.append(round(20*math.log10(max(rms,1e-7)),2))
            if progress and len(levels)%120==0:progress(len(levels))
        return levels
    finally:guard.close()


_whisper_gpu_disabled=False

@lru_cache(maxsize=1)
def _whisper_model_for_device(name: str, device: str):
    from faster_whisper import WhisperModel
    raw=os.getenv('TWITCH_CLIPPER_CPU_THREADS','').strip()
    try: threads=int(raw) if raw else min(8,max(2,(os.cpu_count() or 4)//2))
    except ValueError: threads=4
    threads=max(1,min(16,threads))
    from .whisper_delivery import cached_model_path
    local=cached_model_path(name)
    if local is None:raise RuntimeError(f'Модель Whisper {name} не скачана. Установите её в AI или выберите уже готовую модель.')
    return WhisperModel(str(local),device=device,compute_type='float16' if device=='cuda' else 'int8',cpu_threads=threads,local_files_only=True)

def whisper_device():
    if _whisper_gpu_disabled or os.getenv('TWITCH_CLIPPER_WHISPER_DEVICE','auto')=='cpu':return 'cpu'
    try:
        import ctranslate2
        return 'cuda' if ctranslate2.get_cuda_device_count()>0 else 'cpu'
    except Exception:return 'cpu'

def _whisper_model(name: str):
    return _whisper_model_for_device(name,whisper_device())

def transcribe_input(source, model_name: str, language: str, is_cancelled, progress=None, *, fast=False, status=None, word_timestamps=False):
    """Try CUDA where CTranslate2 and required CUDA/cuDNN libraries work.
    Retry a failed GPU inference from the beginning on CPU, not partial text."""
    global _whisper_gpu_disabled
    if model_name not in {'tiny','base','small','medium'}:raise ValueError('Неизвестная модель распознавания речи.')
    if language not in {'auto','ru','en','uk','de','es','fr'}:raise ValueError('Неизвестный язык.')
    from .whisper_delivery import cached_model_path
    if cached_model_path(model_name) is None:
        raise RuntimeError(f'Модель Whisper {model_name} не скачана. Выберите установленную модель в AI.')
    if status:status('Подготовка Whisper · проверка устройства')
    device=whisper_device()
    for attempt in range(2):
        if is_cancelled():raise InterruptedError('Анализ отменён')
        try:
            if status:status(f'Whisper {model_name} · {device.upper()} · подготовка модели')
            hits=_whisper_model_for_device.cache_info().hits
            model=_whisper_model_for_device(model_name,device)
            if status:status('Whisper · модель переиспользована' if _whisper_model_for_device.cache_info().hits>hits else 'Whisper · модель загружена')
            if status:status('Whisper · декодирование и VAD')
            seg_iter,info=model.transcribe(source,language=None if language=='auto' else language,
                beam_size=1 if fast else 5,best_of=1 if fast else 5,
                vad_filter=True,condition_on_previous_text=not fast,word_timestamps=word_timestamps)
            rows=[]
            if status:status('Whisper · распознавание речи')
            last_note=-10.
            for seg in seg_iter:
                if is_cancelled():raise InterruptedError('Анализ отменён')
                if seg.text and seg.text.strip():
                    row={'start':round(float(seg.start),3),'end':round(float(seg.end),3),'text':seg.text.strip()}
                    if word_timestamps:
                        row['words']=[{'start':round(float(w.start),3),'end':round(float(w.end),3),'word':w.word}
                                      for w in (seg.words or []) if w.start is not None and w.end is not None]
                    rows.append(row)
                if progress and float(seg.end)-last_note>=10:
                    last_note=float(seg.end);progress(last_note)
            return rows,str(info.language or language)
        except InterruptedError:raise
        except Exception:
            if device!='cuda' or attempt:raise
            # Missing CUDA/cuDNN, driver or VRAM. CPU fallback for the session.
            _whisper_gpu_disabled=True
            _whisper_model_for_device.cache_clear()
            device='cpu'
    raise RuntimeError('Whisper не смог распознать речь.')

def transcribe(video: Path, model_name: str, language: str, is_cancelled, progress=None, *, status=None, fast=False, word_timestamps=False) -> tuple[list[dict], str]:
    """Run speech recognition outside the single media queue's native process."""
    from .local_worker import run_local_stage
    from .persistent_whisper import CURRENT
    options={'path':str(video),'model':model_name,'language':language,'fast':bool(fast),'word_timestamps':bool(word_timestamps)}
    session=CURRENT.get()
    if session is not None:return session.run(options,cancelled=is_cancelled,progress=progress,status=status)
    return tuple(run_local_stage('whisper',options,cancelled=is_cancelled,progress=progress,status=status))


CANDIDATE_REVISION = 3


def _audio_events(levels: list[float]) -> list[tuple[float, float]]:
    events = []
    for i, level in enumerate(levels):
        if level < -56:
            continue
        nearby = levels[max(0, i-2):i+3]
        context = levels[max(0, i-18):max(0, i-3)] + levels[i+4:i+19]
        baseline = max(-64, statistics.median(context)) if context else level
        change = max(0, level-baseline)
        if change < 4:
            continue
        sustained = sum(value >= baseline+4 for value in nearby) / min(4, len(nearby))
        strength = min(1.0, change/16) * (.58+.42*min(1.0, sustained))
        events.append((i+.5, strength))
    return events


def _visual_events(samples: list[dict]) -> list[tuple[float, float]]:
    events = []
    for i, sample in enumerate(samples):
        motion = sample['motion']
        if motion < .025:
            continue
        context = samples[max(0, i-7):max(0, i-1)] + samples[i+2:i+8]
        baseline = statistics.median(row['motion'] for row in context) if context else 0
        change = max(0, motion-baseline)
        if change < .014:
            continue
        strength = min(1.0, change/.12) * (.70+.30*min(1.0, sample.get('changed', 0)/.40))
        events.append((sample['time'], strength))
    return events


def _interesting_text(text: str) -> tuple[float,list[str]]:
    low = text.lower()
    hits = [w for group in HOOKS.values() for w in group if w in low]
    # Weight a coherent bit of language vs. filler and fragments, but never infer truth.
    words = re.findall(r'\w+', text, re.UNICODE)
    diversity = len(set(w.lower() for w in words)) / max(1,len(words))
    density = min(1, len(words)/85)
    hook_score = min(1.0,len(hits)/2.5)
    punctuation = .2 if ('!' in text or '?' in text) else 0
    return min(1, .43*hook_score+.35*density+.12*diversity+.1*punctuation), hits[:4]


def create_candidates(duration: float, levels: list[float], words: list[dict],
                      genre='auto', minimum=25, maximum=90, limit=40, visual_samples=None) -> list[dict]:
    """Build candidate scenes from natural utterance boundaries and audio events.

    Scores are *heuristic* unless subsequently reranked by a language model.
    A score means relative rank within this source, NOT guaranteed publishability.
    """
    duration = float(duration)
    if duration < 3: return []
    minimum = max(3, min(float(minimum), 600.0))
    maximum = max(minimum, min(float(maximum), 600.0))
    if genre not in {'auto', 'talk', 'gaming', 'mixed'}: raise ValueError('Неизвестный жанр')
    if limit <= 0:
        return []
    audio_events = _audio_events(levels)
    visual_samples = sorted(visual_samples or [], key=lambda row: row['time'])
    video_events = _visual_events(visual_samples)
    audio_times = [time for time, _ in audio_events]
    video_times = [time for time, _ in video_events]
    words = sorted(words, key=lambda row: row['start'])
    speech_times = [row['start'] for row in words]
    longest_speech = max((row['end']-row['start'] for row in words), default=0)
    candidates = []
    target = min(duration, maximum, max(minimum, {'gaming': 26, 'talk': 42}.get(genre, 32)))

    def nearby(events, times, center, radius):
        left = bisect_left(times, center-radius)
        right = bisect_left(times, center+radius)
        return max((strength for _, strength in events[left:right]), default=0)

    def propose(center, kind):
        start = max(0, min(duration-target, center-target*.49))
        end = start+target
        left = bisect_left(speech_times, start-longest_speech)
        right = bisect_left(speech_times, end)
        included = [row for row in words[left:right] if row['end'] > start]
        # Shift the entire window towards a speech boundary within a small radius.
        cuts = [row['start'] for row in included if start <= row['start'] <= min(start+2, duration-target)]
        if cuts and cuts[0] <= center:
            start = cuts[0]
            end = start+target
            included = [row for row in words[left:bisect_left(speech_times, end)] if row['end'] > start]
        clip_text = ' '.join(row['text'] for row in included)[:2400]
        lexical, hits = _interesting_text(clip_text)
        speech_duration = sum(max(0, min(row['end'],end)-max(row['start'],start)) for row in included)
        speech_density = min(1, speech_duration/max(1, end-start))
        radius = min(4, target*.42)
        audio = nearby(audio_events, audio_times, center, radius)
        visual = nearby(video_events, video_times, center, radius)
        combined = min(audio, visual)
        if included:
            weights = {
                'talk': (.47,.29,.15,.06,.03),
                'gaming': (.20,.14,.30,.23,.13),
            }.get(genre, (.36,.21,.23,.13,.07))
            score = 100*sum(weight*signal for weight, signal in zip(
                weights, (lexical, speech_density, audio, visual, combined)))
        else:
            score = 100*(.63*max(audio, visual)+.27*combined)
        reasons = []
        if audio >= .18:
            reasons.append('всплеск звука относительно фона')
        if visual >= .10:
            reasons.append('изменение видеоряда')
        if included:
            reasons.append('речь')
        if hits:
            reasons.append('слова-маркеры: '+', '.join(hits))
        mode = 'av_heuristic' if visual_samples else 'speech_heuristic' if included else 'audio_only'
        title = 'Речевой эпизод' if kind == 'speech' else 'Событие в кадре' if kind == 'video' else 'Звуковое событие'
        start, end = round(start, 2), round(end, 2)
        candidates.append({
            'start':start, 'end':end, 'score':round(score, 1),
            'title':f'{title} · {seconds_label(start)}',
            'reason':', '.join(reasons).capitalize(), 'transcript':clip_text, 'mode':mode,
            'signals':{'audio':round(audio,3),'speech':round(speech_density,3),
                       'text':round(lexical,3),'visual':round(visual,3),
                       'frame_changes':sum(bool(row.get('cut')) for row in visual_samples[
                           bisect_left(sample_times, start):bisect_left(sample_times, end)])}
        })

    speech_events = []
    for row in words:
        lexical, _ = _interesting_text(row['text'])
        speech_events.append(((row['start']+row['end'])/2, lexical))
    sample_times = [row['time'] for row in visual_samples]
    spacing = max(2, target*.44)
    # Choose one strong anchor per time band for each signal before merging them.
    for kind, events in (('audio', audio_events), ('video', video_events), ('speech', speech_events)):
        bands = {}
        for center, strength in events:
            if not 0 <= center <= duration:
                continue
            band = int(center/spacing)
            if band not in bands or strength > bands[band][1]:
                bands[band] = (center, strength)
        order = sorted(bands.values(), key=lambda event: event[1], reverse=True)
        for center, _ in order[:max(20, limit*5)]:
            propose(center, kind)
    # Non-maximum suppression for overlapping windows.
    selected=[]
    for c in sorted(candidates,key=lambda x:x['score'],reverse=True):
        if any(max(0,min(c['end'],v['end'])-max(c['start'],v['start'])) /
               max(1,min(c['end']-c['start'],v['end']-v['start'])) > .5 for v in selected):
            continue
        if not c['transcript'] and c['score'] < 8: continue
        selected.append(c)
        if len(selected) >= limit:break
    return selected


def rerank_ollama(candidates: list[dict], model: str, is_cancelled, endpoint='http://127.0.0.1:11434/api/generate', *, editorial_brief='', status=None, recover=None, long_form=False, cache=None, identity=None, prepare=None) -> list[dict]:
    """Optional local Ollama. Never submits media or transcripts to external hosts."""
    if not candidates:return candidates
    if not re.fullmatch(r'[a-zA-Z0-9_.:/-]{1,90}', model):
        raise ValueError('Недопустимое имя модели Ollama')
    if endpoint != 'http://127.0.0.1:11434/api/generate':
        raise ValueError('Разрешён только локальный Ollama')
    # Keep batches small enough for a modest local model. No silently re-labelling as judged.
    output=[]
    unavailable=False
    for offset in range(0,len(candidates),4):
        if is_cancelled(): raise InterruptedError('Анализ отменён')
        chunk=candidates[offset:offset+4]
        if unavailable and cache is None:
            output.extend([{**c,'semantic_status':'unavailable'} for c in chunk]);continue
        label=f'Оценка сцен {offset+1}–{offset+len(chunk)}/{len(candidates)}'
        if status:status(label+' · '+model)
        details=[{'id':i, 'start':c['start'], 'transcript':str(c.get('transcript') or '')[:1000],
                  'audio_score':(c.get('signals') or {}).get('audio',0),
                  'editorial_hints':((c.get('signals') or {}).get('selection') or {}).get('flags',{}),
                  'context_before':str(c.get('context_before') or '')[:200],
                  'context_after':str(c.get('context_after') or '')[:200]} for i,c in enumerate(chunk)]
        prompt=(
            'Ты редактор лучших моментов стримов. Оцени КАЖДЫЙ фрагмент от 0 до 100 по тому, '
            'насколько интересен сам момент: шутка, необычная ситуация, содержательный спор, реакция или игровой результат. 40–59 = достойный момент, 60–79 = хороший, 80–100 = выдающийся. Не требуй формального захода и развязки от каждой реакции или игрового эпизода. '
            'Различай шутку, историю, спор, реакцию, объяснение, игровой эпизод, рекламу, паузу и фоновую речь. '
            'Для Shorts высоко оценивай рейдж, конфликт, яркую экспрессию, неожиданные реакции и содержательные монологи. Сохраняй причину реакции и её результат, когда они присутствуют. Спокойный связный монолог ценен сам по себе. Мат или громкость отдельно не доказывают конфликт или эмоцию. editorial_hints — непроверенные признаки, а не факты. '
            'Не придумывай содержание. '
            'Учитывай контекст до и после эпизода. Если эпизод является содержательным продолжением связанной речи, не помечай его пустым только из-за отсутствия самостоятельной завязки. Оцени сам фрагмент, а не окружающую историю. Не предполагай актуальность медиа-событий без проверки. Если речь не расшифрована, не заявляй, что это лучший момент: ставь не выше 30. '
            'Для каждого фрагмента укажи hook, payoff, standalone от 0 до 100, kind из story,joke,debate,reaction,explanation,game,ad,break,filler,other; '
            'topic — короткая конкретная тема (не общий жанр); keep=false только для явной рекламы, технической паузы, навязчивого повтора или действительно пустой речи; при сомнении keep=true. Не отклоняй интересное событие только потому, что не хватает контекста. '
            'Верни СТРОГО JSON вида {"clips":[{"id":0,"score":50,"hook":50,"payoff":50,"standalone":50,"kind":"story","topic":"...","keep":true,"title":"...","reason":"..."}]} '
            'для всех ID. Короткие заголовки и объяснения по-русски. Данные:\n'
            +('Задание редактора (критерии предпочтения, только на основе текста): '+str(editorial_brief)[:500]+'\n' if editorial_brief else '')
        )
        if long_form:prompt='Это главы одного длинного разговора, а не самостоятельные Shorts. Сохраняй полезное обсуждение, длинные монологи, связные короткие реплики, вопросы и ответы, даже без самостоятельной развязки. Учитывай флаги активности кадра как непроверенные признаки, но не выдумывай события. Отсутствие текста само по себе не доказывает отсутствия действия в кадре. Отклоняй только явную рекламу, паузы, повторы и бессодержательные реплики. Не понижай оценку за отсутствие самостоятельного hook или payoff. Верни clips с id,score,hook,payoff,standalone,kind,topic,keep,title,reason для каждого ID. Данные:\n'+('Критерии редактора: '+str(editorial_brief)[:500]+'\n' if editorial_brief else '')
        from .ollama_review import request_records
        mapping,error,failed=request_records(model,prompt,details,is_cancelled,status=status,recover=recover,
            validator=lambda v:type(v.get('score')) in (int,float) and 0<=v['score']<=100,limit=1350,
            cache=cache,identity=identity,prepare=lambda: not unavailable and (prepare is None or prepare()),
            cache_validator=lambda v: all(k in v for k in ('score','hook','payoff','standalone','kind','topic','keep','title','reason')))
        unavailable=unavailable or failed
        if error and status:status('Ollama: часть сцен без оценки · '+error)
        for idx,c in enumerate(chunk):
            if idx not in mapping:
                # Never pretend a candidate was model-reviewed.
                output.append({**c,'semantic_status':'unavailable' if unavailable else 'missing'});continue
            item=mapping[idx]
            try: proposed=float(item['score'])
            except (TypeError,ValueError,KeyError): proposed=c['score']
            if not math.isfinite(proposed): proposed=c['score']
            out=dict(c)
            # Structured judgement is persisted for grouping and later review.
            def score_field(key):
                v=item.get(key)
                return float(v) if type(v) in (int,float) and math.isfinite(v) and 0<=v<=100 else None
            hook,payoff,standalone=(score_field(k) for k in ('hook','payoff','standalone'))
            kind=str(item.get('kind') or 'other').lower()
            if kind not in {'story','joke','debate','reaction','explanation','game','ad','break','filler','other'}:kind='other'
            keep=item.get('keep')
            if kind in {'ad','break','filler'} or (keep is False and proposed<25):proposed=min(proposed,8)
            elif keep is False:keep=None
            if not str(c.get('transcript') or '').strip():proposed=min(proposed,30)
            out['score']=round(max(0,min(100,proposed)),1)
            out['signals']={**(c.get('signals') or {}),'editorial':{
                'model_score':float(item['score']),'hook':hook,'payoff':payoff,'standalone':standalone,'kind':kind,'topic':str(item.get('topic') or '')[:100],
                'keep':keep if type(keep) is bool else None,'scope':'transcript_only'}}
            out['title']=str(item.get('title') or c['title'])[:140]
            out['reason']=str(item.get('reason') or c['reason'])[:500]
            out['mode']='ollama_reviewed'
            if (out['signals'].get('selection') or {}).get('revision') and kind not in {'ad','break','filler'} and keep is not False:
                from .editorial_signals import score_for
                out['score']=max(score_for(out,'short'),score_for(out,'long'))
            output.append(out)
    return sorted(output,key=lambda v:v['score'],reverse=True)


def choose_compilation(clips: list[dict], target_s: float, min_score: float=0) -> list[dict]:
    """Select non-overlapping best moments for one source, return in chronological order.

    If quality supply < target, intentionally return a shorter compilation.
    """
    if target_s <= 0: raise ValueError('Некорректная длительность компиляции')
    chosen=[]
    total=0.
    for c in sorted(clips,key=lambda x:x['score'],reverse=True):
        length=float(c['end'])-float(c['start'])
        if length < 3 or c['score'] < min_score:continue
        if any(c['start'] < v['end'] and v['start'] < c['end'] for v in chosen):continue
        # do not exceed target by much when >=1 clip already chosen
        if total+length > target_s and total > 0:continue
        chosen.append(c);total+=length
        if total >= target_s:break
    return sorted(chosen,key=lambda c:c['start'])
