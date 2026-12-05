"""Editorial planning for v0.4.

All scores derived from existing analysis. No assertion that heuristic-selected
video is publication-ready. An optional local LLM reviews *transcripts only*.
"""
from __future__ import annotations
import json
import math
import re
import urllib.error
import urllib.request


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r'[^\W_]{3,}', text.lower(), flags=re.UNICODE)}


def _similarity(left: str, right: str) -> float:
    a, b = _tokens(left), _tokens(right)
    if len(a) < 6 or len(b) < 6:
        return 0.0
    return len(a & b) / max(1, min(len(a), len(b)))


def _near_overlapping(a: dict, b: dict, cushion: float = 0.10) -> bool:
    return min(a['end'], b['end']) - max(a['start'], b['start']) > cushion


def _scene_with_context(scene: dict, transcripts: list[dict], duration: float,
                        expand_max: float = 8.0) -> dict:
    """Expand only when an ASR utterance is cut in the middle.

    Never claim detection of semantic storytelling boundaries; Whisper segments
    are approximate and this is only a conservative mechanical fix.
    """
    out = dict(scene)
    start, end = float(out['start']), float(out['end'])
    if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
        raise ValueError('Некорректные границы сцены.')
    if end > duration + 0.5:
        end = duration
    if start >= duration or end - start < 3:
        return None
    for t in transcripts:
        ts, te = float(t['start']), float(t['end'])
        if ts < start < te and start - ts <= expand_max:
            start = max(0, ts)
        if ts < end < te and te - end <= expand_max:
            end = min(duration, te)
    # Output encoder accepts chunks of at most 600 seconds.
    if end - start > 600:
        end = min(duration, start + 600)
    out['start'] = round(start, 3)
    out['end'] = round(end, 3)
    out['seconds'] = round(end-start, 3)
    out['context_expanded'] = bool(start != scene['start'] or end != scene['end'])
    return out


def build_plan(highlights: list[dict], transcripts: list[dict], source_duration: float,
               target_seconds: float = 1800, min_score: float = 30,
               order: str = 'chronological', genre: str = 'auto',
               max_scenes: int = 100) -> dict:
    """Diverse, nonoverlapping edit plan with explicit confidence limits.

    Target is a hard maximum. Never pad an edit with low-scoring filler.
    """
    if not math.isfinite(float(source_duration)) or source_duration < 3:
        raise ValueError('Исходник слишком короткий или не имеет длительности.')
    if not math.isfinite(float(target_seconds)) or not 3 <= target_seconds <= 14400:
        raise ValueError('Целевой хронометраж вне 3–14400 секунд.')
    if not math.isfinite(float(min_score)) or not 0 <= min_score <= 100:
        raise ValueError('Порог оценки должен быть от 0 до 100.')
    if order not in {'chronological', 'ranked'}: raise ValueError('Неверный порядок.')
    if genre not in {'auto','talk','gaming','mixed'}: raise ValueError('Неверный тип контента.')
    if type(max_scenes) is not int or not 1 <= max_scenes <= 200:
        raise ValueError('Некорректное ограничение числа сцен.')

    candidates = []
    for item in highlights:
        try:
            score = float(item['score'])
            if not math.isfinite(score) or score < min_score: continue
            scene = _scene_with_context(item, transcripts, source_duration)
            if scene and scene['seconds'] >= 3:
                scene['score'] = score
                candidates.append(scene)
        except (TypeError, ValueError, KeyError):
            continue
    candidates.sort(key=lambda c:(-c['score'], c['start']))
    selected, used = [], 0.0
    rejected = {'overlap': 0, 'duplicate_text': 0, 'budget': 0, 'limit': 0}
    for item in candidates:
        if len(selected) >= max_scenes:
            rejected['limit'] += 1; continue
        if any(_near_overlapping(item, old) for old in selected):
            rejected['overlap'] += 1; continue
        if item.get('transcript') and any(_similarity(item.get('transcript',''),old.get('transcript','')) >= 0.82
                                             for old in selected):
            rejected['duplicate_text'] += 1; continue
        if used + item['seconds'] > target_seconds + .01:
            rejected['budget'] += 1; continue
        selected.append(item)
        used += item['seconds']
    if order == 'chronological':
        selected.sort(key=lambda c:c['start'])
    model_reviewed = sum(c.get('mode') in {'ollama_reviewed','vision_reviewed'} for c in selected)
    has_speech = sum(bool(c.get('transcript','').strip()) for c in selected)
    warnings = []
    if not selected: warnings.append('Нет сцен выше порога и в рамках заданного хронометража.')
    if has_speech < len(selected): warnings.append('У части сцен нет распознанной речи: контекст не подтверждён.')
    if model_reviewed < len(selected): warnings.append('Не все сцены прошли ИИ-оценку; рейтинг может быть эвристическим.')
    warnings.append('Границы речи приближённые; редакторская целостность видео не гарантируется.')
    return {
        'scenes': selected,
        'metrics': {
            'candidate_count': len(highlights), 'eligible_count': len(candidates),
            'selected_count': len(selected), 'duration_seconds': round(used, 3),
            'target_seconds': round(float(target_seconds),3),
            'reviewed_before_plan': model_reviewed, 'speech_scenes': has_speech,
            'rejected': rejected,
        },
        'warnings': warnings,
        'mode': 'editorial_plan_heuristic',
        'order':order,
    }


def review_plan_text(plan: dict, model: str, is_cancelled, *,
                     endpoint: str = 'http://127.0.0.1:11434/api/generate', status=None,recover=None,cache=None,identity=None,prepare=None) -> dict:
    """Independent local language-model screening of transcript coherence.

    Only scenes with real transcripts may be confirmed. Single episodes may
    retain their original rating without confirmation; grouped episodes require
    explicit approval before automatic production export.
    """
    if not re.fullmatch(r'[a-zA-Z0-9_.:/-]{1,90}', model):
        raise ValueError('Неподдерживаемое имя Ollama-модели.')
    if endpoint != 'http://127.0.0.1:11434/api/generate':
        raise ValueError('Для проверки разрешён только локальный адрес Ollama.')
    result = {**plan, 'scenes':[], 'mode':'ollama_text_screen'}
    all_scenes = plan['scenes']
    unavailable=False;unreviewed=0;hard_rejected=0;soft_retained=0
    for offset in range(0,len(all_scenes),3):
        if is_cancelled(): raise InterruptedError('Операция отменена.')
        chunk=all_scenes[offset:offset+3]
        if unavailable and cache is None:
            result['scenes'].extend([{**c,'semantic_status':'unavailable'} for c in chunk]);unreviewed+=len(chunk);continue
        label=f'Проверка монтажа {offset+1}–{offset+len(chunk)}/{len(all_scenes)}'
        if status:status(label+' · '+model)
        details=[{'id':i,'transcript':c.get('transcript','')[:2000],
                  'start':c['start'], 'end':c['end'], 'parts':[{'transcript':str(p.get('transcript') or '')[:700], 'start':p['start'],'end':p['end']} for p in c.get('parts',[])[:5]]} for i,c in enumerate(chunk)]
        prompt=('Ты независимый редактор нарезок. Проверяешь ТОЛЬКО данный текст, не знаешь видеоряд. '
                 'Сохраняй исходный смысл. Не отклоняй отдельное интересное событие только из-за неполной фразы или отсутствия завязки. Для одиночного эпизода недостаток текста не доказывает отсутствие события. '
                'Если указаны parts, проверь порядок, логическую связь и понятность всех частей после склейки; промежутки между ними удалены. ' 
                'Для каждого id верни JSON {"clips":[{"id":0,"approved":true,"coherence":80,'
                '"reason":"обоснование","reject_kind":"none"}]}. reject_kind: ad, break, filler, unrelated (несвязанные склейки), none. При сомнении reject_kind=none. Текст:\n')

        from .ollama_review import request_records
        mapping,error,failed=request_records(model,prompt,details,is_cancelled,status=status,recover=recover,
            validator=lambda v:type(v.get('approved')) is bool and type(v.get('coherence')) in (int,float),limit=850,
            cache=cache,identity=identity,prepare=lambda: not unavailable and (prepare is None or prepare()))
        unavailable=unavailable or failed
        if error and status:status('Ollama: часть плана без проверки · '+error)
        for idx,scene in enumerate(chunk):
            if idx not in mapping:
                result['scenes'].append({**scene,'semantic_status':'unavailable' if unavailable else 'missing'});unreviewed+=1;continue
            item=mapping[idx]
            try: coherence=int(item.get('coherence',0))
            except (ValueError,TypeError):coherence=0
            has_text=bool(scene.get('transcript','').strip())
            grouped=len(scene.get('parts') or [])>1
            rejection=str(item.get('reject_kind') or 'none').lower()
            hard=(rejection in {'ad','break','filler'} and has_text) or (grouped and rejection=='unrelated')
            approved=item.get('approved') is True and coherence>=45 and has_text
            if hard or (grouped and not approved):
                hard_rejected+=1
                continue
            accepted=dict(scene)
            accepted['editorial_check']={'approved':approved,'coherence':min(100,max(0,coherence)),
                'reason':str(item.get('reason',''))[:260],'scope':'transcript_only',
                'status':'confirmed' if approved else 'retained_by_rating'}
            if not approved:soft_retained+=1
            result['scenes'].append(accepted)
    result['metrics']={**plan['metrics'], 'selected_count':len(result['scenes']),
                       'duration_seconds':round(sum(s['seconds'] for s in result['scenes']),3),
                       'text_review_approved':len(result['scenes'])-unreviewed-soft_retained,'text_review_unavailable':unreviewed,
                       'text_review_retained':soft_retained,'text_review_rejected':hard_rejected}
    result['warnings']=[*plan['warnings'],
        'Ollama проверяла текст, а не просмотрела готовый MP4. Визуальное качество не гарантировано.']
    if soft_retained:result['warnings'].append(f'{soft_retained} эпизодов сохранены по первичной оценке: повторная проверка не подтвердила завершённость, но не установила явный брак.')
    if unreviewed:
        result['mode']='mixed_text_screen'
        result['warnings'].append(f'{unreviewed} глав без ответа Ollama: сохранены по исходной эвристической оценке.')
    return result
