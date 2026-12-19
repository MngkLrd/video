"""Loopback-only local UI server, with JSON APIs and streamed file import."""
from __future__ import annotations

import json
import email.utils
import math
import hashlib
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import process as subprocess
from .components import ComponentManager, activate_installed_components

activate_installed_components()

from .core import (DEFAULT_SETTINGS, GENRES, dependency_status, new_id,
                   probe_video, timestamp, validate_local_path, validate_twitch_vod)
from .jobs import JobManager
from .vision import frame_jpeg
from .storage import Repository
from .live_scout import LiveScoutManager
from .browser_capture import BrowserCaptureManager, EXTENSION_ID
from .creator_tools import parse_srt, serialize_srt, locate_subtitle_sidecar

APP_ROOT = Path(__file__).resolve().parent.parent

def _mp4_seconds(path: Path, size: int) -> float:
    """Movie header for Clipper MP4s. Skip media payloads, never start a second decoder."""
    with path.open('rb') as source:
        def find_box(begin, end, kind):
            pos = begin
            for _ in range(128):
                if pos + 8 > end:
                    break
                source.seek(pos)
                header = source.read(8)
                if len(header) != 8:
                    break
                length = int.from_bytes(header[:4], 'big')
                if length == 1:
                    large = source.read(8)
                    if len(large) != 8:
                        break
                    length = int.from_bytes(large, 'big')
                elif length == 0:
                    length = end - pos
                if pos + length < source.tell() or pos + length > end:
                    break
                if header[4:] == kind:
                    return source.tell(), pos + length
                pos += length
            return 0, 0

        start, stop = find_box(*find_box(0, size, b'moov'), b'mvhd')
        source.seek(start)
        header = source.read(min(stop - start, 32))
        if not header or header[0] not in (0, 1):
            return 0
        width = 8 if header[0] else 4
        offset = 4 + 2 * width
        if len(header) < offset + 4 + width:
            return 0
        scale = int.from_bytes(header[offset:offset+4], 'big')
        ticks = int.from_bytes(header[offset+4:offset+4+width], 'big')
        return ticks / scale if scale and ticks < (1 << (width * 8)) - 1 else 0


class Application:
    def __init__(self, data_dir: Path | None = None):
        self.repo = Repository(data_dir or APP_ROOT / 'user_data')
        from .saved_media import SavedMedia
        self.saved_media=SavedMedia(self.repo)
        self.live_scout = LiveScoutManager(self.repo.root)
        try:self.saved_media.restore()
        except OSError:pass
        self.jobs = JobManager(self.repo, self.live_scout)
        self.browser_capture = BrowserCaptureManager(self.repo.root, APP_ROOT / 'browser_extension' / 'live_scout')
        self._waveform_cache: dict[tuple, dict] = {}
        self._thumbnail_lock = threading.BoundedSemaphore(2)
        self._thumbnail_cache_lock = threading.Lock()
        self._thumbnail_writes = 0
        self._export_times: dict[str, tuple[str, float]] = {}
        self.components = ComponentManager(self.repo.root)
        self._component_revision = 0

    def set_server_url(self, url: str) -> None:
        self.browser_capture.set_server_url(url)

    def add_local(self, path: str, genre: str = 'auto') -> dict:
        if genre not in GENRES: raise ValueError('Недопустимый тип контента.')
        p = validate_local_path(path)
        info = {'duration':0, 'width':0, 'height':0, 'size':p.stat().st_size}
        error = ''
        if shutil.which('ffprobe'):
            info = probe_video(p)
        else: error = 'FFprobe отсутствует: длительность и разрешение будут доступны после установки.'
        ident, now = new_id(), timestamp()
        self.repo.add_source({'id':ident, 'kind':'file', 'name':p.name,
            'original':str(p), 'local_path':str(p), 'genre':genre,
            'status':'ready', 'error':error, 'added_at':now, 'updated_at':now,
            **{k:info[k] for k in ('duration','width','height','size')}, 'fps_num':info.get('fps_num',30), 'fps_den':info.get('fps_den',1), 'audio':int(bool(info.get('audio',False)))})
        return self.repo.get('sources', ident)

    def add_result_source(self, kind: str, ident: str, *, published: bool = False) -> dict:
        if kind == 'export':
            result = self.repo.get_export(ident)
            file_path = result.get('path') if result else None
        elif kind == 'job':
            result = self.repo.get('jobs', ident)
            file_path = result.get('output_path') if result and result['status'] == 'completed' else None
        else:
            raise ValueError('Неизвестный тип результата.')
        if not file_path or Path(file_path).suffix.lower() not in {'.mp4', '.mkv', '.mov', '.webm', '.m4v'}:
            raise ValueError('Готовый видеофайл не найден. Открой конкретный MP4 из списка экспортов.')
        path = validate_local_path(file_path)
        # Captioned Shorts edit from the clean master, not the burned publish MP4.
        from .short_captions import editable_master
        master=editable_master(path)
        if not published and master.is_file() and (master.with_suffix('.srt').is_file() or master.with_suffix('.censor.json').is_file()):
            path=validate_local_path(str(master))
        with self.repo.lock:
            for source in self.repo.all('sources'):
                if source.get('local_path') and Path(source['local_path']).resolve() == path:
                    return source
            original = self.repo.get('sources', result['source_id'])
            return self.add_local(str(path), original['genre'] if original else 'auto')

    def add_vod(self, url: str, genre: str = 'auto') -> dict:
        if genre not in GENRES: raise ValueError('Недопустимый тип контента.')
        cleaned = validate_twitch_vod(url)
        ident, now = new_id(), timestamp()
        self.repo.add_source({'id':ident, 'kind':'vod', 'name':'Twitch VOD #' + cleaned.rsplit('/', 1)[1],
            'original':cleaned, 'local_path':'', 'genre':genre,
            'status':'needs_download', 'error':'', 'duration':0, 'width':0,
            'height':0, 'size':0, 'fps_num':30, 'fps_den':1, 'audio':0, 'added_at':now, 'updated_at':now})
        return self.repo.get('sources', ident)

    def state(self) -> dict:
        components=self.components.snapshot()
        if components['revision']!=self._component_revision:
            self._component_revision=components['revision']
            if components['current'] in ('browser', 'check'):
                self.browser_capture.invalidate_installation_status()
        return {'version':'0.41.3','iteration':73,**self.job_state(),
                'live_scout_sessions':self.live_scout.sessions(),
                'browser_capture':self.browser_capture.status(background=True),
                'settings':self.repo.settings.copy(), 'dependencies':dependency_status(),
                'components':components}

    def job_state(self) -> dict:
        jobs=self.repo.all('jobs')
        ready_id,ready_files=getattr(getattr(self,'jobs',None),'_ready_shorts',(None,()))
        for job in jobs:
            if job['id']==ready_id and job['status']=='running' and ready_files:
                job['production_result']={'schema':2,'partial':True,'files':list(ready_files),'short_count':len(ready_files)}
            if job['kind'] in {'local_auto','remote_auto'}:
                try:
                    path=self.repo.root/'production_jobs'/f'{job["id"]}.json'
                    if path.is_file():
                        data=json.loads(path.read_text(encoding='utf-8'))
                        job['production_selection']={k:data[k] for k in ('source_duration','candidate_count','long_seconds','short_count')}
                except (OSError,TypeError,ValueError,KeyError):pass
            if job['status']=='completed' and job['kind'] in {'local_auto','remote_auto'} and job.get('output_path'):
                try:
                    if json.loads(job['options']).get('production'):
                        result=Path(job['output_path']).parent/'production_result.json'
                        if result.is_file():job['production_result']=json.loads(result.read_text(encoding='utf-8'))
                except (OSError,TypeError,ValueError):pass
        sources=self.repo.all('sources')
        for source in sources:
            local=source.get('local_path')
            source['has_subtitles']=bool(local and Path(local).with_suffix('.srt').is_file())
        exports = self.repo.exports()
        with self._thumbnail_cache_lock:
            times = {row['id']: self._export_times[row['id']][1] for row in exports
                     if row['id'] in self._export_times}
        return {'sources':sources,'jobs':jobs,'exports':exports,'export_durations':times,'saved_export_ids':[s['original'][6:] for s in sources if s['kind']=='saved_short' and s.get('original','').startswith('saved:')]}

    def project_source_catalog(self, project: dict, default_source_id: str = '') -> dict:
        """Refresh exact source FPS/audio metadata for all media referenced by a project."""
        source_ids={default_source_id} if default_source_id else set()
        for track in project.get('tracks',[]) if isinstance(project,dict) else []:
            for clip in track.get('clips',[]) if isinstance(track,dict) else []:
                sid=str(clip.get('source_id') or default_source_id)
                if sid and track.get('type')!='effects':source_ids.add(sid)
        result={}
        for sid in source_ids:
            source=self.repo.get('sources',sid)
            if not source:continue
            local=Path(source.get('local_path') or '')
            if local.is_file() and shutil.which('ffprobe'):
                try:
                    from .editor_media import probe_editor_media
                    meta=probe_editor_media(local,source['kind'])
                    source.update(meta)
                    self.repo.update_source(sid,duration=meta['duration'],width=meta['width'],height=meta['height'],
                        fps_num=meta.get('fps_num',30),fps_den=meta.get('fps_den',1),audio=int(bool(meta.get('audio',False))))
                except Exception:
                    pass
            result[sid]=source
        return result

    def close(self):
        self.components.close()
        self.browser_capture.close()
        jobs_stopped=self.jobs.shutdown()
        # The worker may still be terminating external processes. Do not close
        # its SQLite connections underneath it; the exiting process owns them.
        if jobs_stopped:
            self.live_scout.close()
            self.repo.close()


def make_handler(app: Application):
    preview_lock = threading.Lock()
    preview_paths = {}
    class Handler(BaseHTTPRequestHandler):
        server_version = 'TwitchAIClipper/0.41.3'
        protocol_version = 'HTTP/1.1'

        def log_message(self, format, *args):
            # Do not include arbitrary request paths in console logs.
            if self.path.startswith('/api/') and self.command not in {'GET'}:
                print('[API]', self.command, self.path.split('?')[0], args[1] if len(args)>1 else '')

        def _safe_host(self) -> bool:
            host = self.headers.get('Host', '')
            return bool(re.fullmatch(r'(127\.0\.0\.1|localhost):[0-9]{1,5}', host))

        def _extension_origin(self) -> str:
            return f'chrome-extension://{EXTENSION_ID}'

        def _safe_origin(self) -> bool:
            origin = self.headers.get('Origin', '')
            if not origin: return True  # Local CLI clients and tests.
            return origin in {f'http://{self.headers.get("Host")}',
                              f'http://localhost:{self.server.server_port}',
                              f'http://127.0.0.1:{self.server.server_port}',
                              self._extension_origin()}

        def _extension_authorized(self) -> bool:
            return (self.headers.get('Origin', '') == self._extension_origin() and
                    secrets.compare_digest(self.headers.get('X-Clipper-Token', ''), app.browser_capture.token))

        def _send_bytes(self, payload: bytes, ctype: str, status: int = 200, cache_control: str = 'no-store'):
            self.send_response(status)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Cache-Control', cache_control)
            if self.headers.get('Origin', '') == self._extension_origin():
                self.send_header('Access-Control-Allow-Origin', self._extension_origin())
                self.send_header('Vary', 'Origin')
            self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; frame-src https://player.twitch.tv; style-src 'self'; style-src-attr 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(payload)

        def _json(self, data, status=200):
            self._send_bytes(json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8', status)

        def _error(self, message: str, status: int=400):
            self._json({'ok':False, 'error':message}, status)

        def _payload(self) -> dict:
            try: size = int(self.headers.get('Content-Length', '0'))
            except ValueError: raise ValueError('Некорректная длина запроса.')
            if size <= 0 or size > 8_000_000: raise ValueError('Недопустимый размер JSON-запроса.')
            try: data = json.loads(self.rfile.read(size))
            except (json.JSONDecodeError, UnicodeDecodeError): raise ValueError('Неверный JSON.')
            if not isinstance(data, dict): raise ValueError('Ожидается JSON-объект.')
            return data

        @staticmethod
        def _playwright_available() -> bool:
            try:
                import importlib.util
                return importlib.util.find_spec('playwright') is not None
            except (ImportError, ValueError):
                return False

        def do_OPTIONS(self):
            if not self._safe_host() or self.headers.get('Origin', '') != self._extension_origin():
                return self._error('Доступ запрещён.',403)
            self.send_response(204)
            self.send_header('Access-Control-Allow-Origin', self._extension_origin())
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Clipper-Token')
            self.send_header('Access-Control-Max-Age', '600')
            self.send_header('Content-Length', '0')
            self.end_headers()

        def do_GET(self):
            if not self._safe_host(): return self._error('Недопустимый Host.', 403)
            path = urllib.parse.urlsplit(self.path).path
            edit_match=re.fullmatch(r'/api/sources/([a-f0-9]{12})/edit-data',path)
            if edit_match:
                source=app.repo.get('sources',edit_match.group(1))
                if not source or not source.get('local_path'):return self._error('Источник отсутствует.',404)
                if source['kind'] not in {'saved_short','saved_short_unpinned'} and Path(source['local_path']).parent.name!='.editor':return self._json({'ok':True,'cues':[],'censor_ranges':[]})
                from .saved_media import edit_data
                return self._json({'ok':True,**edit_data(source['local_path'],source['duration'])})
            if path == '/api/caption-studio':
                from .caption_design import catalog
                return self._json({'ok':True,**catalog(app.repo.root)})
            font_match=re.fullmatch(r'/api/caption-studio/fonts/([a-z0-9-]+)',path)
            if font_match:
                from .caption_design import font_record
                try:
                    file=font_record(font_match.group(1),app.repo.root)['path']
                    if not file or not file.is_file():return self._error('Файл шрифта отсутствует.',404)
                    return self._send_bytes(file.read_bytes(),'font/otf' if file.suffix=='.otf' else 'font/ttf')
                except (OSError,ValueError):return self._error('Шрифт не найден.',404)
            if path == '/api/state': return self._json({'ok':True, **app.state()})
            if path == '/api/jobs/status': return self._json({'ok':True, **app.job_state()})
            # The heartbeat does not enumerate output folders, check components
            # or read a production sidecar. It survives the full-state request.
            if path == '/api/jobs/progress':
                return self._json({'ok':True,'jobs':app.repo.all('jobs')})
            if path == '/api/components/status':
                return self._json({'ok':True,'components':app.components.snapshot()})
            if path == '/api/production/preferences':
                file=app.repo.root/'production_preferences.json'
                try:prefs=json.loads(file.read_text(encoding='utf-8')) if file.is_file() else {}
                except (OSError,ValueError):prefs={}
                return self._json({'ok':True,'preferences':prefs})
            if path == '/api/workbench/draft':
                file=app.repo.root/'workbench_draft.json'
                try:
                    draft=json.loads(file.read_text(encoding='utf-8')) if file.is_file() else None
                    return self._json({'ok':True,'draft':draft})
                except (OSError,ValueError):return self._json({'ok':True,'draft':None})

            match=re.fullmatch(r'/api/production/jobs/([a-f0-9]{12})/selection',path)
            if match:
                j=app.repo.get('jobs',match[1])
                file=app.repo.root/'production_jobs'/f'{match[1]}.json'
                if not j or not file.is_file():return self._error('План пока не готов.',404)
                try:return self._json({'ok':True,'selection':json.loads(file.read_text(encoding='utf-8'))})
                except (OSError,ValueError):return self._error('Не удалось прочитать план.',500)

            if path == '/api/export-presets':
                q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                source_id=q.get('source_id',[''])[0]
                if source_id and (not re.fullmatch(r'[a-f0-9]{12}',source_id) or not app.repo.get('sources',source_id)):
                    return self._error('Источник для пресетов не найден.',404)
                return self._json({'ok':True,'presets':app.repo.export_presets(source_id)})
            if path == '/api/live-scout/capabilities':
                browser_status=app.browser_capture.status()
                return self._json({'ok':True, **app.live_scout.capabilities(), 'managed_tab_capture':True,
                                   'playwright_available':browser_status.get('playwright_available',False),
                                   'playwright_chromium_installed':browser_status.get('chromium_installed',False)})
            if path == '/api/live-scout/browser/status':
                return self._json({'ok':True, **app.browser_capture.status()})
            if path == '/api/live-scout/extension-state':
                if not self._extension_authorized(): return self._error('Расширение не авторизовано.',403)
                session=app.live_scout.active_session()
                summary=app.live_scout.metrics_summary(session['id']) if session else {}
                fingerprints=app.live_scout.fingerprint_summary(session['id']) if session else {}
                return self._json({'ok':True,'session':session,
                    'capture_active':bool(session and session.get('capture_started_at')),
                    'capture_tab_title':str(session.get('capture_tab_title') or '') if session else '',
                    'capture_health':summary,'fingerprints':fingerprints})
            if path == '/api/live-scout/sessions':
                return self._json({'ok':True,'sessions':app.live_scout.sessions()})
            live_match = re.fullmatch(r'/api/live-scout/([a-f0-9]{12})', path)
            if live_match:
                ident=live_match.group(1)
                session=app.live_scout.get_session(ident)
                if not session:return self._error('Сессия Live Scout не найдена.',404)
                ranges = []
                if session.get('alignment') and session.get('status') != 'capturing':
                    try:
                        ranges = app.live_scout.recovery_ranges(ident)
                    except ValueError:
                        ranges = []
                return self._json({'ok':True,'session':session,'events':app.live_scout.events(ident),
                                   'summary':app.live_scout.metrics_summary(ident),'ranges':ranges,
                                   'fingerprints':app.live_scout.fingerprint_summary(ident)})
            discovery_match=re.fullmatch(r'/api/jobs/([a-f0-9]{12})/discovery',path)
            if discovery_match:
                query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                try:action_map_after=float(query.get('action_map_after',['-1'])[0])
                except (TypeError,ValueError):action_map_after=-1.0
                if not math.isfinite(action_map_after):action_map_after=-1.0
                ident=discovery_match.group(1)
                job=app.repo.get('jobs',ident)
                if not job or job['kind']!='remote_auto':return self._error('Задача не найдена.',404)
                source=app.repo.get('sources',job['source_id'])
                if not source:return self._error('Источник не найден.',404)
                cache=app.repo.root/'scan_checkpoints'
                files=[]
                for f in cache.glob(source['id']+'_*.json'):
                    try:files.append((f.stat().st_mtime,f))
                    except OSError:continue
                files=[f for _,f in sorted(files,key=lambda x:x[0],reverse=True)]
                opts=json.loads(job['options'])
                matched=None
                for file in files:
                    try:
                        if file.stat().st_size>32_000_000:continue
                        info=json.loads(file.read_text(encoding='utf-8'))
                    except (OSError,ValueError):continue
                    signature=info.get('signature') or {}
                    if (signature.get('url')==source['original'] and
                        signature.get('scan_mode','legacy_chunks')==opts.get('scan_mode','legacy_chunks') and
                        signature.get('backend')==opts.get('backend','speech') and
                        info.get('active_job_id')==ident):
                        matched=info;break
                if matched is None:
                    start=float(opts.get('range_start_seconds') or 0)
                    end=float(opts.get('range_end_seconds') or source['duration'] or 0)
                    return self._json({'ok':True,'processed_seconds':start,'duration':source['duration'],
                                      'range_start_seconds':start,'range_end_seconds':end,
                                      'total_scenes':0,'scenes':[],'preview':None,'message':job.get('message')})
                scenes=matched.get('scenes',[])
                preview=matched.get('preview')
                signature=matched.get('signature') or {}
                return self._json({'ok':True,'processed_seconds':matched.get('processed_seconds',0),
                   'duration':source['duration'],
                   'range_start_seconds':signature.get('range_start_seconds',0),
                   'range_end_seconds':signature.get('range_end_seconds',source['duration']),
                   'total_scenes':len(scenes),
                   'scenes':(preview.get('preliminary_scenes',[]) if preview else
                             sorted(scenes,key=lambda x:-x.get('score',0))[:16]),
                   'preview':preview,'stats':matched.get('stats') or {},
                   'action_map':(matched.get('action_map') if float(matched.get('processed_seconds') or 0)>action_map_after else None)})
            if path == '/api/health':
                from .diagnostics import machine_status
                return self._json({'ok':True, **machine_status(app.repo.settings['output_dir'])})
            if path == '/api/director/plan':
                q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                source_id=q.get('source_id',[''])[0]
                if not re.fullmatch(r'[a-f0-9]{12}',source_id) or not app.repo.get('sources',source_id):
                    return self._error('Источник не найден.',404)
                return self._json({'ok':True,'latest':app.repo.latest_plan(source_id)})
            if path == '/api/review':
                from .monologues import highlight_triage
                q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                source_id=q.get('source_id',[''])[0]
                if not re.fullmatch(r'[a-f0-9]{12}',source_id) or not app.repo.get('sources',source_id):
                    return self._error('Источник не найден.',404)
                decisions=app.repo.review_decisions(source_id)
                items=[]
                for e in app.repo.monologues(source_id):
                    state=decisions.get(('monologue',e['id']),{})
                    items.append({**e,'kind':'monologue','decision':state.get('decision','pending'),
                                  'note':state.get('note','')})
                for clip in app.repo.highlights(source_id):
                    check=highlight_triage(clip)
                    state=decisions.get(('highlight',clip['id']),{})
                    items.append({'id':clip['id'],'kind':'highlight','start':clip['start'],'end':clip['end'],
                                  'duration':clip['end']-clip['start'],'transcript':clip['transcript'],
                                  'title':clip['title'],'score':clip['score'],
                                  'confidence':{k:check[k] for k in ('activity','speaker','boundary','context','editorial')},
                                  'issues':check['issues'],'needs_review':check['needs_review'],
                                  'decision':state.get('decision','pending'),'note':state.get('note','')})
                items.sort(key=lambda r:(r['decision']!='pending',r['start']))
                return self._json({'ok':True,'items':items,'counts':{
                    key:sum(1 for i in items if i['decision']==key) for key in ('pending','approved','rejected')}})
            if path == '/api/monologues':
                q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                source_id=q.get('source_id',[''])[0]
                if not re.fullmatch(r'[a-f0-9]{12}',source_id) or not app.repo.get('sources',source_id):
                    return self._error('Источник не найден.',404)
                return self._json({'ok':True,'monologues':app.repo.monologues(source_id)})
            if path == '/api/highlights':
                q=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                source_id=q.get('source_id',[''])[0]
                if not re.fullmatch(r'[a-f0-9]{12}',source_id) or not app.repo.get('sources',source_id):
                    return self._error('Источник не найден.',404)
                return self._json({'ok':True,'highlights':app.repo.highlights(source_id),
                                   'analysis':app.repo.analysis_meta(source_id)})
            match = re.fullmatch(r'/api/highlights/([a-f0-9]{12})/preview', path)
            if match: return self._serve_highlight_preview(match.group(1))
            match = re.fullmatch(r'/api/highlights/([a-f0-9]{12})/frame', path)
            if match: return self._serve_frame(match.group(1))
            match = re.fullmatch(r'/api/highlights/([a-f0-9]{12})/frames/([0-2])', path)
            if match: return self._serve_candidate_frame(match.group(1),int(match.group(2)))
            match = re.fullmatch(r'/api/sources/([a-f0-9]{12})/thumbnail', path)
            if match:
                return self._serve_source_thumbnail(match.group(1))
            match = re.fullmatch(r'/api/sources/([a-f0-9]{12})/waveform', path)
            if match:
                source_id = match.group(1)
                source = app.repo.get('sources', source_id)
                if not source or not source.get('local_path'):
                    return self._error('Локальный источник не найден.', 404)
                media = Path(source['local_path'])
                if not media.is_file():
                    return self._error('Файл источника отсутствует.', 404)
                try:
                    query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    bins = max(128, min(5000, int(query.get('bins', ['1600'])[0])))
                    key = (source_id, media.stat().st_mtime_ns, media.stat().st_size, bins)
                    cached = app._waveform_cache.get(key)
                    if cached is None:
                        if not source.get('audio'):
                            cached = {'sample_rate': 1000, 'bins': [], 'duration': 0.0, 'has_audio': False}
                        else:
                            from .waveform import decode_waveform
                            cached = decode_waveform(media, bins)
                        if len(app._waveform_cache) >= 48:
                            app._waveform_cache.pop(next(iter(app._waveform_cache)))
                        app._waveform_cache[key] = cached
                    return self._json({'ok': True, 'source_id': source_id, **cached})
                except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                    return self._error('Не удалось построить waveform: ' + str(exc)[:350], 422)
            match = re.fullmatch(r'/api/sources/([a-f0-9]{12})/preview', path)
            if match: return self._serve_source_preview(match.group(1))
            match = re.fullmatch(r'/api/sources/([a-f0-9]{12})/video', path)
            if match: return self._serve_source_video(match.group(1))
            match = re.fullmatch(r'/api/exports/([a-f0-9]{12})/thumbnail', path)
            if match: return self._serve_export_thumbnail(match.group(1))
            match = re.fullmatch(r'/api/exports/([a-f0-9]{12})/subtitles', path)
            if match:
                artifact=app.repo.get_export(match.group(1))
                if not artifact:return self._error('Результат не найден.',404)
                video=Path(artifact['path'])
                if not video.is_file():return self._error('Видео экспорта отсутствует.',404)
                subtitle=locate_subtitle_sidecar(video)
                from .short_captions import editable_master
                clean_available=editable_master(video).is_file()
                if not subtitle:return self._json({'ok':True,'exists':False,'cues':[],'duration':probe_video(video)['duration'],'clean_available':clean_available})
                if subtitle.stat().st_size>8_000_000:return self._error('Файл субтитров слишком большой.',413)
                from .caption_design import read_sidecar
                try:cues,design,caption_censor=read_sidecar(subtitle)
                except (OSError,ValueError) as ex:return self._error('Не удалось прочитать SRT: '+str(ex),422)
                return self._json({'ok':True,'exists':True,'cues':cues,'duration':probe_video(video)['duration'],
                                   'subtitle_file':subtitle.name,'export_id':artifact['id'],'caption_design':design,'caption_censor':caption_censor,'clean_available':clean_available})
            match = re.fullmatch(r'/api/jobs/([a-f0-9]{12})/timeline-subtitles', path)
            if match:
                job=app.repo.get('jobs',match.group(1))
                if not job or job['kind']!='timeline_subtitles':return self._error('Задача не найдена.',404)
                if job['status']!='completed':return self._error('Распознавание ещё не закончено.',409)
                result=(app.repo.root/'timeline_subtitles'/f'{match.group(1)}.json')
                if not result.is_file() or result.stat().st_size>8_000_000:return self._error('Результат отсутствует.',404)
                return self._json({'ok':True,'result':json.loads(result.read_text(encoding='utf-8'))})
            match = re.fullmatch(r'/api/jobs/([a-f0-9]{12})/smart-reframe', path)
            if match:
                job=app.repo.get('jobs',match.group(1))
                if not job or job['kind']!='smart_reframe_scan':return self._error('Задача Smart Reframing не найдена.',404)
                if job['status']!='completed':return self._error('Анализ Smart Reframing ещё не завершён.',409)
                result_path=Path(job['output_path'])
                safe_root=(app.repo.root/'smart_reframe').resolve()
                try:result_path.resolve().relative_to(safe_root)
                except ValueError:return self._error('Недопустимый путь результата.',403)
                if not result_path.is_file() or result_path.stat().st_size>8_000_000:return self._error('Результат Smart Reframing отсутствует.',404)
                try:result=json.loads(result_path.read_text(encoding='utf-8'))
                except (OSError,ValueError):return self._error('Повреждён результат Smart Reframing.',422)
                return self._json({'ok':True,'result':result})
            match = re.fullmatch(r'/api/exports/([a-f0-9]{12})/clean-video', path)
            if match:
                artifact=app.repo.get_export(match.group(1))
                if not artifact:return self._error('Результат не найден.',404)
                from .short_captions import editable_master
                master=editable_master(Path(artifact['path']))
                if not master.is_file():return self._error('Чистый мастер отсутствует.',404)
                return self._stream_media(master)
            match = re.fullmatch(r'/api/exports/([a-f0-9]{12})/video', path)
            if match:
                artifact=app.repo.get_export(match.group(1))
                if not artifact:return self._error('Результат не найден.',404)
                file=Path(artifact['path'])
                if not file.is_file():return self._error('Файл результата отсутствует.',404)
                return self._stream_media(file)
            match = re.fullmatch(r'/api/jobs/([a-f0-9]{12})/video', path)
            if match: return self._serve_preview(match.group(1))
            names = {'/audio_mixer.js':'audio_mixer.js','/editor_media.js':'editor_media.js','/caption_studio.js':'caption_studio.js','/caption_studio.css':'caption_studio.css','/':'index.html', '/index.html':'index.html', '/app.js':'app.js', '/gpu_compositor.js':'gpu_compositor.js', '/styles.css':'styles.css', '/production.css':'production.css', '/production.js':'production.js', '/workbench.css':'workbench.css', '/workbench.js':'workbench.js', '/activity.js':'activity.js', '/live-audio-worklet.js':'live-audio-worklet.js'}
            name = names.get(path)
            if not name: return self._error('Не найдено.',404)
            mime = {'audio_mixer.js':'application/javascript; charset=utf-8','editor_media.js':'application/javascript; charset=utf-8','caption_studio.js':'application/javascript; charset=utf-8','caption_studio.css':'text/css; charset=utf-8','index.html':'text/html; charset=utf-8','app.js':'application/javascript; charset=utf-8','gpu_compositor.js':'application/javascript; charset=utf-8','styles.css':'text/css; charset=utf-8','production.css':'text/css; charset=utf-8','production.js':'application/javascript; charset=utf-8', 'workbench.css':'text/css; charset=utf-8','workbench.js':'application/javascript; charset=utf-8', 'activity.js':'application/javascript; charset=utf-8','live-audio-worklet.js':'application/javascript; charset=utf-8'}[name]
            content = (APP_ROOT / 'web' / name).read_bytes()
            if name == 'index.html' and app.repo.settings['theme'] == 'light':
                content = content.replace(b'data-theme="dark"', b'data-theme="light"', 1)
            return self._send_bytes(content, mime)


        def _serve_highlight_preview(self, ident: str):
            """Create/cache a browser-playable MP4 proxy for one local AI candidate."""
            clip = app.repo.highlight(ident)
            if not clip:
                return self._error('Момент не найден.', 404)
            source = app.repo.get('sources', clip['source_id'])
            if not source or not source.get('local_path'):
                return self._error('Локальная копия исходного видео отсутствует.', 404)
            video = Path(source['local_path'])
            if not video.is_file():
                return self._error('Исходное видео отсутствует на диске.', 404)
            ffmpeg = shutil.which('ffmpeg')
            if not ffmpeg:
                return self._error('Для предпросмотра нужен FFmpeg.', 503)

            start = max(0.0, float(clip['start']))
            length = max(1.0, min(600.0, float(clip['end']) - start))
            cache = app.repo.root / 'preview_cache'
            cache.mkdir(parents=True, exist_ok=True)
            stamp = int(video.stat().st_mtime)
            key = f"{ident}_{stamp}_{int(start * 1000)}_{int((start + length) * 1000)}"
            target = cache / f"{key}.mp4"
            if not target.is_file() or target.stat().st_size == 0:
                temp = cache / f".{key}.partial.mp4"
                cmd = [
                    ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error',
                    '-ss', f'{start:.3f}', '-i', str(video), '-t', f'{length:.3f}',
                    '-map', '0:v:0?', '-map', '0:a:0?',
                    '-vf', 'scale=-2:480',
                    '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '29',
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '96k',
                    '-movflags', '+faststart', '-threads', '2', str(temp)
                ]
                try:
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
                    if result.returncode != 0 or not temp.is_file() or temp.stat().st_size == 0:
                        try:
                            temp.unlink(missing_ok=True)
                        except OSError:
                            pass
                        detail = (result.stderr or 'FFmpeg не создал предпросмотр.').strip()[-700:]
                        return self._error('Не удалось подготовить предпросмотр: ' + detail, 500)
                    temp.replace(target)
                except subprocess.TimeoutExpired:
                    try:
                        temp.unlink(missing_ok=True)
                    except OSError:
                        pass
                    return self._error('Подготовка предпросмотра заняла слишком много времени. Попробуйте ещё раз.', 504)
                except OSError as exc:
                    try:
                        temp.unlink(missing_ok=True)
                    except OSError:
                        pass
                    return self._error('Ошибка предпросмотра: ' + str(exc)[:300], 500)
            return self._stream_media(target)

        def _serve_export_thumbnail(self, ident: str):
            artifact=app.repo.get_export(ident)
            video=Path(artifact.get('path') or '') if artifact else None
            if not video or not video.is_file():
                return self._error('Готовый видеофайл не найден.',404)
            try:
                st=video.stat()
                key=hashlib.sha256(f'{ident}:{st.st_mtime_ns}:{st.st_size}:0.5'.encode()).hexdigest()[:24]
                # Populate only on demand from the existing thumbnail worker, never on a UI poll.
                with app._thumbnail_cache_lock:
                    known = app._export_times.get(ident)
                if not known or known[0] != key:
                    try:
                        seconds = _mp4_seconds(video, st.st_size)
                    except (OSError, ValueError, OverflowError):
                        seconds = 0
                    with app._thumbnail_cache_lock:
                        if ident not in app._export_times and len(app._export_times) >= 512:
                            app._export_times.pop(next(iter(app._export_times)))
                        app._export_times[ident] = (key, seconds)
                cache=app.repo.root/'export_thumbnails';cache.mkdir(exist_ok=True)
                target=cache/(key+'.jpg')
                if not target.is_file():
                    with app._thumbnail_lock:
                        if not target.is_file():
                            frame=frame_jpeg(video,0.5,lambda:False)
                            temp=cache/(key+'.'+str(threading.get_ident())+'.partial')
                            temp.write_bytes(frame);temp.replace(target)
                            with app._thumbnail_cache_lock:
                                app._thumbnail_writes += 1
                                if app._thumbnail_writes % 64 == 1:
                                    try:
                                        files=sorted(cache.glob('*.jpg'),key=lambda p:p.stat().st_mtime_ns)
                                        for old in files[:-2048]:
                                            if old != target:old.unlink(missing_ok=True)
                                    except OSError:pass
                return self._send_bytes(target.read_bytes(),'image/jpeg',cache_control='private, max-age=300')
            except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):
                # Scrolling, undo or closing a clip cancels pending frame requests.
                self.close_connection=True
                return
            except (ValueError,OSError,RuntimeError,subprocess.SubprocessError):
                return self._error('Миниатюра готового видео недоступна.',404)

        def _serve_source_thumbnail(self, ident: str):
            source=app.repo.get('sources',ident)
            local=Path(source.get('local_path') or '') if source else None
            if not local or not local.is_file() or source.get('kind')=='editor_audio':return self._error('Нет видеокадра.',404)
            try:
                query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                seconds=float(query.get('t',['0'])[0])
                if not math.isfinite(seconds) or seconds<0:return self._error('Некорректный таймкод.',400)
                duration=float(source.get('duration') or 0)
                if duration>0:seconds=min(seconds,max(0,duration-.1))
                seconds=round(seconds,1)
                st=local.stat()
                key=hashlib.sha256(f'{ident}:{st.st_mtime_ns}:{st.st_size}:{seconds}'.encode()).hexdigest()[:24]
                cache=app.repo.root/'media_thumbnails';cache.mkdir(exist_ok=True)
                target=cache/(key+'.jpg')
                if not target.is_file():
                    # At most two thumbnail decoders compete with editor playback.
                    with app._thumbnail_lock:
                        if not target.is_file():
                            frame=frame_jpeg(local,seconds,lambda:False)
                            temp=cache/(key+'.'+str(threading.get_ident())+'.partial')
                            temp.write_bytes(frame);temp.replace(target)
                            with app._thumbnail_cache_lock:
                                app._thumbnail_writes += 1
                                if app._thumbnail_writes % 64 == 1:
                                    try:
                                        files=sorted(cache.glob('*.jpg'),key=lambda p:p.stat().st_mtime_ns)
                                        for old in files[:-2048]:
                                            if old != target:old.unlink(missing_ok=True)
                                    except OSError:pass
                return self._send_bytes(target.read_bytes(),'image/jpeg',cache_control='private, max-age=300')
            except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):
                # Scrolling, undo or closing a clip cancels pending frame requests.
                self.close_connection=True
                return
            except (ValueError,OSError,RuntimeError,subprocess.SubprocessError):
                return self._error('Миниатюра недоступна.',404)

        def _serve_frame(self, ident: str):
            """Show ACTUAL source frame for a candidate, cached by random clip ID."""
            clip=app.repo.highlight(ident)
            if not clip:return self._error('Момент не найден.',404)
            source=app.repo.get('sources',clip['source_id'])
            if not source or not source.get('local_path') or not Path(source['local_path']).is_file():
                return self._error('Исходник отсутствует.',404)
            cache=app.repo.root/'frame_cache'
            cache.mkdir(parents=True,exist_ok=True)
            path=cache/(ident+'.jpg')
            if not path.is_file():
                try:
                    picture=frame_jpeg(Path(source['local_path']), (clip['start']+clip['end'])/2,lambda:False)
                    temp=cache/(ident+'.pending')
                    temp.write_bytes(picture)
                    temp.replace(path)
                except (RuntimeError,OSError,subprocess.SubprocessError):
                    return self._error('Не удалось извлечь кадр.',500)
            return self._send_bytes(path.read_bytes(),'image/jpeg')

        def _serve_candidate_frame(self, ident: str, index: int):
            candidate=app.repo.highlight(ident)
            if not candidate:return self._error('Момент не найден.',404)
            frame=app.repo.root/'candidate_frames'/f'{ident}_{index}.jpg'
            if not frame.is_file():return self._error('Кадровый предпросмотр ещё не создан.',404)
            return self._send_bytes(frame.read_bytes(),'image/jpeg')

        def _serve_source_preview(self, source_id: str):
            # Serve browser-native media or create a cached H.264 preview proxy.
            source=app.repo.get('sources',source_id)
            if not source or not source.get('local_path'):
                return self._error('Локальная версия видео отсутствует.',404)
            path=Path(source['local_path'])
            if not path.is_file():return self._error('Видео отсутствует на диске.',404)
            if source.get('kind')=='editor_audio':return self._stream_media(path)
            ffprobe=shutil.which('ffprobe')
            ffmpeg=shutil.which('ffmpeg')
            if not ffprobe or not ffmpeg:return self._error('Для предпросмотра нужны FFmpeg и FFprobe.',503)
            try:
                stat=path.stat()
                cache_key=(source_id,stat.st_mtime_ns,stat.st_size)
                # One probe/proxy per immutable source version, not per Range request.
                with preview_lock:
                    served=preview_paths.get(cache_key)
                    if not served or not served.is_file():
                        probe=subprocess.run([ffprobe,'-v','error','-show_entries','stream=codec_type,codec_name,pix_fmt','-of','json',str(path)],
                            capture_output=True,text=True,timeout=25)
                        data=json.loads(probe.stdout or '{}') if probe.returncode==0 else {}
                        streams=data.get('streams') or []
                        stream=next((item for item in streams if item.get('codec_type')=='video'),{})
                        audio_stream=next((item for item in streams if item.get('codec_type')=='audio'),None)
                        video_codec=stream.get('codec_name');pixel_format=stream.get('pix_fmt')
                        audio_codec=audio_stream.get('codec_name') if audio_stream else None
                        native=(path.suffix.lower() in {'.mp4','.m4v'} and video_codec=='h264' and
                                pixel_format in {'yuv420p','yuvj420p'} and audio_codec in {None,'aac','mp3'}) or (
                                path.suffix.lower()=='.webm' and video_codec in {'vp8','vp9','av1'} and
                                audio_codec in {None,'opus','vorbis'})
                        if native:
                            preview_paths[cache_key]=path
                            served=path
                        else:
                            cache=app.repo.root/'source_preview_cache';cache.mkdir(parents=True,exist_ok=True)
                            stat=path.stat();key=f'{source_id}_{stat.st_mtime_ns}_{stat.st_size}'
                            target=cache/f'{key}.mp4'
                            if not target.is_file() or target.stat().st_size==0:
                                temp=cache/f'.{key}.partial.mp4'
                                command=[ffmpeg,'-hide_banner','-nostdin','-y','-loglevel','error','-threads','1','-i',str(path),
                                    '-map','0:v:0','-map','0:a:0?']
                                if video_codec=='h264' and pixel_format in {'yuv420p','yuvj420p'}:
                                    # MKV H.264 can be remuxed instead of re-encoded. This
                                    # makes first preview dramatically faster on long VODs.
                                    command += ['-c:v','copy','-tag:v','avc1']
                                else:
                                    command += ['-vf','scale=1280:1280:force_original_aspect_ratio=decrease:force_divisible_by=2',
                                        '-c:v','libx264','-preset','ultrafast','-g','30','-crf','25','-pix_fmt','yuv420p']
                                command += ['-c:a','aac','-b:a','128k','-movflags','+faststart','-threads','2',str(temp)]
                                result=subprocess.run(command,capture_output=True,text=True,timeout=900)
                                if result.returncode or not temp.is_file() or temp.stat().st_size==0:
                                    temp.unlink(missing_ok=True)
                                    return self._error('Не удалось подготовить браузерное превью: '+(result.stderr or 'FFmpeg error')[-500:],422)
                                temp.replace(target)
                            preview_paths[cache_key]=target
                            served=target
                return self._stream_media(served)
            except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
                return self._error('Ошибка подготовки предпросмотра: '+str(exc)[:350],422)

        def _serve_source_video(self, source_id: str):
            source=app.repo.get('sources',source_id)
            if not source or not source.get('local_path'):
                return self._error('Локальная версия видео отсутствует.',404)
            path=Path(source['local_path'])
            if not path.is_file():return self._error('Видео отсутствует на диске.',404)
            # Browser video playback is supported for MP4 and WebM. Other containers
            # can still be imported / converted but might not play natively.
            return self._stream_media(path)

        def _serve_preview(self, job_id: str):
            job = app.repo.get('jobs', job_id)
            if not job or job['kind'] not in {'sample','highlight','compilation','batch','section','remote_auto','quick_export','edit','timeline','local_auto','segment_batch'} or job['status'] != 'completed':
                return self._error('Экспорт ещё не готов.', 404)
            p = Path(job['output_path'])
            if not p.is_file(): return self._error('Экспортированный файл отсутствует.', 404)
            return self._stream_media(p)

        def _stream_media(self, p: Path):
            stat = p.stat();size = stat.st_size
            etag = f'"{stat.st_mtime_ns:x}-{size:x}"'
            if self.headers.get('If-None-Match') == etag and not self.headers.get('Range'):
                self.send_response(304);self.send_header('ETag',etag);self.send_header('Cache-Control','private, max-age=60');self.end_headers();return
            start, end = 0, size-1
            incoming = self.headers.get('Range', '')
            if incoming:
                match = re.fullmatch(r'bytes=(\d+)-(\d*)', incoming)
                if not match: return self._error('Неподдерживаемый диапазон.', 416)
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else size-1
                if start >= size or end >= size or start > end: return self._error('Диапазон вне файла.',416)
            self.send_response(206 if incoming else 200)
            self.send_header('Content-Type',mimetypes.guess_type(str(p))[0] or 'video/mp4')
            self.send_header('Accept-Ranges','bytes')
            self.send_header('Content-Length',str(end-start+1))
            if incoming: self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('ETag',etag)
            self.send_header('Cache-Control','private, max-age=60')
            self.send_header('Last-Modified',email.utils.formatdate(stat.st_mtime,usegmt=True))
            self.end_headers()
            with p.open('rb') as f:
                f.seek(start)
                remain=end-start+1
                while remain > 0:
                    b=f.read(min(remain, 512*1024))
                    if not b: break
                    try: self.wfile.write(b)
                    except (BrokenPipeError,ConnectionResetError): break
                    remain-=len(b)

        def do_DELETE(self):
            if not self._safe_host() or not self._safe_origin(): return self._error('Доступ запрещён.',403)
            path=urllib.parse.urlsplit(self.path).path
            preset_match=re.fullmatch(r'/api/export-presets/([a-f0-9]{12})',path)
            if preset_match:
                if not app.repo.delete_export_preset(preset_match.group(1)):
                    return self._error('Пресет не найден.',404)
                return self._json({'ok':True,'deleted':True})
            match = re.fullmatch(r'/api/sources/([a-f0-9]{12})', path)
            if not match: return self._error('Маршрут не найден.',404)
            ident = match.group(1)
            source = app.repo.get('sources',ident)
            if not source: return self._error('Источник отсутствует.',404)
            if any(j['source_id'] == ident and j['status'] in {'queued', 'running'} for j in app.repo.all('jobs')):
                return self._error('Нельзя удалить источник с активной задачей.')
            # Normal source deletion never deletes physical media from disk.
            if source.get('kind')=='saved_short':return self._error('Этот Shorts закреплён в постоянной медиатеке. Используйте «Снять закрепление».',409)
            app.repo.delete_source(ident)
            self._json({'ok':True})

        def do_POST(self):
            if not self._safe_host() or not self._safe_origin(): return self._error('Доступ запрещён.',403)
            path = urllib.parse.urlsplit(self.path).path
            if self.headers.get('Origin', '') == self._extension_origin() and not self._extension_authorized():
                return self._error('Расширение не авторизовано.',403)
            try:
                if path == '/api/sources/upload': return self._upload()
                if path == '/api/editor/upload': return self._upload(editor=True)
                if path == '/api/caption-studio/fonts':
                    from .caption_design import import_font,catalog
                    size=int(self.headers.get('Content-Length','0'))
                    if not 12<=size<=8*1024*1024:raise ValueError('Лимит шрифта: 8 МБ.')
                    fid=import_font(self.rfile.read(size),app.repo.root)
                    return self._json({'ok':True,'id':fid,**catalog(app.repo.root)})
                obj=self._payload()
                if path == '/api/library/unpin':
                    if obj.get('confirmed') is not True:raise ValueError('Подтвердите снятие закрепления.')
                    return self._json({'ok':True,'source':app.saved_media.unpin(str(obj.get('source_id','')))})
                if path == '/api/library/save-shorts':
                    result=app.saved_media.save_selected(obj.get('export_ids'))
                    return self._json({'ok':True,**result})
                if path == '/api/editor/import-local':
                    from .editor_media import import_editor_media
                    return self._json({'ok':True,'source':import_editor_media(app,str(obj.get('path','')))})
                if path == '/api/editor/audio-preview':
                    from .editor_audio import audio_filters,normalize_envelope
                    from .supervision import capture
                    source=app.repo.get('sources',str(obj.get('source_id','')))
                    if not source or not source.get('audio') or not Path(source['local_path']).is_file():raise ValueError('Нет звуковой дорожки.')
                    start=float(obj.get('start',0));length=float(obj.get('length',15))
                    if not math.isfinite(start+length) or start<0 or not 0<length<=20 or start>=source['duration']:raise ValueError('Недопустимый диапазон предпросмотра.')
                    length=min(length,source['duration']-start)
                    source_start=float(obj.get('source_start',start))
                    span=float(obj.get('clip_duration',length))
                    offset=start-source_start
                    if not math.isfinite(source_start+span) or source_start<0 or not 0<span<=14400 or offset<-.001 or offset+length>span+.10 or source_start+span>source['duration']+.10:
                        raise ValueError('Недопустимая огибающая предпросмотра.')
                    envelope=normalize_envelope(obj.get('audio_envelope'),span=span,source_duration=source['duration'])
                    filt=audio_filters(obj.get('audio_fx'),obj.get('volume',1),track_db=obj.get('track_db',0),envelope=envelope,span=span,source_start=source_start,offset=max(0,offset))
                    result=capture(['ffmpeg','-hide_banner','-nostdin','-v','error','-ss',str(start),'-i',str(source['local_path']),'-t',str(length),'-map','0:a:0','-vn','-af',filt+',alimiter=limit=0.95:latency=1','-c:a','pcm_s16le','-ar','48000','-f','wav','pipe:1'],timeout=45)
                    if result.returncode:raise ValueError('FFmpeg не смог подготовить звук.')
                    return self._send_bytes(result.stdout,'audio/wav')
                if path == '/api/caption-studio/presets':
                    from .caption_design import save_preset
                    return self._json({'ok':True,'preset':save_preset(app.repo.root,obj.get('name'),obj.get('design'))})
                if path == '/api/caption-studio/production-design':
                    from .caption_design import validate_font,LOCK
                    from .core import atomic_write_json
                    design=validate_font(obj.get('design'),app.repo.root)
                    with LOCK:
                        file=app.repo.root/'production_preferences.json'
                        try:prefs=json.loads(file.read_text(encoding='utf-8')) if file.is_file() else {}
                        except (OSError,ValueError):prefs={}
                        prefs['caption_design']=design
                        atomic_write_json(file,prefs)
                    return self._json({'ok':True})
                if path == '/api/components/install':
                    state = app.components.start(str(obj.get('component', '')), str(obj.get('model', '')))
                    return self._json({'ok':True, 'components':state})
                if path == '/api/batch/plan':
                    from .creator_tools import build_segment_ranges
                    source = app.repo.get('sources', str(obj.get('source_id', '')))
                    if not source or not source.get('duration'):
                        raise ValueError('Выберите источник с известной длительностью.')
                    duration = source['duration']
                    ranges = build_segment_ranges(duration,
                        start=obj.get('range_start_seconds', 0),
                        end=obj.get('range_end_seconds', duration),
                        mode=obj.get('split_mode', 'duration'),
                        segment_seconds=obj.get('segment_seconds', 300),
                        segment_count=obj.get('segment_count', 10),
                        overlap_seconds=obj.get('overlap_seconds', 0),
                        max_segments=1200 if source.get("local_path") else 120)
                    return self._json({'ok':True, 'ranges':ranges, 'source_id':source['id']})

                if path == '/api/export-presets':
                    name=str(obj.get('name') or '').strip()
                    source_id=str(obj.get('source_id') or '')
                    if source_id:
                        if not re.fullmatch(r'[a-f0-9]{12}',source_id):
                            raise ValueError('Некорректный источник пресета.')
                        source=app.repo.get('sources',source_id)
                        if not source:raise ValueError('Источник для пресета не найден.')
                        width=int(source.get('width') or 1280);height=int(source.get('height') or 720)
                    else:
                        width,height=1280,720
                    from .creator_tools import validate_creator_options
                    options=obj.get('options')
                    if not isinstance(options,dict):raise ValueError('В пресете нет настроек экспорта.')
                    checked=validate_creator_options(options,width,height)
                    if checked['webcam']['enabled'] and not source_id:
                        raise ValueError('Пресет с перенесённой вебкой нужно привязать к конкретному VOD: область вебки зависит от исходного кадра.')
                    if checked['layout']=='smart_crop' and checked['smart_reframe']['keyframes'] and not source_id:
                        raise ValueError('Пресет Smart Crop с ключевыми кадрами нужно привязать к конкретному VOD.')
                    if type(obj.get('make_default',False)) is not bool:
                        raise ValueError('Признак пресета по умолчанию должен быть логическим.')
                    saved=app.repo.save_export_preset(name,source_id,checked,
                        preset_id=str(obj.get('id') or ''),make_default=bool(obj.get('make_default',False)))
                    return self._json({'ok':True,'preset':saved,'presets':app.repo.export_presets(source_id)})
                preset_default_match=re.fullmatch(r'/api/export-presets/([a-f0-9]{12})/default',path)
                if preset_default_match:
                    saved=app.repo.set_export_preset_default(preset_default_match.group(1))
                    return self._json({'ok':True,'preset':saved,
                        'presets':app.repo.export_presets(saved['source_id'])})
                subtitle_match=re.fullmatch(r'/api/exports/([a-f0-9]{12})/subtitles',path)
                if subtitle_match:
                    artifact=app.repo.get_export(subtitle_match.group(1))
                    if not artifact:raise ValueError('Результат не найден.')
                    video=Path(artifact['path'])
                    if not video.is_file():raise ValueError('Видео экспорта отсутствует.')
                    duration=probe_video(video)['duration']
                    from .caption_design import write_sidecar,read_sidecar,validate_font
                    existing=locate_subtitle_sidecar(video)
                    old_design=None;old_censor=None
                    if existing:
                        _,old_design,old_censor=read_sidecar(existing)
                    design=validate_font(obj.get('caption_design') or old_design,app.repo.root)
                    text=serialize_srt(obj.get('cues'),duration)
                    subtitle=video.with_suffix('.srt')
                    temp=subtitle.with_suffix('.srt.pending')
                    temp.write_text(text,encoding='utf-8-sig')
                    temp.replace(subtitle)
                    write_sidecar(subtitle,obj['cues'],design,obj.get('caption_censor',old_censor))
                    return self._json({'ok':True,'saved':True,'count':len(parse_srt(text)),'subtitle_file':subtitle.name})
                if path == '/api/production/webcam-preview':
                    url=str(obj.get('url') or '').strip();sid=str(obj.get('source_id') or '')
                    if bool(url)==bool(sid):raise ValueError('Выберите один источник.')
                    if url:
                        cleaned=validate_twitch_vod(url)
                        source=next((s for s in app.repo.all('sources') if s['kind']=='vod' and s['original']==cleaned),None) or app.add_vod(cleaned,'mixed')
                    else:source=app.repo.get('sources',sid)
                    if not source:raise ValueError('Исходник не найден.')
                    if not dependency_status().get('opencv'):raise ValueError('Для предпросмотра вебки установите OpenCV.')
                    start=float(obj.get('start_seconds') or 0)
                    if not math.isfinite(start) or not 0<=start<=604788:raise ValueError('Некорректный таймкод.')
                    end=start+12
                    if source['duration']:end=min(end,float(source['duration']))
                    if end-start<3:raise ValueError('До конца записи осталось менее 3 секунд.')
                    hint=obj.get('webcam_hint','auto')
                    if hint not in {'auto','top-left','top-right','bottom-left','bottom-right','middle-left','middle-right','top-center','bottom-center'}:raise ValueError('Некорректная зона поиска.')
                    return self._json({'ok':True,'id':app.jobs.submit(source['id'],'smart_reframe_scan',
                        {'production_webcam_preview':True,'start_seconds':start,'end_seconds':end,'sample_interval':1,'webcam_hint':hint})})
                if path == '/api/jobs/smart-reframe':
                    source_id=str(obj.get('source_id') or '')
                    source=app.repo.get('sources',source_id)
                    if not source or not source.get('local_path') or not Path(source['local_path']).is_file():
                        raise ValueError('Smart Reframing требует локальную копию видео. Сначала скачай VOD.')
                    meta=probe_video(Path(source['local_path']))
                    start=float(obj.get('start_seconds',0));end=float(obj.get('end_seconds',meta['duration']))
                    interval=float(obj.get('sample_interval',2))
                    if not (0<=start<end<=meta['duration']+.05 and 1<=interval<=10):
                        raise ValueError('Проверь диапазон и интервал анализа Smart Reframing.')
                    return self._json({'ok':True,'id':app.jobs.submit(source_id,'smart_reframe_scan',
                        {'start_seconds':start,'end_seconds':min(end,meta['duration']),'sample_interval':interval})})
                if path == '/api/jobs/subtitle-render':
                    export_id=str(obj.get('export_id') or '')
                    artifact=app.repo.get_export(export_id)
                    if not artifact:raise ValueError('Выбери готовый экспорт.')
                    video=Path(artifact['path'])
                    subtitle=locate_subtitle_sidecar(video)
                    if not video.is_file() or not subtitle:raise ValueError('Сначала сохрани субтитры в Subtitle Studio.')
                    if obj.get('style','bold') not in {'clean','bold','boxed'} or obj.get('position','bottom') not in {'bottom','top','center'}:
                        raise ValueError('Неверный стиль или положение субтитров.')
                    from .caption_design import validate_font,read_sidecar,normalize_design
                    _,saved_design,_=read_sidecar(subtitle)
                    design=validate_font(obj.get('caption_design') or saved_design or normalize_design(style=obj.get('style','bold'),position=obj.get('position','bottom'),size=obj.get('size',100)),app.repo.root)
                    return self._json({'ok':True,'id':app.jobs.submit(artifact['source_id'],'subtitle_render',
                        {'export_id':export_id,'style':obj.get('style','bold'),'position':obj.get('position','bottom'),
                         'quality':obj.get('quality','balanced'),'size':obj.get('size',100),'caption_design':design})})
                if path == '/api/live-scout/browser/launch':
                    channel=str(obj.get('channel',''))
                    result=app.browser_capture.launch(channel)
                    return self._json({'ok':True,**result})
                if path == '/api/live-scout/browser/control-panel':
                    result=app.browser_capture.open_control_panel()
                    return self._json({'ok':True,**result})
                if path == '/api/live-scout/capture-start':
                    session=app.live_scout.capture_started(str(obj.get('session_id','')), str(obj.get('tab_title','Twitch')))
                    return self._json({'ok':True,'session':session})
                if path == '/api/live-scout/start':
                    session=app.live_scout.start(str(obj.get('channel','')),str(obj.get('profile','universal')),
                                                 str(obj.get('capture_surface','unknown')))
                    return self._json({'ok':True,'session':session,'capabilities':app.live_scout.capabilities()})
                if path == '/api/live-scout/metrics':
                    return self._json(app.live_scout.ingest(obj))
                if path == '/api/live-scout/marker':
                    marker=app.live_scout.add_manual_marker(
                        str(obj.get('session_id','')), str(obj.get('note','')),
                        pre_roll_seconds=obj.get('pre_roll_seconds',25),
                        post_roll_seconds=obj.get('post_roll_seconds',30))
                    return self._json({'ok':True,'event':marker})
                if path == '/api/live-scout/fingerprints':
                    if self.headers.get('Origin', '') != self._extension_origin() or not self._extension_authorized():
                        return self._error('Аудиоотпечатки принимаются только от авторизованного расширения.',403)
                    return self._json(app.live_scout.ingest_fingerprints(obj))
                if path == '/api/live-scout/stop':
                    return self._json({'ok':True,'session':app.live_scout.stop(str(obj.get('session_id','')))})
                if path == '/api/live-scout/vod':
                    session_id = str(obj.get('session_id',''))
                    url = validate_twitch_vod(str(obj.get('url','')))
                    session = app.live_scout.get_session(session_id)
                    if not session: raise ValueError('Сессия Live Scout не найдена.')
                    if session.get('status') == 'capturing': raise ValueError('Сначала останови Live Scout.')
                    source = next((s for s in app.repo.all('sources') if s.get('kind') == 'vod' and s.get('original') == url), None)
                    if source is None:
                        genre = {'talk':'talk','gaming':'gaming','podcast':'mixed'}.get(session.get('profile'),'auto')
                        source = app.add_vod(url, genre)
                    updated = app.live_scout.attach_vod(session_id, url, source['id'])
                    return self._json({'ok':True,'session':updated,'source':source})
                if path == '/api/live-scout/align':
                    session_id = str(obj.get('session_id',''))
                    session = app.live_scout.get_session(session_id)
                    if not session: raise ValueError('Сессия Live Scout не найдена.')
                    if not session.get('vod_url'): raise ValueError('Сначала сохрани ссылку на архивный VOD.')
                    from .remote import metadata
                    vod_info = metadata(session['vod_url'])
                    alignment = app.live_scout.align_vod(
                        session_id, vod_info,
                        playback_delay_seconds=obj.get('playback_delay_seconds',15),
                        manual_offset_seconds=obj.get('manual_offset_seconds'))
                    source_id = session.get('vod_source_id')
                    if source_id:
                        app.repo.update_source(source_id, name=vod_info['name'], duration=vod_info['duration'])
                    ranges = app.live_scout.recovery_ranges(
                        session_id, min_score=obj.get('min_score',25),
                        max_total_seconds=obj.get('max_total_seconds',3600),
                        max_segments=obj.get('max_segments',100))
                    return self._json({'ok':True,'alignment':alignment,'ranges':ranges,
                        'summary':{'count':len(ranges),'duration_seconds':round(sum(x['duration'] for x in ranges),1),
                                   'download_seconds':round(sum(x['duration'] for x in ranges),1),
                                   'vod_duration_seconds':vod_info['duration']}})
                if path == '/api/live-scout/fingerprint-align':
                    session_id = str(obj.get('session_id',''))
                    session = app.live_scout.get_session(session_id)
                    if not session: raise ValueError('Сессия Live Scout не найдена.')
                    if session.get('status') == 'capturing': raise ValueError('Сначала останови Live Scout.')
                    if not session.get('vod_url') or not session.get('alignment'):
                        raise ValueError('Сначала привяжи VOD и выполни первичное сопоставление таймкодов.')
                    if not session.get('vod_source_id') or not app.repo.get('sources',session.get('vod_source_id')):
                        raise ValueError('Источник VOD не привязан к сессии.')
                    radius = int(obj.get('radius_seconds',120))
                    if radius not in {60,120,180,300}: raise ValueError('Поисковый радиус: 60, 120, 180 или 300 секунд.')
                    summary = app.live_scout.fingerprint_summary(session_id)
                    if not summary.get('available'):
                        raise ValueError('Недостаточно аудиоотпечатков. Сессия должна быть записана в версии 0.17 или новее.')
                    job_id = app.jobs.submit(session['vod_source_id'],'live_fingerprint_align',
                                             {'session_id':session_id,'radius_seconds':radius})
                    return self._json({'ok':True,'id':job_id,'fingerprints':summary,
                                       'message':'Аудиосинхронизация поставлена в очередь.'})
                if path == '/api/live-scout/preview-recovery':
                    session_id = str(obj.get('session_id',''))
                    ranges = app.live_scout.recovery_ranges(session_id, min_score=obj.get('min_score',25),
                        max_total_seconds=obj.get('max_total_seconds',3600), max_segments=obj.get('max_segments',100),
                        extra_handle_seconds=obj.get('extra_handle_seconds',5), merge_gap_seconds=obj.get('merge_gap_seconds',8),
                        event_ids=obj.get('event_ids'))
                    return self._json({'ok':True,'ranges':ranges,'summary':{'count':len(ranges),'duration_seconds':round(sum(x['duration'] for x in ranges),1)}})
                if path == '/api/live-scout/recover':
                    session_id = str(obj.get('session_id',''))
                    session = app.live_scout.get_session(session_id)
                    if not session: raise ValueError('Сессия Live Scout не найдена.')
                    source_id = str(session.get('vod_source_id') or '')
                    if not source_id or not app.repo.get('sources', source_id):
                        raise ValueError('Источник VOD не привязан к сессии. Сохрани ссылку на VOD ещё раз.')
                    ranges = app.live_scout.recovery_ranges(
                        session_id, min_score=obj.get('min_score',25),
                        max_total_seconds=obj.get('max_total_seconds',3600),
                        max_segments=obj.get('max_segments',100), extra_handle_seconds=obj.get('extra_handle_seconds',5),
                        merge_gap_seconds=obj.get('merge_gap_seconds',8), event_ids=obj.get('event_ids'))
                    if not ranges: raise ValueError('По выбранному порогу не найдено подходящих диапазонов.')
                    options = {'session_id':session_id,'ranges':ranges,
                               'profile':session.get('profile','universal'),
                               'alignment':session.get('alignment') or {}}
                    job_id = app.jobs.submit(source_id, 'live_recover', options)
                    return self._json({'ok':True,'id':job_id,'ranges':ranges,
                        'summary':{'count':len(ranges),'duration_seconds':round(sum(x['duration'] for x in ranges),1)}})
                if path == '/api/sources/from-result':
                    source=app.add_result_source(str(obj.get('kind','')),str(obj.get('id','')),published=obj.get('published') is True)
                    media=Path(source['local_path'])
                    subtitle=media.with_suffix('.srt')
                    cues=[];design=None;caption_censor=None
                    if media.parent.name=='.editor' and subtitle.is_file() and subtitle.stat().st_size<=8_000_000:
                        try:
                            from .caption_design import read_sidecar
                            cues,design,caption_censor=read_sidecar(subtitle)
                            if any(len(c['text'].splitlines())>2 or c['end']-c['start']>3.2 for c in cues):
                                from .creator_tools import compact_caption_cues
                                cues=compact_caption_cues(cues,max_line=24 if source.get('height',0)>source.get('width',0) else 40,duration=source['duration'])
                        except (OSError,ValueError,UnicodeError):pass
                    censor_ranges=[]
                    censor_sidecar=media.with_suffix('.censor.json')
                    if media.parent.name=='.editor' and censor_sidecar.is_file() and censor_sidecar.stat().st_size<=8_000_000:
                        try:
                            from .profanity import normalize_mute_ranges
                            censor_ranges=normalize_mute_ranges(json.loads(censor_sidecar.read_text(encoding='utf-8')).get('ranges',[]),source['duration'])
                        except (OSError,ValueError,TypeError):pass
                    return self._json({'ok':True,'source':source,'editable_short':media.parent.name=='.editor','cues':cues,'censor_ranges':censor_ranges,'caption_design':design,'caption_censor':caption_censor})
                if path == '/api/sources/local':
                    return self._json({'ok':True,'source':app.add_local(str(obj.get('path','')), obj.get('genre','auto'))})
                if path == '/api/sources/vod':
                    source=app.add_vod(str(obj.get('url','')), obj.get('genre','auto'))
                    if obj.get('download',False) and dependency_status()['yt_dlp']:
                        app.jobs.submit(source['id'], 'download')
                    return self._json({'ok':True,'source':source})
                if path == '/api/jobs/vod-info':
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')), 'vod_info')})
                if path == '/api/jobs/section':
                    from .remote import validate_section
                    validate_section(obj.get('start'),obj.get('end'))
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')), 'section',obj)})
                if path == '/api/preflight':
                    from .diagnostics import preflight
                    source=app.repo.get('sources',str(obj.get('source_id','')))
                    if not source:raise ValueError('Выберите исходное видео.')
                    return self._json({'ok':True,**preflight(obj,source,app.repo.settings['output_dir'])})
                if path == '/api/history/preview':
                    return self._json({'ok':True, **app.jobs.clean_history(obj.get('media'))})
                if path == '/api/history/clear':
                    digest = obj.get('fingerprint')
                    if obj.get('confirmed') is not True or not isinstance(digest, str) or not digest:
                        raise ValueError('Проверьте список и подтвердите очистку.')
                    return self._json({'ok':True, **app.jobs.clean_history(obj.get('media'), digest)})
                if path == '/api/production/jobs/delete':
                    if obj.get('confirmed') is not True:raise ValueError('Подтвердите удаление файлов работы.')
                    return self._json({'ok':True,**app.jobs.delete_production(str(obj.get('job_id','')))})
                if path == '/api/production/preferences':
                    value=obj.get('preferences')
                    if not isinstance(value,dict):raise ValueError('Некорректные параметры.')
                    keys={'output','target_minutes','short_count','short_min_seconds','short_max_seconds','short_framing','genre','analysis','whisper_model','ollama_model','quality','min_score','resolution','editorial_brief','combine_shorts','webcam_mode','webcam_size','encoder','short_subtitles','short_pacing','censor_profanity','webcam_layout_revision','webcam_split_screen','webcam_trim_borders','long_mode','retain_percent','conversation_focus','mirror','gray_tint','gray_strength','long_framing','caption_censor'}
                    clean={k:v for k,v in value.items() if k in keys and type(v) in (str,int,float,bool)}
                    if 'caption_design' in value:
                        from .caption_design import validate_font
                        clean['caption_design']=validate_font(value['caption_design'],app.repo.root)
                    if len(json.dumps(clean))>8000:raise ValueError('Слишком большие настройки.')
                    from .core import atomic_write_json
                    atomic_write_json(app.repo.root/'production_preferences.json',clean)
                    return self._json({'ok':True})
                if path == '/api/workbench/draft':
                    if obj.get('clear') is True:
                        (app.repo.root/'workbench_draft.json').unlink(missing_ok=True)
                        return self._json({'ok':True})
                    draft=obj.get('draft')
                    if not isinstance(draft,dict) or not isinstance(draft.get('snapshot'),str) or len(draft['snapshot'])>5_000_000:
                        raise ValueError('Некорректный черновик.')
                    value=json.loads(draft['snapshot'])
                    if not isinstance(value,dict) or not isinstance(value.get('tracks'),list) or len(value['tracks'])>64 or sum(len(t.get('clips',[])) for t in value['tracks'] if isinstance(t,dict))>600:
                        raise ValueError('Недопустимый размер проекта.')
                    from .core import atomic_write_json
                    atomic_write_json(app.repo.root/'workbench_draft.json',draft)
                    return self._json({'ok':True})
                if path == '/api/production/start':
                    from .production import submit_production
                    return self._json({'ok':True,**submit_production(app,obj)})
                if path == '/api/jobs/local-auto':
                    from .diagnostics import preflight
                    source=app.repo.get('sources',str(obj.get('source_id','')))
                    if not source:raise ValueError('Выберите исходное видео.')
                    checked=preflight(obj,source,app.repo.settings['output_dir'])
                    if not checked['ready']:raise ValueError('Предпроверка: '+'; '.join(checked['blockers']))
                    return self._json({'ok':True,'id':app.jobs.submit(source['id'],'local_auto',obj)})
                if path == '/api/jobs/remote-auto':
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')), 'remote_auto',obj)})
                if path == '/api/jobs/quick-export':
                    clips=obj.get('clips')
                    if not isinstance(clips,list) or not 1<=len(clips)<=20:
                        raise ValueError('Выбери от 1 до 20 моментов для экспорта.')
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')), 'quick_export',obj)})
                if path == '/api/jobs/segment-batch':
                    source_id=str(obj.get('source_id',''))
                    source=app.repo.get('sources',source_id)
                    if not source:raise ValueError('Выбери источник из медиатеки.')
                    local=Path(source['local_path']) if source.get('local_path') else None
                    if source.get('kind')!='vod' and not (local and local.is_file()):
                        raise ValueError('Для пакетной нарезки нужен локальный файл или Twitch VOD.')
                    from .creator_tools import build_segment_ranges, validate_creator_options
                    if local and local.is_file():
                        meta=probe_video(local)
                        validate_creator_options(obj,meta['width'],meta['height'])
                        duration=meta['duration']
                    else:
                        validate_creator_options(obj,1280,720)
                        duration=float(source.get('duration') or 0)
                    if duration>0:
                        build_segment_ranges(duration,start=obj.get('range_start_seconds',0),
                            end=obj.get('range_end_seconds',duration),mode=obj.get('split_mode','duration'),
                            segment_seconds=obj.get('segment_seconds',300),
                            segment_count=obj.get('segment_count',10),
                            overlap_seconds=obj.get('overlap_seconds',0),
                            max_segments=120 if not (local and local.is_file()) else 1200)
                    return self._json({'ok':True,'id':app.jobs.submit(source_id,'segment_batch',obj)})
                if path == '/api/jobs/refine-candidates':
                    source_id=str(obj.get('source_id',''))
                    ids=obj.get('candidate_ids')
                    if not isinstance(ids,list) or not 1<=len(ids)<=20:
                        raise ValueError('Выбери от 1 до 20 кандидатов для проверки.')
                    source=app.repo.get('sources',source_id)
                    if not source or source.get('kind')!='vod':raise ValueError('Выбери Twitch VOD.')
                    for ident in ids:
                        if not re.fullmatch(r'[a-f0-9]{12}',str(ident or '')):
                            raise ValueError('Некорректный ID кандидата.')
                        candidate=app.repo.highlight(str(ident))
                        if not candidate or candidate['source_id']!=source_id:
                            raise ValueError('Один из кандидатов не принадлежит выбранному VOD.')
                    return self._json({'ok':True,'id':app.jobs.submit(source_id,'candidate_refine',obj)})
                if path == '/api/jobs/timeline-subtitles':
                    from .project import validate_project
                    source_id=str(obj.get('source_id',''))
                    if not app.repo.get('sources',source_id):raise ValueError('Источник не найден.')
                    if obj.get('speech_action','captions') not in {'captions','censor'}:raise ValueError('Неизвестная операция распознавания.')
                    language=obj.get('language','auto')
                    if language not in {'auto','ru','en','uk','de','es','fr'}:raise ValueError('Неподдерживаемый язык распознавания.')
                    obj['language']=language
                    raw=obj.get('project')
                    if not isinstance(raw,dict):raise ValueError('Нет монтажного проекта.')
                    from .project_render import audible_project_clips
                    from .whisper_delivery import cached_model_path
                    catalog=app.project_source_catalog(raw,source_id)
                    obj['project']=validate_project(raw,catalog,source_id)
                    if not audible_project_clips(obj['project'],catalog):
                        raise ValueError('В монтажном проекте нет активного звука. Проверьте аудио видео, Mute/Solo и громкость.')
                    model=obj.get('whisper_model','base')
                    if model not in {'tiny','base','small','medium'}:raise ValueError('Неверная модель Whisper.')
                    if not dependency_status().get('faster_whisper') or cached_model_path(model) is None:
                        raise ValueError(f'Для обработки речи нужна установленная модель Whisper {model}. Выберите скачанную модель или установите её в разделе AI.')
                    return self._json({'ok':True,'id':app.jobs.submit(source_id,'timeline_subtitles',obj)})
                if path == '/api/jobs/timeline':
                    source_id=str(obj.get('source_id',''))
                    if not app.repo.get('sources',source_id):raise ValueError('Источник проекта не найден.')
                    if isinstance(obj.get('project'),dict):
                        from .project import validate_project
                        sources=app.project_source_catalog(obj['project'],source_id)
                        obj['project']=validate_project(obj['project'],sources,source_id)
                        from .export_paths import export_name
                        obj['export_name']=export_name(obj.get('export_name',''))
                        obj['export_dir']=app.repo.settings['output_dir']
                    return self._json({'ok':True,'id':app.jobs.submit(source_id,'timeline',obj)})
                if path == '/api/timeline/save':
                    source_id=str(obj.get('source_id',''))
                    source=app.repo.get('sources',source_id)
                    if not source:raise ValueError('Источник не найден.')
                    if isinstance(obj.get('project'),dict):
                        from .project import validate_project
                        sources=app.project_source_catalog(obj['project'],source_id)
                        checked=validate_project(obj['project'],sources,source_id)
                        plan={'project':checked,'mode':'multitrack_project','warnings':[],
                              'metrics':{'track_count':len(checked['tracks']),
                              'clip_count':sum(len(t['clips']) for t in checked['tracks']),
                              'duration_seconds':checked['duration'],'fps':checked['fps']}}
                        ident=app.repo.save_plan(source_id,{**obj,'project':checked},plan)
                        return self._json({'ok':True,'plan_id':ident})
                    from .timeline import validate_timeline
                    input_job_id=str(obj.get('input_job_id',''))
                    input_export_id=str(obj.get('input_export_id',''))
                    if input_export_id:
                        artifact=app.repo.get_export(input_export_id)
                        if not artifact or artifact['source_id']!=source_id:raise ValueError('Экспорт недоступен.')
                        target=Path(artifact['path'])
                    elif input_job_id:
                        parent=app.repo.get('jobs',input_job_id)
                        if not parent or parent['source_id']!=source_id or parent['status']!='completed':raise ValueError('Экспорт недоступен.')
                        target=Path(parent['output_path'])
                    else:
                        target=Path(source['local_path']) if source['local_path'] else None
                    if target is None or not target.is_file():raise ValueError('Сначала скачайте материал.')
                    checked=validate_timeline(obj,probe_video(target)['duration'])
                    plan={'scenes':checked['clips'],'mode':'manual_timeline','warnings':[],
                          'metrics':{'selected_count':len(checked['clips'])}}
                    ident=app.repo.save_plan(source_id,obj,plan)
                    return self._json({'ok':True,'plan_id':ident})
                if path == '/api/jobs/edit':
                    if obj.get('aspect','16:9') not in {'16:9','9:16','1:1'}:
                        raise ValueError('Недопустимое соотношение сторон.')
                    if obj.get('framing','contain') not in {'contain','crop','blur_background'}:
                        raise ValueError('Недопустимое кадрирование.')
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')), 'edit',obj)})
                if path == '/api/review/decision':
                    source_id=str(obj.get('source_id',''))
                    if not re.fullmatch(r'[a-f0-9]{12}',source_id):raise ValueError('Некорректный источник.')
                    app.repo.decision(source_id,str(obj.get('kind','')),str(obj.get('item_id','')),
                                      str(obj.get('decision','')),str(obj.get('note','')))
                    return self._json({'ok':True})
                if path == '/api/jobs/monologues':
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')),'monologues',obj)})
                if path == '/api/jobs/analyze':
                    source_id=str(obj.get('source_id',''))
                    backend=obj.get('backend','speech')
                    if backend not in {'audio','speech','ollama','visual','multimodal','vision_ollama'}:raise ValueError('Некорректный режим анализа.')
                    if obj.get('whisper_model','base') not in {'tiny','base','small','medium'}:
                        raise ValueError('Некорректная модель Whisper.')
                    if obj.get('language','auto') not in {'auto','ru','en','uk','de','es','fr'}:
                        raise ValueError('Некорректный язык.')
                    return self._json({'ok':True,'id':app.jobs.submit(source_id,'analyze',obj)})
                if path == '/api/jobs/highlight':
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')),'highlight',obj)})
                if path == '/api/jobs/director':
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')),'director',obj)})
                if path == '/api/jobs/batch':
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')),'batch',obj)})
                if path == '/api/jobs/compilation':
                    return self._json({'ok':True,'id':app.jobs.submit(str(obj.get('source_id','')),'compilation',obj)})
                if path == '/api/jobs/download':
                    return self._json({'ok':True, 'id':app.jobs.submit(str(obj.get('source_id','')), 'download')})
                if path == '/api/jobs/sample':
                    source_id = str(obj.get('source_id',''))
                    start = obj.get('start_seconds',0)
                    duration = obj.get('duration_seconds',30)
                    if type(start) not in {int,float} or not 0 <= start <= 1_000_000:
                        raise ValueError('Некорректное время начала.')
                    if type(duration) is not int or not 3 <= duration <= 180:
                        raise ValueError('Тестовый отрезок должен длиться от 3 до 180 секунд.')
                    if obj.get('aspect','16:9') not in {'16:9','9:16','1:1'}:
                        raise ValueError('Неизвестный формат.')
                    if obj.get('framing','contain') not in {'contain','crop'}:
                        raise ValueError('Некорректное кадрирование.')
                    if obj.get('quality','balanced') not in {'fast','balanced','high'}:
                        raise ValueError('Неизвестный профиль качества.')
                    return self._json({'ok':True,'id':app.jobs.submit(source_id,'sample',obj)})
                if path == '/api/jobs/retry':
                    app.jobs.retry(str(obj.get('job_id','')))
                    return self._json({'ok':True})
                if path == '/api/jobs/cancel':
                    app.jobs.cancel(str(obj.get('job_id','')))
                    return self._json({'ok':True})
                if path == '/api/settings/portable-export':
                    settings=app.repo.save_settings({'output_dir':str(app.repo.default_export_dir)})
                    return self._json({'ok':True,'settings':settings})
                if path == '/api/settings':
                    settings=app.repo.save_settings(obj)
                    return self._json({'ok':True,'settings':settings})
                if path == '/api/open-dir':
                    kind = obj.get('kind')
                    if kind == 'exports': directory=Path(app.repo.settings['output_dir'])
                    elif kind == 'timeline_export':
                        job=app.repo.get('jobs',str(obj.get('job_id') or ''))
                        if not job or job['kind']!='timeline':raise ValueError('Экспорт не найден.')
                        if job.get('output_path') and Path(job['output_path']).is_file():directory=Path(job['output_path']).parent
                        else:directory=Path(json.loads(job['options']).get('export_dir') or app.repo.settings['output_dir'])
                    elif kind == 'job':
                        job=app.repo.get('jobs',str(obj.get('job_id') or ''))
                        if not job or not job.get('output_path') or not Path(job['output_path']).is_file():
                            raise ValueError('Готовый экспорт не найден.')
                        directory=Path(job['output_path']).parent

                    elif kind == 'downloads': directory=app.repo.root/'downloads'
                    elif kind == 'imports': directory=app.repo.root/'imports'
                    elif kind == 'data': directory=app.repo.root
                    else: raise ValueError('Неизвестная папка.')
                    directory.mkdir(parents=True,exist_ok=True)
                    if sys.platform == 'win32': os.startfile(str(directory))
                    elif sys.platform == 'darwin': subprocess.Popen(['open',str(directory)])
                    else:
                        if not shutil.which('xdg-open'): raise ValueError('Файловый менеджер не обнаружен.')
                        subprocess.Popen(['xdg-open',str(directory)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    return self._json({'ok':True})
                return self._error('Маршрут не найден.',404)
            except ValueError as ex: return self._error(str(ex))
            except OSError as ex: return self._error('Ошибка файловой системы: '+str(ex))
            except Exception as ex:
                print('Unhandled API exception:', repr(ex))
                return self._error('Внутренняя ошибка приложения.',500)

        def _upload(self,editor=False):
            try: size=int(self.headers.get('Content-Length','0'))
            except ValueError: raise ValueError('Размер файла не указан.')
            if not 1 <= size <= 40*1024**3: raise ValueError('Допустимый размер видео: до 40 ГБ.')
            raw=self.headers.get('X-Filename','')
            name=Path(urllib.parse.unquote(raw).replace('\\','/')).name[:180]
            from .editor_media import EDITOR_EXT,import_editor_media
            allowed=EDITOR_EXT if editor else {'.mp4','.mkv','.mov','.webm','.avi','.m4v','.ts','.flv'}
            if not name or Path(name).suffix.lower() not in allowed:
                raise ValueError('Выберите видео поддерживаемого формата.')
            genre=self.headers.get('X-Genre','auto')
            if genre not in GENRES: raise ValueError('Неверная категория видео.')
            root=app.repo.root/'imports'; root.mkdir(exist_ok=True)
            dest=root/(new_id()+'_'+name)
            try:
                with dest.open('xb') as file:
                    left=size
                    while left:
                        data=self.rfile.read(min(1024*1024,left))
                        if not data: raise ValueError('Соединение прервалось до окончания загрузки файла.')
                        file.write(data); left-=len(data)
                source=import_editor_media(app,dest,name,force_audio=self.headers.get('X-Voiceover')=='1') if editor else app.add_local(str(dest),genre)
                return self._json({'ok':True,'source':source})
            except Exception:
                dest.unlink(missing_ok=True)
                raise
    return Handler


def create_app_server(port: int = 0, data_dir: Path | None = None):
    app = Application(data_dir)
    try:
        server = ThreadingHTTPServer(('127.0.0.1', port), make_handler(app))
        address = f'http://127.0.0.1:{server.server_port}'
        app.set_server_url(address)
    except Exception:
        app.close()
        raise
    return app, server, address


def start_app(port: int = 0, auto_browser: bool = True, data_dir: Path | None = None):
    app, server, address = create_app_server(port, data_dir)
    print('Twitch AI Clipper v0.41.3 — локальный адрес:', address, flush=True)
    if auto_browser:
        threading.Timer(0.6, lambda: webbrowser.open(address)).start()
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.close()
