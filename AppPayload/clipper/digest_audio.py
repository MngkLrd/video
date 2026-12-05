"""Conservative VAD-first batched ASR for the long stream digest only.

Input and output timestamps are the original PCM timeline. Silence is not
materialized to disk, and no speech-containing interval is skipped by budget.
"""
from __future__ import annotations

_batch_disabled=False
REVISION=1

def speech_windows(stamps, sample_count, sample_rate=16000):
    """Merge close VAD intervals into <=25s decoder windows, no time compression."""
    limit=25*sample_rate
    rows=[]
    for item in sorted(stamps,key=lambda x:x['start']):
        a=max(0,min(sample_count,int(item['start'])));b=max(a,min(sample_count,int(item['end'])))
        while a<b:
            stop=min(b,a+limit)
            if rows and a-rows[-1][1]<=int(2.0*sample_rate) and stop-rows[-1][0]<=limit:
                rows[-1]=(rows[-1][0],max(rows[-1][1],stop))
            else:rows.append((a,stop))
            a=stop
    return [{'start':a/sample_rate,'end':b/sample_rate} for a,b in rows if b>a]

def digest_transcribe(prepared, context_seconds, model_name, language, cancelled, status=None, progress=None):
    global _batch_disabled
    import numpy as np
    from .analysis import transcribe_input,_whisper_model_for_device,whisper_device
    duration=len(prepared)/16000.
    current=max(0.,duration-context_seconds)
    report=status or (lambda _:None)
    def normal(audio,ctx):
        rows,_=transcribe_input(audio,model_name,language,cancelled,fast=True,status=status,progress=progress)
        return rows,ctx
    if cancelled():raise InterruptedError('Анализ отменён.')
    if not len(prepared) or float(np.max(np.abs(prepared[int(context_seconds*16000):]),initial=0.))<.0008:
        return [],context_seconds,{'asr_windows':0,'vad_speech_seconds':0.,'asr_skipped_seconds':current,'asr_mode':'digital_quiet'}
    try:
        from faster_whisper.vad import get_speech_timestamps,VadOptions
        report('Silero VAD · выделяю речь, пропускаю фон')
        stamps=get_speech_timestamps(prepared,VadOptions(threshold=.35,min_speech_duration_ms=120,max_speech_duration_s=24,min_silence_duration_ms=600,speech_pad_ms=450))
        windows=speech_windows(stamps,len(prepared))
        speech_seconds=sum(max(0.,x['end']-max(context_seconds,x['start'])) for x in windows)
        info={'asr_windows':len(windows),'vad_speech_seconds':round(speech_seconds,3),'asr_skipped_seconds':round(max(0.,current-speech_seconds),3),'asr_mode':'vad_batch'}
        if speech_seconds<=.12:
            return [],context_seconds,info
    except InterruptedError:raise
    except Exception:
        report('VAD-предотбор недоступен · обычное распознавание')
        rows,ctx=normal(prepared,context_seconds)
        return rows,ctx,{'asr_windows':0,'vad_speech_seconds':None,'asr_skipped_seconds':0.,'asr_mode':'fallback'}
    if cancelled():raise InterruptedError('Анализ отменён.')
    # Avoid padding dozens of tiny isolated windows to 30 seconds; the proven
    # normal Whisper path packs sparse speech more efficiently in that case.
    dense_windows=len(windows)<=2 or sum(x['end']-x['start'] for x in windows)/len(windows)>=8
    if not _batch_disabled and dense_windows:
        try:
            from faster_whisper import BatchedInferencePipeline
            device=whisper_device()
            report(f'Пакетный Whisper · {len(windows)} речевых окон · {device.upper()}')
            model=_whisper_model_for_device(model_name,device)
            pipeline=BatchedInferencePipeline(model=model)
            segments,_=pipeline.transcribe(prepared,language=None if language=='auto' else language,
                clip_timestamps=[dict(r) for r in windows],vad_filter=False,beam_size=1,best_of=1,
                without_timestamps=False,word_timestamps=False,batch_size=4 if device=='cuda' else 2,
                condition_on_previous_text=False)
            rows=[];last_note=-10.
            for seg in segments:
                if cancelled():raise InterruptedError('Анализ отменён.')
                a,b=float(seg.start),float(seg.end)
                if seg.text and seg.text.strip() and 0<=a<b<=duration+.25:
                    rows.append({'start':a,'end':min(b,duration),'text':seg.text.strip()})
                if progress and b-last_note>=10:last_note=b;progress(min(b,duration))
            if rows and any(r['end']>context_seconds+.12 for r in rows):
                return rows,context_seconds,info
            # Conservative recovery: VAD heard speech but model did not return
            # new utterances. Use the proven single-window decoder once.
        except InterruptedError:raise
        except Exception:
            _batch_disabled=True
            report('Пакетный Whisper недоступен · обычный режим')
    info['asr_mode']='vad_fallback';info['asr_skipped_seconds']=0.
    rows,ctx=normal(prepared,context_seconds)
    if context_seconds and speech_seconds>=1 and not any(r['end']>context_seconds+.12 for r in rows):
        rows,ctx=normal(prepared[int(context_seconds*16000):],0.)
    return rows,ctx,info
