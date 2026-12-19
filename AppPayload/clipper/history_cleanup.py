"""Explicit cleanup of terminal history and registered, app-owned outputs."""
from __future__ import annotations

import hashlib
import json
import re
import stat
import uuid
from pathlib import Path

from .job_cleanup import TERMINAL, META, _link, retry_folder
from .saved_media import library_root

_ID = re.compile(r'[a-f0-9]{12}')
_JOB_VIDEO = {'sample', 'edit', 'section', 'highlight', 'compilation', 'timeline',
              'batch', 'local_auto', 'remote_auto', 'quick_export', 'segment_batch', 'subtitle_render'}
_FOLDERS = ('batch_', 'remote_', 'conversation_', 'quick_shorts_', 'subtitle_render_')
_SUFFIXES = ('.report.json', '.censor.json', '.captions.json', '.srt')


def _path(value):
    # Rust's canonicalize() prefixes local Windows drive paths with \\?\.
    text = str(value)
    if re.match(r'^\\\\\?\\[A-Za-z]:\\', text):
        text = text[4:]
    return Path(text)


def _safe(p):
    """No UNC paths, path escapes, redirected parents or junctions."""
    if not p.is_absolute() or '..' in p.parts or str(p).startswith(('\\\\', '//')):
        return False
    try:
        return all(not _link(part) for part in (*reversed(p.parents), p)) and p.resolve() == p
    except (OSError, ValueError, RuntimeError):
        return False


def _info(path):
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise ValueError('Файл перенаправлен или у него несколько имён.')
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def _plan(repo, remove_media):
    db = repo.conn
    jobs = {row['id']: dict(row) for row in db.execute('SELECT id,status,kind,output_path FROM jobs ORDER BY id')}
    if any(row['status'] not in TERMINAL for row in jobs.values()):
        raise ValueError('Сначала завершите или отмените задания в очереди.')
    # Deliberately read the full tables, including items outside the UI's 250-row page.
    exports = list(db.execute('SELECT id,job_id,path FROM exports ORDER BY id'))
    protected = set()
    for row in db.execute('SELECT local_path,original FROM sources'):
        for name in row:
            if name and _path(name).is_absolute():
                protected.add(_path(name))
                try:
                    protected.add(_path(name).resolve())
                except (OSError, ValueError, RuntimeError):
                    pass
    base = _path(repo.root)
    shared = _path(library_root(repo.root))
    roots = {p for p in {_path(repo.settings['output_dir']), _path(repo.default_export_dir)} if _safe(p)}
    files, skipped, folders, missing, entries = {}, set(), set(), set(), set()
    videos, logs = set(), set()

    def add(path, group=None):
        if path in files:
            return
        try:
            if path in protected or shared in path.parents or not _safe(path):
                skipped.add(path)
                return
            info = _info(path)
        except (OSError, ValueError):
            skipped.add(path)
            return
        if info is not None:
            files[path] = info
            if group is not None:
                group.add(path)

    def media(path, ident):
        if path.suffix.lower() != '.mp4' or not _ID.fullmatch(ident) or not _safe(path):
            skipped.add(path)
            return
        folder = path.parent
        owned = folder.parent in roots and (folder.name in {prefix+ident for prefix in _FOLDERS}
                                            or retry_folder(folder.name,ident))
        if folder not in roots and not owned and not (folder.parent in roots and folder.name in ('sections','timelines')):
            skipped.add(path)
            return
        add(path, videos)
        if path in skipped:
            return
        # The report belongs to the MP4. Only pick up subtitle sidecars
        # inside job-specific directories, never a user's adjacent SRT.
        report = path.with_suffix('.report.json')
        if owned:
            add(report)
        elif _safe(report) and report.is_file() and report.stat().st_size <= 8_000_000:
            try:
                meta = json.loads(report.read_text(encoding="utf-8-sig"))
                if isinstance(meta, dict) and 'verified' in meta and ('renderer' in meta or 'project' in meta):
                    add(report)
            except (OSError, ValueError):
                pass
        if owned:
            folders.add(folder)
            for suffix in _SUFFIXES:
                add(path.with_suffix(suffix))
            master = folder/'.editor'/path.name
            add(master, videos)
            if master not in skipped:
                for suffix in _SUFFIXES:
                    add(master.with_suffix(suffix))
            if _safe(master.parent) and master.parent.is_dir():
                folders.add(master.parent)

    for row in exports:
        path = _path(row['path'])
        try:
            absent = not row['path'] or (_safe(path) and not path.exists())
        except OSError:
            absent = False
        if absent:
            missing.add(row['id'])
        if remove_media or absent:
            entries.add(row['id'])
        if remove_media and row['path']:
            media(path, row['job_id'])
    for ident, job in jobs.items():
        if not _ID.fullmatch(ident):
            continue
        if remove_media and job['kind'] in _JOB_VIDEO and job['output_path']:
            p = _path(job['output_path'])
            if p.suffix.lower() == '.mp4':
                media(p, ident)
        if remove_media and job['kind'] in _JOB_VIDEO:
            for root in roots:
                for prefix in _FOLDERS:
                    folder = root/(prefix+ident)
                    if folder.is_dir() and _safe(folder):
                        folders.add(folder)
    for folder in tuple(folders):
        if folder.name != '.editor':
            for name in META | {'segments.json'}:
                add(folder/name)
    # The current native UI and backend logs are open. Only clear older
    # rotations and the application's dedicated per-job logs.
    log_dir = base/'logs'
    if _safe(log_dir) and log_dir.is_dir():
        for p in log_dir.iterdir():
            if re.fullmatch(r'[\w.-]+\.log(?:\.\d+)?', p.name, re.I):
                add(p, logs)
    for p in base.iterdir():
        if re.fullmatch(r'native-(?:backend|ui)\.log\.\d+',p.name):
            add(p, logs)
    selection = base/'production_jobs'
    if _safe(selection) and selection.is_dir():
        for p in selection.iterdir():
            if _ID.fullmatch(p.stem) and p.suffix == '.json':
                add(p, logs)

    physical = sorted((str(p), info) for p, info in files.items())
    signature = json.dumps([remove_media, jobs, sorted(entries), sorted(missing),
                            physical, sorted(map(str,skipped))], sort_keys=True)
    summary = dict(jobs=len(jobs), exports=len(entries), missing=len(missing), videos=len(videos),
                   logs=len(logs), files=len(files), bytes=sum(v[2] for v in files.values()),
                   paths=[s for s,_ in physical], skipped=sorted(map(str,skipped)),
                   fingerprint=hashlib.sha256(signature.encode()).hexdigest())
    return summary, jobs, entries, files, folders


def cleanup(repo, remove_media, fingerprint=None):
    if type(remove_media) is not bool:
        raise ValueError('Выберите режим очистки.')
    with repo.lock:
        summary, jobs, entries, files, folders = _plan(repo, remove_media)
        if fingerprint is None:
            return summary
        if not fingerprint or fingerprint != summary['fingerprint']:
            raise ValueError('Состав файлов или истории изменился. Обновите список перед удалением.')
        staged = []
        try:
            with repo.conn:
                repo.conn.execute('BEGIN IMMEDIATE')
                for path, info in files.items():
                    if not _safe(path) or _info(path) != info:
                        raise ValueError('Список файлов изменился. Повторите проверку.')
                    tmp = path.with_name('.cleanup_'+uuid.uuid4().hex)
                    path.rename(tmp)
                    staged.append((path, tmp))
                repo.conn.executemany('DELETE FROM exports WHERE id=?', ((key,) for key in entries))
                repo.conn.executemany('DELETE FROM jobs WHERE id=?', ((key,) for key in jobs))
        except Exception:
            for path, tmp in reversed(staged):
                if not path.exists():
                    tmp.rename(path)
            raise
        leftovers = []
        for _, tmp in staged:
            try:
                tmp.unlink()
            except OSError:
                leftovers.append(str(tmp))
        for folder in sorted(folders, key=lambda p: len(p.parts), reverse=True):
            try:
                if _safe(folder):
                    folder.rmdir()  # only if empty
            except OSError:
                pass
        summary.update(removed=len(staged)-len(leftovers), remaining=leftovers)
        return summary
