"""Compact, explainable audio-activity map for selected VOD ranges.

Scores are relative signal strength within the scanned range. They are NOT
calibrated probabilities and do not claim to recognize semantic game events.
"""
from __future__ import annotations

import math


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return -60.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * fraction)))
    return ordered[index]


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def build_action_map(levels_dbfs: list[float], start_seconds: float, *,
                     bin_seconds: float = 1.0, peak_limit: int = 24) -> dict | None:
    """Normalize one-second RMS levels and extract separated local audio peaks.

    The curve combines contrast to the surrounding local baseline with
    persistence across nearby bins. A peak may reflect a shout, music,
    a sound effect, or another change in the audio signal.
    """
    try:
        start = float(start_seconds)
        step = float(bin_seconds)
    except (TypeError, ValueError):
        raise ValueError('Некорректная временная шкала Action Radar.') from None
    if not math.isfinite(start) or start < 0 or not math.isfinite(step) or not .1 <= step <= 10:
        raise ValueError('Некорректные параметры временной шкалы Action Radar.')
    if type(peak_limit) is not int or not 1 <= peak_limit <= 100:
        raise ValueError('Ограничение пиков должно быть от 1 до 100.')

    levels=[]
    for value in levels_dbfs or []:
        try:
            number=float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            levels.append(max(-120.0, min(0.0, number)))
    if not levels:
        return None

    median=_percentile(levels,.50)
    upper=_percentile(levels,.90)

    # Local background is estimated outside the immediate event. A continuous
    # loud music bed should stop generating peaks after its onset.
    radius=max(4,int(round(18.0/step)))
    exclusion=max(1,int(round(3.0/step)))
    scores=[]
    for i,value in enumerate(levels):
        context=levels[max(0,i-radius):max(0,i-exclusion)] + levels[i+exclusion+1:i+radius+1]
        baseline=max(-64.0,_percentile(context,.50)) if context else value
        contrast=_clamp(max(0.0,value-baseline)/16.0)
        if value < -56 or value-baseline < 4:
            scores.append(0)
            continue
        nearby=levels[max(0,i-2):i+3]
        persistence=min(1.0,sum(level >= baseline+4 for level in nearby)/min(4,len(nearby)))
        scores.append(int(round(100*contrast*(.58+.42*persistence))))

    threshold=max(22.0,_percentile([float(x) for x in scores],.73))
    candidates=[]
    local_radius=max(2,int(round(5.0/step)))
    baseline_radius=max(local_radius+1,int(round(15.0/step)))
    for i,score in enumerate(scores):
        if score < threshold:
            continue
        left=max(0,i-local_radius);right=min(len(scores),i+local_radius+1)
        if score < max(scores[left:right]):
            continue
        bleft=max(0,i-baseline_radius);bright=min(len(scores),i+baseline_radius+1)
        local=scores[bleft:bright]
        baseline=sum(local)/max(1,len(local))
        prominence=score-baseline
        if prominence < 8:
            continue
        raw_index=i
        candidates.append({'index':raw_index,'time':round(start+raw_index*step,3),'score':int(score),
                           'level_dbfs':round(levels[raw_index],1),'prominence':round(prominence,1)})

    selected=[]
    min_gap=max(8.0,15.0/step)
    for peak in sorted(candidates,key=lambda x:(-x['score'],-x['prominence'],x['time'])):
        if any(abs(peak['index']-other['index'])<min_gap for other in selected):
            continue
        selected.append(peak)
        if len(selected)>=peak_limit:
            break
    selected.sort(key=lambda x:x['time'])
    for peak in selected:
        peak.pop('index',None)

    return {
        'kind':'relative_audio_activity',
        'calibrated_probability':False,
        'start_seconds':round(start,3),
        'end_seconds':round(start+len(levels)*step,3),
        'bin_seconds':step,
        'bin_count':len(levels),
        'median_dbfs':round(median,1),
        'p90_dbfs':round(upper,1),
        'scores':scores,
        'peaks':selected,
        'explanation':'Относительная аудиоактивность в выбранном диапазоне. Пики могут быть голосом, музыкой или звуковыми эффектами; это не вероятность интересного события.'
    }
