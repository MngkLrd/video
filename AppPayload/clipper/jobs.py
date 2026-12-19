"""Sequential background media task worker, with cancellation and real progress."""
from __future__ import annotations

import json
import importlib.util
import hashlib
import math
import os
import queue
import re
import shutil
import sys
import threading
import tempfile
import time
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

from . import process as subprocess

from .core import make_sample_command, make_clip_command, new_id, probe_video, timestamp, atomic_write_json, GENRES
from .storage import Repository
from .analysis import CANDIDATE_REVISION
from .episode_engine import episode_candidates, build_episode_plan, select_shorts, group_story_shorts, MAX_SHORTS, REVISION as EPISODE_REVISION
from .takes import speech_takes
from .analysis import audio_loudness, transcribe, create_candidates, rerank_ollama, choose_compilation
from .vision import scan_frames, vision_review, frame_jpeg
from .multimodal import context_for
from .director import build_plan, review_plan_text
from .factory import build_factory_plan
from .fast_assembly import manifest_text, onepass_command
from .quality import render_command, verify_mp4
from .remote import section_command, find_section_file, metadata, chunk_ranges, validate_section, validate_scan_range, scan_option_range, clip_rows, ranged_shorts, ranged_plan, bounded_twitch_info
from .editor import edit_command, validate_edit
from .takes import correlate_takes, short_candidates
from .monologues import discover_monologues, silero_vad_segments
from .timeline import validate_timeline, timeline_total, concat_manifest, xfade_command
from .fast_scan import resolve_twitch_stream, scan_pcm_source
from .audio_worker import scan_pcm_source_isolated
from .supervision import launch,process_options,file_lines
from .editorial import semantic_shortlist, attach_neighbor_context, normalize_semantic_budget
from .segment_cache import merged_ranges, covering_range
from .timing import verify_join_decoding
from .progressive import progressive_snapshot
from .action_radar import build_action_map
from .fingerprints import (decode_audio_window, fingerprint_pcm, match_anchor,
                           select_anchor_windows, fit_time_map)
from .creator_tools import (build_segment_ranges, validate_creator_options,
                            build_creator_render_command, build_srt,
                            extract_segment_audio_command, asr_cache_key,
                            build_subtitle_burn_command, locate_subtitle_sidecar)
from .smart_reframe import analyze_faces

class Cancelled(Exception): pass


def _scan_local_av(scan_audio,video,cancelled,interval,bounds):
    """Keep the audio worker and its checkpoints on the job thread."""
    from concurrent.futures import ThreadPoolExecutor
    abort=threading.Event()
    def stop_frames():return abort.is_set() or cancelled()
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='clipper-frames') as pool:
        frames=pool.submit(scan_frames,video,stop_frames,interval,background=True,**bounds)
        try:
            scan_audio()
            if cancelled():raise Cancelled()
            return frames.result()
        finally:
            # Stop the guarded decoder before joining the thread on audio failure.
            abort.set()


def timecode_safe(seconds: float) -> str:
    value=max(0,int(float(seconds)))
    return f"{value//3600:02}{(value%3600)//60:02}{value%60:02}"

class JobManager:
    def __init__(self, repo: Repository, live_scout=None):
        self.repo = repo
        self.live_scout = live_scout
        self.tasks: queue.Queue[tuple[str,threading.Event] | None] = queue.Queue()
        self.events: dict[str, threading.Event] = {}
        self._state_lock=threading.RLock()
        self._user_cancelled:set[str]=set()
        self.stop = threading.Event()
        self.active_process: subprocess.Popen | None = None
        self.job_ollama=None
        self._twitch_media=None
        self.encoder_preference="auto";self.job_encoder=None;self.job_encoding=[];self.encoder_fallback="";self.job_gpu_profile=None
        self.active_id: str | None = None
        self.thread = threading.Thread(target=self._loop, daemon=True, name='media-jobs')
        for job in repo.pending_jobs():
            # Only repeatable analysis jobs auto-resume. Manual exports need explicit retry.
            if job['status'] == 'interrupted' and job['kind'] in {'remote_auto','analyze','monologues','live_fingerprint_align'}:
                repo.update_job(job['id'],status='queued',message='Восстановлено после перезапуска')
                job['status']='queued'
            if job['status'] == 'queued':
                token=threading.Event();self.events[job['id']]=token
                self.tasks.put((job['id'],token))
        self.thread.start()

    def submit(self, source_id: str, kind: str, options: dict | None = None) -> str:
        if kind not in {'download', 'sample', 'analyze', 'highlight', 'compilation', 'director', 'batch', 'section', 'remote_auto', 'edit', 'vod_info', 'timeline', 'local_auto', 'monologues', 'live_recover', 'live_fingerprint_align', 'quick_export', 'candidate_refine', 'segment_batch', 'smart_reframe_scan', 'subtitle_render', 'timeline_subtitles'}: raise ValueError('Неизвестный тип задачи.')
        options = options or {}
        source = self.repo.get('sources', source_id)
        if not source: raise ValueError('Исходное видео не найдено.')
        if source['kind'] in {'editor_audio','editor_image'} and kind not in {'timeline','timeline_subtitles'}:raise ValueError('Это материал монтажа; автоматическая нарезка требует видео.')
        if kind in {'download','section','remote_auto','vod_info','live_recover','live_fingerprint_align','quick_export','candidate_refine'} and source['kind'] != 'vod': raise ValueError('Это не Twitch VOD.')
        if kind in {'sample','analyze','highlight','compilation','director','batch','local_auto'} and not (source['local_path'] and Path(source['local_path']).is_file()):
            raise ValueError('Сначала необходимо скачать или добавить исходное видео.')
        if kind == 'segment_batch' and source['kind'] != 'vod' and not (source.get('local_path') and Path(source['local_path']).is_file()):
            raise ValueError('Для пакетной нарезки нужен локальный видеофайл или Twitch VOD.')
        if kind == 'smart_reframe_scan' and not (source.get('local_path') and Path(source['local_path']).is_file()) and not (source['kind']=='vod' and (options or {}).get('production_webcam_preview')):
            raise ValueError('Smart Reframing пока работает с локальной копией видео. Сначала скачай VOD.')
        with self._state_lock:
            if self.stop.is_set():raise RuntimeError('Приложение закрывается.')
            if not self.repo.get('sources',source_id):raise ValueError('Исходник удалён.')
            # A new manual-preview request replaces an older preview for this source.
            # Running work receives a cancellation token and is allowed to unwind in the
            # single worker before the replacement starts; queued work is cancelled now.
            if kind == 'smart_reframe_scan' and options.get('production_webcam_preview'):
                for pending in self.repo.pending_jobs():
                    if pending['source_id'] != source_id or pending['kind'] != 'smart_reframe_scan':
                        continue
                    try:
                        pending_options = json.loads(pending.get('options') or '{}')
                    except (TypeError, ValueError):
                        pending_options = {}
                    if not pending_options.get('production_webcam_preview'):
                        continue
                    token = self.events.get(pending['id'])
                    if token is not None:
                        token.set()
                    if pending['status'] == 'queued':
                        self.repo.update_job(pending['id'],status='cancelled',
                                             message='Предпросмотр заменён новым запросом')
                    elif token is not None:
                        self.repo.update_job(pending['id'],
                                             message='Отмена · заменяется новым предпросмотром')

            duplicate = False
            if kind not in {'highlight','section','edit'}:
                for pending in self.repo.pending_jobs():
                    if pending['source_id'] != source_id or pending['kind'] != kind:
                        continue
                    if kind == 'smart_reframe_scan':
                        try:
                            pending_options = json.loads(pending.get('options') or '{}')
                        except (TypeError, ValueError):
                            pending_options = {}
                        pending_token = self.events.get(pending['id'])
                        if (pending_options.get('production_webcam_preview')
                                and pending_token is not None and pending_token.is_set()):
                            continue
                    duplicate = True
                    break
            if duplicate:
                raise ValueError('Для этого источника уже выполняется аналогичная задача.')
            ident=new_id();now=timestamp()
            self.repo.add_job({'id':ident,'source_id':source_id,'kind':kind,'status':'queued',
                               'progress':0,'message':'В очереди','options':json.dumps(options,ensure_ascii=False),
                               'output_path':'','error':'','created_at':now,'updated_at':now})
            token=threading.Event();self.events[ident]=token
            self.tasks.put((ident,token))
            return ident

    def cancel(self, ident: str) -> None:
        with self._state_lock:
            job=self.repo.get('jobs',ident)
            if not job or job['status'] not in {'running','queued'}:raise ValueError('Эту задачу нельзя отменить.')
            self.events.setdefault(ident,threading.Event()).set()
            if job['status']=='running':self._user_cancelled.add(ident)
            if job['status']=='queued':
                self.repo.update_job(ident,status='cancelled',message='Отменено пользователем')
            else:self.repo.update_job(ident,message='Отмена · завершаю текущий процесс')

    def retry(self, ident: str) -> None:
        with self._state_lock:
            job=self.repo.get('jobs',ident)
            if not job or job['status'] not in {'failed','interrupted','cancelled'}:
                raise ValueError('Повторить можно только завершившуюся ошибкой или прерванную задачу.')
            if self.active_id==ident:raise ValueError('Предыдущий процесс ещё завершается. Повторите через несколько секунд.')
            if self.stop.is_set():raise RuntimeError('Приложение закрывается.')
            if not self.repo.get('sources',job['source_id']):raise ValueError('Исходник удалён.')
            if job['kind'] not in {'highlight','section','edit'} and any(
                 j['source_id']==job['source_id'] and j['kind']==job['kind'] and j['status'] in {'running','queued'}
                 for j in self.repo.pending_jobs()):
                raise ValueError('Аналогичная задача уже выполняется.')
            self.repo.update_job(ident,status='queued',message='Повторный запуск',progress=0,error='',output_path='')
            token=threading.Event();self.events[ident]=token
            self.tasks.put((ident,token))

    def clean_history(self, remove_media, fingerprint=None):
        from .history_cleanup import cleanup
        with self._state_lock:
            if self.active_id:
                raise ValueError('Дождитесь окончания обработки видео.')
            result = cleanup(self.repo, remove_media, fingerprint)
            if fingerprint is not None:
                self.events.clear()
                self._user_cancelled.clear()
            return result

    def delete_production(self,ident):
        from .job_cleanup import delete_job_outputs
        with self._state_lock:
            job=self.repo.get('jobs',ident)
            if not job:raise ValueError('Работа уже удалена.')
            if self.active_id==ident:raise ValueError('Работа ещё завершается. Повторите через несколько секунд.')
            result=delete_job_outputs(self.repo,job)
            self.events.pop(ident,None);self._user_cancelled.discard(ident)
            return result

    def _register_fast_process(self, process: subprocess.Popen | None):
        self.active_process=process

    @staticmethod
    def _kill(process):
        if process.poll() is not None:return
        from .supervision import _kill_tree
        if os.name=='nt':
            cleaner=threading.Thread(target=_kill_tree,args=(process,),daemon=True,name='shutdown-tree-cleanup')
            cleaner.start();cleaner.join(timeout=5)
            if cleaner.is_alive():
                try:
                    if process.poll() is None:process.kill()
                except OSError:pass
        else:
            try:process.kill()
            except OSError:pass

    def shutdown(self):
        with self._state_lock:
            self.stop.set()
            ident=self.active_id
            if ident and ident in self.events:
                self.events[ident].set()
                job=self.repo.get('jobs',ident)
                if job and job['status']=='running' and ident not in self._user_cancelled:
                    self.repo.update_job(ident,status='interrupted',message='Прервано при закрытии приложения')
            process=self.active_process
        if process:self._kill(process)
        self.tasks.put(None)
        self.thread.join(timeout=8)
        return not self.thread.is_alive()

    def _loop(self):
        while not self.stop.is_set():
            entry=self.tasks.get()
            if entry is None:return
            ident,event=entry
            with self._state_lock:
                if self.stop.is_set():return
                job=self.repo.get('jobs',ident)
                if self.events.get(ident) is not event or not job or job['status']!='queued' or event.is_set():
                    if self.events.get(ident) is event:self.events.pop(ident,None)
                    continue
                self.active_id=ident
                self._ready_shorts=(ident,())
                self.repo.update_job(ident,status='running',message='Запуск обработки')
            self.job_ollama=None
            self._ollama_warmed=set();self._ollama_recovery_used=False;self._ollama_failed=False;self._ollama_partial=0
            self._twitch_media=None
            self._webcam_layouts={}
            self.job_encoding=[];self.job_encoder=None;self.encoder_fallback="";self.job_gpu_profile=None
            self._decode_policy={}
            outputs=None
            self._production_timings={}
            self._production_began=time.monotonic()
            from .analysis_cache import FeatureCache
            from .persistent_whisper import WhisperSession,CURRENT
            self._feature_cache=FeatureCache(self.repo.root)
            try:self._feature_cache.refresh=bool(json.loads(job.get('options') or '{}').get('refresh_analysis'))
            except (ValueError,TypeError,AttributeError):pass
            whisper_session=WhisperSession();whisper_token=CURRENT.set(whisper_session)
            try:
                self.encoder_preference=json.loads(job.get("options") or "{}").get("encoder","auto")
                if event.is_set() or self.stop.is_set():raise Cancelled()
                if job['kind'] in {'local_auto','remote_auto'} and json.loads(job['options']).get('production'):
                    (self.repo.root/'production_jobs'/f'{ident}.json').unlink(missing_ok=True)
                if job['kind'] == 'download': self._download(job, event)
                elif job['kind'] == 'sample': self._sample(job, event)
                elif job['kind'] == 'analyze': self._analyze(job, event)
                elif job['kind'] == 'highlight': self._highlight(job, event)
                elif job['kind'] == 'compilation': self._compilation(job, event)
                elif job['kind'] == 'director': self._director(job, event)
                elif job['kind'] == 'batch': self._batch(job, event)
                elif job['kind'] == 'vod_info': self._vod_info(job, event)
                elif job['kind'] == 'section': self._section(job, event)
                elif job['kind'] == 'remote_auto': outputs=self._remote_auto(job, event)
                elif job['kind'] == 'edit': self._edit(job, event)
                elif job['kind'] == 'timeline': self._timeline(job, event)
                elif job['kind'] == 'timeline_subtitles': self._timeline_subtitles(job,event)
                elif job['kind'] == 'local_auto': outputs=self._local_auto(job, event)
                elif job['kind'] == 'monologues': self._monologues(job,event)
                elif job['kind'] == 'live_recover': self._live_recover(job,event)
                elif job['kind'] == 'live_fingerprint_align': self._live_fingerprint_align(job,event)
                elif job['kind'] == 'quick_export': self._quick_export(job,event)
                elif job['kind'] == 'candidate_refine': self._candidate_refine(job,event)
                elif job['kind'] == 'segment_batch': self._segment_batch(job,event)
                elif job['kind'] == 'smart_reframe_scan': self._smart_reframe_scan(job,event)
                elif job['kind'] == 'subtitle_render': self._subtitle_render(job,event)
                if event.is_set() or self.stop.is_set(): raise Cancelled()
                if job['kind'] in {'local_auto','remote_auto'} and json.loads(job['options']).get('production'):
                    self._finish_production(job,event,outputs)
                with self._state_lock:
                    if event.is_set() or self.stop.is_set():raise Cancelled()
                    self.repo.update_job(ident,status='completed',progress=100,message='Готово · Qwen недоступна, часть оценки эвристическая' if getattr(self,'_ollama_failed',False) else 'Готово · часть сцен без оценки Qwen' if getattr(self,'_ollama_partial',0) else 'Готово')
            except Exception as exc:
                with self._state_lock:
                    # App exit is resumable, explicit user cancellation is not.
                    if self.stop.is_set() and ident not in self._user_cancelled:
                        self.repo.update_job(ident,status='interrupted',message='Прервано при закрытии приложения')
                        source_status='needs_download'
                    elif event.is_set() or isinstance(exc,(Cancelled,InterruptedError)):
                        self.repo.update_job(ident,status='cancelled',message='Отменено')
                        source_status='needs_download'
                    else:
                        self.repo.update_job(ident,status='failed',message='Ошибка',error=str(exc)[:1800])
                        source_status='failed'
                    if job['kind']=='download':
                        self.repo.update_source(job['source_id'],status=source_status,
                                                error=str(exc)[:800] if source_status=='failed' else '')
            finally:
                try:whisper_session.close()
                except Exception:pass
                CURRENT.reset(whisper_token)
                try:self._feature_cache.prune()
                except Exception:pass
                self._feature_cache=None
                from .components import stop_owned_ollama
                try:stop_owned_ollama(self.job_ollama)
                except Exception:pass
                self.job_ollama=None
                self._twitch_media=None
                with self._state_lock:
                    self.active_process=None
                    self.active_id=None
                    if self.events.get(ident) is event:self.events.pop(ident,None)
                    self._user_cancelled.discard(ident)

    def _finish_production(self,job,event,outputs):
        # Validate precisely the outputs of this execution, not old library history.
        verification_began=time.monotonic()
        if not outputs:raise RuntimeError('Нет готовых файлов текущего запуска.')
        final=self.repo.get('jobs',job['id'])
        if not final or not final.get('output_path'):raise RuntimeError('Не сохранён основной файл результата.')
        primary=Path(final['output_path']).resolve()
        files=[];seen=set();cam_total=cam_missing=0
        self.repo.update_job(job['id'],message='Проверяю готовые видео текущего запуска')
        for row in outputs:
            if event.is_set() or self.stop.is_set():raise Cancelled()
            path=Path(row['path']).resolve()
            if path in seen:raise RuntimeError('Повторяющийся файл в результате обработки.')
            seen.add(path)
            if not path.is_file():raise RuntimeError(f'Файл результата недоступен: {path.name}')
            try:meta=probe_video(path)
            except Exception as exc:raise RuntimeError(f'Не удалось проверить готовое видео {path.name}: {exc}') from exc
            if not (math.isfinite(meta['duration']) and meta['duration']>0 and meta['width']>0 and meta['height']>0 and meta['size']>0):
                raise RuntimeError(f'Некорректное готовое видео: {path.name}')
            pacing=None;performance=None
            if row['kind']=='short':
                try:
                    report=json.loads(path.with_suffix('.report.json').read_text(encoding='utf-8'))
                    pacing=(report.get('technical') or {}).get('short_pacing')
                    performance=(report.get('technical') or {}).get('performance')
                    if json.loads(job['options']).get('webcam_mode','off')!='off':
                        cams=report.get('webcam') or []
                        cam_total+=len(cams);cam_missing+=sum(not c.get('relocated') for c in cams)
                except (OSError,ValueError,TypeError):pass
            files.append({'id':row['id'],'kind':row['kind'],'title':row.get('title',path.stem),'path':str(path),'duration':meta['duration'],
                          **{k:row[k] for k in ('selection_kind','selection_reason') if k in row},
                          'width':meta['width'],'height':meta['height'],'subtitles':path.with_suffix('.srt').is_file(),**({'short_pacing':pacing} if pacing else {}),**({'performance':performance} if performance else {})})
        if primary not in seen:raise RuntimeError('Основной файл не входит в текущий результат.')
        if event.is_set() or self.stop.is_set():raise Cancelled()
        atomic_write_json(primary.parent/'production_result.json',
            {'schema':2,'files':files,'long_duration':sum(f['duration'] for f in files if f['kind']=='long'),
             'short_count':sum(f['kind']=='short' for f in files),'webcam_total_parts':cam_total,'webcam_missing_parts':cam_missing,
             'encoders':sorted(set(self.job_encoding)),'encoder_fallback':self.encoder_fallback,
             'hardware_profile':self.job_gpu_profile or {},
             'decoder_policies':list(getattr(self,'_decode_policy',{}).values()),
             'semantic_warning':bool(getattr(self,'_ollama_failed',False) or getattr(self,'_ollama_partial',0)),
             'analysis_cache':self._feature_summary(),
             'phase_seconds':{**self._production_timings,'verification':round(time.monotonic()-verification_began,2),
                              'total':round(time.monotonic()-self._production_began,2)}})

    def _features(self,opts=None):
        from .analysis_cache import FeatureCache
        cache=getattr(self,'_feature_cache',None)
        if cache is None:
            cache=FeatureCache(self.repo.root,refresh=bool((opts or {}).get('refresh_analysis')))
            self._feature_cache=cache
        return cache

    def _feature_summary(self):
        from .persistent_whisper import CURRENT
        cache=getattr(self,'_feature_cache',None);session=CURRENT.get()
        return {'hits':cache.hits if cache else 0,'writes':cache.writes if cache else 0,
                'stages':dict(cache.hit_stages) if cache else {},
                'whisper_worker_starts':session.starts if session else 0,
                'whisper_requests':session.requests if session else 0}

    def _release_whisper_before_llm(self):
        from .persistent_whisper import CURRENT
        session=CURRENT.get()
        if session is not None:session.close()

    def _ollama_status(self,message):
        ident=self.active_id
        if not ident:return
        safe=re.sub(r'https?://[^\s\'\" ]+','[local API]',str(message))[:500]
        now=time.monotonic()
        self.repo.update_job(ident,message=safe)
        previous=getattr(self,'_last_ollama_trace',(None,0.))
        if safe!=previous[0] and now-previous[1]>=1.:
            print(f'[Ollama {ident}] {safe}',flush=True)
            self._last_ollama_trace=(safe,now)

    def _need_ollama(self, model, event):
        from .components import ensure_ollama,ollama_models,stop_owned_ollama
        cancelled=lambda:event.is_set() or self.stop.is_set()
        if cancelled():raise Cancelled()
        if self.job_ollama is not None:
            if self.job_ollama.poll() is None:
                self._ollama_status(f'Ollama · проверяю модель {model}')
                models=ollama_models(cancelled=cancelled)
                if models is not None:
                    if model not in models and model+':latest' not in models:
                        raise RuntimeError(f'Модель {model} не установлена в локальной Ollama.')
                    self._ollama_status(f'Ollama API готов · {model} доступна')
                    return
            stop_owned_ollama(self.job_ollama);self.job_ollama=None
        self.job_ollama=ensure_ollama(model,cancelled,status=self._ollama_status,
          log_path=self.repo.root/'logs'/f'ollama_{self.active_id or "job"}.log')

    def _recover_ollama(self,model,event):
        from .components import stop_owned_ollama
        if getattr(self,'_ollama_recovery_used',False):
            raise RuntimeError('Ollama: повторный обрыв, продолжение без смысловой оценки.')
        self._ollama_recovery_used=True
        self._ollama_status('Ollama · восстанавливаю локальный сервер')
        # Never terminate a server started by the user.
        stop_owned_ollama(self.job_ollama);self.job_ollama=None
        self._need_ollama(model,event)

    def _warm_ollama(self,model,event):
        if getattr(self,'_ollama_failed',False):return False
        self._release_whisper_before_llm()
        warmed=getattr(self,'_ollama_warmed',set())
        if model in warmed:return True
        from .local_worker import ollama_json
        cancelled=lambda:event.is_set() or self.stop.is_set()
        def generate():
            answer=ollama_json({'model':model,'prompt':'Ответь одним словом: OK','think':False,'stream':False,
                'keep_alive':'5m','options':{'num_ctx':4096,'num_predict':16,'temperature':0}},cancelled,120,status=self._ollama_status)
            if not str(answer.get('response','')).strip():raise RuntimeError('Модель вернула пустой ответ при проверке.')
        try:
            try:
                self._need_ollama(model,event)
                self._ollama_status('Ollama · проверяю реальную генерацию '+model)
                generate()
            except (InterruptedError,Cancelled):raise
            except Exception:
                self._recover_ollama(model,event);generate()
            warmed.add(model);self._ollama_warmed=warmed
            return True
        except (InterruptedError,Cancelled):raise
        except Exception as exc:
            self._ollama_failed=True
            self._ollama_status('Ollama недоступна, продолжение по речевым признакам: '+str(exc)[:180])
            return False

    def _semantic_rank(self,rows,model,event,brief='',long_form=False):
        if not rows:return rows
        from .analysis_cache import ollama_identity
        result=rerank_ollama(rows,model,lambda:event.is_set() or self.stop.is_set(),
            editorial_brief=brief,status=self._ollama_status,recover=lambda:self._recover_ollama(model,event),long_form=long_form,cache=self._features(),identity=ollama_identity(model),prepare=lambda:self._warm_ollama(model,event))
        self._ollama_partial=getattr(self,'_ollama_partial',0)+sum(r.get('mode')!='ollama_reviewed' for r in result)
        if any(r.get('semantic_status')=='unavailable' for r in result):self._ollama_failed=True
        return result

    def _conversation_rank(self,rows,source_id,opts,event,contexts=None):
        if not rows or not opts.get('review_ollama'):return rows
        from .conversation_semantics import review_conversation
        model=opts.get('ollama_model','qwen2.5:3b')
        from .analysis_cache import ollama_identity
        result=review_conversation(rows,model,lambda:event.is_set() or self.stop.is_set(),
            status=self._ollama_status,recover=lambda:self._recover_ollama(model,event),
            prepare=lambda:self._warm_ollama(model,event),brief=opts.get('editorial_brief',''),digest=opts.get('long_mode')=='digest',feature_cache=self._features(opts),identity=ollama_identity(model),contexts=contexts)
        self._ollama_partial=getattr(self,'_ollama_partial',0)+sum(c.get('mode')!='ollama_reviewed' for c in result)
        if any(c.get('semantic_status')=='unavailable' for c in result):self._ollama_failed=True
        return result

    def _digest_plan(self,job,source,opts,event,words,levels,visual,a,b,stats=None,visual_warning='',allowed_units=None):
        from .stream_digest import build_units,review_subset,select_digest
        units,music=build_units(words,a,b)
        if allowed_units is not None:
            allowed={(round(c['start'],3),round(c['end'],3)) for c in allowed_units}
            units=[c for c in units if (round(c['start'],3),round(c['end'],3)) in allowed]
        target=float(opts.get('target_minutes',20))*60
        if opts.get('review_ollama') and units:
            budget=min(48,max(12,int(target/60)*2))
            indexes=review_subset(units,a,b,target,budget)
            self.repo.update_job(job['id'],progress=71,message=f'Выжимка: Qwen проверяет {len(indexes)} глав из {len(units)}')
            from .conversation_semantics import semantic_context
            reviewed=self._conversation_rank([units[i] for i in indexes],source['id'],opts,event,
                 contexts=[semantic_context(units,i) for i in indexes])
            for i,row in zip(indexes,reviewed):units[i]=row
        if event.is_set() or self.stop.is_set():raise Cancelled()
        self.repo.update_job(job['id'],progress=73,message='Выжимка: распределяю хронометраж по всей записи')
        plan=select_digest(units,words,levels,visual,a,b,target,opts.get('genre','mixed'),
                           music=music,visual_warning=visual_warning,vad_stats=stats)
        plan['metrics']['semantic_budget']=min(48,max(12,int(target/60)*2)) if opts.get('review_ollama') else 0
        return plan

    def _digest_remote_visual(self,job,source,resolved,a,b,event,cache_path):
        """Optional low-bandwidth storyboards; a missing preview never blocks speech."""
        from .storyboard import resolve_storyboard
        from .local_worker import run_local_stage
        from .analysis_cache import source_identity
        features=self._features()
        key=features.key('vod_storyboard',source_identity(source),{'range':[a,b],'algorithm':'storyboard-v2'})
        cached=features.get(key)
        if isinstance(cached,dict) and isinstance(cached.get('frames'),list) and cached['frames']:return cached['frames'],''
        cancelled=lambda:event.is_set() or self.stop.is_set()
        try:
            cached=json.loads(cache_path.read_text(encoding='utf-8')) if not features.refresh else {}
            if cached.get('range')==[a,b] and isinstance(cached.get('frames'),list) and cached['frames']:
                features.put(key,{'frames':cached['frames'],'stats':{}})
                return cached['frames'],''
        except (OSError,ValueError,TypeError):pass
        status=lambda msg:self.repo.update_job(job['id'],message=str(msg)[:350])
        self.repo.update_job(job['id'],progress=70,message='Выжимка: дополнительная проверка игровых кадров')
        try:
            try:
                if not resolved or not resolved.media_info:raise ValueError('Нет форматов')
                board=resolve_storyboard(source['original'],info=resolved.media_info)
            except (ValueError,RuntimeError,TypeError):
                board=resolve_storyboard(source['original'],timeout=18,status=status,cancelled=cancelled)
            if abs(float(board['duration'])-float(source['duration']))>2:raise ValueError('Изменился таймлайн превью.')
            frames,frame_stats=run_local_stage('storyboard',{'board':board,'start':a,'end':b,
                    'checkpoint':str(cache_path.with_suffix('.partial.json')),'hard_limit':90},
                    cancelled=cancelled,progress=lambda n,total,frames,bytes_:status(f'Выжимка: кадры {n}/{total} · {frames} замеров'),
                    status=status,on_process=self._register_fast_process)
            if not cancelled():features.put(key,{'frames':frames,'stats':frame_stats})
            atomic_write_json(cache_path,{'range':[a,b],'frames':frames},compact=True)
            cache_path.with_suffix('.partial.json').unlink(missing_ok=True)
            return frames,''
        except (Cancelled,InterruptedError):raise
        except Exception:
            return [],'Превью Twitch недоступны; игровые события без речи не включались без подтверждения кадром.'

    def _semantic_screen(self,plan,model,event):
        from .analysis_cache import ollama_identity
        result=review_plan_text(plan,model,lambda:event.is_set() or self.stop.is_set(),status=self._ollama_status,
                                recover=lambda:self._recover_ollama(model,event),cache=self._features(),identity=ollama_identity(model),prepare=lambda:self._warm_ollama(model,event))
        self._ollama_partial=getattr(self,'_ollama_partial',0)+int(result['metrics'].get('text_review_unavailable',0))
        if any(r.get('semantic_status')=='unavailable' for r in result['scenes']):self._ollama_failed=True
        return result

    @staticmethod
    def _needs_word_timing(opts,length):
        # Mixed selection needs the gaps between words even without captions.
        return bool(opts.get('mixed_shorts') or (length<=300 and (
            opts.get('censor_profanity') or opts.get('short_pacing') or opts.get('short_subtitles'))))

    def _short_result(self,job,export_id,scene,dest,audit):
        """Expose a verified MP4 from the active run while the rest are rendering."""
        kind=scene.get('selection_kind') or ('reaction' if (scene.get('signals') or {}).get('micro_moment') else 'story')
        record={'id':export_id,'kind':'short','path':str(dest),'title':scene.get('title','Short'),
                'duration':(audit or {}).get('duration',float(scene['end'])-float(scene['start'])),
                'selection_kind':kind,'selection_reason':str(scene.get('reason') or '')[:180]}
        active,ready=getattr(self,'_ready_shorts',(None,()))
        if job['id']==active and json.loads(job.get('options') or '{}').get('production'):
            self._ready_shorts=(active,(*ready,record))
        return record

    def _select_production_shorts(self,pool,words,a,b,count,min_s,max_s,threshold,opts,event):
        from .story_quality import approved_story,same_story
        from .editorial_signals import score_for
        if not count:return [],{}
        combine=bool(opts.get('combine_shorts',False))
        review_metrics={}
        began=time.monotonic()
        try:
            from .remote import ranged_mixed_shorts
            select=ranged_mixed_shorts if opts.get('mixed_shorts') else ranged_shorts
            initial=select(pool,count,min_s,max_s,threshold,a,b,words,combine=combine,
                review=not opts.get('review_ollama'),metrics=review_metrics,
                cancelled=lambda:event.is_set() or self.stop.is_set())
        except InterruptedError:raise Cancelled()
        review_metrics['selection_s']=round(time.monotonic()-began,4)
        review_metrics['diversified']=sum(c.get('diversity_penalty',0)>0 for c in initial)
        metrics={'candidates':len(pool),'above_threshold':sum(score_for(c,'short')>=threshold for c in pool),
                 'eligible':sum(score_for(c,'short')>=threshold and approved_story(c) for c in pool),
                 'initial':len(initial),'threshold':threshold,'rejected_groups':0,'replaced':0,
                 'local_review':review_metrics}
        if not opts.get('review_ollama'):
            return initial,metrics
        model=opts.get('ollama_model','qwen2.5:3b')
        # Singles already have an editorial score. Only check newly assembled groups.
        groups=[c for c in initial if len(c.get('parts') or [])>1]
        approved=[]
        if groups:
            screening={'scenes':groups,'metrics':{'selected_count':len(groups),
                'duration_seconds':sum(c['seconds'] for c in groups)},'warnings':[],'mode':'shortlist'}
            judged=self._semantic_screen(screening,model,event)
            approved=[c for c in judged['scenes'] if c.get('editorial_check',{}).get('approved') is True]
        metrics['rejected_groups']=len(groups)-len(approved)
        selected=[c for c in initial if len(c.get('parts') or [])<=1]+approved
        if len(selected)<count:
            reserve=ranged_shorts(pool,20,min_s,max_s,threshold,a,b,words,combine=False,review=False)
            def conflicts(c):
                return any(min(c['end'],p['end'])-max(c['start'],p['start'])>.05 or same_story(c,p)
                           for r in selected for p in (r.get('parts') or [r]))
            for c in reserve:
                if len(selected)>=count:break
                if not conflicts(c):
                    selected.append(c);metrics['replaced']+=1
        selected.sort(key=lambda c:(-float(c.get('score',0)),c['start']))
        return selected[:count],metrics

    @staticmethod
    def _short_selection_message(metrics):
        return (f"Кандидатов: {metrics.get('candidates',0)}; выше порога {metrics.get('threshold',0)}: "
                f"{metrics.get('above_threshold',0)}; после исключения рекламы/пустой речи: {metrics.get('eligible',0)}; "
                f"подходят по длительности и не дублируются: {metrics.get('initial',0)}; "
                f"отклонено склеек: {metrics.get('rejected_groups',0)}; заменено: {metrics.get('replaced',0)}.")

    def _gpu_profile(self):
        if self.job_gpu_profile is None:
            from .hardware import gpu_profile
            self.job_gpu_profile=gpu_profile(self.encoder_preference)
        return self.job_gpu_profile

    def _run(self, cmd: list[str], ident: str, event: threading.Event,
             percent_parser, complete_message: str):
        from .hardware import is_cpu_render, select_encoder, rewrite_encoder, LABELS, ENCODERS
        if not is_cpu_render(cmd):
            return self._run_process(cmd,ident,event,percent_parser,complete_message)
        if event.is_set() or self.stop.is_set():raise Cancelled()
        profile=self._gpu_profile()
        if self.job_encoder is None:
            self.repo.update_job(ident,message='Проверка выбранного графического адаптера')
            self.job_encoder=select_encoder(self.encoder_preference,cmd[0])
            if self.job_encoder=='libx264' and self.encoder_preference!='cpu':
                vendor=profile.get('selected_vendor')
                if vendor:self.encoder_fallback=LABELS[ENCODERS[vendor]]+' недоступен; повтор на CPU. Другие производители не проверялись.'
                elif self.encoder_preference in ENCODERS:self.encoder_fallback=self.encoder_preference.upper()+' не обнаружена; CPU'
                else:self.encoder_fallback='Совместимый GPU не обнаружен; CPU'
        encoder=self.job_encoder
        self.repo.update_job(ident,message=complete_message+' · '+LABELS[encoder])
        try:
            result=self._run_process(rewrite_encoder(cmd,encoder),ident,event,percent_parser,
                                     complete_message+' · '+LABELS[encoder])
        except Cancelled:raise
        except RuntimeError as exc:
            if encoder=='libx264':raise
            if event.is_set() or self.stop.is_set():raise Cancelled()
            # Some adapters allow only one concurrent session. Let the caller
            # try sequential rendering before disabling hardware for the job.
            if cmd.count('-c:v')>1:raise
            self.encoder_fallback=LABELS[encoder]+': '+str(exc)[-220:]+'; повтор на CPU'
            self.job_encoder='libx264'
            self.repo.update_job(ident,message='Аппаратный экспорт недоступен · повтор на CPU')
            Path(cmd[-1]).unlink(missing_ok=True)
            result=self._run_process(cmd,ident,event,percent_parser,complete_message+' · CPU')
            encoder='libx264'
        self.job_encoding.append(encoder)
        return result

    def _long_render(self,cmd,job,event,meta,source,start,message,progress):
        from .hardware import choose_long_decoder,decoder_args,ENCODERS,LABELS
        profile=self._gpu_profile()
        cancelled=lambda:event.is_set() or self.stop.is_set()
        key=(meta.get('codec_name'),meta.get('profile'),meta.get('pix_fmt'),meta.get('width'),meta.get('height'))
        policy=getattr(self,'_decode_policy',None)
        if policy is None:policy=self._decode_policy={}
        if key not in policy:
            self.repo.update_job(job['id'],message='Длинный монтаж: проверка декодирования исходника')
            policy[key]=choose_long_decoder(cmd[0],source,start,cancelled,preference=self.encoder_preference,
                                               selected_vendor=profile.get('selected_vendor'))
        decision=policy[key]
        if decision['decoder']=='d3d11va':
            # Keep decode failure separate from the hardware encoder's own
            # fallback; otherwise a decode problem permanently disables AMF.
            try:
                from .hardware import select_encoder,rewrite_encoder
                if self.job_encoder is None:
                    self.job_encoder=select_encoder(self.encoder_preference,cmd[0])
                    if self.job_encoder=='libx264' and self.encoder_preference!='cpu':
                        vendor=profile.get('selected_vendor')
                        if vendor:self.encoder_fallback=LABELS[ENCODERS[vendor]]+' недоступен; повтор на CPU. Другие производители не проверялись.'
                        elif self.encoder_preference in ENCODERS:self.encoder_fallback=self.encoder_preference.upper()+' не обнаружена; CPU'
                        else:self.encoder_fallback='Совместимый GPU не обнаружен; CPU'
                encoder=self.job_encoder
                self._run_process(decoder_args(rewrite_encoder(cmd,encoder),'d3d11va',decision.get('vendor')),job['id'],event,progress,
                    message+' · D3D11VA + '+LABELS[encoder])
                self.job_encoding.append(encoder)
                return
            except (Cancelled,InterruptedError):raise
            except RuntimeError:
                decision['decoder']='cpu';decision['reason']='render_fallback'
                Path(cmd[-1]).unlink(missing_ok=True)
                self.repo.update_job(job['id'],message='Аппаратное декодирование недоступно; повтор только этой сцены на CPU')
        self._run(cmd,job['id'],event,progress,message)

    def _run_process(self, cmd: list[str], ident: str, event: threading.Event,
             percent_parser, complete_message: str, *, background=False):
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        is_ffmpeg=Path(cmd[0]).stem.lower()=='ffmpeg'
        if os.name=='nt' and is_ffmpeg:flags |= subprocess.BELOW_NORMAL_PRIORITY_CLASS
        cmd=list(cmd)
        # Export commands write files, not pipe:1 media; obtain measured activity
        # even when the original command used -loglevel error and no parser.
        if is_ffmpeg and '-progress' not in cmd and cmd[-1] not in ('-','pipe:1'):
            cmd[1:1]=['-progress','pipe:1','-nostats']
        section='--download-sections' in cmd
        downloader='yt_dlp' in cmd
        idle_limit=100 if downloader else 120
        hard_limit=24*3600
        if section:
            seconds=cmd[cmd.index('--download-sections')+1].lstrip('*').split('-')
            hard_limit=max(100,min(1800,45+3*(float(seconds[1])-float(seconds[0]))))
        cancelled=lambda:event.is_set() or self.stop.is_set()
        tail=[]; output_file=None; last_percent=-1
        def report(**changes):
            if not background:self.repo.update_job(ident,**changes)
        report(message=complete_message+' · запускаю процесс')
        with tempfile.TemporaryDirectory(prefix='clipper_process_',ignore_cleanup_errors=True) as tmp:
            output=Path(tmp)/'output.log'
            def spawn():
                with output.open('wb') as log:
                    return subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                                            creationflags=flags,**process_options())
            try:
                guard=launch(spawn,cancelled=cancelled,timeout=25,
                             status=lambda m:report(message=complete_message+' · '+m))
            except InterruptedError:raise Cancelled()
            process=guard.proc
            if not background:self.active_process=process
            began=last_activity=time.monotonic();last_note=began-4
            metrics={};last_line='';initial_progress=int((self.repo.get('jobs',ident) or {}).get('progress',0))
            try:
                with output.open('rb') as log:
                    lines=file_lines(log)
                    while True:
                        if cancelled():raise Cancelled()
                        line=next(lines)
                        now=time.monotonic()
                        if line is not None:
                            line=line.strip()
                            if line.startswith('__FILE__:'):output_file=line[len('__FILE__:'):].strip()
                            if line:
                                # Do not retain signed URLs in public job errors.
                                safe=re.sub(r'https?://\S+','[CDN]',line)
                                tail=(tail+[safe[-500:]])[-16:]
                            progress=percent_parser(line)
                            if progress is not None:
                                percent=min(99,max(0,int(progress)))
                                # Preserve existing global progress, never roll back to local 0%.
                                if percent>last_percent:
                                    last_activity=now
                                    last_percent=percent
                                    report(progress=max(initial_progress,percent),
                                                         message=f'{complete_message}: {percent}%')
                                    last_note=now
                            # FFmpeg -progress fields; identical periodic heartbeats
                            # are NOT evidence of actual rendering progress.
                            match=re.fullmatch(r'(out_time_us|out_time_ms|frame|total_size)=(\d+)',line)
                            if match:
                                key,value=match[1],int(match[2])
                                if value>metrics.get(key,-1):
                                    metrics[key]=value
                                    last_activity=now
                            elif downloader:
                                if (line.startswith('[download]') or re.search(r'\b(time|size|frame)=\s*[0-9]',line)) and line!=last_line:
                                    last_activity=now
                                    last_line=line
                        elif process.poll() is not None:
                            break
                        if now-last_activity>idle_limit:
                            raise RuntimeError(f'{complete_message}: нет новых данных {idle_limit:g} сек. Процесс остановлен.')
                        if now-began>hard_limit:
                            raise RuntimeError(f'{complete_message}: операция не завершилась вовремя ({hard_limit:.0f} сек).')
                        if now-last_note>=3:
                            suffix=f'{last_percent}%' if last_percent>=0 else f'{now-began:.0f} сек'
                            clock=metrics.get('out_time_us',0)
                            if clock and now-last_activity<4:
                                report(message=f'{complete_message} · обработано {clock/1e6:.1f} с')
                            else:
                                report(message=f'{complete_message} · {suffix} · без новых данных {now-last_activity:.0f} сек')
                            last_note=now
                        if line is None:time.sleep(.15)
                if cancelled():raise Cancelled()
                if process.returncode:
                    raise RuntimeError('Ошибка процесса (код '+str(process.returncode)+'): '+ ' | '.join(tail)[-1000:])
                return output_file
            finally:
                guard.close()
                if not background and self.active_process is process:self.active_process=None

    def _download(self, job: dict, event: threading.Event):
        source = self.repo.get('sources', job['source_id'])
        if not source: raise ValueError('Исходный источник удалён.')
        try: import yt_dlp  # noqa: F401
        except ImportError: raise RuntimeError('Не установлен yt-dlp. Запустите install_tools_windows.bat.')
        outdir = self.repo.root / 'downloads'
        outdir.mkdir(exist_ok=True)
        self.repo.update_source(source['id'], status='downloading', error='')
        cmd = [sys.executable,'-X','utf8','-u','-m','yt_dlp', '--no-playlist', '--newline','--progress','--socket-timeout','12','--retries','2','--fragment-retries','2',
               '--restrict-filenames', '--merge-output-format', 'mp4',
               '--print', 'after_move:__FILE__:%(filepath)s',
               '-P', str(outdir), '-o', source['id'] + '__%(title).90B.%(ext)s', source['original']]
        def percentage(line):
            match = re.search(r'\[download\]\s+([0-9]+(?:\.[0-9]+)?)%', line)
            return float(match.group(1)) if match else None
        output = self._run(cmd, job['id'], event, percentage, 'Загрузка Twitch VOD')
        path = Path(output) if output else None
        if not path or not path.is_file():
            candidates = sorted(outdir.glob(source['id'] + '__*'), key=lambda p:p.stat().st_mtime, reverse=True)
            path = next((p for p in candidates if p.suffix.lower() in {'.mp4','.mkv','.webm'}), None)
        if not path or not path.is_file(): raise RuntimeError('Загрузчик завершился, но итоговый файл не найден.')
        if path.resolve().parent != outdir.resolve(): raise RuntimeError('Некорректный путь файла после загрузки.')
        metadata = {}
        if shutil.which('ffprobe'):
            metadata = probe_video(path)
        self.repo.update_source(source['id'], local_path=str(path), status='ready', name=path.stem,
                                duration=metadata.get('duration', 0), width=metadata.get('width', 0),
                                height=metadata.get('height', 0), size=path.stat().st_size,
                                fps_num=metadata.get('fps_num',30), fps_den=metadata.get('fps_den',1),
                                audio=int(bool(metadata.get('audio',False))))
        self.repo.update_job(job['id'], output_path=str(path))

    def _vod_info(self, job: dict, event: threading.Event):
        source=self.repo.get('sources',job['source_id'])
        self.repo.update_job(job['id'],progress=10,message='Получение длительности VOD')
        info=metadata(source['original'])
        if event.is_set():raise Cancelled()
        self.repo.update_source(source['id'],duration=info['duration'],name=info['name'])
        self.repo.update_job(job['id'],progress=99,message='Длительность и название получены')

    def _section_download(self, source: dict, folder: Path, start: float, end: float,
                          job: dict, event: threading.Event, prefix: str, quality='best', *, background=False) -> Path:
        if not shutil.which('ffmpeg'):
            raise RuntimeError('Для выборочной загрузки требуется FFmpeg.')
        try: import yt_dlp
        except ImportError: raise RuntimeError('Нужен yt-dlp. Запустите install_tools_windows.bat.')
        folder.mkdir(parents=True, exist_ok=True)
        def stage(msg):
            if not background:self.repo.update_job(job['id'],message=msg)
        def cancelled():return event.is_set() or self.stop.is_set()
        # Each attempt gets its own temporary destination. A failed no-part
        # download can never be mistaken for a complete clip on retry.
        url=source['original']
        for attempt in range(2):
            if cancelled():raise Cancelled()
            snapshot=self._twitch_media
            use_cache=not attempt and snapshot and snapshot[0]==url and time.monotonic()-snapshot[1]<=900
            if use_cache:info=snapshot[2]
            else:
                length=snapshot[2].get('duration') if snapshot and snapshot[0]==url else source.get('duration')
                info=bounded_twitch_info(url,mode='media',status=stage,cancelled=cancelled,duration_hint=length)
                self._twitch_media=(url,time.monotonic(),info)
            if not info.get('formats'):raise RuntimeError('Twitch не выдал видеопоток для выбранного фрагмента.')
            with tempfile.TemporaryDirectory(prefix='section_attempt_',dir=folder,ignore_cleanup_errors=True) as download, \
                 tempfile.TemporaryDirectory(prefix='twitch_media_',ignore_cleanup_errors=True) as private:
                manifest=Path(private)/'vod.info.json'
                atomic_write_json(manifest,info)
                work=Path(download)
                cmd=section_command(url,work,start,end,quality,prefix,info_file=manifest)
                stage(f'Twitch: скачиваю фрагмент {start:.0f}–{end:.0f} сек · попытка {attempt+1}/2')
                try:
                    output=(self._run_process(cmd,job['id'],event,lambda line:None,
                                      f'Загрузка {start:.0f}–{end:.0f} сек',background=True) if background else
                            self._run(cmd,job['id'],event,lambda line:None,f'Загрузка {start:.0f}–{end:.0f} сек'))
                    piece=find_section_file(work,prefix,output)
                    measured=probe_video(piece,cancelled=cancelled)
                    if measured['duration']<max(1.,end-start-2.5):
                        raise RuntimeError('Загрузка дала неполный фрагмент.')
                    if cancelled():raise Cancelled()
                    dest=folder/(prefix+piece.suffix)
                    if dest.exists():dest=folder/(prefix+'_'+new_id()+piece.suffix)
                    piece.replace(dest)
                    return dest
                except (Cancelled,InterruptedError):raise
                except (RuntimeError,ValueError,OSError) as exc:
                    reason=str(exc).lower()
                    if '403' in reason or 'forbidden' in reason:
                        detail='Twitch отказал в доступе к медиасегменту (HTTP 403). Проверьте доступ к записи и предупреждение о контенте.'
                        # A stale cached URL may be legitimately refreshed once;
                        # do not keep trying a newly denied playback grant.
                        if not use_cache:raise RuntimeError(detail) from None
                    elif '404' in reason or 'not found' in reason:
                        detail='Twitch не нашёл медиасегмент записи.'
                    elif 'вовремя' in reason or 'timed out' in reason or 'нет новых данных' in reason:
                        detail='Медиасегмент Twitch не ответил вовремя.'
                    else:detail='Загрузчик не смог получить целый медиасегмент Twitch.'
                    self._twitch_media=None
                    if attempt:raise RuntimeError(f'{detail} Отрезок: {start:.0f}–{end:.0f} сек.') from None
                    stage(detail+' · обновляю ссылку и повторяю один раз')
        raise RuntimeError('Не удалось получить выбранный фрагмент.')


    def _live_fingerprint_align(self, job: dict, event: threading.Event):
        """Refine a stopped Live Scout session against bounded Twitch VOD audio windows."""
        if self.live_scout is None:
            raise RuntimeError("Live Scout не подключён к менеджеру фоновых задач.")
        opts = json.loads(job.get("options") or "{}")
        session_id = str(opts.get("session_id") or "")
        radius = int(opts.get("radius_seconds") or 120)
        if radius not in {60, 120, 180, 300}:
            raise ValueError("Поисковый радиус должен быть 60, 120, 180 или 300 секунд.")
        session = self.live_scout.get_session(session_id)
        if not session:
            raise ValueError("Сессия Live Scout не найдена.")
        if session.get("status") == "capturing":
            raise ValueError("Сначала останови Live Scout.")
        if not session.get("vod_url") or not session.get("alignment"):
            raise ValueError("Сначала привяжи VOD и выполни первичное сопоставление таймкодов.")
        live_rows = self.live_scout.fingerprint_rows(session_id)
        summary = self.live_scout.fingerprint_summary(session_id)
        if not summary.get("available"):
            raise ValueError(
                f"Недостаточно аудиоотпечатков: {summary.get('usable_count', 0)} пригодных точек. "
                "Нужно не менее 29 пригодных точек из окна длиной 18 секунд."
            )
        anchors = select_anchor_windows(live_rows)
        if not anchors:
            raise ValueError("Не удалось выбрать неповторяющиеся 18-секундные окна с достаточным уровнем аудио.")
        if event.is_set():
            raise Cancelled()

        from .fast_scan import resolve_twitch_stream
        self.repo.update_job(job["id"], progress=3, message="Получение аудиопотока архивного VOD")
        stream = resolve_twitch_stream(session["vod_url"])
        alignment = session["alignment"]
        vod_duration = float(stream.duration)
        if vod_duration < 18:
            raise RuntimeError("VOD слишком короткий для аудиосинхронизации.")
        radius = min(radius, 300)
        matches = []
        failures = []
        total = len(anchors)
        for index, anchor in enumerate(anchors, 1):
            if event.is_set() or self.stop.is_set():
                raise Cancelled()
            live_start = float(anchor["start_seconds"])
            expected = self.live_scout._map_live_to_vod(alignment, live_start)
            search_start = max(0.0, expected - radius)
            search_end = min(vod_duration, expected + 18.0 + radius)
            window_duration = search_end - search_start
            if window_duration < 18.0:
                failures.append({"live_seconds": live_start, "reason": "Недостаточно VOD вокруг ожидаемого таймкода."})
                continue
            self.repo.update_job(job["id"], progress=8 + int((index - 1) / total * 78),
                                 message=f"Аудиосинхронизация: опорная точка {index}/{total}")
            last_progress = [-1]
            def decode_progress(percent: float, idx=index):
                overall = 8 + ((idx - 1 + percent / 100.0) / total) * 78
                progress = min(86, int(overall))
                if progress >= last_progress[0] + 1 or percent >= 100:
                    self.repo.update_job(job["id"], progress=progress,
                                         message=f"Аудиосинхронизация: окно {idx}/{total} · декодирование {int(percent)}%")
                    last_progress[0] = progress
            pcm = decode_audio_window(
                stream, search_start, window_duration,
                cancelled=lambda: event.is_set() or self.stop.is_set(),
                on_process=self._register_fast_process,
                on_progress=decode_progress,
            )
            if event.is_set() or self.stop.is_set():
                raise Cancelled()
            vod_rows = fingerprint_pcm(pcm)
            result = match_anchor(anchor["rows"], vod_rows, vod_window_start=search_start)
            if result.get("matched"):
                matches.append({
                    **result,
                    "live_seconds": live_start,
                    "vod_seconds": float(result["vod_seconds"]),
                    "window_start_seconds": round(search_start, 3),
                    "window_end_seconds": round(search_end, 3),
                    "live_window_seconds": 18.0,
                    "selection_score": anchor["selection_score"],
                })
            else:
                failures.append({"live_seconds": live_start, "reason": result.get("reason", "Совпадение не найдено."),
                                 "score": result.get("score"), "margin": result.get("margin")})
            self.repo.update_job(job["id"], progress=8 + int(index / total * 78),
                                 message=f"Проверено опорных точек: {index}/{total}")
        if event.is_set() or self.stop.is_set():
            raise Cancelled()
        if not matches:
            details = "; ".join(x["reason"] for x in failures[:3])
            raise RuntimeError("Надёжные аудиосовпадения не найдены. Прежняя привязка сохранена. " + details)
        fit = fit_time_map(matches)
        fit["attempted_anchors"] = total
        fit["failed_anchors"] = failures
        updated = self.live_scout.apply_fingerprint_alignment(session_id, fit)
        self.repo.update_job(job["id"], progress=99,
                             message=(f"Синхронизация уточнена: {len(fit['anchors'])} опорные точки, "
                                      f"погрешность оценки ±{fit['uncertainty_seconds']:.2f} с"))
        return updated

    def _live_recover(self, job: dict, event: threading.Event):
        """Download only Live Scout candidate ranges and assemble a local source."""
        source = self.repo.get('sources', job['source_id'])
        if not source or source.get('kind') != 'vod':
            raise ValueError('Архивный Twitch VOD не найден.')
        if not shutil.which('ffmpeg'):
            raise RuntimeError('Для сборки выбранных фрагментов требуется FFmpeg.')
        try:
            import yt_dlp  # noqa: F401
        except ImportError as exc:
            raise RuntimeError('Не установлен yt-dlp. Запустите install_tools_windows.bat.') from exc
        opts = json.loads(job.get('options') or '{}')
        session_id = str(opts.get('session_id') or '')
        raw_ranges = opts.get('ranges') or []
        if not re.fullmatch(r'[a-f0-9]{12}', session_id) or not isinstance(raw_ranges, list) or not raw_ranges:
            raise ValueError('Нет корректных диапазонов Live Scout для загрузки.')
        if len(raw_ranges) > 250:
            raise ValueError('Слишком много диапазонов для одной сборки (максимум 250).')

        ranges = []
        total_requested = 0.0
        for item in raw_ranges:
            if not isinstance(item, dict):
                raise ValueError('Некорректный диапазон Live Scout.')
            start, end = validate_section(item.get('start'), item.get('end'))
            total_requested += end - start
            ranges.append({'start': start, 'end': end, 'score': float(item.get('score') or 0)})
        if total_requested > 21600:
            raise ValueError('Суммарная длительность выбранных фрагментов превышает 6 часов.')
        ranges.sort(key=lambda x: x['start'])

        workdir = self.repo.root / 'live_recovery' / session_id / job['id']
        workdir.mkdir(parents=True, exist_ok=True)
        parts: list[Path] = []
        part_durations: list[float] = []
        for index, item in enumerate(ranges, 1):
            if event.is_set() or self.stop.is_set():
                raise Cancelled()
            prefix = f'live_{index:03d}'
            cmd = section_command(source['original'], workdir, item['start'], item['end'], 'best', prefix)
            def percent_parser(line: str, idx=index):
                match = re.search(r'\[download\]\s+([0-9]+(?:\.[0-9]+)?)%', line)
                if not match:
                    return None
                local = max(0.0, min(100.0, float(match.group(1))))
                return 5 + ((idx - 1 + local / 100.0) / len(ranges)) * 80
            output = self._run(cmd, job['id'], event, percent_parser,
                               f'Загрузка фрагментов {index}/{len(ranges)}')
            path = find_section_file(workdir, prefix, output)
            info = probe_video(path)
            expected = item['end'] - item['start']
            if info['duration'] < max(2.5, expected * 0.70):
                raise RuntimeError(f'Фрагмент {index} получился слишком коротким ({info["duration"]:.1f} из {expected:.1f} сек).')
            parts.append(path)
            part_durations.append(float(info['duration']))
            self.repo.update_job(job['id'], progress=5 + int(index / len(ranges) * 80),
                                 message=f'Получено фрагментов: {index}/{len(ranges)}')

        if not parts:
            raise RuntimeError('Не удалось загрузить ни одного фрагмента.')
        output_dir = Path(self.repo.settings['output_dir'])
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / f'live_scout_{session_id}.mp4'
        manifest = workdir / 'concat.txt'
        manifest.write_text(concat_manifest(parts), encoding='utf-8')
        copy_target = workdir / 'assembled_copy.mp4'
        concat_cmd = ['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error',
                      '-f','concat','-safe','0','-i',str(manifest),'-c','copy',
                      '-movflags','+faststart',str(copy_target)]
        self.repo.update_job(job['id'], progress=88, message='Сборка выбранных фрагментов без перекодирования')
        try:
            self._run(concat_cmd, job['id'], event, lambda _line: None, 'Объединение фрагментов')
            verify_join_decoding(copy_target, part_durations)
            shutil.copy2(copy_target, target)
        except Exception:
            if event.is_set() or self.stop.is_set():
                raise Cancelled()
            # Some Twitch sections can have slightly different stream parameters.
            # Fall back to a real re-encode rather than deliver a broken concat.
            if copy_target.exists():
                copy_target.unlink()
            reencode_cmd = ['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error',
                            '-f','concat','-safe','0','-i',str(manifest),
                            '-c:v','libx264','-preset','veryfast','-crf','21','-pix_fmt','yuv420p',
                            '-c:a','aac','-b:a','160k','-movflags','+faststart',str(target)]
            self._run(reencode_cmd, job['id'], event, lambda _line: None, 'Перекодирование и сборка фрагментов')
        if not target.is_file() or target.stat().st_size < 4096:
            raise RuntimeError('Итоговый файл Live Scout не создан или пуст.')
        final_info = probe_video(target)
        expected_total = sum(part_durations)
        if final_info['duration'] < expected_total * 0.85:
            raise RuntimeError('Итоговая сборка короче ожидаемой длительности. Файл не добавлен в библиотеку.')
        try:
            verify_join_decoding(target, part_durations)
        except Exception as exc:
            raise RuntimeError('Проверка стыков итоговой сборки не пройдена: ' + str(exc)[:300])

        # A deterministic ID makes retries idempotent and avoids duplicate library rows.
        import hashlib
        recovered_id = hashlib.sha256(f'live-scout:{session_id}:{source["id"]}'.encode()).hexdigest()[:12]
        profile = str(opts.get('profile') or 'universal')
        genre = {'talk':'talk','gaming':'gaming','podcast':'mixed'}.get(profile, 'auto')
        existing = self.repo.get('sources', recovered_id)
        recovered = {'id': recovered_id, 'kind':'file',
                     'name': f'Live Scout — {source.get("name") or "Twitch VOD"}',
                     'original':str(target), 'local_path':str(target), 'genre':genre,
                     'status':'ready', 'duration':final_info['duration'],
                     'width':final_info['width'], 'height':final_info['height'],
                     'size':target.stat().st_size, 'error':'',
                     'added_at':timestamp(), 'updated_at':timestamp()}
        if existing:
            self.repo.update_source(recovered_id, name=recovered['name'], local_path=str(target),
                                    status='ready', duration=final_info['duration'],
                                    width=final_info['width'], height=final_info['height'],
                                    size=target.stat().st_size, error='')
        else:
            self.repo.add_source(recovered)
        self.repo.update_job(job['id'], progress=99, output_path=str(target),
                             message=f'Готово: {len(parts)} фрагментов · {final_info["duration"] / 60:.1f} мин')
        shutil.rmtree(workdir, ignore_errors=True)

    def _section(self, job: dict, event: threading.Event):
        source = self.repo.get('sources',job['source_id'])
        opts = json.loads(job['options'])
        start,end = validate_section(opts.get('start'),opts.get('end'))
        if source['duration'] and end > source['duration'] + .5:
            raise ValueError('Фрагмент выходит за пределы VOD.')
        destdir = Path(self.repo.settings['output_dir']) / 'sections'
        # One safe file per job; never delete the full original VOD.
        destdir.mkdir(parents=True,exist_ok=True)
        dest = self._section_download(source,destdir,start,end,job,event,'section_'+job['id'])
        info = probe_video(dest)
        if info['duration'] < 1: raise RuntimeError('Загруженный фрагмент пустой.')
        self.repo.update_job(job['id'],output_path=str(dest),progress=99)

    def _edit(self, job: dict, event: threading.Event):
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        input_job_id=opts.get('input_job_id','')
        input_export_id=opts.get('input_export_id','')
        if input_job_id:
            inp_job=self.repo.get('jobs',input_job_id)
            if not inp_job or inp_job['status']!='completed' or inp_job['source_id']!=source['id']:
                raise ValueError('Готовый фрагмент для монтажа не найден.')
            video=Path(inp_job['output_path'])
        elif input_export_id:
            artifact=self.repo.get_export(input_export_id)
            if not artifact or artifact['source_id']!=source['id']:
                raise ValueError('Готовый экспорт для монтажа не найден.')
            video=Path(artifact['path'])
        else:
            if not source['local_path']:raise ValueError('Для редактирования VOD сначала загрузите выбранный фрагмент.')
            video=Path(source['local_path'])
        if not video.is_file():raise ValueError('Файл для монтажа отсутствует.')
        checked=validate_edit(opts,probe_video(video)['duration'])
        outdir=Path(self.repo.settings['output_dir']);outdir.mkdir(parents=True,exist_ok=True)
        target=outdir/f'edit_{job["id"]}.mp4';partial=outdir/f'.{job["id"]}.partial.mp4'
        try:
            command=edit_command(video,partial,checked)
            self._run(command,job['id'],event,lambda line:self._time_progress(line,checked['end']-checked['start']),
                      'Ручная доработка')
            duration=checked['end']-checked['start']
            has_audio=probe_video(video)['audio']
            audit=verify_mp4(partial,duration,checked['aspect'],has_audio,
                             duration_tolerance=max(.12,2*checked['fps']['den']/checked['fps']['num']),
                             sample_decode=True,expected_fps=(checked['fps']['num'],checked['fps']['den']),
                             expected_audio_range=(0.0,duration) if has_audio else None)
            if event.is_set(): raise Cancelled()
            partial.replace(target)
            self._write_audit(target,{'type':'manual_edit','settings':checked,'technical':audit})
            self.repo.update_job(job['id'],output_path=str(target),progress=99)
        finally:partial.unlink(missing_ok=True)

    def _render_production_short(self,job,event,scene,dest,opts,provider):
        from .short_captions import editable_master
        with tempfile.TemporaryDirectory(prefix='short_publish_',dir=dest.parent,ignore_cleanup_errors=True) as tmp:
            staged=Path(tmp)/dest.name
            audit=self._render_production_short_staged(job,event,scene,staged,opts,provider)
            if event.is_set() or self.stop.is_set():raise Cancelled()
            master=editable_master(staged);published_master=editable_master(dest)
            pairs=[(staged.with_suffix('.srt'),dest.with_suffix('.srt')),
                   (staged.with_suffix('.captions.json'),dest.with_suffix('.captions.json')),
                   (master,published_master),(master.with_suffix('.srt'),published_master.with_suffix('.srt')),
                   (master.with_suffix('.captions.json'),published_master.with_suffix('.captions.json')),
                   (master.with_suffix('.censor.json'),published_master.with_suffix('.censor.json')),
                   (staged.with_suffix('.report.json'),dest.with_suffix('.report.json'))]
            pairs.append((staged,dest))
            recovery=dest.parent/f'.publish_recovery_{new_id()}'
            backups=[];installed=[];committed=False
            try:
                for index,(source,target) in enumerate(pairs):
                    if event.is_set() or self.stop.is_set():raise Cancelled()
                    if target.is_file():
                        recovery.mkdir(exist_ok=True)
                        backup=recovery/f'{index}_{target.name}'
                        target.replace(backup);backups.append((backup,target))
                    if source.is_file():
                        target.parent.mkdir(parents=True,exist_ok=True)
                        source.replace(target);installed.append(target)
                    elif target==dest:
                        raise RuntimeError('Нет финального видео Shorts.')
                committed=True
            except BaseException:
                rollback_errors=[]
                for target in reversed(installed):
                    try:target.unlink(missing_ok=True)
                    except OSError as exc:rollback_errors.append(str(exc))
                for backup,target in reversed(backups):
                    try:backup.replace(target)
                    except OSError as exc:rollback_errors.append(str(exc))
                if rollback_errors:
                    raise RuntimeError(f'Не удалось полностью восстановить предыдущий экспорт. Резервные файлы: {recovery}') from None
                raise
            finally:
                if committed:
                    keep_recovery=False
                    for backup,target in backups:
                        if target.suffix=='.srt' and target not in installed:
                            try:
                                history=target.parent/'.previous_subtitles'
                                history.mkdir(exist_ok=True)
                                backup.replace(history/(target.stem+'_'+new_id()+'.srt'))
                            except OSError:keep_recovery=True
                    if not keep_recovery:shutil.rmtree(recovery,ignore_errors=True)
                elif recovery.exists() and not any(recovery.iterdir()):
                    shutil.rmtree(recovery,ignore_errors=True)
            if getattr(self,'_production_began',None) is not None:
                self._production_timings.setdefault('first_short_ready',round(time.monotonic()-self._production_began,3))
            return audit

    def _recognize_censor_words(self, path, opts, job, event):
        self.repo.update_job(job['id'],message='Запикивание: распознаю слова готового фрагмента')
        rows,_=transcribe(Path(path),opts.get('whisper_model','base'),opts.get('language','auto'),
                         lambda:event.is_set() or self.stop.is_set(),
                         progress=lambda sec:self.repo.update_job(job['id'],message=f'Запикивание · распознано {int(sec)} сек'),
                         status=lambda msg:self.repo.update_job(job['id'],message='Запикивание · '+msg),
                         fast=True,word_timestamps=True)
        if rows and not any(r.get('words') for r in rows):
            self.repo.update_job(job['id'],message='Автоцензура · оценка времени по границам реплик')
        return rows

    def _censor_rendered(self, path, opts, job, event, rows=None):
        """Mute only the mixed output audio, never change timing or re-encode video."""
        from .profanity import detect_mute_ranges,write_mute_commands,build_mute_command
        if not opts.get('censor_profanity'):return {'status':'disabled','ranges':[]}
        path=Path(path);meta=probe_video(path)
        if not meta.get('audio'):return {'status':'no_audio','ranges':[]}
        if rows is None:rows=self._recognize_censor_words(path,opts,job,event)
        ranges=detect_mute_ranges(rows,meta['duration'])
        if not ranges:
            return {'status':'no_detected_profanity','ranges':[]}
        return self._apply_censor_ranges(path,ranges,job,event)

    def _apply_censor_ranges(self,path,ranges,job,event,*,publish_path=None):
        from .profanity import normalize_mute_ranges,write_mute_commands,build_mute_command
        path=Path(path);target=Path(publish_path) if publish_path is not None else path
        meta=probe_video(path);ranges=normalize_mute_ranges(ranges,meta['duration'])
        if not ranges:
            if target!=path:shutil.copy2(path,target)
            return {'status':'no_detected_profanity','ranges':[]}
        temp=target.with_name('.'+target.stem+'.mute.partial.mp4')
        command_file=target.with_name('.'+target.stem+'.mute.commands.txt')
        try:
            write_mute_commands(command_file,ranges,meta['duration'])
            self._run(build_mute_command(path,temp,command_file),job['id'],event,
                      lambda line:None,f'Запикивание · {len(ranges)} участков, только звук')
            result=probe_video(temp)
            if not result.get('audio') or (result['width'],result['height'])!=(meta['width'],meta['height']) or abs(result['duration']-meta['duration'])>.35:
                raise RuntimeError('Запикивание изменило параметры видео; исходный результат сохранён.')
            if event.is_set() or self.stop.is_set():raise Cancelled()
            temp.replace(target)
            return {'status':'muted','ranges':ranges}
        finally:
            temp.unlink(missing_ok=True);command_file.unlink(missing_ok=True)

    def _record_long_censor(self,path,opts,job,event,*,alignment=None,scenes=None):
        if opts.get('censor_profanity'):
            rows=None
            if opts.get('mixed_shorts') and alignment and scenes:
                # Only trust the source clock for a verified one-pass assembly.
                # Fall back to the actual mix if any word boundary is uncertain.
                from .short_pacing import selected_alignment
                expected=sum(c['end']-c['start'] for c in scenes)
                if abs(probe_video(Path(path))['duration']-expected)<=.075:
                    rows=selected_alignment(alignment,scenes)
            result=self._censor_rendered(path,opts,job,event,rows=rows)
            result['alignment']='source' if rows is not None else 'rendered'
            atomic_write_json(Path(path).with_suffix('.censor.json'),result)

    def _prepare_short_pacing(self,root,opts,job,event,scene,prepared,metrics):
        """Analyze only PCM from already selected source spans, before any video encode."""
        import wave
        from .short_pacing import plan_pacing,remap_words,map_keep_to_parts,_base
        lengths=[interval['end']-interval['start'] for _,_,interval in prepared]
        duration=sum(lengths)
        original=[(i,0.,n) for i,n in enumerate(lengths)]
        pace=bool(opts.get('short_pacing'))
        if not all(info.get('audio') for _,info,_ in prepared):
            return original,None,None,_base(duration,'skipped','no_audio') if pace else None
        from .analysis_cache import source_identity,whisper_identity
        features=self._features(opts)
        source_ref=self.repo.get('sources',job.get('source_id','')) if job.get('source_id') else None
        ident=source_identity(source_ref);model_ident=whisper_identity(opts.get('whisper_model','base'))
        source_parts=scene.get('parts') or [scene]
        identity={'source':ident,'model':model_ident} if ident and model_ident else None
        key=features.key('selected_word_timing',identity,{'ranges':[[round(float(p['start']),6),round(n,6)] for p,n in zip(source_parts,lengths)],
            'language':opts.get('language','auto'),'fast':True,'word_timestamps':True,'algorithm':'selected_pcm16-v1'})
        cached=features.get(key)
        audio=root/'selected_speech.wav';raw_rows=None;reusable=None
        try:
            if not isinstance(cached,list) and opts.get('_aligned_speech'):
                from .short_pacing import selected_alignment
                if all(abs(float(p['end'])-float(p['start'])-n)<.001 for p,n in zip(source_parts,lengths)):
                    cached=selected_alignment(opts['_aligned_speech'],source_parts)
                    metrics['asr_from_analysis']=cached is not None
            if isinstance(cached,list):
                raw_rows=cached;metrics['asr_cache_hit']=not metrics.get('asr_from_analysis',False)
                self.repo.update_job(job['id'],message='Shorts · использую готовые таймкоды слов')
            else:
                metrics['asr_cache_hit']=False
                began=time.monotonic()
                try:
                    with wave.open(str(audio),'wb') as joined:
                        joined.setnchannels(1);joined.setsampwidth(2);joined.setframerate(16000)
                        for i,(source,_,interval) in enumerate(prepared):
                            if event.is_set() or self.stop.is_set():raise Cancelled()
                            pcm=root/f'speech_{i:03}.wav'
                            try:
                                self._run(['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error',
                                    '-ss',f"{interval['start']:.6f}",'-i',str(source),'-t',f'{lengths[i]:.6f}',
                                    '-map','0:a:0','-vn','-sn','-dn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(pcm)],
                                    job['id'],event,lambda line:None,f'Shorts · извлекаю только звук {i+1}/{len(prepared)}')
                                with wave.open(str(pcm),'rb') as clip:
                                    if (clip.getnchannels(),clip.getsampwidth(),clip.getframerate())!=(1,2,16000):
                                        raise RuntimeError('Неожиданный формат PCM.')
                                    count=round(lengths[i]*16000)
                                    actual=clip.getnframes()
                                    if abs(actual-count)>1600:
                                        raise RuntimeError('Звуковой отрезок не совпадает с выбранным диапазоном.')
                                    # Preserve the exact timeline, allowing at most 100 ms codec edge variance.
                                    data=clip.readframes(min(actual,count))
                                    joined.writeframesraw(data+b'\x00'*(max(0,count-len(data)//2)*2))
                            finally:pcm.unlink(missing_ok=True)
                finally:metrics['audio_extract_s']+=time.monotonic()-began
                began=time.monotonic()
                try:
                    raw_rows,_=transcribe(audio,opts.get('whisper_model','base'),opts.get('language','auto'),
                        lambda:event.is_set() or self.stop.is_set(),
                        progress=lambda sec:self.repo.update_job(job['id'],message=f'Shorts · точная речь {int(sec)}/{round(duration)} сек'),
                        status=lambda msg:self.repo.update_job(job['id'],message='Shorts · '+msg),
                        fast=True,word_timestamps=True)
                finally:metrics['asr_s']+=time.monotonic()-began
            if event.is_set() or self.stop.is_set():raise Cancelled()
            editorial=(scene.get('signals') or {}).get('editorial') or {}
            pacing=plan_pacing(raw_rows,duration,gameplay=editorial.get('kind')=='game' or opts.get('genre')=='gaming')
            reusable=raw_rows if isinstance(raw_rows,list) and pacing['reason']!='incomplete_word_timing' else None
            if reusable is not None and not isinstance(cached,list):features.put(key,reusable)
            if reusable is None and raw_rows and opts.get('censor_profanity'):
                # Retain the actual ASR text for an estimated mute. Incomplete
                # timing must never be used to cut pauses out of speech.
                return original,raw_rows,raw_rows,pacing if pace else None
            if not pace:return original,reusable,reusable,None
            if pacing['status']!='applied':
                return original,reusable,reusable,pacing
            new_rows=remap_words(raw_rows,pacing['keep'])
            plan=map_keep_to_parts(lengths,pacing['keep'])
            if not new_rows or not plan or sum(len(r['words']) for r in new_rows)!=sum(len(r.get('words') or []) for r in raw_rows):
                raise RuntimeError('Не удалось безопасно сопоставить временную шкалу.')
            if any(b-a<1.-1e-6 for _,a,b in plan):
                # Existing renderers accept >=1 s; do not discard a word at an original scene boundary.
                return original,reusable,reusable,_base(duration,'skipped','short_boundary_fragment')
            return plan,new_rows,reusable,pacing
        except (Cancelled,InterruptedError):raise
        except Exception as exc:
            self.repo.update_job(job['id'],message='Точный анализ Shorts недоступен · сохраняю исходный монтаж')
            pacing=_base(duration,'fallback','processing_failed')
            pacing['diagnostic']=str(exc)[:240]
            return original,reusable,reusable,pacing if pace else None
        finally:audio.unlink(missing_ok=True)

    def _render_production_short_staged(self,job,event,scene,dest,opts,provider):
        """Render selected source intervals exactly once after optional speech planning."""
        from .creator_tools import build_creator_render_command
        from .smart_reframe import analyze_faces
        from .short_pacing import _base
        from .short_render import limit_frame_work,prepare_dual_render,progress_for
        resolution=opts.get('resolution',720);aspect=opts.get('short_aspect','9:16')
        mode=opts.get('webcam_mode','off')
        parts=scene.get('parts') or [scene]
        began=time.monotonic()
        metrics={k:0. for k in ('source_s','audio_extract_s','asr_s','render_s','decorate_s')}
        metrics.update({'render_attempts':0,'rendered_source_seconds':0.,'pacing_before_render':bool(opts.get('short_pacing'))})
        prepared={};camera_cache={}
        def obtain(i):
            if event.is_set() or self.stop.is_set():raise Cancelled()
            if i not in prepared:
                started=time.monotonic()
                try:prepared[i]=provider(parts[i])
                finally:metrics['source_s']+=time.monotonic()-started
            return prepared[i]
        with tempfile.TemporaryDirectory(prefix='short_parts_',dir=dest.parent,ignore_cleanup_errors=True) as tmp:
            root=Path(tmp)
            pacing=None; paced_rows=None; original_rows=None
            plan=[(i,0.,None) for i in range(len(parts))]
            needs_precise=bool(opts.get('short_pacing') or opts.get('censor_profanity'))
            if opts.get('short_subtitles') and not opts.get('captions_existing_only'):
                from .core import dependency_status
                from .whisper_delivery import cached_model_path
                needs_precise=needs_precise or bool(dependency_status().get('faster_whisper') and cached_model_path(opts.get('whisper_model','base')) is not None)
            if needs_precise:
                inputs=[obtain(i) for i in range(len(parts))]
                plan,paced_rows,original_rows,pacing=self._prepare_short_pacing(root,opts,job,event,scene,inputs,metrics)
            dual=None
            def render_pass(specs):
                nonlocal pacing,dual
                dual=None
                applied=bool(pacing and pacing['status']=='applied')
                render_share=.74 if opts.get('short_subtitles') else .98
                duration=0.;audits=[];audio=None;webcams=[];caption_parts=[];rendered=[]
                metrics['render_attempts']+=1
                for i,(source_index,lo,hi) in enumerate(specs):
                    if event.is_set() or self.stop.is_set():raise Cancelled()
                    downloaded,info,source_interval=obtain(source_index)
                    interval=source_interval
                    if hi is None:hi=interval['end']-interval['start']
                    length=hi-lo
                    has_audio=bool(info['audio'])
                    if audio is None:audio=has_audio
                    elif audio!=has_audio:raise RuntimeError('У частей Shorts различаются аудиопотоки.')
                    if source_index not in camera_cache:
                        crop=None;face_error=''
                        if mode!='off' and aspect=='9:16':
                            if opts.get('webcam_crop'):
                                crop=opts['webcam_crop'];face_error='Точная область, заданная в предпросмотре.'
                            else:
                                try:
                                    source_ref=self.repo.get('sources',job['source_id']) or {}
                                    source_path=Path(source_ref.get('local_path') or '.')
                                    stamp=source_path.stat() if source_path.is_file() else None
                                    identity=f"{job['source_id']}:{mode}:{round(info['width']/max(1,info['height']),2)}:{(stamp.st_size,stamp.st_mtime_ns) if stamp else source_ref.get('original','')}"
                                    preferred_key=hashlib.sha256(identity.encode()).hexdigest()
                                    layouts=getattr(self,'_webcam_layouts',{})
                                    cache_path=self.repo.root/'webcam_layouts'/f'{job["source_id"]}_{mode}.json'
                                    preferred=layouts.get(preferred_key)
                                    if not preferred:
                                        try:
                                            cached=json.loads(cache_path.read_text(encoding='utf-8'))
                                            if cached.get('key')==preferred_key:
                                                q=cached['crop'];x,y,w,h=(float(q[k]) for k in ('x','y','w','h'))
                                                if min(x,y)>=0 and min(w,h)>=.02 and x+w<=1.00001 and y+h<=1.00001:preferred={'x':x,'y':y,'w':w,'h':h}
                                        except (OSError,KeyError,ValueError,TypeError):pass
                                    def find(samples,prior):
                                        return analyze_faces(downloaded,start=interval['start'],end=interval['end'],sample_interval=1.,
                                            max_samples=samples,webcam_focus=True,webcam_hint=mode,preferred_crop=prior,
                                            cancelled=lambda:event.is_set() or self.stop.is_set(),
                                            progress=lambda n,total:self.repo.update_job(job['id'],message=f'Вебка: кадр {n}/{total} · {mode}'),
                                            status=lambda m:self.repo.update_job(job['id'],message=m)).get('suggested_webcam_crop')
                                    candidate=find(7 if preferred else 14,preferred)
                                    if preferred and (not candidate or not candidate.get('layout_reconfirmed')):
                                        candidate=find(14,None)
                                    if candidate and candidate.get('hits',0)>=2 and candidate.get('coverage',0)>=.40 and candidate.get('confidence')!='ambiguous' and candidate.get('bounds_confidence')=='border':
                                        crop={k:candidate[k] for k in ('x','y','w','h')}
                                        layouts[preferred_key]=crop;self._webcam_layouts=layouts
                                        try:atomic_write_json(cache_path,{'key':preferred_key,'crop':crop})
                                        except OSError:pass
                                        face_error='Границы подтверждены на выборке кадров.'
                                    else:
                                        face_error='Рамка не подтверждена или несколько похожих лиц. Вебка не перенесена; укажите точную область через предпросмотр.'
                                except InterruptedError:raise
                                except Exception as exc:crop=None;face_error=str(exc)[:300]
                        requested_crop=dict(crop) if crop else None
                        crop_audit=None
                        if crop and aspect=='9:16':
                            from .webcam_geometry import pixel_crop,normalized_crop,cleanup_camera_crop,REVISION
                            outer=pixel_crop(crop,info['width'],info['height'])
                            crop=normalized_crop(outer,info['width'],info['height'])
                            if opts.get('webcam_split_screen') or opts.get('webcam_trim_borders',True):
                                crop,crop_audit=cleanup_camera_crop(downloaded,interval['start'],interval['end'],info,crop,
                                    cancelled=lambda:event.is_set() or self.stop.is_set(),
                                    status=lambda msg:self.repo.update_job(job['id'],message=msg))
                                if crop_audit['trimmed']:
                                    face_error+=' Устойчивые пустые полосы удалены в пределах рамки.'
                            else:
                                crop_audit={'outer_pixels':list(outer),'effective_pixels':list(outer),'trimmed':False,'frames_sampled':0,'revision':REVISION}
                        camera_cache[source_index]=(crop,requested_crop,crop_audit,face_error)
                    crop,requested_crop,crop_audit,face_error=camera_cache[source_index]
                    interval={'start':source_interval['start']+lo,'end':source_interval['start']+hi}
                    caption_parts.append({'start':float(parts[source_index]['start'])+lo,'length':length})
                    duration+=length
                    target=root/f'part_{i:03}.mp4' if len(specs)>1 else dest
                    if crop and aspect=='9:16':
                        cmd=build_creator_render_command(downloaded,target,interval['start'],length,info,
                            {'aspect':aspect,'layout':opts.get('short_framing','contain'),'quality':opts.get('quality','fast'),
                             'mirror':opts.get('mirror',False),'gray_tint':opts.get('gray_tint',0),
                             'webcam':{'enabled':True,'crop':crop,'position':'top-center','size':opts.get('webcam_size',.78),'mask_original':True,'split_screen':bool(opts.get('webcam_split_screen'))}},resolution=resolution,production_picture=True)
                    else:
                        cmd=render_command(str(downloaded),str(target),interval,aspect,
                            opts.get('short_framing','crop'),opts.get('quality','fast'),has_audio=has_audio,smart_audio=True,resolution=resolution,
                            picture=opts,source_size=(info['width'],info['height']))
                    # Cache geometry by the original selection, not by each retained phrase.
                    webcams.append({'part':i+1,'source_part':source_index+1,'relocated':bool(crop) and aspect=='9:16','crop':crop,'requested_crop':requested_crop,'geometry':crop_audit,'layout':'split_screen' if crop and aspect=='9:16' and opts.get('webcam_split_screen') else 'overlay' if crop and aspect=='9:16' else 'none','diagnostic':face_error})
                    metrics['rendered_source_seconds']+=length
                    cmd=limit_frame_work(cmd,info)
                    if len(specs)==1 and paced_rows and opts.get('short_subtitles'):
                        try:
                            dual=prepare_dual_render(cmd,root,dest,paced_rows,opts,duration,aspect,resolution,
                                                     self.repo.root,caption_parts)
                            if dual:
                                self._run(dual['cmd'],job['id'],event,progress_for(opts,length,0,.98),
                                          'Shorts · монтаж и субтитры за один проход')
                                verify_mp4(dual['master'],duration,aspect,has_audio,sample_decode=False,resolution=resolution)
                                dual['final']=verify_mp4(dest,duration,aspect,has_audio,
                                    duration_tolerance=.18 if applied else .5,sample_decode=True,
                                    resolution=resolution,expected_audio_range=(0.,duration) if applied and audio else None)
                        except (Cancelled,InterruptedError):raise
                        except (OSError,ValueError,RuntimeError) as exc:
                            if event.is_set() or self.stop.is_set():raise Cancelled()
                            metrics['dual_fallback']=str(exc)[-240:]
                            metrics['render_attempts']+=1
                            if dual:
                                dual['master'].unlink(missing_ok=True)
                                dest.unlink(missing_ok=True)
                            dual=None
                            self.repo.update_job(job['id'],message='Shorts · повторяю монтаж и субтитры по отдельности')
                    if not dual:
                        progress=progress_for(opts,length,render_share*i/len(specs),render_share*(i+1)/len(specs))
                        self._run(cmd,job['id'],event,progress,f'Shorts: монтаж {i+1}/{len(specs)}')
                    # The final file is decoded below. Do not duplicate full decoding for a single part.
                    if len(specs)>1:
                        audits.append(verify_mp4(target,length,aspect,has_audio,sample_decode=False,resolution=resolution))
                    rendered.append(target)
                if len(specs)>1:
                    manifest=root/'parts.ffconcat'
                    manifest.write_text(concat_manifest(rendered),encoding='utf-8')
                    self._run(['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error','-f','concat','-safe','0','-i',str(manifest),
                        '-c','copy','-movflags','+faststart',str(dest)],job['id'],event,lambda line:None,'Объединение связанных моментов')
                final=dual['final'] if dual else verify_mp4(dest,duration,aspect,bool(audio),duration_tolerance=max(.18,len(specs)*.05) if applied else max(.5,len(specs)*.12),
                    sample_decode=True,resolution=resolution,expected_audio_range=(0.,duration) if applied and audio else None)
                if applied:
                    # Individually encoded spans are 30 fps; concat timestamps may
                    # have harmless codec-edge rounding, but reject material drift.
                    from fractions import Fraction
                    if abs(float(Fraction(final['fps']))-30.)>.5:
                        raise RuntimeError('Частота кадров после уплотнения отклонилась от 30 FPS.')
                if applied and len(specs)>1:
                    at=0.
                    for audit,length in zip(audits,[x['length'] for x in caption_parts]):
                        at+=audit['duration']-length
                        if abs(at)>.18:raise RuntimeError('Накопленное расхождение таймингов после склейки.')
                # Full decode already tests every join in a short file.
                if len(specs)>1 and final.get('decode_mode')!='full_decode':
                    verify_join_decoding(dest,[a['duration'] for a in audits])
                return final,duration,caption_parts,webcams,audio
            started=time.monotonic();source_before=metrics['source_s']
            try:
                try:
                    final,duration,caption_parts,webcams,audio=render_pass(plan)
                except (Cancelled,InterruptedError):raise
                except Exception as exc:
                    if not pacing or pacing['status']!='applied':raise
                    self.repo.update_job(job['id'],message='Уплотнение: контроль склейки не пройден · исходный монтаж')
                    pacing=_base(pacing['original_seconds'],'fallback','render_failed')
                    pacing['diagnostic']=str(exc)[:240]
                    dest.unlink(missing_ok=True)
                    for f in root.glob('part_*.mp4'):f.unlink(missing_ok=True)
                    paced_rows=original_rows
                    final,duration,caption_parts,webcams,audio=render_pass([(i,0.,None) for i in range(len(parts))])
            finally:metrics['render_s']+=max(0.,time.monotonic()-started-(metrics['source_s']-source_before))
            decorate_began=time.monotonic();asr_before=metrics['asr_s']
            from .short_captions import editable_master
            from .profanity import detect_mute_ranges
            metrics['shared_render']=bool(dual)
            censor_rows=None;mute_ranges=[];cues=dual['cues'] if dual else []
            censorship={'status':'disabled','ranges':[]}
            if opts.get('censor_profanity'):
                censorship={'status':'no_audio' if not audio else 'no_detected_profanity','ranges':[]}
                if audio:
                    if paced_rows is not None:censor_rows=paced_rows
                    else:
                        asr_began=time.monotonic()
                        try:censor_rows=self._recognize_censor_words(dest,opts,job,event)
                        finally:metrics['asr_s']+=time.monotonic()-asr_began
                    mute_ranges=dual['ranges'] if dual else detect_mute_ranges(censor_rows,final['duration'],
                        reference=opts.get('_censor_reference'),parts=caption_parts)
            if opts.get('short_subtitles') and not dual:
                from .short_captions import remap_captions, editable_master
                from .creator_tools import compact_caption_cues
                from .production import local_text
                if censor_rows is not None:
                    rows=censor_rows
                elif paced_rows is not None:
                    rows=paced_rows
                else:
                    source=self.repo.get('sources',job.get('source_id','')) if job.get('source_id') else None
                    transcript=(local_text(self.repo,source) if source and source.get('local_path') else
                                self.repo.transcripts(source['id']) if source else [])
                    rows=remap_captions(transcript,caption_parts)
                    if audio and not opts.get('captions_existing_only'):
                        from .core import dependency_status
                        from .whisper_delivery import cached_model_path
                        model=opts.get('whisper_model','base')
                        if dependency_status().get('faster_whisper') and cached_model_path(model) is not None:
                            self.repo.update_job(job['id'],message='Субтитры: точные тайминги слов выбранного Shorts')
                            asr_began=time.monotonic()
                            try:
                                rows,_=transcribe(dest,model,opts.get('language','auto'),
                                    lambda:event.is_set() or self.stop.is_set(),
                                    status=lambda m:self.repo.update_job(job['id'],message=m),fast=True,word_timestamps=True)
                            except (InterruptedError,Cancelled):raise
                            except Exception:
                                if not rows:raise
                                self.repo.update_job(job['id'],message='Субтитры: резервный сохранённый текст')
                            finally:metrics['asr_s']+=time.monotonic()-asr_began
                cues=compact_caption_cues(rows,max_line=24 if aspect=='9:16' else 40,duration=duration)
            # The editor always sees the undecorated video and original audio.
            # Materialize a second MP4 only when there is actually an effect to edit.
            if cues or mute_ranges:
                master=editable_master(dest);master.parent.mkdir(parents=True,exist_ok=True)
                if not dual:dest.replace(master)
                if cues:
                    from .profanity import mask_cues
                    from .creator_tools import build_subtitle_burn_command,serialize_srt,write_caption_ass
                    published_cues=dual['published'] if dual else (mask_cues(cues) if opts.get('caption_censor',False) else cues)
                    dest.with_suffix('.srt').write_text(serialize_srt(published_cues,duration),encoding='utf-8-sig')
                    master.with_suffix('.srt').write_text(serialize_srt(cues,duration),encoding='utf-8-sig')
                    from .caption_design import normalize_design,write_sidecar,font_directory
                    design=dual['design'] if dual else normalize_design(opts.get('caption_design'))
                    write_sidecar(dest.with_suffix('.srt'),published_cues,design,opts.get('caption_censor'))
                    write_sidecar(master.with_suffix('.srt'),cues,design,opts.get('caption_censor'))
                    if not dual:
                        from .core import output_dimensions
                        width,height=output_dimensions(aspect,resolution)
                        ass=write_caption_ass(published_cues,root/'caption.ass',width,height,design=design,font_root=self.repo.root)
                        cmd=build_subtitle_burn_command(master,dest,ass,width,height,
                            'clean','bottom',opts.get('quality','fast'),font_directory=font_directory(design,self.repo.root))
                        if mute_ranges:
                            from .profanity import mute_filter,write_mute_commands
                            commands=write_mute_commands(root/'public_mute.txt',mute_ranges,final['duration'])
                            cmd[-1:-1]=['-af',mute_filter(commands)]
                        elif '-c:a' in cmd:
                            ai=cmd.index('-c:a');cmd[ai+1]='copy'
                            if '-b:a' in cmd:del cmd[cmd.index('-b:a'):cmd.index('-b:a')+2]
                        self._run(cmd,job['id'],event,progress_for(opts,duration,.74,.98),'Shorts · встраивание субтитров')
                    if mute_ranges:censorship={'status':'muted','ranges':mute_ranges}
                else:
                    censorship=self._apply_censor_ranges(master,mute_ranges,job,event,publish_path=dest)
                if mute_ranges:atomic_write_json(master.with_suffix('.censor.json'),{'ranges':censorship['ranges'],'duration':duration})
                if not dual:final=verify_mp4(dest,duration,aspect,bool(audio),sample_decode=True,resolution=resolution)
            final['subtitles']={'status':'burned' if cues else ('no_speech' if opts.get('short_subtitles') else 'disabled'),'cues':len(cues)}
            if cues or mute_ranges:
                final['editable_master']=dest.name
                if cues:final['subtitles'].update({'editable_master':dest.name,'caption_design':design,'timed_cues':sum(bool(c.get('words')) for c in cues)})
            final['censorship']=censorship
            final['parts']=[{'start':p['start'],'end':round(p['start']+p['length'],6)} for p in caption_parts] if pacing and pacing['status']=='applied' else [{'start':p['start'],'end':p['end']} for p in parts]
            if pacing:
                pacing['original_parts']=[{'start':p['start'],'end':p['end']} for p in parts]
                final['short_pacing']=pacing
            final['webcam']=webcams
            metrics['decorate_s']=max(0.,time.monotonic()-decorate_began-(metrics['asr_s']-asr_before))
            metrics['wall_s']=time.monotonic()-began
            final['performance']={k:round(v,3) if isinstance(v,float) else v for k,v in metrics.items()}
            self._write_audit(dest,{'type':'production_short','technical':final,'camera_mode':mode,'parts':final['parts'],'webcam':webcams})
            return final

    def _production_selection(self,job,source,plan,shorts,candidate_count):
        """Snapshot the actual selection for this run, not mutable source-wide analysis."""
        def item(c):
            keys=('start','end','score','title','reason','mode','seconds','sections','editorial_check',
                  'selection_kind','auto_review','diversity_penalty')
            return {**{k:c[k] for k in keys if k in c},
                    **({'editorial':c['signals']['editorial']} if (c.get('signals') or {}).get('editorial') else {}),
                    **({'parts':[item(p) for p in c['parts']]} if c.get('parts') else {})}
        data={'source_id':source['id'],'source_duration':source['duration'],
              'candidate_count':int(candidate_count),'long_seconds':round(sum(c['end']-c['start'] for c in plan['scenes']),3),
              'short_count':len(shorts),'plan_metrics':plan.get('metrics',{}),'long':[item(c) for c in plan['scenes']],
              'shorts':[item(c) for c in shorts],'warnings':[*plan.get('warnings',[]),*(['Qwen не подтвердила часть сцен; неоценённые участки сохранены по эвристике.'] if getattr(self,'_ollama_failed',False) or getattr(self,'_ollama_partial',0) else [])]}
        atomic_write_json(self.repo.root/'production_jobs'/f'{job["id"]}.json',data)

    def _remote_auto(self, job: dict, event: threading.Event):
        """Scan temporary VOD chunks, globally align speech takes, rank clips,
        optionally require semantic LLM approval, then download HQ selections.
        Checkpoints store *text and timestamps*, not full video payloads.
        """
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        episode_mode=opts.get('episode_revision') in (2, 3, 5, 6, 7, 8, 9, 10, EPISODE_REVISION)
        digest_mode=opts.get('long_mode')=='digest'
        scan_genre=opts.get('genre',source['genre'])
        if scan_genre not in GENRES:raise ValueError('Недопустимый профиль контента.')
        stage_began=time.monotonic()
        stage_times={}
        scan_mode=opts.get('scan_mode','legacy_chunks')
        if scan_mode not in {'fast_audio','legacy_chunks','storyboard'}:
            raise ValueError('Неверный режим быстрого поиска.')
        self.repo.update_job(job['id'],progress=1,message='Twitch: проверяю источник и сохранённый анализ')
        resolved=None;board=None;storyboard_stats=None;fast_stats={}
        cancelled=lambda:event.is_set() or self.stop.is_set()
        last_trace=[None,0.]
        def status(msg):
            # Desktop log carries actual phase timings, never signed URLs.
            safe=re.sub(r'https?://[^\s\'\" ]+','[CDN]',str(msg))[:500]
            self.repo.update_job(job['id'],message=safe)
            now=time.monotonic()
            if safe!=last_trace[0] and now-last_trace[1]>=1.:
                print(f'[VOD {job["id"]}] +{now-stage_began:.1f}s {safe}',flush=True)
                last_trace[:]=[safe,now]
        probe_args={'status':status,'cancelled':cancelled}
        force_refresh=bool(opts.get('refresh_analysis'))
        def audio_fallback(reason):
            if cancelled():raise Cancelled()
            if not opts.get('adaptive_storyboard'):raise RuntimeError(reason)
            reason=re.sub(r'https?://[^\s\'\" ]+','[CDN]',str(reason))[:250]
            status('Превью не ответили: '+reason+' · переключаюсь на звук')
            fallback={**opts,'scan_mode':'fast_audio','adaptive_storyboard':False,'refresh_analysis':force_refresh,
                      'storyboard_fallback_reason':reason}
            self.repo.update_job(job['id'],options=json.dumps(fallback,ensure_ascii=False))
            try:return self._remote_auto({**job,'options':json.dumps(fallback,ensure_ascii=False)},event)
            except (Cancelled,InterruptedError):raise
            except Exception as exc:
                detail=re.sub(r'https?://[^\s\'\" ]+','[CDN]',str(exc))[:650]
                print(f'[VOD {job["id"]}] Оба пути завершились ошибкой: {reason}; {detail}',flush=True)
                raise RuntimeError('Превью: '+reason+'; резервный звук: '+detail) from exc
        known=float(source.get('duration') or 0)
        if not (math.isfinite(known) and 3<=known<=7*86400) or force_refresh:
            status('Twitch: запрашиваю метаданные записи')
            if scan_mode=='fast_audio':
                resolved=resolve_twitch_stream(source['original'],timeout=40 if opts.get('production') else 65,**probe_args)
                if resolved.media_info:self._twitch_media=(source['original'],time.monotonic(),resolved.media_info)
            if scan_mode=='storyboard':
                from .storyboard import resolve_storyboard
                try:board=resolve_storyboard(source['original'],**probe_args)
                except (Cancelled,InterruptedError):raise
                except (RuntimeError,ValueError,OSError,ImportError) as exc:
                    return audio_fallback(str(exc))
            details=({'duration':resolved.duration,'name':resolved.name} if resolved else
                     board if board is not None else metadata(source['original'],**probe_args))
            self.repo.update_source(source['id'],duration=details['duration'],name=details['name'])
            source=self.repo.get('sources',source['id'])
        range_start,range_end=scan_option_range(opts,source['duration'])
        range_duration = range_end - range_start
        target_minutes=opts.get('target_minutes',20)
        if opts.get('long_mode')=='conversation':target_minutes=max(.05,range_duration*opts.get('retain_percent',70)/6000)
        min_score=opts.get('min_score',30)
        if type(target_minutes) not in (int,float) or (opts.get('long_mode')!='conversation' and not 1<=target_minutes<=240):raise ValueError('Длительность подборки: 1–240 минут.')
        if type(min_score) not in (int,float) or not 0<=min_score<=100:raise ValueError('Порог оценки: 0–100.')
        backend=opts.get('backend','speech')
        if backend not in {'audio','speech','visual','multimodal'}:raise ValueError('Неверный режим VOD-анализа.')
        has_asr=backend in {'speech','multimodal'}
        if scan_mode=='fast_audio' and backend in {'visual','multimodal'}:
            # Audio-first discovery with subsequent HQ video checks is not yet
            # equivalent to visual scanning: refuse rather than pretend.
            raise ValueError('Быстрый режим анализирует речь и звук. Для видеоряда выберите прежний режим по блокам.')
        if has_asr:
            import importlib.util
            if importlib.util.find_spec('faster_whisper') is None:
                raise RuntimeError('Для распознавания речи установите faster-whisper.')
        chunk_seconds=int(opts.get('chunk_seconds',600))
        if scan_mode=='legacy_chunks':
            if not 60 <= chunk_seconds <= 1800:
                raise ValueError('Временный блок анализа должен длиться 60–1800 секунд.')
            ranges=[]
            cursor=range_start
            while cursor < range_end - 2.5:
                next_cursor=min(range_end,cursor+chunk_seconds)
                if next_cursor-cursor>=3:ranges.append((round(cursor,3),round(next_cursor,3)))
                cursor=next_cursor
            if ranges and ranges[-1][1]<range_end:
                ranges[-1]=(ranges[-1][0],range_end)
        else:
            ranges=[]
        stream_chunk_seconds=int(opts.get('fast_chunk_seconds',120))
        if scan_mode=='fast_audio' and not 30<=stream_chunk_seconds<=600:
            raise ValueError('Блок потокового распознавания должен длиться 30–600 секунд.')
        short_count=opts.get('short_count',3)
        if type(short_count) is not int or not 0<=short_count<=MAX_SHORTS:raise ValueError(f'Количество Shorts: 0–{MAX_SHORTS}.')
        include_long=opts.get('include_long',True)
        if type(include_long) is not bool or (not include_long and not short_count and not opts.get('discovery_only',False)):
            raise ValueError('Выберите хотя бы один формат результата.')
        short_aspect=opts.get('short_aspect','9:16')
        long_aspect=opts.get('aspect','16:9')
        resolution=opts.get('resolution',720)
        if short_aspect not in {'16:9','9:16','1:1'} or long_aspect not in {'16:9','9:16','1:1'}:raise ValueError('Недопустимый формат.')
        short_min=float(opts.get('short_min_seconds',3));short_max=float(opts.get('short_max_seconds',90))
        if not 3<=short_min<=short_max<=600:raise ValueError('Длительность Shorts: 3–600 секунд.')
        semantic=opts.get('review_ollama',has_asr)
        if type(semantic) is not bool:raise ValueError('Неверный параметр смыслового анализа.')
        if semantic and not has_asr:raise ValueError('Смысловая оценка требует распознавания речи.')
        if opts.get('quality','fast') not in {'fast','balanced','high'}:raise ValueError('Неверное качество.')
        cancelled=lambda:event.is_set() or self.stop.is_set()
        if opts.get('production') and not include_long and short_count and range_duration<(5 if opts.get('mixed_shorts') else short_min):
            raise ValueError('Выбранный отрезок короче минимальной длительности Shorts.')
        if has_asr or opts.get('short_subtitles'):
            from .whisper_delivery import cached_model_path
            if cached_model_path(opts.get('whisper_model','base')) is None:
                raise RuntimeError('Выбранная модель Whisper не скачана. Установите её или выберите готовую.')
        from .analysis_cache import source_identity,whisper_identity
        features=self._features(opts);identity=source_identity(source)
        speech_id=whisper_identity(opts.get('whisper_model','base')) if has_asr else None
        speech_identity={'source':identity,'model':speech_id} if identity and speech_id else None
        pcm_identity=speech_identity if has_asr else identity
        align_scan=bool(has_asr and episode_mode and scan_mode=='fast_audio' and not digest_mode and
                        short_count and self._needs_word_timing(opts,range_duration))
        pcm_key=features.key('vod_pcm_asr' if has_asr else 'vod_pcm_levels',pcm_identity,{
            'range':[range_start,range_end],'chunk':stream_chunk_seconds,'startup':int(opts.get('fast_startup_chunk_seconds',15)),
            'language':opts.get('language','auto') if has_asr else None,'digest':digest_mode,'algorithm':'pcm-v1',
            **({'word_timestamps':True} if align_scan else {})})
        storyboard_key=features.key('vod_storyboard',identity,{'range':[range_start,range_end],'algorithm':'storyboard-v2'})
        multimodal=context_for(getattr(self,'live_scout',None),source,opts) if episode_mode and not digest_mode else {}
        scan_min=3 if episode_mode and scan_mode=='legacy_chunks' and opts.get('mixed_shorts') else opts.get('min_seconds',25)
        signature={'url':source['original'],'duration':source['duration'],'backend':backend,
                   'scan_mode':scan_mode,'fast_chunk_seconds':stream_chunk_seconds,
                   'fast_startup_chunk_seconds':int(opts.get('fast_startup_chunk_seconds',15)),
                   'chunk_seconds':chunk_seconds,'range_start_seconds':range_start,
                   'range_end_seconds':range_end,'whisper_model':opts.get('whisper_model','base'),
                   'language':opts.get('language','auto'),'min_seconds':scan_min,
                   'max_seconds':opts.get('max_seconds',120),'genre':scan_genre,
                   'candidate_revision':CANDIDATE_REVISION,
                   'action_map_version':3 if scan_mode=='fast_audio' and not has_asr else 2 if scan_mode=='fast_audio' else 0}
        if has_asr:signature['whisper_identity']=speech_id
        if multimodal:signature['multimodal']=multimodal
        if align_scan:signature['word_timestamps']=True
        if episode_mode:signature.update({'episode_revision':EPISODE_REVISION,'frame_interval':opts.get('frame_interval',3),'chunk_context':20,'hybrid_visual':bool(opts.get('hybrid_visual'))})
        if digest_mode:signature['digest_audio_revision']=1
        signature_hash=hashlib.sha256(json.dumps(signature,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]
        cache_dir=self.repo.root/'scan_checkpoints';cache_dir.mkdir(parents=True,exist_ok=True)
        checkpoint=cache_dir/f'{source["id"]}_{signature_hash}.json'
        storyboard_partial=checkpoint.with_suffix('.storyboard.json')
        data={'signature':signature,'completed':0,'processed_seconds':range_start,
              'scenes':[],'words':[],'activity_levels':[],'action_map':None}
        if opts.get('refresh_analysis'):
            if cancelled():raise Cancelled()
            checkpoint.unlink(missing_ok=True)
            storyboard_partial.unlink(missing_ok=True)
            opts['refresh_analysis']=False
            self.repo.update_job(job['id'],options=json.dumps(opts,ensure_ascii=False))
        if checkpoint.exists():
            try:
                loaded=json.loads(checkpoint.read_text(encoding='utf-8'))
                processed=float(loaded.get('processed_seconds',range_start))
                if loaded.get('signature')==signature and (
                     (scan_mode=='legacy_chunks' and 0<=loaded.get('completed',-1)<=len(ranges)) or
                     (scan_mode in {'fast_audio','storyboard'} and range_start-.5<=processed<=range_end+.5)):
                    data=loaded
            except (ValueError,OSError,TypeError):pass
        if episode_mode and scan_mode=='fast_audio' and float(data.get('processed_seconds',range_start))<range_end-.25:
            raw=features.get(pcm_key)
            if isinstance(raw,dict) and isinstance(raw.get('words'),list) and isinstance(raw.get('levels'),list) and raw['levels']:
                data={**data,'completed':1,'processed_seconds':range_end,'scenes':[],'words':raw['words'],
                      'activity_levels':raw['levels'],'digest_stats':raw.get('digest_stats',{}),'action_map':None}
                atomic_write_json(checkpoint,data,compact=True)
                status('Twitch: речь и звук из общего кеша, без повторной загрузки')
        all_scenes=list(data['scenes']);all_words=list(data['words']);completed=int(data['completed'])
        activity_levels=list(data.get('activity_levels') or [])
        action_map=data.get('action_map')
        digest_stats=dict(data.get('digest_stats') or {})
        # Update the editor's *current* options even when scan checkpoints from
        # another target length are reused. Don't re-transcribe those bytes.
        resumed_until=float(data.get('processed_seconds') if data.get('processed_seconds') is not None else range_start)
        if resumed_until>range_start+1 and checkpoint.exists() and not digest_mode:
            snapshot=progressive_snapshot(all_scenes,all_words,resumed_until,
                source['duration'],target_seconds=float(target_minutes)*60,
                min_score=float(min_score),genre=scan_genre,speech=has_asr,
                max_scenes=int(opts.get('max_scenes',130)))
            if episode_mode and resumed_until>=range_end-.25:self.repo.update_job(job['id'],progress=67,message='Готовый анализ VOD найден: повторная загрузка не нужна')
            data.update({'preview':snapshot,'active_job_id':job['id']})
            atomic_write_json(checkpoint,data)
        with tempfile.TemporaryDirectory(prefix='vod_scan_',dir=self.repo.root) as tmp, ExitStack() as pipeline_cleanup:
            root=Path(tmp)
            if scan_mode=='fast_audio':
                self.repo.update_job(job['id'],progress=min(67,max(2,round(2+65*max(0,resumed_until-range_start)/max(1.,range_duration)))),message='Аудио: проверяю сохранённые блоки')
                scan_began=time.monotonic()
                first_moment_wall_seconds=None;last_preview=-1e9;current_preview=data.get('preview') or {};current_map=data.get('action_map')
                def scan_chunk(idx, end_second, scenes, words, stats):
                    nonlocal first_moment_wall_seconds,last_preview,current_preview,current_map
                    if cancelled():raise Cancelled()
                    all_scenes.extend(scenes)
                    all_words.extend(words)
                    if stats.get('voice_chunk_s'):
                        stage_times['voice_s']=round(stage_times.get('voice_s',0.)+stats['voice_chunk_s'],5)
                    if digest_mode:
                        metrics=stats.get('digest_audio') or {}
                        for key in ('vad_speech_seconds','asr_windows','asr_skipped_seconds'):
                            digest_stats[key]=digest_stats.get(key,0)+(metrics.get(key) or 0)
                        digest_stats['unverified_vad_blocks']=digest_stats.get('unverified_vad_blocks',0)+int(metrics.get('vad_speech_seconds') is None)
                        digest_stats['batch_blocks']=digest_stats.get('batch_blocks',0)+int(metrics.get('asr_mode')=='vad_batch' and bool(words))
                    chunk_levels=stats.pop('audio_levels_dbfs', [])
                    if isinstance(chunk_levels,list):
                        for level in chunk_levels:
                            try:
                                value=float(level)
                                if math.isfinite(value):activity_levels.append(value)
                            except (TypeError,ValueError):
                                continue
                    processed=max(0.,end_second-range_start)
                    # The preview is optional and expensive on a seven-hour recording.
                    # Save raw checkpoint every block; refresh the global preview at
                    # most once per 20 wall seconds, and on the final block.
                    now=time.monotonic()
                    if digest_mode:
                        current_preview={'status':'scanning','processed_seconds':end_second,'candidate_count':len(all_words),'explanation':'Выжимка: полный проход речи, финальный отбор после всей записи.'}
                    elif idx==0 or now-last_preview>=20 or end_second>=range_end-.25:
                        current_map=build_action_map(activity_levels,range_start) if activity_levels else None
                        current_preview=progressive_snapshot(all_scenes,all_words,end_second,source['duration'],
                            target_seconds=float(target_minutes)*60,min_score=float(min_score),genre=scan_genre,
                            speech=has_asr,max_scenes=int(opts.get('max_scenes',130)))
                        last_preview=now
                    preview=current_preview
                    action_map=current_map
                    stats['preliminary_selected_seconds']=preview.get('selected_seconds',0)
                    if first_moment_wall_seconds is None and preview.get('preliminary_plan'):
                        first_moment_wall_seconds=round(time.monotonic()-scan_began,2)
                    stats['first_moment_wall_seconds']=first_moment_wall_seconds
                    atomic_write_json(checkpoint,{'signature':signature,
                        'active_job_id':job['id'],
                        'completed':int(data.get('completed',0))+idx+1,
                        'processed_seconds':end_second,
                        'scenes':all_scenes,'words':all_words,
                        'activity_levels':activity_levels,'action_map':action_map,
                        'preview':preview,'stats':stats,**({'digest_stats':digest_stats} if digest_mode else {})},compact=True)
                    self.repo.update_job(job['id'],progress=min(67,max(3,round(2+65*processed/max(1.,range_duration)))),
                        message=f'Поиск: {processed/60:.1f}/{range_duration/60:.1f} мин · '
                                f'{len(all_words) if digest_mode else len(all_scenes)} '+('реплик' if digest_mode else 'кандидатов')+f' · {stats["speed_x"]:.1f}× · '
                                f'ETA {max(0,(range_duration-processed)/max(.01,stats["speed_x"]))/60:.0f} мин')
                resume=float(data.get('processed_seconds') if data.get('processed_seconds') is not None else range_start)
                if resume<range_end-.25:
                    if resolved is None:
                        resolved=resolve_twitch_stream(source['original'],duration_hint=source['duration'],timeout=35 if opts.get('production') else 65,**probe_args)
                        if resolved.media_info:self._twitch_media=(source['original'],time.monotonic(),resolved.media_info)
                    scan_source=replace(resolved,duration=range_end)
                    def update_media(info):
                        self._twitch_media=(source['original'],time.monotonic(),info)
                    fast_stats=scan_pcm_source_isolated(scan_source,seconds_per_chunk=stream_chunk_seconds,
                        model_name=opts.get('whisper_model','base'),language=opts.get('language','auto'),
                        speech=has_asr,cancelled=cancelled,on_chunk=scan_chunk,
                        start_seconds=max(range_start,resume),genre=scan_genre,
                        min_seconds=float(opts.get('min_seconds',25)),
                        max_seconds=float(opts.get('max_seconds',120)),
                        on_process=self._register_fast_process,
                        vod_url=source['original'],full_duration=resolved.duration,on_media=update_media,
                        stall_timeout=20 if opts.get("production") else 35,
                        startup_timeout=18 if opts.get('production') else 35,max_retries=1 if opts.get('production') else 2,
                        startup_limit=50 if opts.get('production') else 100,
                        startup_chunk_seconds=int(opts.get('fast_startup_chunk_seconds',15)),
                        build_scenes=not digest_mode,digest_audio=digest_mode,on_status=status,word_timestamps=align_scan,
                        analyze_voice=bool(episode_mode and has_asr and not digest_mode))
                else:
                    fast_stats={'chunks':0,'elapsed_seconds':0,'pcm_max_buffer_bytes':0,
                                'decoded_audio_seconds':0,'stream_variant':'cached',
                                'estimated_stream_kbps':None}
                if episode_mode and not cancelled() and (resume>=range_end-.25 or (checkpoint.is_file() and float(json.loads(checkpoint.read_text(encoding='utf-8')).get('processed_seconds',0))>=range_end-.25)):
                    features.put(pcm_key,{'words':all_words,'levels':activity_levels,'digest_stats':digest_stats})
                stage_times['fast_stream_scan']=round(time.monotonic()-scan_began,2)
                stage_times['time_to_first_preliminary_moment']=first_moment_wall_seconds
                action_map=build_action_map(activity_levels,range_start) if activity_levels else data.get('action_map')
                if checkpoint.exists():
                    saved_map=json.loads(checkpoint.read_text(encoding='utf-8'))
                    saved_map['activity_levels']=activity_levels
                    saved_map['action_map']=action_map
                    saved_map['active_job_id']=job['id']
                    atomic_write_json(checkpoint,saved_map)
            elif scan_mode=='storyboard':
                if resumed_until<range_end-.25:
                    from .storyboard import resolve_storyboard
                    try:
                        saved=features.get(storyboard_key)
                        if isinstance(saved,dict) and isinstance(saved.get('frames'),list):
                            frames=saved['frames'];storyboard_stats=saved.get('stats') or {}
                            status('Twitch: видеосигналы из общего кеша')
                        else:
                            if board is None:board=resolve_storyboard(source['original'],**probe_args)
                            if abs(float(board['duration'])-source['duration'])>1:
                                raise RuntimeError('Длительность превью изменилась; требуется обновление анализа.')
                            self.repo.update_job(job['id'],progress=2,message='Twitch: быстрый поиск по листам превью, без скачивания записи')
                            def preview_progress(done,total,frames,received):
                                self.repo.update_job(job['id'],progress=min(66,2+round(64*done/total)),
                                    message=f'Кадры Twitch: {done}/{total} листов · {frames} кадров · {received/1e6:.1f} МБ')
                            from .local_worker import run_local_stage
                            frames,storyboard_stats=run_local_stage('storyboard',
                                {'board':board,'start':range_start,'end':range_end,'checkpoint':str(storyboard_partial)},
                                cancelled=cancelled,progress=preview_progress,status=status,on_process=self._register_fast_process)
                            if not cancelled():features.put(storyboard_key,{'frames':frames,'stats':storyboard_stats})
                        self.repo.update_job(job['id'],progress=67,message='Листы превью готовы · отбор эпизодов')
                        status('Листы превью готовы · отбираю эпизоды по видеосигналам')
                        scenes=episode_candidates(range_duration,[],[],scan_genre,3,120,limit=500,visual_samples=frames,
                                                  multimodal=multimodal,time_origin=range_start)
                    except (Cancelled,InterruptedError):raise
                    except (RuntimeError,ValueError,ImportError) as exc:
                        return audio_fallback(str(exc))
                    if opts.get('adaptive_storyboard') and not any(c['score']>=min_score for c in scenes):
                        return audio_fallback('По превью не найдено достаточных сигналов.')
                    all_scenes=[{**c,'start':round(c['start']+range_start,3),'end':round(c['end']+range_start,3)}
                                for c in scenes]
                    all_words=[]
                    atomic_write_json(checkpoint,{'signature':signature,'completed':1,'processed_seconds':range_end,
                        'active_job_id':job['id'],'scenes':all_scenes,'words':[], 'storyboard_stats':storyboard_stats},compact=True)
                    storyboard_partial.unlink(missing_ok=True)
                else:
                    storyboard_stats=data.get('storyboard_stats')
            else:
                legacy_began=time.monotonic()
                for i in range(completed,len(ranges)):
                    a,b=ranges[i]
                    if cancelled():raise Cancelled()
                    self.repo.update_job(job['id'],progress=min(67,2+int(i*65/max(1,len(ranges)))),
                                         message=f'Анализ {i+1}/{len(ranges)} · возобновляемый')
                    if shutil.disk_usage(root).free < 300*1024*1024:
                        raise RuntimeError('На диске меньше 300 МБ свободного места. Освободите пространство перед продолжением.')
                    decode_a=max(range_start,a-20) if episode_mode else a
                    decode_b=min(range_end,b+20) if episode_mode else b
                    raw_range={'range':[decode_a,decode_b],'quality':'preview','revision':'preview-v1'}
                    info_key=features.key('vod_preview_meta',identity,raw_range)
                    audio_key=features.key('vod_preview_audio_levels',identity,{**raw_range,'algorithm':'rms8k-v1'})
                    text_key=features.key('vod_preview_asr',speech_identity,{**raw_range,'language':opts.get('language','auto'),'algorithm':'asr-v1'})
                    every=float(opts.get('frame_interval',3)) if episode_mode else 15
                    vision_key=features.key('vod_preview_visual',identity,{**raw_range,'interval':every,'algorithm':'gray96-v2'})
                    need_vision=backend in {'visual','multimodal'}
                    info=features.get(info_key)
                    valid_info=isinstance(info,dict) and 'duration' in info and 'audio' in info
                    levels=features.get(audio_key) if valid_info and info['audio'] else []
                    words=features.get(text_key) if has_asr and valid_info and info['audio'] else []
                    vision=features.get(vision_key) if need_vision else []
                    ready=valid_info and isinstance(levels,list) and isinstance(words,list) and isinstance(vision,list)
                    try:
                        if not ready:
                            video=self._section_download(source,root,decode_a,decode_b,job,event,f'probe{i:04}',quality='preview')
                            actual=probe_video(video)
                            if episode_mode and actual['duration'] < decode_b-decode_a-2.5:
                                raise RuntimeError('Неполный блок VOD. Повторите задачу: завершённые блоки не потеряются.')
                            # If the downloaded preview changed, never combine different data.
                            if not valid_info or abs(float(actual['duration'])-float(info['duration']))>.05 or bool(actual['audio'])!=bool(info['audio']):
                                levels=words=vision=None
                            info={'duration':actual['duration'],'audio':bool(actual['audio'])}
                            if info['audio'] and not isinstance(levels,list):
                                levels=audio_loudness(video,cancelled)
                                if not cancelled():features.put(audio_key,levels)
                            if not info['audio']:levels=[]
                            if has_asr and info['audio'] and not isinstance(words,list):
                                words,_=transcribe(video,opts.get('whisper_model','base'),opts.get('language','auto'),cancelled,status=lambda m:self.repo.update_job(job['id'],message=m))
                                if not cancelled():features.put(text_key,words)
                            if not has_asr or not info['audio']:words=[]
                            if need_vision and not isinstance(vision,list):
                                vision=scan_frames(video,cancelled,every)
                                if not cancelled():features.put(vision_key,vision)
                            if not need_vision:vision=[]
                            if not cancelled():features.put(info_key,info)
                        else:status(f'Анализ {i+1}/{len(ranges)} · сигналы из общего кеша')
                        local_d=min(decode_b-decode_a,info['duration'])
                        builder=episode_candidates if episode_mode else create_candidates
                        scene_rows=builder(local_d,levels,words,scan_genre,
                          float(scan_min),float(opts.get('max_seconds',120)),35,visual_samples=vision,
                          **({'multimodal':multimodal,'time_origin':decode_a} if episode_mode else {}))
                        for c in scene_rows:
                            anchor=decode_a+c['start']+float((c.get('signals') or {}).get('anchor_offset',(c['end']-c['start'])/2))
                            if episode_mode and not a<=anchor<b:continue
                            c['start']=round(decode_a+c['start'],3);c['end']=round(decode_a+c['end'],3)
                            all_scenes.append(c)
                        all_words.extend({'start':round(decode_a+t['start'],3),'end':round(decode_a+t['end'],3),
                                          'text':t['text']} for t in words if not episode_mode or a<=decode_a+(t['start']+t['end'])/2<b)
                        # Persist AFTER successful analysis of the whole chunk.
                        preview=progressive_snapshot(all_scenes,all_words,b,source['duration'],
                             target_seconds=float(target_minutes)*60,min_score=float(min_score),
                             genre=scan_genre,speech=has_asr,
                             max_scenes=int(opts.get('max_scenes',130)))
                        atomic_write_json(checkpoint,{'signature':signature,'completed':i+1,
                             'processed_seconds':b,'active_job_id':job['id'],
                             'scenes':all_scenes,'words':all_words,'preview':preview})
                    finally:
                        for file in root.glob(f'probe{i:04}*'):
                            if file.is_file():file.unlink(missing_ok=True)
                stage_times['legacy_chunk_scan']=round(time.monotonic()-legacy_began,2)
            if cancelled():raise Cancelled()
            # A single GLOBAL pass across ALL speech segments joins takes
            # straddling adjacent scan chunks and de-duplicates identical windows.
            if digest_mode:
                from .stream_digest import build_units
                all_scenes=[{**c,'signals':{'conversation':c['conversation']}} for c in build_units(all_words,range_start,range_end)[0]]
                takes=[]
            elif episode_mode:
                if scan_mode=='fast_audio' and (activity_levels or all_words):
                    relative_words=clip_rows(all_words,range_start,range_end,offset=range_start)
                    visual=[]
                    if opts.get('hybrid_visual'):
                        visual,visual_warning=self._digest_remote_visual(job,source,resolved,range_start,range_end,event,checkpoint.with_suffix('.digest_visual.json'))
                        if visual_warning:stage_times['hybrid_visual_unavailable']=True;status(visual_warning)
                    generated=episode_candidates(range_duration,activity_levels,relative_words,scan_genre,3,120,limit=500,
                                                 visual_samples=visual,multimodal=multimodal,time_origin=range_start)
                    all_scenes=[{**c,'start':round(c['start']+range_start,3),'end':round(c['end']+range_start,3)} for c in generated]
                takes=speech_takes(all_words,min_duration=6,max_duration=120)
            else:
                all_scenes,takes=correlate_takes(all_scenes,all_words,source['duration'],
                     silence_gap=float(opts.get('take_silence_gap',2.8)))
                # All scores below use an identical formula applied globally; original
                # per-chunk score is only a weak hint, not a calibrated probability.
                for c in all_scenes:
                    signals=c.get('signals') or {}
                    text=c.get('transcript','')
                    lexical=min(1,len(set(text.lower().split()))/65.) if text else 0.
                    speech=min(1.,float(signals.get('speech',0)))
                    visual=min(1.,float(signals.get('visual',0)))
                    audio=min(1.,float(signals.get('audio',0)))
                    if has_asr:
                        c['score']=round(min(100,100*(.52*lexical+.26*speech+.12*audio+.10*visual)),1)
                    else:
                        c['score']=round(min(100,100*(.60*audio+.40*visual)),1)
                        c['mode']='activity_heuristic'
                    if opts.get('production'):
                        combined=min(audio,visual)
                        if has_asr and text:
                            weights={'talk':(.47,.29,.15,.06,.03),'gaming':(.20,.14,.30,.23,.13)}.get(scan_genre,(.36,.21,.23,.13,.07))
                            c['score']=round(100*sum(w*v for w,v in zip(weights,(max(lexical,float(signals.get('text',0))),speech,audio,visual,combined))),1)
                        else:
                            c['score']=round(100*(.63*max(audio,visual)+.27*combined),1)
                    c['score_scope']='global_heuristic'
            self.repo.update_job(job['id'],progress=70,message=f'Обнаружено {len(takes)} речевых тейков, {len(all_scenes)} сцен')
            discovery_began=time.monotonic()
            total_candidates=len(all_scenes)
            conversation=opts.get('long_mode')=='conversation'
            if semantic and not (conversation or digest_mode):
                model=opts.get('ollama_model','qwen2.5:3b')
                budget=normalize_semantic_budget(opts.get('llm_candidate_budget'))
                shortlist=semantic_shortlist(all_scenes,source['duration'],budget=budget)
                self.repo.update_job(job['id'],progress=71,
                    message=f'LLM: {len(shortlist)} сцен из {total_candidates} после глобальной фильтрации')
                reviewed=self._semantic_rank(attach_neighbor_context(shortlist,all_words),model,event,opts.get('editorial_brief',''),long_form=bool(include_long and not short_count))
                if any(c.get('mode')!='ollama_reviewed' for c in reviewed):
                    stage_times['llm_unreviewed']=sum(c.get('mode')!='ollama_reviewed' for c in reviewed)
                # Unreviewed candidates are preserved for manual inspection but
                # excluded from AUTOMATIC editorial export when semantic mode is required.
                reviewed_ids={id(c) for c in shortlist}
                # rerank_ollama builds copies, so link candidates by object identity
                # in the shortlist before the model call; original scenes remain separate.
                untouched=[c for c in all_scenes if id(c) not in reviewed_ids]
                all_scenes=reviewed+untouched
                publish_candidates=reviewed
                stage_times['llm_candidates_selected']=len(shortlist)
            else:
                publish_candidates=all_scenes
            all_scenes.sort(key=lambda c:-c['score'])
            stage_times['ranking_and_llm']=round(time.monotonic()-discovery_began,2)
            partial_range = range_start>.001 or range_end<source['duration']-.001
            assigned_ids=self.repo.save_analysis(source['id'],all_scenes,all_words,
                ('ollama_budgeted_review' if all(c.get('mode')=='ollama_reviewed' for c in publish_candidates) else 'mixed_review') if semantic and not (conversation or digest_mode) else 'global_speech_heuristic',
                opts.get('language','auto'),opts.get('ollama_model','qwen2.5:3b') if semantic else 'no_semantic_model',
                merge_existing=bool(partial_range), replace_range=(range_start,range_end) if partial_range else None,
                preserve_transcripts=not has_asr)
            for scene,ident in zip(all_scenes,assigned_ids):scene['id']=ident
            decisions=self.repo.review_decisions(source['id'])
            publish_candidates=[scene for scene in publish_candidates
                if decisions.get(('highlight',scene.get('id')),{}).get('decision')!='rejected'
                and (not opts.get('approved_only') or decisions.get(('highlight',scene.get('id')),{}).get('decision')=='approved')]
            discovery_only=bool(opts.get('discovery_only',False))
            if not discovery_only and has_asr:
                self.repo.save_monologues(source['id'],discover_monologues(all_words,source['duration']) if all_words else [],
                    replace_range=(range_start,range_end) if partial_range else None)
            if discovery_only:
                if checkpoint.exists():
                    saved=json.loads(checkpoint.read_text(encoding='utf-8'))
                    preview=saved.get('preview') or {}
                    preview.update({'status':'ready_for_review','candidate_count':len(all_scenes),
                                    'range_start_seconds':range_start,'range_end_seconds':range_end,
                                    'explanation':'Поиск завершён. Выбери кандидаты вручную перед экспортом.'})
                    saved['preview']=preview;saved['action_map']=action_map
                    saved['activity_levels']=activity_levels
                    saved['active_job_id']=job['id']
                    atomic_write_json(checkpoint,saved)
                self.repo.update_job(job['id'],progress=99,
                    message=f'Поиск завершён: {len(all_scenes)} кандидатов · выбери лучшие для экспорта')
                return
            planner=build_episode_plan if episode_mode else (build_factory_plan if opts.get('factory_mode')=='reverse' else build_plan)
            plan=ranged_plan(planner,publish_candidates,all_words,range_start,range_end,
                float(target_minutes)*60,float(min_score),'chronological',scan_genre,
                max_scenes=int(opts.get('max_scenes',130 if planner is build_factory_plan else 100))) if include_long and not (conversation or digest_mode) else {
                    'scenes':[], 'metrics':{'duration_seconds':0,'selected_count':0,'target_seconds':0},
                    'mode':'short_only','warnings':[]}
            if conversation:
                from .conversation_edit import chapters,select_chapters
                units=chapters(all_words,range_start,range_end)
                if semantic:units=self._conversation_rank(units,source['id'],opts,event)
                plan=select_chapters(units,range_start,range_end,opts.get('retain_percent',70),opts.get('conversation_focus','talk'))
            if digest_mode:
                digest_began=time.monotonic()
                visual=[];visual_warning=''
                if scan_genre!='talk' or opts.get('hybrid_visual'):
                    visual_path=checkpoint.with_suffix('.digest_visual.json')
                    if force_refresh:visual_path.unlink(missing_ok=True);visual_path.with_suffix('.partial.json').unlink(missing_ok=True)
                    visual,visual_warning=self._digest_remote_visual(job,source,resolved,range_start,range_end,event,visual_path)
                plan=self._digest_plan(job,source,opts,event,all_words,activity_levels,visual,range_start,range_end,digest_stats,visual_warning,publish_candidates)
                stage_times['digest_selection']=round(time.monotonic()-digest_began,2)
            if semantic and not (conversation or digest_mode) and plan['scenes'] and opts.get('factory_mode')!='reverse':
                self.repo.update_job(job['id'],progress=72,message='Независимая проверка завершённости реплик')
                plan=self._semantic_screen(plan,opts.get('ollama_model','qwen2.5:3b'),event)
            if not plan['scenes'] and short_count==0:
                raise ValueError('Не найдено подходящих сцен; анализ сохранён. Снизьте порог.')
            if include_long and plan['scenes']:
                self.repo.save_plan(source['id'],opts,plan)
            if checkpoint.exists():
                # Preserve committed chunk history; do not expose final plan
                # before semantic validation and plan construction succeeded.
                saved=json.loads(checkpoint.read_text(encoding='utf-8'))
                preview=saved.get('preview') or {}
                preview.update({'status':'final','has_semantic_review':bool(semantic and not getattr(self,'_ollama_failed',False) and not stage_times.get('llm_unreviewed') and not getattr(self,'_ollama_partial',0)),
                    'selected_seconds':round(float(plan['metrics']['duration_seconds']),2),
                    'target_fill_ratio':round(float(plan['metrics']['duration_seconds'])/max(1.,float(target_minutes)*60),3),
                    'preliminary_plan':[{'start':c['start'],'end':c['end'],
                        'score':c.get('score',0),'title':c.get('title','Сцена'),
                        'mode':c.get('mode','final')} for c in plan['scenes'][:30]],
                    'explanation':'Финальный монтажный план сформирован после полного анализа.' if include_long else 'Анализ завершён. Отбираются самостоятельные Shorts.'})
                saved['preview']=preview
                atomic_write_json(checkpoint,saved)
            if digest_mode:
                shorts,short_metrics=[],{}
            elif episode_mode:
                shorts,short_metrics=self._select_production_shorts(publish_candidates,all_words,range_start,range_end,short_count,short_min,short_max,float(min_score),opts,event)
            else:
                shorts=short_candidates(publish_candidates,short_count,short_min,short_max,float(min_score));short_metrics={}
            if short_metrics:plan['metrics']['short_selection']=short_metrics
            if stage_times.get('hybrid_visual_unavailable'):plan['warnings'].append('Видеопревью недоступны; отбор опирался на доступные звуковые и речевые признаки.')
            if opts.get('production'):self._production_selection(job,source,plan,shorts,plan['metrics'].get('candidate_count',len(publish_candidates)) if conversation or digest_mode else len(publish_candidates))
            if not plan['scenes'] and not shorts:
                if opts.get('adaptive_storyboard'):return audio_fallback('По превью нет эпизодов заданной длины/качества.')
                raise ValueError('Нет подходящих эпизодов. '+self._short_selection_message(short_metrics) if short_metrics else 'После проверки не осталось подходящих эпизодов.')
            folder=Path(self.repo.settings['output_dir'])/f'remote_{job["id"]}'
            folder.mkdir(parents=True,exist_ok=True)
            render_began=time.monotonic()
            parts=[];audits=[];published=[]
            # Download each overlapping HQ source region once and reuse it for
            # long-compilation clips and Shorts. Keep files through all renders.
            union=merged_ranges([*plan['scenes'],*[p for c in shorts for p in (c.get('parts') or [c])]])
            hq_files={}
            cache_hits=0;download_count=0
            from collections import Counter
            references=Counter(covering_range(union,float(c['start']),float(c['end']))[0]
                               for c in [*plan['scenes'],*[p for clip in shorts for p in (clip.get('parts') or [clip])]])
            def release_hq(scene):
                index,_=covering_range(union,float(scene['start']),float(scene['end']))
                references[index]-=1
                if references[index]<=0 and index in hq_files:
                    try:hq_files[index][0].unlink(missing_ok=True)
                    except OSError:return
                    hq_files.pop(index,None)
            long_seconds=sum(c['end']-c['start'] for c in plan['scenes'])
            staged_long=bool(plan['scenes'] and opts.get('production') and max(long_seconds,float(plan['metrics'].get('target_seconds',0)))>=1200)
            pipeline=None
            def fetch_hq(index,token,background=False):
                span=union[index]
                if shutil.disk_usage(root).free<300*1024*1024:
                    raise RuntimeError('На диске недостаточно места для временного фрагмента HQ.')
                kwargs={'background':True} if background else {}
                downloaded=self._section_download(source,root,span.start,span.end,job,token,f'hq{index:04}',**kwargs)
                try:
                    info=probe_video(downloaded,cancelled=lambda:token.is_set() or self.stop.is_set())
                    if info['duration']<span.seconds-2.5:
                        raise RuntimeError('HQ-отрезок неполный: проверьте Twitch seek и повторите задачу.')
                    return downloaded,info
                except BaseException:
                    downloaded.unlink(missing_ok=True)
                    raise
            if staged_long:
                from .render_pipeline import Lookahead
                pipeline=Lookahead(event,lambda index,token:fetch_hq(index,token,True))
                pipeline_cleanup.callback(pipeline.close)
            def cached_scene(scene):
                nonlocal cache_hits,download_count
                a,b=validate_section(scene['start'],scene['end'],max_seconds=600)
                index,span=covering_range(union,a,b)
                if index not in hq_files:
                    fetched=None
                    if pipeline and pipeline.pending and pipeline.pending[0]==index:
                        self.repo.update_job(job['id'],message='Twitch: ожидаю следующий заранее загруженный фрагмент')
                        fetched=pipeline.take(index)
                    hq_files[index]=fetched if fetched is not None else fetch_hq(index,event)
                    download_count+=1
                else:cache_hits+=1
                downloaded,info=hq_files[index]
                relative_start=max(0.,a-span.start)
                relative_end=min(info['duration'],b-span.start)
                if relative_end-relative_start<max(2.,b-a-2.5):
                    raise RuntimeError('HQ-отрезок не покрывает выбранную сцену с нужной точностью.')
                return downloaded,info,{'start':relative_start,'end':relative_end}
            total=len(plan['scenes'])+len(shorts);done=0
            long_file=None
            join_report=None
            fast_assembly_error=None
            from .profanity import is_profanity
            censor_reference=[r for r in all_words if is_profanity(r.get('text',''))] if opts.get('censor_profanity') else []
            for i,scene in enumerate(shorts):
                if cancelled():raise Cancelled()
                dest=folder/f'short_{i+1:02}.mp4'
                if opts.get('production'):
                    audit=self._render_production_short(job,event,scene,dest,
                        {**opts,'_aligned_speech':all_words if align_scan else None,
                         '_censor_reference':censor_reference,
                         '_progress_from':75+22*done/max(1,total),'_progress_to':75+22*(done+1)/max(1,total)},cached_scene)
                else:
                    downloaded,info,interval=cached_scene(scene)
                    audit={}
                    duration=interval['end']-interval['start']
                    self._run(render_command(str(downloaded),str(dest),interval,
                              short_aspect,opts.get('short_framing','crop'),opts.get('quality','fast'),
                              has_audio=info['audio'],smart_audio=True,resolution=resolution),
                              job['id'],event,lambda line:None,f'Shorts {i+1}/{len(shorts)}')
                    verify_mp4(dest,duration,short_aspect,info['audio'],sample_decode=True,resolution=resolution)
                for part in (scene.get('parts') or [scene]):release_hq(part)
                export_id=self.repo.save_export(source['id'],job['id'],'short',scene.get('title','Short'),dest)
                published.append({**self._short_result(job,export_id,scene,dest,audit),'type':'short'})
                done+=1
                self.repo.update_job(job['id'],progress=round(75+22*done/max(1,total)),
                                     message=f'Смонтировано {done}/{total}')
            long_base=75+22*done/max(1,total)
            if plan['scenes'] and not conversation and not staged_long and opts.get('assembly_mode','legacy')=='auto':
                long_committed=False
                try:
                    edit_items=[]
                    for scene in plan['scenes']:
                        if cancelled():raise Cancelled()
                        downloaded,info,interval=cached_scene(scene)
                        if info['audio'] != hq_files[next(iter(hq_files))][1]['audio']:
                            raise RuntimeError('Дорожки разных сцен несовместимы.')
                        edit_items.append((downloaded,interval['start'],interval['end']))
                    manifest=root/'factory_remote.ffconcat'
                    manifest.write_text(manifest_text(edit_items),encoding='utf-8')
                    long_file=folder/'compilation.mp4'
                    draft=folder/f'.compilation_{job["id"]}.partial.mp4'
                    self.repo.update_job(job['id'],progress=round(long_base),message='Clip Factory: единый проход FFmpeg')
                    self._run(onepass_command(manifest,draft,long_aspect,
                        opts.get('framing','contain'),opts.get('quality','fast'),
                        has_audio=hq_files[next(iter(hq_files))][1]['audio'],resolution=resolution,duration=long_seconds,
                        picture=opts if opts.get('production') else None,
                        source_size=(hq_files[next(iter(hq_files))][1]['width'],hq_files[next(iter(hq_files))][1]['height'])),
                        job['id'],event,lambda line:(None if self._time_progress(line,sum(c['seconds'] for c in plan['scenes'])) is None else long_base+22*len(plan['scenes'])/max(1,total)*min(100,self._time_progress(line,sum(c['seconds'] for c in plan['scenes'])))/100),'Сборка длинного видео')
                    verify_mp4(draft,sum(c['seconds'] for c in plan['scenes']),long_aspect,
                               hq_files[next(iter(hq_files))][1]['audio'],
                               duration_tolerance=max(.55,len(plan['scenes'])*.06),sample_decode=True,resolution=resolution)
                    join_report=verify_join_decoding(draft,
                                    [float(c['seconds']) for c in plan['scenes']]) if len(plan['scenes'])>1 else None
                    if cancelled():raise Cancelled()
                    draft.replace(long_file)
                    long_committed=True
                    self._record_long_censor(long_file,opts,job,event,alignment=all_words if align_scan else None,
                                             scenes=plan['scenes'])
                    if staged_long and opts.get('censor_profanity'):
                        verify_mp4(long_file,sum(a['duration'] for a in audits),long_aspect,audits[0]['audio'],resolution=resolution,strict_av=True)
                    export_id=self.repo.save_export(source['id'],job['id'],'long','Длинная подборка',long_file)
                    published.append({'id':export_id,'type':'long','path':str(long_file),'title':'Длинная подборка'})
                    stage_times['factory_onepass_success']=True
                    done+=len(plan['scenes'])
                    for scene in plan['scenes']:release_hq(scene)
                except (Cancelled,InterruptedError):
                    if 'draft' in locals():draft.unlink(missing_ok=True)
                    raise
                except Exception as exc:
                    if long_committed:raise
                    fast_assembly_error=str(exc)[:300]
                    stage_times['factory_onepass_success']=False
                    if 'draft' in locals():draft.unlink(missing_ok=True)
                    long_file=None
                    self.repo.update_job(job['id'],message='Быстрая сборка недоступна; безопасный монтаж по сценам')
            if long_file is None:
                long_done_seconds=0.
                render_span=22*len(plan['scenes'])/max(1,total)
                for i,scene in enumerate(plan['scenes']):
                    if cancelled():raise Cancelled()
                    downloaded,info,interval=cached_scene(scene)
                    if pipeline and i+1<len(plan['scenes']):
                        following=plan['scenes'][i+1]
                        follow_index,_=covering_range(union,float(following['start']),float(following['end']))
                        if follow_index not in hq_files:pipeline.schedule(follow_index)
                    duration=interval['end']-interval['start']
                    ready=root/f'part_{i:04}.mp4'
                    cmd=render_command(str(downloaded),str(ready),interval,
                        long_aspect,opts.get('framing','contain'),opts.get('quality','fast'),
                        has_audio=info['audio'],smart_audio=True,resolution=resolution,
                        picture=opts if opts.get('production') else None,source_size=(info['width'],info['height']))
                    def piece_progress(line):
                        p=self._time_progress(line,duration)
                        return None if p is None else long_base+render_span*(long_done_seconds+duration*min(100,max(0,p))/100)/max(1,long_seconds)
                    if staged_long:
                        self._long_render(cmd,job,event,info,downloaded,interval['start'],f'Длинная нарезка: сцена {i+1}',piece_progress)
                    else:self._run(cmd,job['id'],event,lambda line:None,f'Длинная нарезка: сцена {i+1}')
                    audits.append(verify_mp4(ready,duration,long_aspect,info['audio'],resolution=resolution,strict_av=staged_long))
                    long_done_seconds+=scene['end']-scene['start']
                    parts.append(ready)
                    release_hq(scene)
                    done+=1
                    self.repo.update_job(job['id'],progress=round(long_base+render_span*long_done_seconds/max(1,long_seconds)),
                                         message=f'Смонтировано {done}/{total}')
                if parts:
                    manifest=root/'long_manifest.txt';manifest.write_text(concat_manifest(parts),encoding='utf-8')
                    long_file=folder/'compilation.mp4'
                    draft=folder/f'.compilation_{job["id"]}.partial.mp4'
                    try:
                        self._run(['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error','-f','concat','-safe','0','-i',str(manifest),
                                   '-c','copy','-movflags','+faststart',str(draft)],job['id'],event,lambda line:None,'Сборка подборки')
                        verify_mp4(draft,sum(a['duration'] for a in audits),long_aspect,
                                   audits[0]['audio'],duration_tolerance=max(6,len(parts)*.4),sample_decode=True,resolution=resolution,strict_av=staged_long)
                        join_report=verify_join_decoding(draft,[a['duration'] for a in audits]) if len(parts)>1 else None
                        if cancelled():raise Cancelled()
                        draft.replace(long_file)
                    finally:draft.unlink(missing_ok=True)
                    self._record_long_censor(long_file,opts,job,event)
                    if staged_long and opts.get('censor_profanity'):
                        verify_mp4(long_file,sum(a['duration'] for a in audits),long_aspect,audits[0]['audio'],resolution=resolution,strict_av=True)
                    export_id=self.repo.save_export(source['id'],job['id'],'long','Длинная подборка',long_file)
                    published.append({'id':export_id,'type':'long','path':str(long_file),'title':'Длинная подборка'})
                    for part in parts:part.unlink(missing_ok=True)
            if pipeline:stage_times.update(pipeline.metrics())
            stage_times['hq_regions_downloaded']=download_count
            stage_times['hq_cache_hits']=cache_hits
            atomic_write_json(folder/'exports.json',published)
            primary=long_file or Path(published[0]['path'])
            stage_times['hq_download_and_render']=round(time.monotonic()-render_began,2)
            stage_times['total']=round(time.monotonic()-stage_began,2)
            self._write_audit(primary,{'type':'remote_auto','scan_mode':scan_mode,
                  'phase_seconds':stage_times, 'chunks_scanned':len(ranges) if scan_mode=='legacy_chunks' else int(data.get('completed',0))+fast_stats.get('chunks',0),
                  'audio_scan_stats':fast_stats if scan_mode=='fast_audio' else None,'storyboard_stats':storyboard_stats,
                  'range':[range_start,range_end],'speech_takes':len(takes),
                  'candidates':len(all_scenes),'selected_long':len(plan['scenes']),'shorts':len(shorts),
                  'join_integrity':join_report,'hq_cache_ranges':len(union),
                  'fast_assembly_error':fast_assembly_error,'assembly_mode':opts.get('assembly_mode','legacy'),
                  'long_plan_metrics':plan['metrics'],
                  'semantic_check':'ollama_text_reviewed' if semantic and not getattr(self,'_ollama_failed',False) and not stage_times.get('llm_unreviewed') and not getattr(self,'_ollama_partial',0) else 'unverified_heuristic_or_partial',
                  'warning':'Проверена речь, но качество видеоряда итоговых файлов не оценено целиком.'})
            self.repo.update_job(job['id'],output_path=str(primary),progress=99)
            self._production_timings.update(stage_times)
            return [{**r,'kind':r['type']} for r in published]


    def _transcribe_cached(self, source: dict, media_path: Path, start: float, end: float,
                           model: str, language: str, event: threading.Event):
        """Reuse local ASR output for the same source interval/model/language across exports."""
        key=asr_cache_key(source,start,end,model,language)
        getter=getattr(self.repo,'get_asr_cache',None)
        cached=getter(key) if callable(getter) else None
        if cached:
            self.repo.update_job(self.active_id or '',message='Субтитры взяты из локального ASR-кэша')
            return cached.get('segments') or [],cached.get('detected_language') or language,True
        if callable(media_path):media_path=media_path()
        rows,detected=transcribe(media_path,model,language,
            lambda:event.is_set() or self.stop.is_set())
        saver=getattr(self.repo,'save_asr_cache',None)
        if callable(saver):
            saver(key,source['id'],start,end,model,language,detected,rows)
        return rows,detected,False

    def _quick_export(self, job: dict, event: threading.Event):
        """Download and render only user-approved Twitch VOD candidates as separate clips."""
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        clips=opts.get('clips')
        if not isinstance(clips,list) or not 1<=len(clips)<=20:
            raise ValueError('Выбери от 1 до 20 моментов для экспорта.')
        aspect=opts.get('aspect','9:16')
        layout=opts.get('layout',opts.get('framing','contain'))
        quality=opts.get('quality','balanced')
        if aspect not in {'9:16','16:9','1:1'}:raise ValueError('Недопустимый формат ролика.')
        if layout not in {'contain','crop','blur','original','smart_crop'}:raise ValueError('Недопустимый макет экспорта.')
        if quality not in {'fast','balanced','high'}:raise ValueError('Недопустимое качество экспорта.')
        render_opts={'aspect':aspect,'layout':layout,'quality':quality,
                     'subtitle_mode':opts.get('subtitle_mode','none'),
                     'subtitle_style':opts.get('subtitle_style','clean'),
                     'subtitle_position':opts.get('subtitle_position','bottom'),
                     'whisper_model':opts.get('whisper_model','tiny'),
                     'language':opts.get('language','auto'),
                     'webcam':opts.get('webcam') or {},
                     'smart_reframe':opts.get('smart_reframe') or {},
                     'mirror':opts.get('mirror',False),
                     'gray_tint':opts.get('gray_tint',0)}
        render_opts=validate_creator_options(render_opts,1280,720)
        if render_opts['subtitle_mode']!='none':
            if importlib.util.find_spec('faster_whisper') is None:
                raise RuntimeError('Для локальных субтитров установите faster-whisper в разделе AI-компоненты.')
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            raise RuntimeError('Для сборки Shorts нужны FFmpeg и FFprobe в PATH.')
        if source.get('duration',0)<=0:
            details=metadata(source['original'],cancelled=lambda:event.is_set() or self.stop.is_set(),status=lambda m:self.repo.update_job(job['id'],message=m))
            self.repo.update_source(source['id'],duration=details['duration'],name=details['name'])
            source=self.repo.get('sources',source['id'])
        output_dir=Path(self.repo.settings['output_dir'])/f'quick_shorts_{job["id"]}'
        output_dir.mkdir(parents=True,exist_ok=True)
        decisions=self.repo.review_decisions(source['id'])
        prepared=[]
        seen=set()
        for item in clips:
            if not isinstance(item,dict):raise ValueError('Некорректный список выбранных моментов.')
            ident=str(item.get('id') or '')
            candidate=self.repo.highlight(ident)
            if not candidate or candidate['source_id']!=source['id']:
                raise ValueError('Один из выбранных моментов больше не существует.')
            if ident in seen:continue
            seen.add(ident)
            if decisions.get(('highlight',ident),{}).get('decision')=='rejected':
                raise ValueError('Один из выбранных моментов ранее отклонён. Сначала верни его в очередь.')
            start,end=validate_section(item.get('start',candidate['start']),
                                      item.get('end',candidate['end']),max_seconds=180)
            if end>source['duration']+.5:raise ValueError('Граница Shorts выходит за пределы VOD.')
            if start < float(candidate['start'])-60 or end > float(candidate['end'])+60:
                raise ValueError('Изменённые границы слишком далеко от найденного кандидата.')
            title=str(item.get('title') or candidate.get('title') or f'Short {len(prepared)+1}')[:120]
            prepared.append({'id':ident,'start':start,'end':end,'title':title,'score':float(candidate.get('score') or 0)})
        if not prepared:raise ValueError('Не выбраны моменты для экспорта.')
        published=[]
        with tempfile.TemporaryDirectory(prefix='quick_export_',dir=self.repo.root) as tmp:
            work=Path(tmp)
            for index,clip in enumerate(prepared,1):
                if event.is_set() or self.stop.is_set():raise Cancelled()
                requested=clip['end']-clip['start']
                downloaded=self._section_download(source,work,clip['start'],clip['end'],job,event,
                                                   f'candidate_{index:02}',quality='best')
                info=probe_video(downloaded)
                if info['duration']<requested-2.5:
                    raise RuntimeError(f'Фрагмент {index} неполный: Twitch HLS вернул {info["duration"]:.1f} сек вместо {requested:.1f}.')
                actual=min(requested,float(info['duration']))
                temp=output_dir/f'.short_{index:02}.partial.mp4'
                dest=output_dir/f'short_{index:02}_{job["id"]}_{aspect.replace(":","x")}.mp4'
                subtitle_path=None
                sidecar_path=dest.with_suffix('.srt')
                try:
                    if render_opts['subtitle_mode']!='none':
                        if not info['audio']:raise RuntimeError('В выбранном фрагменте нет аудиодорожки для субтитров.')
                        rows,detected_language,_cache_hit=self._transcribe_cached(
                            source,downloaded,clip['start'],clip['end'],render_opts['whisper_model'],
                            render_opts['language'],event)
                        srt_text=build_srt(rows,max_line=24 if aspect=='9:16' else 40)
                        sidecar_path.write_text(srt_text,encoding='utf-8-sig')
                        subtitle_path=sidecar_path
                    clip_render_opts=dict(render_opts)
                    if clip_render_opts['layout']=='smart_crop':
                        smart=dict(clip_render_opts.get('smart_reframe') or {})
                        smart['time_offset']=float(clip['start'])
                        clip_render_opts['smart_reframe']=smart
                    render_command_v020=build_creator_render_command(
                        downloaded,temp,0,actual,info,clip_render_opts,
                        subtitles_file=subtitle_path if render_opts['subtitle_mode']=='burn' else None)
                    self._run(render_command_v020,job['id'],event,
                              lambda line:self._time_progress(line,actual),
                              f'Short {index}/{len(prepared)} · макет и кодирование')
                    audit=verify_mp4(temp,actual,aspect,info['audio'],sample_decode=True)
                    if event.is_set():raise Cancelled()
                    temp.replace(dest)
                    self._write_audit(dest,{'type':'quick_short','source_id':source['id'],
                        'candidate_id':clip['id'],'source_range':{'start':clip['start'],'end':clip['end']},
                        'score':clip['score'],'technical':audit,
                        'layout':layout,'mirror':render_opts['mirror'],'gray_tint':render_opts['gray_tint'],'subtitle_mode':render_opts['subtitle_mode'],
                        'subtitle_file':str(sidecar_path) if sidecar_path.is_file() else '',
                        'subtitle_language':detected_language if render_opts['subtitle_mode']!='none' else '',
                        'semantic_review':'not_verified'})
                    self.repo.save_export(source['id'],job['id'],'short',clip['title'],dest)
                    self.repo.decision(source['id'],'highlight',clip['id'],'approved')
                    published.append({'path':str(dest),'title':clip['title'],'start':clip['start'],
                                      'end':clip['end'],'score':clip['score'],'subtitle_file':str(sidecar_path) if sidecar_path.is_file() else '',
                                      'technical':audit})
                finally:
                    temp.unlink(missing_ok=True)
                self.repo.update_job(job['id'],progress=round(95*index/len(prepared)),
                                     message=f'Готово Shorts: {index}/{len(prepared)}')
        manifest=output_dir/'exports.json'
        manifest.write_text(json.dumps(published,ensure_ascii=False,indent=2),encoding='utf-8')
        self.repo.update_job(job['id'],output_path=published[0]['path'],progress=99,
                             message=f'Готово: {len(published)} отдельных Shorts · {aspect}')


    def _segment_batch(self, job: dict, event: threading.Event):
        """Split a source into equal/duration-based files with optional portrait layout and local subtitles."""
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job.get('options') or '{}')
        local=Path(source['local_path']) if source.get('local_path') else None
        local=local if local and local.is_file() else None
        if local:
            source_meta=probe_video(local)
            duration=float(source_meta['duration'])
            self.repo.update_source(source['id'],duration=duration,width=source_meta['width'],
                                    height=source_meta['height'],name=source.get('name') or local.stem,
                                    fps_num=source_meta.get('fps_num',30),fps_den=source_meta.get('fps_den',1),
                                    audio=int(bool(source_meta.get('audio',False))))
        elif source.get('kind')=='vod':
            self.repo.update_job(job['id'],progress=1,message='Получение длительности Twitch VOD')
            details=metadata(source['original'],cancelled=lambda:event.is_set() or self.stop.is_set(),status=lambda m:self.repo.update_job(job['id'],message=m))
            duration=float(details['duration'])
            self.repo.update_source(source['id'],duration=duration,name=details['name'])
            source=self.repo.get('sources',source['id'])
            # The source resolution is known only after a short section has been downloaded.
            source_meta=None
        else:
            raise ValueError('Для пакетной нарезки нужен доступный локальный файл или Twitch VOD.')

        range_start=float(opts.get('range_start_seconds',0))
        range_end=float(opts.get('range_end_seconds',duration))
        ranges=build_segment_ranges(duration,start=range_start,end=range_end,
            mode=opts.get('split_mode','duration'),
            segment_seconds=opts.get('segment_seconds',300),
            segment_count=opts.get('segment_count',10),
            overlap_seconds=opts.get('overlap_seconds',0))
        if not local and len(ranges)>120:
            raise ValueError('Для удалённого Twitch VOD за один запуск разрешено не более 120 сегментов. Сначала скачай VOD для массовой нарезки.')
        if local:
            creator=validate_creator_options(opts,source_meta['width'],source_meta['height'])
        else:
            # Preview resolution is discovered from the first downloaded section.
            creator=None
        if opts.get('subtitle_mode','none')!='none':
            if not local and not shutil.which('ffmpeg'):
                raise RuntimeError('Для локальных субтитров нужен FFmpeg.')
            if importlib.util.find_spec('faster_whisper') is None:
                raise RuntimeError('Для локальных субтитров установи faster-whisper в разделе AI-компоненты.')
            if local and not source_meta['audio']:
                raise RuntimeError('В исходном файле нет аудиодорожки для распознавания речи.')
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            raise RuntimeError('Для пакетной нарезки нужны FFmpeg и FFprobe в PATH.')

        safe_name=re.sub(r'[^\w-]+','_',str(source.get('name') or 'video'),flags=re.UNICODE).strip('_')[:40] or 'video'
        output_dir=Path(self.repo.settings['output_dir'])/f'batch_{job["id"]}'
        output_dir.mkdir(parents=True,exist_ok=True)
        published=[]
        with tempfile.TemporaryDirectory(prefix='batch_source_',dir=self.repo.root) as tmp:
            work=Path(tmp)
            for index,segment in enumerate(ranges,1):
                if event.is_set() or self.stop.is_set():raise Cancelled()
                render_input=local
                render_start=segment['start']
                actual_duration=segment['duration']
                if not local:
                    downloaded=self._section_download(source,work,segment['start'],segment['end'],
                                                      job,event,f'segment_{index:04}',quality='best')
                    downloaded_meta=probe_video(downloaded)
                    if downloaded_meta['duration']<segment['duration']-max(2.5,segment['duration']*.015):
                        raise RuntimeError(f'Сегмент {index} неполный: Twitch вернул {downloaded_meta["duration"]:.1f} c вместо {segment["duration"]:.1f} c.')
                    render_input=downloaded
                    render_start=0.0
                    actual_duration=min(segment['duration'],float(downloaded_meta['duration']))
                    source_meta=downloaded_meta
                    if creator is None:
                        creator=validate_creator_options(opts,source_meta['width'],source_meta['height'])
                if creator is None:
                    raise RuntimeError('Не удалось определить разрешение исходника.')

                partial=output_dir/f'.{safe_name}_{index:04}.partial.mp4'
                dest=output_dir/f'{safe_name}_{index:04}_{timecode_safe(segment["start"])}.mp4'
                subtitle_path=dest.with_suffix('.srt') if creator['subtitle_mode']!='none' else None
                subtitle_mode=creator['subtitle_mode']
                if subtitle_mode!='none':
                    if event.is_set() or self.stop.is_set():raise Cancelled()
                    self.repo.update_job(job['id'],progress=round(96*(index-1)/len(ranges)),
                                         message=f'Субтитры · сегмент {index}/{len(ranges)}')
                    if local:
                        wav=work/f'segment_{index:04}.wav'
                        def make_transcription_audio():
                            self._run(extract_segment_audio_command(local,wav,segment['start'],actual_duration),
                                      job['id'],event,lambda line:None,
                                      f'Аудио сегмента {index}/{len(ranges)}')
                            return wav
                        transcription_input=make_transcription_audio
                    else:
                        transcription_input=render_input
                    rows,detected_language,cache_hit=self._transcribe_cached(
                        source,transcription_input,segment['start'],segment['end'],
                        creator['whisper_model'],creator['language'],event)
                    subtitle_text=build_srt(rows,max_line=24 if creator['aspect']=='9:16' else 40)
                    subtitle_path.write_text(subtitle_text,encoding='utf-8-sig')
                    if cache_hit:
                        self.repo.update_job(job['id'],message=f'Субтитры из кэша · сегмент {index}/{len(ranges)}')

                segment_creator=dict(creator)
                if creator.get('layout')=='smart_crop':
                    smart=dict(creator.get('smart_reframe') or {})
                    smart['time_offset']=float(segment['start'])
                    segment_creator['smart_reframe']=smart
                try:
                    command=build_creator_render_command(
                        render_input,partial,render_start,actual_duration,source_meta,segment_creator,
                        subtitles_file=subtitle_path if subtitle_mode=='burn' else None)
                    def segment_progress(line):
                        value=self._time_progress(line,actual_duration)
                        return None if value is None else 96*((index-1)+value/100)/len(ranges)
                    self._run(command,job['id'],event,segment_progress,
                              f'Сегмент {index}/{len(ranges)} · макет и кодирование')
                    audit=verify_mp4(partial,actual_duration,creator['aspect'],
                                     bool(source_meta.get('audio')),sample_decode=True)
                    if event.is_set():raise Cancelled()
                    partial.replace(dest)
                    report={'type':'batch_segment','source_id':source['id'],'job_id':job['id'],
                            'segment':segment,'layout':creator['layout'],'aspect':creator['aspect'],
                            'mirror':creator['mirror'],'gray_tint':creator['gray_tint'],
                            'webcam':creator['webcam'],'subtitle_mode':subtitle_mode,
                            'subtitle_style':creator['subtitle_style'],'technical':audit}
                    self._write_audit(dest,report)
                    export_id=self.repo.save_export(source['id'],job['id'],'segment',
                                                    f'Часть {index:03}/{len(ranges)}',dest)
                    published.append({'export_id':export_id,'path':str(dest),'title':dest.name,
                                      'start':segment['start'],'end':segment['end'],
                                      'duration':actual_duration,'subtitle':str(subtitle_path) if subtitle_path else '',
                                      'technical':audit})
                finally:
                    partial.unlink(missing_ok=True)
                self.repo.update_job(job['id'],progress=round(96*index/len(ranges)),
                                     message=f'Готово частей: {index}/{len(ranges)}')
        manifest=output_dir/'segments.json'
        manifest.write_text(json.dumps({'source_id':source['id'],'job_id':job['id'],
                                        'count':len(published),'segments':published},
                                       ensure_ascii=False,indent=2),encoding='utf-8')
        self.repo.update_job(job['id'],output_path=published[0]['path'],progress=99,
                             message=f'Готово: {len(published)} частей · {creator["aspect"]}')

    def _smart_reframe_scan(self, job: dict, event: threading.Event):
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job.get('options') or '{}')
        preview=bool(opts.get('production_webcam_preview'))
        if not source:raise ValueError('Исходник не найден.')
        local=bool(source.get('local_path') and Path(source['local_path']).is_file())
        if not local and not (preview and source['kind']=='vod'):
            raise ValueError('Для Smart Reframing нужен локальный видеофайл.')
        def progress(done,total):
            self.repo.update_job(job['id'],progress=min(94,5+round(88*done/max(1,total))),
                message=f'Поиск вебки · {done}/{total} кадров' if preview else f'Поиск лица · {done}/{total} кадров')
        def scan(path,start,end):
            return analyze_faces(path,start=start,end=end,sample_interval=float(opts.get('sample_interval',2)),
                max_samples=10 if preview else 1800,webcam_focus=preview,webcam_hint=opts.get('webcam_hint','auto'),
                include_preview=preview,cancelled=lambda:event.is_set() or self.stop.is_set(),progress=progress,
                status=lambda m:self.repo.update_job(job['id'],message=m))
        if local:
            path=Path(source['local_path']);meta=probe_video(path)
            start=float(opts.get('start_seconds',0));end=min(meta['duration'],float(opts.get('end_seconds',meta['duration'])))
            result=scan(path,start,end)
        else:
            start=float(opts['start_seconds']);end=float(opts['end_seconds'])
            with tempfile.TemporaryDirectory(prefix='webcam_preview_',ignore_cleanup_errors=True) as tmp:
                path=self._section_download(source,Path(tmp),start,end,job,event,'camera','best')
                result=scan(path,0,min(end-start,probe_video(path)['duration']))
        if event.is_set() or self.stop.is_set():raise Cancelled()
        result['source_id']=source['id']
        folder=self.repo.root/'smart_reframe';folder.mkdir(parents=True,exist_ok=True)
        path=folder/(job['id']+'.json')
        atomic_write_json(path,result)
        self.repo.update_job(job['id'],output_path=str(path),progress=99,
            message=result.get('message') or 'Smart Reframing завершён')

    def _subtitle_render(self, job: dict, event: threading.Event):
        opts=json.loads(job.get('options') or '{}')
        export=self.repo.get_export(str(opts.get('export_id') or ''))
        if not export or export['source_id']!=job['source_id']:
            raise ValueError('Исходный экспорт для Subtitle Studio не найден.')
        video=Path(export['path'])
        if not video.is_file():raise ValueError('Исходный MP4 отсутствует.')
        subtitle=locate_subtitle_sidecar(video)
        if not subtitle or not subtitle.is_file():raise ValueError('Сначала сохрани субтитры в Subtitle Studio.')
        from .short_captions import editable_master
        from .creator_tools import parse_srt,write_caption_ass,_caption_scale
        from .caption_design import read_sidecar,write_sidecar,normalize_design,font_directory
        master=editable_master(video)
        render_input=master if master.is_file() else video
        censor_sidecar=master.with_suffix('.censor.json')
        mute_ranges=[]
        if master.is_file() and censor_sidecar.is_file():
            mute_ranges=json.loads(censor_sidecar.read_text(encoding='utf-8')).get('ranges',[])
        meta=probe_video(render_input)
        size=_caption_scale(opts.get('size',100))
        style=opts.get('style','bold');position=opts.get('position','bottom');quality=opts.get('quality','balanced')
        output_dir=Path(self.repo.settings['output_dir'])/f'subtitle_render_{job["id"]}'
        output_dir.mkdir(parents=True,exist_ok=True)
        temp=output_dir/'.render.partial.mp4';dest=output_dir/(video.stem+'_subtitled.mp4')
        ass=output_dir/'.render.ass'
        try:
            cues,saved_design,censor_text=read_sidecar(subtitle)
            design=normalize_design(opts.get('caption_design') or saved_design,style=style,position=position,size=size)
            write_caption_ass(cues,ass,meta['width'],meta['height'],design=design,font_root=self.repo.root)
            command=build_subtitle_burn_command(render_input,temp,ass,meta['width'],meta['height'],style,position,quality,font_directory=font_directory(design,self.repo.root))
            if '-c:a' in command and meta['audio']:
                # Copy only AAC, since the output container is MP4.
                streams=subprocess.run(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=codec_name','-of','default=nw=1:nk=1',str(render_input)],capture_output=True,text=True,timeout=10)
                if streams.returncode==0 and streams.stdout.strip()=='aac':
                    command[command.index('-c:a')+1]='copy'
                    if '-b:a' in command:del command[command.index('-b:a'):command.index('-b:a')+2]
            self._run(command,job['id'],event,lambda line:self._time_progress(line,meta['duration']),
                      'Встраивание исправленных субтитров')
            if mute_ranges:self._apply_censor_ranges(temp,mute_ranges,job,event)
            rendered=probe_video(temp)
            if abs(rendered['duration']-meta['duration'])>max(2.0,meta['duration']*.015):
                raise RuntimeError('Subtitle Studio: длительность после рендера изменилась сильнее допуска.')
            if (rendered['width'],rendered['height'])!=(meta['width'],meta['height']):
                raise RuntimeError('Subtitle Studio: изменилось разрешение исходного видео.')
            if meta['audio'] and not rendered['audio']:
                raise RuntimeError('Subtitle Studio: потеряна аудиодорожка.')
            decoded=[]
            for sec in sorted(set([0.0,max(0.,rendered['duration']*.5-.2),max(0.,rendered['duration']-.5)])):
                check=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-v','error','-xerror','-ss',
                    f'{sec:.3f}','-i',str(temp),'-t','0.4','-f','null','-'],capture_output=True,text=True,timeout=40)
                if check.returncode:raise RuntimeError('Subtitle Studio: FFmpeg не смог декодировать итоговый MP4.')
                decoded.append(round(sec,3))
            audit={'ok':True,'scope':'ffprobe_metadata_and_spot_decoding','duration':rendered['duration'],
                   'width':rendered['width'],'height':rendered['height'],'audio':rendered['audio'],
                   'sample_decoded_at_s':decoded}
            if event.is_set():raise Cancelled()
            temp.replace(dest)
            subtitle_copy=dest.with_suffix('.srt')
            if subtitle.resolve()!=subtitle_copy.resolve():
                shutil.copy2(subtitle,subtitle_copy)
            write_sidecar(subtitle_copy,cues,design,censor_text)
            if master.is_file():
                new_master=editable_master(dest)
                new_master.parent.mkdir(parents=True,exist_ok=True)
                if not new_master.exists():
                    try:os.link(render_input,new_master)
                    except OSError:shutil.copy2(render_input,new_master)
                raw=cues
                if master.with_suffix('.srt').is_file():
                    previous,_,_=read_sidecar(master.with_suffix('.srt'))
                    from .profanity import mask_cues
                    # Preserve original speech when only a design was changed.
                    if censor_text and [(c['start'],c['end'],c['text']) for c in mask_cues(previous)]==[(c['start'],c['end'],c['text']) for c in cues]:raw=previous
                from .creator_tools import serialize_srt
                new_master.with_suffix('.srt').write_text(serialize_srt(raw),encoding='utf-8-sig')
                write_sidecar(new_master.with_suffix('.srt'),raw,design,censor_text)
                if mute_ranges:shutil.copy2(censor_sidecar,new_master.with_suffix('.censor.json'))
            self._write_audit(dest,{'type':'subtitle_render','source_export_id':export['id'],
                'subtitle_file':str(subtitle),'style':style,'position':position,'size':size,'caption_design':design,'technical':audit})
            self.repo.save_export(job['source_id'],job['id'],'subtitle_render',
                                  export['title']+' · субтитры',dest)
            self.repo.update_job(job['id'],output_path=str(dest),progress=99,
                                 message='Готово: субтитры встроены в отдельный MP4')
        finally:
            temp.unlink(missing_ok=True)
            ass.unlink(missing_ok=True)

    def _candidate_refine(self, job: dict, event: threading.Event):
        'Deepen only selected Radar candidates: bounded ASR windows + real low-res frame strips.'
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        ids=opts.get('candidate_ids')
        if not isinstance(ids,list) or not 1<=len(ids)<=20:
            raise ValueError('Выбери от 1 до 20 кандидатов для углублённой проверки.')
        model=opts.get('whisper_model','tiny')
        language=opts.get('language','auto')
        if model not in {'tiny','base','small','medium'}:
            raise ValueError('Неизвестная модель Whisper.')
        if language not in {'auto','ru','en','uk','de','es','fr'}:
            raise ValueError('Неизвестный язык.')
        if importlib.util.find_spec('faster_whisper') is None:
            raise RuntimeError('Для проверки речи установи faster-whisper в разделе AI-компоненты.')
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            raise RuntimeError('Для кадрового предпросмотра нужны FFmpeg и FFprobe в PATH.')
        if not source.get('duration'):
            details=metadata(source['original'],cancelled=lambda:event.is_set() or self.stop.is_set(),status=lambda m:self.repo.update_job(job['id'],message=m))
            self.repo.update_source(source['id'],duration=details['duration'],name=details['name'])
            source=self.repo.get('sources',source['id'])
        selected=[];seen=set()
        for raw_id in ids:
            ident=str(raw_id or '')
            if not re.fullmatch(r'[a-f0-9]{12}',ident) or ident in seen:
                continue
            seen.add(ident)
            candidate=self.repo.highlight(ident)
            if not candidate or candidate['source_id']!=source['id']:
                raise ValueError('Один из выбранных кандидатов больше не существует.')
            start,end=validate_section(candidate['start'],candidate['end'],max_seconds=180)
            if end>source['duration']+.5:
                raise ValueError('Один из кандидатов выходит за пределы VOD.')
            selected.append({**candidate,'start':start,'end':end})
        if not selected:
            raise ValueError('Нет корректных кандидатов для проверки.')
        selected.sort(key=lambda c:(c['start'],c['end']))

        # Merge nearby candidate windows so Whisper does not decode the same audio repeatedly.
        windows=[]
        for candidate in selected:
            left=max(0.,candidate['start']-8.)
            right=min(float(source['duration']),candidate['end']+12.)
            if windows and left<=windows[-1]['end']+5.:
                windows[-1]['end']=max(windows[-1]['end'],right)
                windows[-1]['candidates'].append(candidate)
            else:
                windows.append({'start':left,'end':right,'candidates':[candidate]})
        total_audio=sum(max(0.,w['end']-w['start']) for w in windows)
        if total_audio>2400:
            raise ValueError('Точечная проверка ограничена 40 минутами аудио за один запуск. Выбери меньше или короче кандидаты.')

        self.repo.update_job(job['id'],progress=2,
            message=f'Подготовка Deep Scan · {len(selected)} выбранных моментов')
        stream=resolve_twitch_stream(source['original'],cancelled=lambda:event.is_set() or self.stop.is_set(),
            status=lambda m:self.repo.update_job(job['id'],message=m))
        words=[]
        processed_audio=0.
        for window_index,window in enumerate(windows,1):
            if event.is_set() or self.stop.is_set():raise Cancelled()
            window_start,window_end=window['start'],window['end']
            bounded=replace(stream,duration=window_end)
            def on_chunk(idx,end_second,scenes,chunk_words,stats):
                if event.is_set() or self.stop.is_set():raise Cancelled()
                words.extend(chunk_words)
                done=max(0.,min(window_end,end_second)-window_start)
                overall=processed_audio+done
                percent=5+round(48*overall/max(1.,total_audio))
                speed=float(stats.get('speed_x') or 0)
                self.repo.update_job(job['id'],progress=min(55,percent),
                    message=f'Речь: окно {window_index}/{len(windows)} · {done:.0f}/{window_end-window_start:.0f} сек'
                            +(f' · {speed:.1f}×' if speed else ''))
            scan_pcm_source_isolated(bounded,seconds_per_chunk=60,model_name=model,language=language,
                speech=True,cancelled=lambda:event.is_set() or self.stop.is_set(),
                on_chunk=on_chunk,start_seconds=window_start,genre=source.get('genre','auto'),
                min_seconds=10,max_seconds=60,context_seconds=6.,prefetch_seconds=30.,
                vod_url=source['original'],full_duration=stream.duration,on_process=self._register_fast_process,
                on_status=lambda m:self.repo.update_job(job['id'],message=m))
            processed_audio+=window_end-window_start

        # De-duplicate ASR rows from adjacent PCM chunks and keep their absolute VOD timebase.
        unique_words={}
        for row in words:
            key=(round(float(row['start']),2),round(float(row['end']),2),str(row['text']).strip())
            if key[2]:unique_words[key]={'start':float(row['start']),'end':float(row['end']),'text':key[2]}
        words=sorted(unique_words.values(),key=lambda x:(x['start'],x['end']))
        frame_dir=self.repo.root/'candidate_frames'
        frame_dir.mkdir(parents=True,exist_ok=True)
        failures=[]
        for index,candidate in enumerate(selected,1):
            if event.is_set() or self.stop.is_set():raise Cancelled()
            start,end=candidate['start'],candidate['end']
            relevant=[w for w in words if w['end']>start and w['start']<end]
            transcript=' '.join(w['text'] for w in relevant).strip()[:2400]
            # Union overlapping ASR intervals; avoid double-counting words from adjacent chunks.
            speech_intervals=sorted((max(start,w['start']),min(end,w['end']))
                                    for w in relevant if min(end,w['end'])>max(start,w['start']))
            speech_seconds=0.;cursor_start=cursor_end=None
            for a,b in speech_intervals:
                if cursor_start is None:cursor_start,cursor_end=a,b
                elif a<=cursor_end:cursor_end=max(cursor_end,b)
                else:speech_seconds+=cursor_end-cursor_start;cursor_start,cursor_end=a,b
            if cursor_start is not None:speech_seconds+=cursor_end-cursor_start
            duration=max(.01,end-start)
            speech_density=max(0.,min(1.,speech_seconds/duration))
            word_count=sum(len(re.findall(r'\w+',w['text'],re.UNICODE)) for w in relevant)

            frames_ready=False;frame_error=''
            preview_start=max(0.,start-2.)
            preview_end=min(float(source['duration']),end+2.)
            try:
                with tempfile.TemporaryDirectory(prefix='candidate_preview_',dir=self.repo.root) as tmp:
                    preview=self._section_download(source,Path(tmp),preview_start,preview_end,job,event,
                                                   f'preview_{index:02}',quality='preview')
                    info=probe_video(preview)
                    if info['duration']<max(2.,preview_end-preview_start-3.):
                        raise RuntimeError('Короткий preview-отрезок Twitch.')
                    stamps=[max(0.,min(info['duration']-.05,info['duration']*fraction))
                            for fraction in (.15,.5,.85)]
                    images=[frame_jpeg(preview,stamp,lambda:event.is_set() or self.stop.is_set())
                            for stamp in stamps]
                    if len(images)!=3:raise RuntimeError('Не удалось получить три кадра.')
                    for frame_index,picture in enumerate(images):
                        pending=frame_dir/f'.{candidate["id"]}_{frame_index}.pending'
                        pending.write_bytes(picture)
                        pending.replace(frame_dir/f'{candidate["id"]}_{frame_index}.jpg')
                    frames_ready=True
            except (RuntimeError,OSError,subprocess.SubprocessError) as exc:
                frame_error=str(exc)[:160]
                failures.append(f'{candidate["id"]}: {frame_error}')
                for frame_index in range(3):
                    (frame_dir/f'{candidate["id"]}_{frame_index}.jpg').unlink(missing_ok=True)

            try:signals=json.loads(candidate.get('signals') or '{}')
            except (ValueError,TypeError):signals={}
            if not isinstance(signals,dict):signals={}
            signals.update({'speech':round(speech_density,3),'speech_density':round(speech_density,3),
                'speech_words':word_count,'asr_refined':True,'preview_frames':frames_ready,
                'preview_generated_at':timestamp() if frames_ready else ''})
            if transcript:
                note=f'Deep Scan: распознано {word_count} слов; речь занимает {speech_density*100:.0f}% фрагмента.'
            else:
                note='Deep Scan: речь не распознана на выбранном отрезке; проверь момент вручную.'
            if frame_error:note+=' Кадровый предпросмотр недоступен.'
            self.repo.refine_highlight(source['id'],candidate['id'],transcript=transcript,
                reason=note,signals=signals,mode='quick_refined_asr')
            self.repo.update_job(job['id'],progress=55+round(43*index/len(selected)),
                message=f'Проверено {index}/{len(selected)} · {word_count} слов · '
                        f'{"3 кадра готовы" if frames_ready else "кадры недоступны"}')
        self.repo.update_job(job['id'],progress=99,
            message=f'Проверка завершена: {len(selected)} кандидатов · ASR + выборочные кадры'
                    +(f' · без кадров: {len(failures)}' if failures else ''))

    def _monologues(self, job: dict, event: threading.Event):
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        duration=float(source['duration'])
        video=Path(source['local_path']) if source['local_path'] else None
        if not duration and video and video.is_file():
            duration=float(probe_video(video)['duration'])
            self.repo.update_source(source['id'],duration=duration)
        if not duration:raise ValueError('Нет длительности: сначала получите метаданные VOD.')
        method=opts.get('method','transcript')
        if method not in {'transcript','silero'}:raise ValueError('Неизвестный режим определения речи.')
        min_seconds=opts.get('min_seconds',120)
        density=opts.get('density',.55)
        max_pause=opts.get('max_pause',18)
        if type(min_seconds) not in (float,int) or type(density) not in (float,int) or type(max_pause) not in (float,int):
            raise ValueError('Некорректные параметры анализа.')
        cancelled=lambda:event.is_set() or self.stop.is_set()
        self.repo.update_job(job['id'],progress=10,message='Подготовка речевого анализа')
        transcripts=self.repo.transcripts(source['id'])
        if not transcripts and video and video.is_file() and (method=='transcript' or opts.get('transcribe',False)):
            self.repo.update_job(job['id'],progress=15,message='Расшифровка речи для поиска монологов')
            transcripts,_=transcribe(video,opts.get('whisper_model','base'),opts.get('language','auto'),cancelled,status=lambda m:self.repo.update_job(job['id'],message=m))
            # Do not wipe old highlights or plans: this is a separate workflow.
            self.repo.replace_transcripts(source['id'],transcripts)
        vad=None
        if method=='silero':
            if not video or not video.is_file():raise ValueError('Silero VAD требует локальное видео с аудио.')
            if not probe_video(video)['audio']:raise ValueError('В этом видео нет аудиодорожки.')
            self.repo.update_job(job['id'],progress=30,message='Silero ONNX: анализ звука блоками')
            vad=silero_vad_segments(video,cancelled,duration=duration)
        if cancelled():raise Cancelled()
        if not transcripts and not vad:raise RuntimeError('Нет речевых данных. Сначала выполните анализ через Whisper.')
        self.repo.update_job(job['id'],progress=85,message='Сборка длинных речевых эпизодов')
        episodes=discover_monologues(transcripts,duration,vad=vad,min_seconds=min_seconds,
                                     threshold=density,max_pause=max_pause)
        if cancelled():raise Cancelled()
        self.repo.save_monologues(source['id'],episodes)
        self.repo.update_job(job['id'],progress=99,message=f'Найдено речевых эпизодов: {len(episodes)}; требует проверки')

    def _local_auto(self, job: dict, event: threading.Event):
        """One-click local input -> actual analysis -> independently selected shorts + long edit.

        All work is performed under the same cancellable queued job.  Source files
        are never modified. Models are real or explicitly switched off.
        """
        from .diagnostics import preflight
        source=self.repo.get('sources',job['source_id'])
        if not source or not source.get('local_path') or not Path(source['local_path']).is_file():
            raise ValueError('Для локального полного цикла нужен видеофайл.')
        opts=json.loads(job['options'])
        if opts.get('long_mode') in {'conversation','digest'}:return self._local_conversation(job,event,opts)
        checked=preflight(opts,source,self.repo.settings['output_dir'])
        if not checked['ready']:
            raise RuntimeError('Проверка перед запуском: '+'; '.join(checked['blockers']))
        if event.is_set():raise Cancelled()
        self.repo.update_job(job['id'], progress=1, message='Полный цикл: анализ речи, звука и кадров')
        analysis_began=time.monotonic()
        analysis=self._analyze(job,event) or {}
        self._production_timings['analysis']=round(time.monotonic()-analysis_began,2)
        if event.is_set():raise Cancelled()
        clips=self.repo.highlights(source['id'])
        if not clips:raise ValueError('Анализ завершён, но подходящих сцен не найдено. Настройте фильтр.')
        self.repo.update_job(job['id'],progress=70 if opts.get('production') else 88,message='Анализ завершён; отбор независимых Shorts и длинной версии')
        export_began=time.monotonic()
        outputs=self._batch(job,event,analysis=analysis)
        self._production_timings['selection_and_export']=round(time.monotonic()-export_began,2)
        if event.is_set():raise Cancelled()
        self.repo.update_job(job['id'],progress=99,message='Проверяю готовые файлы')
        return outputs

    def _local_conversation(self,job,event,opts):
        from .conversation_edit import chapters,select_chapters
        digest_mode=opts.get('long_mode')=='digest'
        ids=opts.get('source_ids') or [job['source_id']]
        if not isinstance(ids,list) or not 1<=len(ids)<=40:raise ValueError('Ожидается от 1 до 40 локальных записей.')
        folder=Path(self.repo.settings['output_dir'])/f'conversation_{job["id"]}'
        folder.mkdir(parents=True,exist_ok=True)
        cancelled=lambda:event.is_set() or self.stop.is_set()
        plans=[];all_scenes=[];total_source=0.;total_target=0.;warnings=[];all_metrics=[]
        long_scan_began=time.monotonic()
        for i,sid in enumerate(ids):
            if cancelled():raise Cancelled()
            src=self.repo.get('sources',sid)
            if not src or not Path(src.get('local_path') or '').is_file():raise ValueError('Один из исходников недоступен.')
            meta=probe_video(Path(src['local_path']))
            if not meta['audio']:raise ValueError(f'Нет звука: {src["name"]}')
            src={**src,**meta}
            a,b=scan_option_range(opts,src['duration'])
            self.repo.update_job(job['id'],message=f'Разговорный монтаж · запись {i+1}/{len(ids)}: {src["name"]}')
            # Reuse the proven streamed ASR path. Semantic chapter ranking is separate.
            scanopts={**opts,'backend':'speech','review_ollama':False,'ollama_review':False,'requested_analysis':'auto',
                      'transcript_mode':'recognize','sparse_visual':False,'_nested_scan':True,
                      '_progress_base':int(i*67/len(ids)),'_progress_span':67/len(ids)}
            scan=self._analyze({**job,'source_id':sid,'options':json.dumps(scanopts,ensure_ascii=False)},event)
            words=self.repo.transcripts(sid)
            if digest_mode:
                plan=self._digest_plan(job,src,opts,event,words,scan['levels'],scan['visual'],a,b,scan['digest_stats'],scan['visual_warning'],scan['allowed_units'])
            else:
                units=chapters(words,a,b)
                if opts.get('review_ollama') and units:
                    units=self._conversation_rank(units,sid,opts,event)
                plan=select_chapters(units,a,b,opts.get('retain_percent',70),opts.get('conversation_focus','talk'))
            all_metrics.append(plan['metrics']);total_source+=b-a;total_target+=plan['metrics']['target_seconds']
            warnings.extend(plan['warnings'])
            if not plan['scenes']:
                warnings.append(f'{src["name"]}: нет подходящих разговорных глав.')
                continue
            self.repo.save_plan(sid,opts,plan);plans.append((src,plan))
            all_scenes.extend([{**c,'title':src['name']+' · '+c['title']} for c in plan['scenes']])
        if opts.get('refresh_analysis'):self.repo.update_job(job['id'],options=json.dumps({**opts,'refresh_analysis':False},ensure_ascii=False))
        if not plans:raise ValueError('Не найдено достаточно содержательной речи; исходники сохранены.')
        self._production_timings['analysis_and_selection']=round(time.monotonic()-long_scan_began,2)
        total=sum(c['seconds'] for c in all_scenes)
        aggregate={'scenes':all_scenes,'mode':'conversation_folder' if len(ids)>1 else 'conversation_retention',
                   'warnings':list(dict.fromkeys(warnings)), 'metrics':{'duration_seconds':round(total,3),
                   'target_seconds':round(total_target,3),'source_seconds':round(total_source,3),
                   'retained_percent':round(100*total/max(.001,total_source),1),'selected_count':len(all_scenes)}}
        for key in ('classified_model_count','heuristic_count','context_bridges','candidate_count','speech_seconds'):
            aggregate['metrics'][key]=round(sum(m.get(key,0) for m in all_metrics),2)
        for key in ('category_seconds','selected_category_seconds'):
            result={}
            for m in all_metrics:
                for kind,seconds in m.get(key,{}).items():result[kind]=round(result.get(kind,0)+seconds,2)
            aggregate['metrics'][key]=result
        aggregate['metrics']['conversation_focus']=opts.get('conversation_focus','talk')
        if digest_mode and len(all_metrics)==1:aggregate['metrics'].update(all_metrics[0]);aggregate['mode']=plans[0][1]['mode']
        summary_source={**plans[0][0],'duration':total_source}
        self._production_selection(job,summary_source,aggregate,[],int(aggregate['metrics']['candidate_count']))
        dest=folder/'conversation.mp4'
        long_render_began=time.monotonic()
        with tempfile.TemporaryDirectory(prefix='conversation_parts_',dir=folder) as td:
            root=Path(td);parts=[]
            for i,(src,plan) in enumerate(plans):
                target=dest if len(plans)==1 else root/f'chapter_{i:03}.mp4'
                self._render_compilation(job,event,src,opts,plan,target,(74 if digest_mode else 70)+int((21 if digest_mode else 25)*i/len(plans)),max(1,int((21 if digest_mode else 25)/len(plans))))
                parts.append(target)
            if len(parts)>1:
                manifest=root/'folder.ffconcat';manifest.write_text(concat_manifest(parts),encoding='utf-8')
                temp=root/'combined.mp4'
                self._run(['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error','-f','concat','-safe','0','-i',str(manifest),
                          '-c','copy','-movflags','+faststart',str(temp)],job['id'],event,lambda _:None,'Соединение записей в один выпуск')
                verify_mp4(temp,total,opts.get('aspect','16:9'),True,duration_tolerance=max(2.,len(all_scenes)*.1),resolution=opts.get('resolution',720))
                if cancelled():raise Cancelled()
                temp.replace(dest)
        self._production_timings['render']=round(time.monotonic()-long_render_began,2)
        censor_began=time.monotonic()
        self._record_long_censor(dest,opts,job,event)
        if opts.get('censor_profanity'):self._production_timings['censor']=round(time.monotonic()-censor_began,2)
        audit=verify_mp4(dest,total,opts.get('aspect','16:9'),True,duration_tolerance=max(2.,len(all_scenes)*.1),resolution=opts.get('resolution',720),strict_av=max(total,total_target)>=1200)
        self._write_audit(dest,{'type':'conversation_compilation','plan':aggregate,'sources':[s['name'] for s,p in plans],'technical':audit})
        export_id=self.repo.save_export(job['source_id'],job['id'],'long','Выжимка стрима' if digest_mode else 'Разговорная нарезка',dest)
        self.repo.update_job(job['id'],output_path=str(dest),progress=99,message='Готов разговорный выпуск')
        return [{'id':export_id,'kind':'long','path':str(dest),'title':'Выжимка стрима' if digest_mode else 'Разговорная нарезка'}]

    def _timeline_subtitles(self, job, event):
        from .project import validate_project
        from .project_render import build_project_audio_command
        from .creator_tools import validate_subtitle_cues, compact_caption_cues
        opts=json.loads(job['options']);raw=opts['project'];censor=opts.get('speech_action')=='censor'
        sources={}
        for t in raw['tracks']:
            for c in t['clips']:
                sid=c.get('source_id')
                if sid and sid not in sources:
                    src=self.repo.get('sources',sid)
                    if not src or not Path(src.get('local_path') or '').is_file():raise ValueError('Исходник не найден.')
                    from .editor_media import probe_editor_media
                    src.update(probe_editor_media(Path(src['local_path']),src['kind']));sources[sid]=src
        project=validate_project(raw,sources,job['source_id'])
        folder=self.repo.root/'timeline_subtitles';folder.mkdir(parents=True,exist_ok=True)
        wav=folder/f'.{job["id"]}.wav';result=folder/f'{job["id"]}.json'
        try:
            cmd=build_project_audio_command(project,{sid:Path(src['local_path']) for sid,src in sources.items()},wav,sources)
            self._run(cmd,job['id'],event,lambda line:15 if line=='progress=end' else None,'Подготовка звука монтажа')
            self.repo.update_job(job['id'],progress=16,message='Faster Whisper: распознавание аудио монтажа')
            rows,lang=transcribe(wav,opts.get('whisper_model','base'),opts.get('language','auto'),
                lambda:event.is_set() or self.stop.is_set(),
                lambda sec:self.repo.update_job(job['id'],progress=min(95,16+int(79*sec/project['duration'])),message=f'Распознано {int(sec)} сек'),
                status=lambda msg:self.repo.update_job(job['id'],message=msg),word_timestamps=True,fast=censor)
            if event.is_set():raise Cancelled()
            if censor:
                from .profanity import detect_mute_ranges
                ranges=detect_mute_ranges(rows,project['duration'])
                atomic_write_json(result,{'censor_ranges':ranges,'language':lang})
                self.repo.update_job(job['id'],output_path=str(result),progress=99,message=f'Найдено участков для запикивания: {len(ranges)}')
                return
            rows=compact_caption_cues(rows,max_line=24 if project['aspect']=='9:16' else 40,duration=project['duration'])
            rows=validate_subtitle_cues(rows,project['duration'])
            atomic_write_json(result,{'cues':rows,'language':lang})
            self.repo.update_job(job['id'],output_path=str(result),progress=99,message='Субтитры готовы')
        finally:
            wav.unlink(missing_ok=True)

    def _timeline(self, job: dict, event: threading.Event):
        """Render a v2 multi-track project or migrate a legacy ordered EDL.

        No destruction of source. No fake fast-path previews: real FFmpeg.
        """
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        if isinstance(opts.get('project'), dict):
            from .project import validate_project
            from .project_render import build_project_command, project_audio_range
            source_ids={job['source_id']}
            for track in opts['project'].get('tracks',[]):
                for clip in track.get('clips',[]):
                    sid=str(clip.get('source_id') or job['source_id'])
                    if sid and track.get('type')!='effects':source_ids.add(sid)
            all_sources={}
            metadata={}
            for sid in source_ids:
                item=self.repo.get('sources',sid)
                if not item:continue
                path=Path(item.get('local_path') or '')
                if path.is_file():
                    from .editor_media import probe_editor_media
                    meta=probe_editor_media(path,item['kind']);item.update(meta);metadata[sid]=meta
                    self.repo.update_source(sid,duration=meta['duration'],width=meta['width'],height=meta['height'],
                        fps_num=meta.get('fps_num',30),fps_den=meta.get('fps_den',1),audio=int(bool(meta.get('audio',False))))
                all_sources[sid]=item
            project=validate_project(opts['project'],all_sources,job['source_id'])
            paths={sid:Path(all_sources[sid]['local_path']) for sid in project['source_ids']}
            from .editor_media import probe_editor_media
            metadata={sid:metadata.get(sid) or probe_editor_media(path,all_sources[sid]['kind']) for sid,path in paths.items()}
            from .export_paths import reserve_output, export_name
            folder=Path(opts.get('export_dir') or self.repo.settings['output_dir'])
            folder.mkdir(parents=True,exist_ok=True)
            name=export_name(opts.get('export_name',''),f'Монтаж_{job["id"]}')
            output=None
            temp=folder/f'.timeline_{job["id"]}.partial.mp4'
            subtitle_temp=folder/f'.timeline_{job["id"]}.srt'
            ass_temp=subtitle_temp.with_suffix('.ass')
            censor_temp=subtitle_temp.with_suffix('.mute.txt')
            text_overlay_files=[]
            try:
                from .creator_tools import serialize_srt, write_caption_ass
                caption_opts=project.get('subtitles',{})
                from .caption_design import normalize_design,font_directory,write_sidecar
                design=normalize_design(caption_opts.get('design'))
                cues=caption_opts.get('cues',[])
                from .core import output_dimensions
                width,height=output_dimensions(project['aspect'],project.get('resolution',720))
                if caption_opts.get('censor_text'):
                    from .profanity import mask_cues
                    cues=mask_cues(cues)
                if cues:
                    subtitle_temp.write_text(serialize_srt(cues,project['duration']),encoding='utf-8')
                    write_caption_ass(cues,ass_temp,width,height,caption_opts.get('style','clean'),caption_opts.get('position','bottom'),caption_opts.get('size',100),design=design,font_root=self.repo.root)
                for index,overlay in enumerate(project.get('text_overlays',[])):
                    overlay_file=folder/f'.timeline_{job["id"]}.text_{index}.ass'
                    write_caption_ass([overlay],overlay_file,width,height,design=overlay.get('design'),font_root=self.repo.root)
                    text_overlay_files.append({'path':overlay_file,'font_directory':font_directory(overlay.get('design'),self.repo.root)})
                from .profanity import write_mute_commands
                audio_range=project_audio_range(project,metadata)
                if audio_range:
                    first,last=audio_range
                    ranges=[{'start':max(first,r['start']),'end':min(last,r['end'])} for r in project.get('censor_ranges',[]) if r['end']>first and r['start']<last]
                    ranges=[r for r in ranges if r['end']-r['start']>=.025]
                    if ranges:write_mute_commands(censor_temp,ranges,project['duration'],offset=first)
                command=build_project_command(project,paths,temp,metadata,subtitles_file=ass_temp if cues else None,
                                              text_overlay_files=text_overlay_files,
                                              censor_file=censor_temp if censor_temp.is_file() else None,font_directory=font_directory(design,self.repo.root) if cues else None)
                def project_progress(line):
                    if line == 'progress=end':return 99
                    if line.startswith('out_time_ms='):
                        try:return min(99,max(0,int(int(line.split('=',1)[1])/1_000_000/project['duration']*100)))
                        except (ValueError,ZeroDivisionError):return None
                    return None
                self._run(command,job['id'],event,project_progress,'Многодорожечный композитинг и экспорт')
                audio_range=project_audio_range(project,metadata)
                has_audio=audio_range is not None
                audit=verify_mp4(temp,project['duration'],project['aspect'],has_audio,
                                 duration_tolerance=max(.12,2/project['fps']['num']*project['fps']['den']),
                                 sample_decode=True,expected_fps=(project['fps']['num'],project['fps']['den']),
                                 expected_audio_range=audio_range,resolution=project.get('resolution',720))
                if event.is_set():raise Cancelled()
                output=reserve_output(folder,name)
                try:temp.replace(output)
                except OSError:
                    if output.is_file() and output.stat().st_size==0:output.unlink(missing_ok=True)
                    raise
                self.repo.update_job(job['id'],output_path=str(output),progress=99,message='Сохранение готового MP4')
                if subtitle_temp.is_file():
                    subtitle_temp.replace(output.with_suffix('.srt'))
                    write_sidecar(output.with_suffix('.srt'),cues,design,caption_opts.get('censor_text'))
                self.repo.save_export(job['source_id'],job['id'],'timeline',output.stem,output)
                self.repo.save_plan(job['source_id'],opts,{'project':project,'mode':'multitrack_project',
                    'warnings':[],'metrics':{'track_count':len(project['tracks']),
                    'clip_count':sum(len(t['clips']) for t in project['tracks']),
                    'duration_seconds':project['duration'],'fps':project['fps']}})
                self._write_audit(output,{'type':'multitrack_project','project':project,'verified':audit,
                    'renderer':'FFmpeg filtergraph; GPU is used for interactive browser preview'})
                self.repo.update_job(job['id'],output_path=str(output),progress=99,
                                     message='Многодорожечный проект экспортирован и проверен')
            finally:
                temp.unlink(missing_ok=True)
                subtitle_temp.unlink(missing_ok=True)
                ass_temp.unlink(missing_ok=True)
                censor_temp.unlink(missing_ok=True)
                for item in text_overlay_files:
                    item['path'].unlink(missing_ok=True)
            return
        input_job_id=opts.get('input_job_id','')
        input_export_id=opts.get('input_export_id','')
        if input_export_id:
            artifact=self.repo.get_export(input_export_id)
            if not artifact or artifact['source_id']!=source['id']:raise ValueError('Экспорт для редактирования не найден.')
            video=Path(artifact['path'])
        elif input_job_id:
            parent=self.repo.get('jobs',input_job_id)
            if not parent or parent['source_id']!=source['id'] or parent['status']!='completed':
                raise ValueError('Файл-предшественник для таймлайна не найден.')
            video=Path(parent['output_path'])
        else:
            video=Path(source['local_path']) if source['local_path'] else None
        if video is None or not video.is_file():
            raise ValueError('Для локального таймлайна сначала скачайте фрагмент или импортируйте видео.')
        meta=probe_video(video)
        cfg=validate_timeline(opts,meta['duration'])
        scenes=cfg['clips']
        folder=Path(self.repo.settings['output_dir'])/'timelines'
        folder.mkdir(parents=True,exist_ok=True)
        output=folder/f'timeline_{job["id"]}.mp4'
        temp=folder/f'.timeline_{job["id"]}.partial.mp4'
        try:
            with tempfile.TemporaryDirectory(prefix='timeline_',dir=self.repo.root) as tmp:
                wd=Path(tmp);parts=[];durations=[]
                animated=any(c['transition'] in {'slideleft','wipeleft'} for c in scenes)
                any_fade=any(c['transition']=='fade' for c in scenes)
                if animated and len(scenes)>24:raise ValueError('Анимированные переходы ограничены 24 сценами.')
                for i,clip in enumerate(scenes):
                    if event.is_set() or self.stop.is_set():raise Cancelled()
                    part=wd/f'scene_{i:04}.mp4'
                    opts_local={'start':clip['start'],'end':clip['end'],
                                'aspect':cfg['aspect'],'framing':cfg['framing'],
                                'quality':cfg['quality'],'blur':clip['blur'],
                                'blur_keyframes':clip.get('blur_keyframes') or [],
                                'blur_strength':clip.get('blur_strength',18),
                                'mirror':bool(cfg.get('mirror') or clip.get('mirror')),
                                'scale':clip.get('scale',1.0),'position_x':clip.get('position_x',0.0),
                                'position_y':clip.get('position_y',0.0)}
                    if (clip['blur'] or clip.get('blur_keyframes') or opts_local['mirror'] or cfg['framing']=='blur_background' or
                        abs(opts_local['scale']-1.0)>.001 or abs(opts_local['position_x'])>.001 or abs(opts_local['position_y'])>.001):
                        cmd=edit_command(video,part,opts_local)
                    else:
                        cmd=render_command(str(video),str(part),clip,cfg['aspect'],cfg['framing'],
                                           cfg['quality'],has_audio=meta['audio'],smart_audio=False)
                    # For simple cut/fade-through-black, fades are applied INSIDE
                    # the segments to avoid graph memory scaling with scene count.
                    if not animated:
                        incoming=clip['transition_seconds'] if i>0 and clip['transition']=='fade' else 0.
                        outgoing=scenes[i+1]['transition_seconds'] if i+1<len(scenes) and scenes[i+1]['transition']=='fade' else 0.
                        if incoming or outgoing:
                            cmd=self._add_segment_fade(cmd,clip['end']-clip['start'],incoming,outgoing,meta['audio'])
                    self._run(cmd,job['id'],event,lambda line:None,f'Таймлайн: сцена {i+1}/{len(scenes)}')
                    info=probe_video(part)
                    if info['duration']<.8:raise RuntimeError(f'Пустая сцена {i+1}')
                    parts.append(part);durations.append(info['duration'])
                    self.repo.update_job(job['id'],progress=min(85,round(80*(i+1)/len(scenes))),
                                         message=f'Готово сцен {i+1}/{len(scenes)}')
                if len(parts)==1:
                    shutil.copyfile(parts[0],temp)
                elif animated:
                    cmd=xfade_command(parts,scenes,temp,durations,has_audio=meta['audio'],quality=cfg['quality'])
                    self._run(cmd,job['id'],event,lambda line:None,'Анимированные переходы')
                else:
                    manifest=wd/'scenes.txt';manifest.write_text(concat_manifest(parts),encoding='utf-8')
                    cmd=['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error','-f','concat',
                         '-safe','0','-i',str(manifest),'-c','copy','-movflags','+faststart',str(temp)]
                    self._run(cmd,job['id'],event,lambda line:None,'Сборка монтажной дорожки')
                actual_duration=timeline_total(scenes) if animated else sum(durations)
                audit=verify_mp4(temp,actual_duration,cfg['aspect'],meta['audio'],
                                 duration_tolerance=max(2,len(parts)*.25),sample_decode=True)
                if event.is_set():raise Cancelled()
                temp.replace(output)
                self.repo.save_export(source['id'],job['id'],'timeline','Монтажная дорожка',output)
                self.repo.save_plan(source['id'],opts,{'scenes':scenes,'mode':'manual_timeline',
                   'warnings':['Ручной монтаж не является автоматической AI-оценкой.'],
                   'metrics':{'selected_count':len(scenes),'duration_seconds':actual_duration}})
                self._write_audit(output,{'type':'timeline','scenes':scenes,'verified':audit,
                   'note':'Анимированные slide/wipe переходы используют xfade. Fade на больших дорожках — через чёрный кадр.'})
                self.repo.update_job(job['id'],output_path=str(output),progress=99)
        finally:temp.unlink(missing_ok=True)

    @staticmethod
    def _add_segment_fade(cmd: list[str], duration: float, fade_in: float,
                          fade_out: float, has_audio: bool) -> list[str]:
        """Fade video AND audio at joins, including filtered blur segments."""
        effects=[]
        if fade_in:effects.append(f'fade=t=in:st=0:d={fade_in:.3f}')
        if fade_out:effects.append(f'fade=t=out:st={max(0,duration-fade_out):.3f}:d={fade_out:.3f}')
        if '-filter_complex' in cmd:
            idx=cmd.index('-filter_complex')+1
            cmd[idx]=cmd[idx].replace('[v]','[pre_fade]')+';[pre_fade]'+','.join(effects)+'[v]'
        elif '-vf' in cmd:
            idx=cmd.index('-vf')+1;cmd[idx]+=','+','.join(effects)
        if has_audio:
            aud=[]
            if fade_in:aud.append(f'afade=t=in:st=0:d={fade_in:.3f}')
            if fade_out:aud.append(f'afade=t=out:st={max(0,duration-fade_out):.3f}:d={fade_out:.3f}')
            if '-af' in cmd:
                idx=cmd.index('-af')+1;cmd[idx]+=','+','.join(aud)
            else:
                index=cmd.index('-movflags') if '-movflags' in cmd else len(cmd)-1
                cmd[index:index]=['-af',','.join(aud)]
        return cmd

    def _sample(self, job: dict, event: threading.Event):
        source = self.repo.get('sources', job['source_id'])
        if not source: raise RuntimeError('Исходник удалён.')
        source_path = Path(source['local_path'])
        if not source_path.is_file(): raise RuntimeError('Исходный видеофайл отсутствует на диске.')
        if not shutil.which('ffmpeg'): raise RuntimeError('Не установлен FFmpeg (добавьте в PATH).')
        opts = json.loads(job['options'])
        start = float(opts.get('start_seconds', 0))
        length = int(opts.get('duration_seconds', 30))
        if source['duration'] and start >= source['duration']:
            raise ValueError('Время начала превышает длительность видео.')
        fmt = opts.get('aspect', '16:9')
        framing = opts.get('framing', 'contain')
        quality = opts.get('quality', 'balanced')
        outdir = Path(self.repo.settings['output_dir'])
        outdir.mkdir(parents=True, exist_ok=True)
        label = re.sub(r'[^\w\-]+', '_', source['name'], flags=re.UNICODE).strip('_')[:48] or 'video'
        dest = outdir / f'{label}_sample_{fmt.replace(":", "x")}_{job["id"]}.mp4'
        temp = outdir / f'.{job["id"]}.partial.mp4'
        cmd = make_sample_command(str(source_path), str(temp), start, length, fmt, framing, quality)
        def percent(line):
            if not line.startswith('out_time='): return None
            try:
                hh, mm, ss = line.split('=', 1)[1].split(':')
                seconds = int(hh)*3600 + int(mm)*60 + float(ss)
                return (seconds/length)*100
            except (ValueError, IndexError): return None
        try:
            self._run(cmd, job['id'], event, percent, 'Тестовый экспорт')
            if not temp.is_file() or temp.stat().st_size == 0:
                raise RuntimeError('FFmpeg не создал выходной видеофайл.')
            temp.replace(dest)
            self.repo.update_job(job['id'], output_path=str(dest))
        finally:
            if temp.exists():
                try: temp.unlink()
                except OSError: pass


    def _analyze(self, job: dict, event: threading.Event):
        source=self.repo.get('sources',job['source_id'])
        if not source or not Path(source['local_path']).is_file():raise RuntimeError('Исходник недоступен.')
        if not source['duration']:
            metadata=probe_video(Path(source['local_path']))
            self.repo.update_source(source['id'],duration=metadata['duration'])
            source=self.repo.get('sources',source['id'])
        opts=json.loads(job['options'])
        # 8.1 defaults to the event-anchored engine and balanced, fast first-pass ASR.
        # Full-quality Whisper remains selectable by passing fast_asr=False.
        opts.setdefault('episode_revision',EPISODE_REVISION)
        opts.setdefault('analysis_profile','balanced')
        opts.setdefault('fast_asr',opts.get('analysis_profile')!='quality')
        opts.setdefault('llm_candidate_budget',12)
        if opts.get('analysis_profile') not in {'balanced','quality'}:raise ValueError('Неизвестный профиль анализа.')
        fast_asr=bool(opts.get('fast_asr'))
        digest_mode=opts.get('long_mode')=='digest'
        backend=opts.get('backend','speech')
        if backend not in {'audio','speech','ollama','visual','multimodal','vision_ollama'}: raise ValueError('Недопустимый режим анализа.')
        scale = .70 if job['kind']=='local_auto' and opts.get('production') else 1.
        def update(progress, message):
            value=opts.get('_progress_base',0)+progress*opts['_progress_span']/100 if '_progress_span' in opts else progress*scale
            self.repo.update_job(job['id'],progress=int(value),message=message)
        model=opts.get('whisper_model','base')
        language=opts.get('language','auto')
        minimum=opts.get('min_seconds',25)
        maximum=opts.get('max_seconds',90)
        limit=opts.get('limit',40)
        if type(minimum) is not int or type(maximum) is not int or not 3<=minimum<=maximum<=600:
            raise ValueError('Минимальная/максимальная длина: от 3 до 600 секунд.')
        if type(limit) is not int or not 1<=limit<=200:raise ValueError('Количество кандидатов: от 1 до 200.')
        def cancelled():return event.is_set() or self.stop.is_set()
        video=Path(source['local_path'])
        meta=probe_video(video)
        source={**source,**meta}
        self.repo.update_source(source['id'],duration=meta['duration'],width=meta['width'],height=meta['height'],audio=int(meta['audio']),
                                fps_num=meta.get('fps_num',30),fps_den=meta.get('fps_den',1),size=meta['size'])
        start,end=scan_option_range(opts,meta['duration'])
        length=end-start
        limited=bool(start or end<meta['duration']-.001)
        sparse=bool(opts.get('sparse_visual'))
        bounds={'start':start,'end':end} if limited else {}
        needs_video = backend in {'visual','multimodal','vision_ollama'} or bool(opts.get('hybrid_visual'))
        needs_speech = backend in {'speech','ollama','multimodal','vision_ollama'}
        if not meta['audio'] and not needs_video:
            raise RuntimeError('У исходника нет звуковой дорожки. Выберите «Видеоряд».')
        interval=opts.get('frame_interval',3)
        if type(interval) not in (int,float) or not 1<=interval<=15:
            raise ValueError('Интервал кадров должен быть 1–15 секунд.')
        vision_limit=opts.get('vision_limit',10)
        if type(vision_limit) is not int or not 1<=vision_limit<=30:
            raise ValueError('ИИ-проверок должно быть 1–30.')
        episode_mode=opts.get('episode_revision') in (2, 3, 5, 6, 7, 8, 9, 10, EPISODE_REVISION)
        if sparse and opts.get('requested_analysis')=='auto' and not digest_mode and length<=180:
            # A long GOP can hide every short visual event. Bound full decoding
            # to short inputs and keep the inexpensive scan on long streams.
            interval,sparse=1,False
        existing_words=[]
        if opts.get('transcript_mode')=='existing' or (opts.get('short_subtitles') and not needs_speech):
            from .production import local_text
            existing_words=clip_rows(local_text(self.repo,source),start,end,offset=start)
            if not existing_words and opts.get('transcript_mode')=='existing':raise ValueError('Готовая расшифровка или SRT отсутствует.')
        scan_path=None;cache=None;pcm_path=None
        digest_stats={};visual_samples=[];levels=[];visual_warning=''
        stream_asr=bool(episode_mode and opts.get('production') and needs_speech and meta['audio'])
        align_scan=bool(stream_asr and not digest_mode and opts.get('short_count') and
                        self._needs_word_timing(opts,length))
        from .analysis_cache import source_identity,whisper_identity
        features=self._features(opts);identity=source_identity(source);speech_id=whisper_identity(model) if needs_speech else None
        speech_identity={'source':identity,'model':speech_id} if identity and speech_id else None
        raw_range={'range':[start,end]}
        audio_key=features.key('local_audio_levels',identity,{**raw_range,'algorithm':'rms8k-v1'})
        stream_key=features.key('local_pcm_asr',speech_identity,{**raw_range,'language':language,'chunk':180 if digest_mode else 120,
                    'startup':15,'fast_asr':fast_asr,'digest':digest_mode,'algorithm':'pcm-v2',
                    **({'word_timestamps':True} if align_scan else {})})
        text_key=features.key('local_asr_segments',speech_identity,{**raw_range,'language':language,'limited_pcm':limited,'fast':fast_asr,'algorithm':'asr-v2'})
        def visual_key(every,keyframes):
            return features.key('local_visual_frames',identity,{**raw_range,'interval':every,'keyframes':bool(keyframes),'algorithm':'gray96-v2'})
        def visual_feature(every,keyframes,compute):
            key=visual_key(every,keyframes)
            cached=features.get(key)
            if isinstance(cached,list):
                self.repo.update_job(job['id'],message=f'Видеосигналы из кеша · {len(cached)} кадров')
                return cached
            value=compute()
            if not cancelled():features.put(key,value)
            return value
        if episode_mode:
            stat=video.stat()
            signature={'revision':EPISODE_REVISION,'file':str(video.resolve()),'size':stat.st_size,
                       'mtime_ns':stat.st_mtime_ns,'duration':meta['duration'],'backend':backend,
                       'genre':opts.get('genre',source['genre']),'whisper':model,'language':language,
                       'interval':interval,'range':[start,end],'sparse':sparse,'minimum':minimum,'maximum':maximum,'limit':limit,
                       'analysis_profile':opts.get('analysis_profile'),'fast_asr':fast_asr,
                       'existing_text_hash':hashlib.sha256(json.dumps(existing_words,ensure_ascii=False).encode()).hexdigest() if existing_words else ''}
            if align_scan:signature['word_timestamps']=True
            if needs_speech:signature['whisper_identity']=speech_id
            if identity:signature['file_identity']=identity
            if digest_mode:signature['digest_audio_revision']=1
            if opts.get('sparse_with_audio'):signature['sparse_with_audio']=True
            if opts.get('hybrid_visual'):signature['hybrid_visual']=True
            multimodal=context_for(getattr(self,'live_scout',None),source,opts) if not digest_mode else {}
            if multimodal:signature['multimodal']=multimodal
            if stream_asr:signature['pcm_stream_revision']=2;signature['fast_asr']=fast_asr
            key=hashlib.sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest()[:20]
            scan_path=self.repo.root/'local_episode_cache'/f'{source["id"]}_{key}.json'
            pcm_path=scan_path.with_suffix('.pcm.json')
            if opts.get('refresh_analysis'):
                if cancelled():raise Cancelled()
                scan_path.unlink(missing_ok=True)
                pcm_path.unlink(missing_ok=True)
                opts['refresh_analysis']=False
                if not opts.get('_nested_scan'):self.repo.update_job(job['id'],options=json.dumps(opts,ensure_ascii=False))
            else:
                try:
                    loaded=json.loads(scan_path.read_text(encoding='utf-8'))
                    if loaded.get('signature')==signature and isinstance(loaded.get('candidates'),list):cache=loaded
                except (OSError,TypeError,ValueError):pass
        if cache is not None:
            candidates=cache['candidates'];words=cache['words'];detected=cache['detected']
            if digest_mode:
                levels=cache.get('levels',[]);visual_samples=cache.get('visual',[]);digest_stats=cache.get('digest_stats',{});visual_warning=cache.get('visual_warning','')
            update(progress=85,message=f'Повторно использован анализ: {len(candidates)} эпизодов. Повторного декодирования нет.')
        else:
            update(progress=5,message='Извлечение сигналов аудио')
            words=list(existing_words)
            detected='existing_subtitles' if words else 'not_detected'
            frames_ready=None
            if stream_asr:
                from .fast_scan import StreamSource
                # Only timestamps/text/RMS are retained, not decoded PCM.
                cursor=start;absolute_words=[];levels=[]
                raw=features.get(stream_key)
                if isinstance(raw,dict) and isinstance(raw.get('words'),list) and isinstance(raw.get('levels'),list):
                    cursor=end;absolute_words=raw['words'];levels=raw['levels'];digest_stats=dict(raw.get('digest_stats') or {})
                    update(progress=57,message='Речь и уровни звука из общего кеша')
                try:
                    saved=json.loads(pcm_path.read_text(encoding='utf-8')) if cursor<end-.25 else {}
                    if saved.get('signature')==signature and start<=float(saved['cursor'])<=end+.001:
                        cursor=float(saved['cursor'])
                        absolute_words=list(saved['words']);levels=list(saved['levels']);digest_stats=dict(saved.get('digest_stats') or {})
                except (OSError,ValueError,TypeError,KeyError):
                    if cursor<end-.25:cursor=start;absolute_words=[];levels=[]
                def audio_commit(index,until,scenes,rows,stats):
                    nonlocal cursor
                    if cancelled():raise Cancelled()
                    absolute_words.extend(rows);levels.extend(stats.get('audio_levels_dbfs') or [])
                    if stats.get('voice_chunk_s') and hasattr(self,'_production_timings'):
                        totals=self._production_timings
                        totals['voice_s']=round(totals.get('voice_s',0.)+stats['voice_chunk_s'],5)
                    if digest_mode:
                        metrics=stats.get('digest_audio') or {}
                        for key in ('vad_speech_seconds','asr_windows','asr_skipped_seconds'):
                            digest_stats[key]=digest_stats.get(key,0)+(metrics.get(key) or 0)
                        digest_stats['unverified_vad_blocks']=digest_stats.get('unverified_vad_blocks',0)+int(metrics.get('vad_speech_seconds') is None)
                        digest_stats['batch_blocks']=digest_stats.get('batch_blocks',0)+int(metrics.get('asr_mode')=='vad_batch' and bool(rows))
                    atomic_write_json(pcm_path,{'signature':signature,'cursor':until,
                        'words':absolute_words,'levels':levels,'digest_stats':digest_stats},compact=True)
                    cursor=until
                    update(progress=min(57,5+52*(cursor-start)/max(1,length)),
                           message=f'Локальный звук + Whisper: {(cursor-start)/60:.1f}/{length/60:.1f} мин · {stats["speed_x"]:.1f}×')
                def scan_audio():
                    scan_pcm_source_isolated(StreamSource(str(video),end,source['name'],{},None,'local'),
                        seconds_per_chunk=180 if digest_mode else 120,model_name=model,language=language,speech=True,
                        cancelled=cancelled,on_chunk=audio_commit,start_seconds=cursor,
                        genre=opts.get('genre',source['genre']),min_seconds=minimum,max_seconds=maximum,
                        on_process=self._register_fast_process,stall_timeout=40,startup_timeout=30,
                        startup_chunk_seconds=15,prefetch_seconds=120,build_scenes=False,
                        fast_asr=fast_asr,digest_audio=digest_mode,word_timestamps=align_scan,analyze_voice=not digest_mode,
                        on_status=lambda msg:self.repo.update_job(job['id'],message=msg))
                    if cursor<end-.25:raise RuntimeError('Локальный аудиоанализ прервался; сохранённые блоки доступны при повторном запуске.')
                if cursor<end-.25:
                    parallel=(needs_video and not sparse and not digest_mode and length<=180 and
                              job['kind']=='local_auto' and opts.get('requested_analysis')=='auto' and
                              not opts.get('_nested_scan') and (os.cpu_count() or 1)>=4)
                    if parallel:
                        # Cache reads/writes and progress remain on the job thread.
                        key=visual_key(interval,False)
                        cached=features.get(key)
                        if isinstance(cached,list):
                            frames_ready=cached
                            scan_audio()
                        else:
                            update(progress=5,message='Параллельный анализ речи и видеокадров')
                            frames_ready=_scan_local_av(scan_audio,video,cancelled,interval,bounds)
                            if not cancelled():features.put(key,frames_ready)
                    else:scan_audio()
                if raw is None and not cancelled():features.put(stream_key,{'words':absolute_words,'levels':levels,'digest_stats':digest_stats})
                words=clip_rows(absolute_words,start,end,offset=start)
                detected=language
            else:
                if meta['audio'] and (not sparse or opts.get('sparse_with_audio')):
                    value=features.get(audio_key)
                    if isinstance(value,list):levels=value;update(progress=19,message='Уровни звука из общего кеша')
                    else:
                        levels=audio_loudness(video,cancelled,progress=lambda sec:update(progress=min(19,5+14*sec/max(1,length)),
                            message=f'Аудио: {int(sec)} / {length:.0f} сек'),**bounds)
                        if not cancelled():features.put(audio_key,levels)
            if cancelled():raise Cancelled()
            visual_samples=[]
            if digest_mode and (opts.get('genre')!='talk' or opts.get('hybrid_visual')):
                update(progress=58,message='Выжимка: лёгкий анализ ключевых кадров')
                try:
                    visual_samples=visual_feature(15,True,lambda:scan_frames(video,cancelled,15,keyframes=True,**bounds,
                        on_sample=lambda n:self.repo.update_job(job['id'],message=f'Выжимка: {n} ключевых кадров')))
                except InterruptedError:raise
                except Exception:
                    visual_warning='Ключевые кадры недоступны; игровые события без речи не включались без видеосигнала.'
            elif frames_ready is not None:
                visual_samples=frames_ready
            elif needs_video:
                floor,ceiling=(57,84) if stream_asr else (20,55)
                update(progress=floor,message='Эксперимент: декодирую только ключевые кадры' if sparse else 'Сканирование реальных кадров')
                visual_samples=visual_feature(interval,sparse,lambda:scan_frames(video,cancelled,interval,
                    lambda sec:update(progress=min(ceiling,floor+int((ceiling-floor)*sec/max(1,length))),
                                                      message=f'Видеокадры: {int(sec)} сек'), **bounds, keyframes=sparse,
                    on_sample=lambda count:self.repo.update_job(job['id'],message=f'Поиск моментов · обработано кадров: {count}')))
                if sparse and opts.get('requested_analysis')=='auto' and levels:
                    from .vision import refine_sparse_frames
                    visual_samples=refine_sparse_frames(video,cancelled,visual_samples,levels,start,length,
                        status=lambda msg:self.repo.update_job(job['id'],message=msg))
            update(progress=84 if stream_asr else 55,message=f'Видеозамеров: {len(visual_samples)}; звуковых окон: {len(levels)}')
            if needs_speech and meta['audio'] and not stream_asr:
                update(progress=56,message='Распознавание речи через faster-whisper · авто CPU/CUDA')
                def recognise(path):
                    return transcribe(path,model,language,cancelled,
                        lambda sec:update(progress=min(84,56+int(28*sec/max(1,length))),
                                          message=f'Распознано до {int(sec)} сек от начала отрезка'),
                        fast=fast_asr)
                raw_text=features.get(text_key)
                if isinstance(raw_text,dict) and isinstance(raw_text.get('words'),list):
                    words,detected=raw_text['words'],raw_text.get('detected',language)
                    update(progress=84,message='Речь из общего кеша')
                elif limited:
                    with tempfile.TemporaryDirectory(prefix='range_audio_',dir=self.repo.root) as td:
                        wav=Path(td)/'range.wav'
                        self._run(['ffmpeg','-hide_banner','-nostdin','-loglevel','error','-y','-ss',str(start),
                            '-i',str(video),'-t',str(length),'-vn','-ar','16000','-ac','1',str(wav)],
                            job['id'],event,lambda _:None,'Читаю аудио выбранного отрезка')
                        words,detected=recognise(wav)
                else:
                    words,detected=recognise(video)
                if raw_text is None and not cancelled():features.put(text_key,{'words':words,'detected':detected})
            if cancelled():raise Cancelled()
            update(progress=85,message='Объединение речи, звука и видеосигналов')
            builder=episode_candidates if episode_mode else create_candidates
            if digest_mode:
                from .stream_digest import build_units
                candidates=[{**c,'signals':{'conversation':c['conversation']}} for c in build_units(words,0,length)[0]]
            else:
                candidates=builder(length,levels,words,opts.get('genre',source['genre']),
                                   minimum,maximum,limit,visual_samples=visual_samples,
                                   **({'multimodal':multimodal,'time_origin':start} if episode_mode else {}))
            if words and not opts.get('episode_revision'):
                candidates,_=correlate_takes(candidates,words,length or len(levels),
                                              max_scene_s=min(600.,maximum))
                candidates=candidates[:limit]
            if start:
                candidates=[{**c,'start':round(c['start']+start,3),'end':round(c['end']+start,3)} for c in candidates]
                from .remote import absolute_rows
                words=absolute_rows(words,start)
            if scan_path and not cancelled():
                atomic_write_json(scan_path,{'signature':signature,'candidates':candidates,'words':words,'detected':detected,**({'levels':levels,'visual':visual_samples,'digest_stats':digest_stats,'visual_warning':visual_warning} if digest_mode else {})},compact=True)
                if pcm_path is not None:pcm_path.unlink(missing_ok=True)
        result_mode=('visual_keyframes_experimental' if sparse else 'av_heuristic' if needs_video else
                     ('speech_heuristic' if needs_speech and words else 'audio_only'))
        if (backend=='ollama' or (opts.get('review_ollama',False) and (needs_speech or existing_words))) and candidates:
            update(progress=89,message='Оценка текста через локальную Ollama')
            if episode_mode:
                candidates=semantic_shortlist(candidates,source['duration'],budget=normalize_semantic_budget(opts.get('llm_candidate_budget')))
            candidates=self._semantic_rank(attach_neighbor_context(candidates,words) if episode_mode else candidates,opts.get('ollama_model','qwen2.5:3b'),event,opts.get('editorial_brief',''),long_form=bool(opts.get('production') and opts.get('include_long') and not opts.get('short_count')))
            result_mode='ollama_reviewed' if all(c.get('mode')=='ollama_reviewed' for c in candidates) else 'mixed_review'
        if backend=='vision_ollama' and candidates:
            update(progress=90,message='Проверка реальных кадров визуальной моделью')
            self._need_ollama(opts.get('vision_model','llava:7b'),event)
            candidates=vision_review(video,candidates,opts.get('vision_model','llava:7b'),cancelled,
                                     limit=vision_limit,
                                     progress=lambda n,total:update(progress=min(98,90+int(8*n/total)),
                                                               message=f'Проверено сцен: {n}/{total}'),status=self._ollama_status)
            result_mode='partial_vision_review'
        if cancelled():raise Cancelled()
        assigned=self.repo.save_analysis(source['id'],candidates,words,result_mode,detected,model if words else 'no_asr',
                                merge_existing=limited,replace_range=(start,end) if limited else None,
                                preserve_transcripts=not needs_speech and not existing_words)
        if needs_speech or existing_words:
            self.repo.save_monologues(source['id'],discover_monologues(words,source['duration']) if words else [],
                                      replace_range=(start,end) if limited else None)
        update(progress=99,
                             message=f'Найдено {len(candidates)} кандидатов; режим {result_mode}')
        if digest_mode:
            decisions=self.repo.review_decisions(source['id'])
            allowed=[c for c,ident in zip(candidates,assigned) if decisions.get(('highlight',ident),{}).get('decision')!='rejected' and (not opts.get('approved_only') or decisions.get(('highlight',ident),{}).get('decision')=='approved')]
            return {'levels':levels,'visual':visual_samples,'digest_stats':digest_stats,'visual_warning':visual_warning,'allowed_units':allowed}
        return {'meta':meta,'alignment':words if align_scan else None}

    @staticmethod
    def _time_progress(line: str, length: float):
        if not line.startswith('out_time='):return None
        try:
            hh,mm,ss=line.split('=',1)[1].split(':')
            return 100*(int(hh)*3600+int(mm)*60+float(ss))/max(1,length)
        except (ValueError,IndexError):return None

    def _plan_options(self, opts: dict) -> dict:
        target=opts.get('target_minutes',30)
        threshold=opts.get('min_score',30)
        if type(target) not in {float,int} or not 1 <= target <= 240:
            raise ValueError('Длительность компиляции должна быть от 1 до 240 минут.')
        if type(threshold) not in {float,int} or not 0 <= threshold <= 100:
            raise ValueError('Порог оценки должен быть от 0 до 100.')
        if opts.get('order','chronological') not in {'chronological','ranked'}:
            raise ValueError('Некорректный порядок эпизодов.')
        if type(opts.get('max_scenes',100)) is not int or not 1 <= opts.get('max_scenes',100) <= 200:
            raise ValueError('Ограничение количества эпизодов: 1–200.')
        if opts.get('factory_mode','classic') not in {'classic','reverse'}:
            raise ValueError('Неизвестный режим отбора сцен.')
        if opts.get('assembly_mode','legacy') not in {'legacy','auto'}:
            raise ValueError('Неизвестный режим сборки.')
        if type(opts.get('ollama_review',False)) is not bool:
            raise ValueError('Неправильный параметр Ollama review.')
        return opts

    def _create_plan(self, source: dict, opts: dict, event: threading.Event) -> dict:
        opts=self._plan_options(opts)
        interval=scan_option_range(opts,source['duration']) if opts.get('production') else None
        clips=self.repo.curated_highlights(source['id'],only_approved=bool(opts.get('approved_only',False)),interval=interval)
        if not clips:raise ValueError('Нет найденных моментов в заданном диапазоне. Сначала запустите анализ.')
        planner=build_episode_plan if opts.get('episode_revision') in (2, 5, 6, 7, 8, 9, 10, EPISODE_REVISION) else (build_factory_plan if opts.get('factory_mode')=='reverse' else build_plan)
        a,b=interval or (0.,source['duration'])
        plan=ranged_plan(planner,clips,self.repo.transcripts(source['id']),a,b,
                         target_seconds=float(opts.get('target_minutes',30))*60,
                         min_score=float(opts.get('min_score',30)),
                         order=opts.get('order','chronological'),genre=opts.get('genre',source['genre']),
                         max_scenes=opts.get('max_scenes',100))
        if opts.get('ollama_review',False) and plan['scenes']:
            plan=self._semantic_screen(plan,opts.get('ollama_model','qwen2.5:3b'),event)
        if not plan['scenes']: raise ValueError('После отбора достойных сцен не осталось. Уменьшите порог или увеличьте длительность.')
        return plan

    def _director(self, job: dict, event: threading.Event):
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        self.repo.update_job(job['id'],progress=12,message='Формирование монтажного плана')
        plan=self._create_plan(source,opts,event)
        if event.is_set():raise Cancelled()
        ident=self.repo.save_plan(source['id'],opts,plan)
        self.repo.update_job(job['id'],progress=99,message=f'План сохранён: {len(plan["scenes"])} сцен, {plan["metrics"]["duration_seconds"]:.1f} сек; ID {ident}')

    def _export_scene(self, job: dict, event: threading.Event, source: dict,
                      scene: dict, target: Path, opts: dict, message='Экспорт') -> dict:
        fmt=opts.get('aspect','16:9')
        has_audio=probe_video(Path(source['local_path']))['audio']
        cmd=render_command(source['local_path'],str(target),scene,fmt,
                           opts.get('framing','contain'),opts.get('quality','balanced'),
                           has_audio=has_audio,smart_audio=opts.get('smart_audio',True),resolution=opts.get('resolution',720))
        duration=scene['end']-scene['start']
        def export_progress(line):
            value=self._time_progress(line,duration)
            if value is None:return None
            if '_progress_from' in opts:
                return opts['_progress_from']+(opts['_progress_to']-opts['_progress_from'])*min(100.,max(0.,value))/100
            return value
        self._run(cmd,job['id'],event,export_progress,message)
        return verify_mp4(target,duration,fmt,has_audio,sample_decode=True,expected_fps=(30,1),
                          expected_audio_range=(0.0,duration) if has_audio else None,resolution=opts.get('resolution',720))

    def _highlight(self, job: dict, event: threading.Event):
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        clip=self.repo.highlight(str(opts.get('highlight_id','')))
        if not clip or clip['source_id']!=source['id']:
            raise ValueError('Выбранный момент не найден в анализе этого видео.')
        decision=self.repo.review_decisions(source['id']).get(('highlight',clip['id']),{}).get('decision')
        if decision=='rejected':raise ValueError('Эпизод отклонён редактором. Сначала измените решение.')
        outdir=Path(self.repo.settings['output_dir']);outdir.mkdir(parents=True,exist_ok=True)
        temp=outdir/f'.{job["id"]}.partial.mp4'
        name=re.sub(r'[^\w-]+','_',source['name']).strip('_')[:40] or 'clip'
        aspect=opts.get('aspect','16:9')
        dest=outdir/f'{name}_highlight_{job["id"]}_{aspect.replace(":","x")}.mp4'
        try:
            audit=self._export_scene(job,event,source,clip,temp,opts,'Экспорт момента')
            if event.is_set():raise Cancelled()
            temp.replace(dest)
            self._write_audit(dest,{'type':'highlight','source_id':source['id'],
                          'scene':{'start':clip['start'],'end':clip['end'],'score':clip['score']},
                          'technical':audit,'semantic_review':'not_verified'})
            self.repo.update_job(job['id'],output_path=str(dest))
        finally:temp.unlink(missing_ok=True)

    @staticmethod
    def _write_audit(target: Path, result: dict):
        from .core import atomic_write_json
        atomic_write_json(target.with_suffix('.report.json'),result)

    def _render_compilation(self, job:dict, event:threading.Event, source:dict,
                            opts:dict, plan:dict, dest:Path, phase_start:int=0,
                            phase_range:int=95) -> dict:
        scenes=plan['scenes']
        if not scenes:raise ValueError('В плане нет сцен.')
        fmt=opts.get('aspect','16:9')
        resolution=opts.get('resolution',720)
        meta=probe_video(Path(source['local_path']));has_audio=meta['audio']
        picture=opts if opts.get('production') else None
        source_size=(meta['width'],meta['height'])
        total=sum(c['end']-c['start'] for c in scenes)
        optimize_long=max(total,float(plan.get('metrics',{}).get('target_seconds',0)))>=1200
        outdir=dest.parent
        temp=outdir/f'.{job["id"]}.partial.mp4'
        audits=[]
        fast_error=None
        try:
            with tempfile.TemporaryDirectory(prefix='clipper_',dir=outdir) as directory:
                wd=Path(directory)
                if opts.get('assembly_mode','legacy')=='auto':
                    try:
                        manifest=wd/'factory.ffconcat'
                        manifest.write_text(manifest_text([(Path(source['local_path']),c['start'],c['end']) for c in scenes]),encoding='utf-8')
                        self._run(onepass_command(manifest,temp,fmt,opts.get('framing','contain'),
                            opts.get('quality','fast'),has_audio=has_audio,resolution=resolution,picture=picture,source_size=source_size,duration=total),job['id'],event,
                            lambda line:(None if self._time_progress(line,total) is None else phase_start+phase_range*.92*min(100,self._time_progress(line,total))/100),'Сборка одним проходом')
                        technical=verify_mp4(temp,total,fmt,has_audio,
                            duration_tolerance=max(.55,len(scenes)*.06),sample_decode=True,resolution=resolution,strict_av=optimize_long)
                        joins=verify_join_decoding(temp,[c['end']-c['start'] for c in scenes]) if len(scenes)>1 else None
                        if event.is_set() or self.stop.is_set():raise Cancelled()
                        temp.replace(dest)
                        audit={'type':'compilation','source_id':source['id'],
                               'editorial_mode':plan['mode'],'plan_metrics':plan['metrics'],
                               'warnings':plan['warnings'],'assembly':'onepass_concatdec_select',
                               'join_integrity':joins,'individual_segments_checked':0,
                               'technical':technical,'semantic_review':'not_verified'}
                        self._write_audit(dest,audit)
                        return audit
                    except Cancelled:raise
                    except Exception as exc:
                        fast_error=str(exc)[:350]
                        temp.unlink(missing_ok=True)
                rendered_seconds=0.
                for idx,clip in enumerate(scenes):
                    if event.is_set() or self.stop.is_set():raise Cancelled()
                    part=wd/f'scene_{idx:04}.mp4'
                    cmd=render_command(source['local_path'],str(part),clip,fmt,
                                       opts.get('framing','contain'),opts.get('quality','balanced'),
                                       has_audio=has_audio,smart_audio=opts.get('smart_audio',True),resolution=resolution,picture=picture,source_size=source_size)
                    seconds=clip['end']-clip['start']
                    def piece_progress(line):
                        p=self._time_progress(line,seconds)
                        return None if p is None else phase_start+phase_range*.9*(rendered_seconds+seconds*min(100,max(0,p))/100)/max(1,total)
                    if optimize_long:
                        self._long_render(cmd,job,event,meta,source['local_path'],clip['start'],f'Монтаж {idx+1}/{len(scenes)}',piece_progress)
                    else:self._run(cmd,job['id'],event,lambda line:None,f'Монтаж {idx+1}/{len(scenes)}')
                    audits.append(verify_mp4(part,seconds,fmt,has_audio,resolution=resolution,strict_av=optimize_long))
                    rendered_seconds+=seconds
                    self.repo.update_job(job['id'],progress=min(99,phase_start+int(phase_range*.9*rendered_seconds/max(1,total))),
                                         message=f'Смонтировано сцен: {idx+1}/{len(scenes)}')
                manifest=wd/'scenes.txt'
                manifest.write_text(''.join(f"file 'scene_{i:04}.mp4'\n" for i in range(len(scenes))),encoding='utf-8')
                cmd=['ffmpeg','-hide_banner','-nostdin','-y','-loglevel','error','-f','concat',
                     '-safe','1','-i',str(manifest),'-c','copy','-movflags','+faststart',str(temp)]
                self._run(cmd,job['id'],event,lambda line:None,'Финальная сборка')
                final=verify_mp4(temp,total,fmt,has_audio,duration_tolerance=max(2.,len(scenes)*.10),sample_decode=True,resolution=resolution,strict_av=optimize_long)
                joins=verify_join_decoding(temp,[a['duration'] for a in audits]) if optimize_long and len(audits)>1 else None
                if event.is_set() or self.stop.is_set():raise Cancelled()
                temp.replace(dest)
                audit={'type':'compilation','source_id':source['id'],
                       'editorial_mode':plan['mode'],'plan_metrics':plan['metrics'],
                       'warnings':plan['warnings'],'scenes':[
                         {'start':c['start'],'end':c['end'],'score':c['score'],
                          'title':c.get('title',''),'mode':c.get('mode','')} for c in scenes],
                       'individual_segments_checked':len(audits),'technical':final,'join_integrity':joins,
                       'assembly':'legacy_fallback' if fast_error else 'legacy',
                       'fast_assembly_error':fast_error,
                       'semantic_review':'text_only' if plan['mode']=='ollama_text_screen' else 'not_verified'}
                self._write_audit(dest,audit)
                return audit
        finally:temp.unlink(missing_ok=True)

    def _compilation(self, job: dict, event: threading.Event):
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        self.repo.update_job(job['id'],progress=2,message='Планирование сцен')
        plan=self._create_plan(source,opts,event)
        if event.is_set():raise Cancelled()
        self.repo.save_plan(source['id'],opts,plan)
        outdir=Path(self.repo.settings['output_dir']);outdir.mkdir(parents=True,exist_ok=True)
        name=re.sub(r'[^\w-]+','_',source['name']).strip('_')[:40] or 'compilation'
        dest=outdir/f'{name}_bestof_{len(plan["scenes"])}scenes_{job["id"]}_{opts.get("aspect","16:9").replace(":","x")}.mp4'
        self._render_compilation(job,event,source,opts,plan,dest)
        self.repo.update_job(job['id'],output_path=str(dest),progress=99)

    def _batch(self,job:dict,event:threading.Event,*,analysis=None):
        analysis=analysis or {}
        source=self.repo.get('sources',job['source_id'])
        opts=json.loads(job['options'])
        count=opts.get('short_count',5)
        limit=MAX_SHORTS if opts.get('production') else 20
        if type(count) is not int or not 0 <= count <= limit:
            raise ValueError(f'Количество коротких роликов: 0–{limit}.')
        if count == 0 and not opts.get('include_long',True):
            raise ValueError('Не выбраны выходные файлы.')
        plan={'scenes':[],'metrics':{'selected_count':0,'duration_seconds':0},'mode':'short_only','warnings':[]}
        if opts.get('include_long',True):
            try:plan=self._create_plan(source,opts,event)
            except ValueError as exc:
                if not (opts.get('production') and count):raise
                plan['warnings'].append(str(exc))

        if event.is_set():raise Cancelled()
        if plan['scenes']: self.repo.save_plan(source['id'],opts,plan)
        outdir=Path(self.repo.settings['output_dir'])
        folder=outdir/f'batch_{job["id"]}'
        folder.mkdir(parents=True,exist_ok=True)
        shorts=[];outputs=[]
        is_production=bool(opts.get('production'))
        short_from=70 if is_production else 0
        short_to=(82 if opts.get('include_long') else 96) if is_production else 60
        try:
            min_s,max_s,threshold=float(opts.get('short_min_seconds',3)),float(opts.get('short_max_seconds',90)),float(opts.get('min_score',30))
            a,b=scan_option_range(opts,source['duration']) if is_production else (0,source['duration'])
            pool=self.repo.curated_highlights(source['id'],only_approved=bool(opts.get('approved_only',False)),interval=(a,b) if is_production else None)
            speech=(analysis.get('alignment') or self.repo.transcripts(source['id'])) if is_production else []
            if opts.get('episode_revision') in (2, 5, 6, 7, 8, 9, 10, EPISODE_REVISION) and is_production:
                scene_choices,short_metrics=self._select_production_shorts(pool,speech,a,b,count,min_s,max_s,threshold,opts,event)
                if short_metrics:plan['metrics']['short_selection']=short_metrics
            else:
                short_metrics={}
                scene_choices=ranged_shorts(pool,count,min_s,max_s,threshold,a,b,self.repo.transcripts(source['id']),combine=bool(opts.get('combine_shorts',False))) if opts.get('episode_revision') in (2, 5, 6, 7, 8, 9, 10, EPISODE_REVISION) else short_candidates(pool,count,min_s,max_s,threshold)
            if is_production:self._production_selection(job,source,plan,scene_choices,len(pool))
            if is_production and scene_choices:
                path=Path(source['local_path'])
                meta=analysis.get('meta') or probe_video(path)
                from .profanity import is_profanity
                censor_reference=[r for r in speech if is_profanity(r.get('text',''))] if opts.get('censor_profanity') else []
            for i,scene in enumerate(scene_choices):
                progress_opts={'_progress_from':short_from+(short_to-short_from)*i/max(1,len(scene_choices)),
                               '_progress_to':short_from+(short_to-short_from)*(i+1)/max(1,len(scene_choices))} if is_production else {}
                if event.is_set() or self.stop.is_set():raise Cancelled()
                dest=folder/f'short_{i+1:02}.mp4'
                try:
                    if is_production:
                        audit=self._render_production_short(job,event,scene,dest,
                            {**opts,**progress_opts,'_aligned_speech':analysis.get('alignment'),
                             '_censor_reference':censor_reference},lambda part:(path,meta,part))
                    else:
                        audit=self._export_scene(job,event,source,scene,dest,
                            {**opts,**progress_opts,'aspect':opts.get('short_aspect','9:16'),'framing':opts.get('short_framing',opts.get('framing','contain'))},
                            f'Клип {i+1}/{len(scene_choices)}')
                    export_id=self.repo.save_export(source['id'],job['id'],'short',scene.get('title','Short'),dest)
                    outputs.append(self._short_result(job,export_id,scene,dest,audit))
                    shorts.append({'file':dest.name,'start':scene['start'],'end':scene['end'],'seconds':audit.get('duration',scene.get('seconds',scene['end']-scene['start'])),'parts':audit.get('parts',[]),
                                   'score':scene['score'],'technical':audit})
                except Exception:
                    if not is_production:dest.unlink(missing_ok=True)
                    raise
                self.repo.update_job(job['id'],progress=int(short_from+(short_to-short_from)*(i+1)/max(1,len(scene_choices))),
                                    message=f'Коротких роликов: {i+1}/{len(scene_choices)}')
            long_name=None
            if not scene_choices and not plan['scenes']:raise ValueError('Нет подходящих эпизодов. '+self._short_selection_message(short_metrics) if short_metrics else 'Нет сцен нужного качества и длительности. Измените порог или параметры нарезки.')
            if opts.get('include_long',True) and plan['scenes']:
                long_name='long_compilation.mp4'
                audit=self._render_compilation(job,event,source,opts,plan,folder/long_name,short_to,98-short_to if is_production else 35)
                self._record_long_censor(folder/long_name,opts,job,event,scenes=plan['scenes'],
                    alignment=analysis.get('alignment') if (audit or {}).get('assembly')=='onepass_concatdec_select' else None)
                export_id=self.repo.save_export(source['id'],job['id'],'long','Длинная подборка',folder/long_name)
                outputs.append({'id':export_id,'kind':'long','path':str(folder/long_name),'title':'Длинная подборка'})
            report={'type':'batch','source_id':source['id'],'plan_metrics':plan['metrics'],
                    'editorial_mode':plan['mode'],'shorts':shorts,'long_video':long_name,
                    'warnings':plan['warnings']}
            (folder/'QA_MANIFEST.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            self._write_audit(folder/'batch.mp4',report)
            # UI playback points to compiled full video, or the first short.
            preview=folder/long_name if long_name else folder/shorts[0]['file']
            self.repo.update_job(job['id'],output_path=str(preview),progress=99,
                                 message=f'Выпущено {len(shorts)} коротких и {1 if long_name else 0} длинное')
            return outputs
        except Exception:
            # Preserve successful intermediate files for diagnostics; no false completion.
            raise
