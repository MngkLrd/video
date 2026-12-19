"""Delete one finished production job and its own generated media.

Never traverse arbitrary output directories, symlinks or junctions. Source
files and files still registered to another job are protected.
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

JOB_KINDS={'local_auto','remote_auto','batch','compilation'}
TERMINAL={'completed','failed','cancelled','interrupted'}
MEDIA=re.compile(r'(?:short_\d{1,4}|compilation|long_compilation|conversation)\.(?:mp4|srt|report\.json|censor\.json)$',re.I)
META={'QA_MANIFEST.json','batch.report.json','exports.json','production_result.json'}


def new_output_folder(root,kind,ident):
    """Reserve a fresh directory. Published clips may already have manual edits."""
    if kind not in ('batch','remote') or not re.fullmatch(r'[a-zA-Z0-9_-]+',ident):
        raise ValueError('Некорректный идентификатор нарезки.')
    folder=root/f'{kind}_{ident}'
    try:
        folder.mkdir(parents=True,exist_ok=False)
    except FileExistsError:
        folder=root/f'{kind}_{ident}_retry_{uuid.uuid4().hex[:12]}'
        folder.mkdir(exist_ok=False)
    return folder


def retry_folder(name,ident):
    return bool(re.fullmatch(r'(?:batch|remote)_'+re.escape(ident)+r'_retry_[a-f0-9]{12}',name))

def _resolved(value):
    if not value:return None
    try:return Path(value).expanduser().resolve()
    except (OSError,ValueError,RuntimeError):return None

def _link(p):
    return p.is_symlink() or getattr(p,'is_junction',lambda:False)()

def _safe_dir(p):
    return p.is_dir() and not _link(p) and p.resolve()==p.parent.resolve()/p.name

def delete_job_outputs(repo,job):
    ident=job['id']
    if not re.fullmatch(r'[a-f0-9]{12}',ident) or job['kind'] not in JOB_KINDS:
        raise ValueError('Удалять можно только работы из раздела производства.')
    if job['status'] not in TERMINAL:raise ValueError('Сначала остановите активную работу.')
    owned_names={f'batch_{ident}',f'remote_{ident}',f'conversation_{ident}'}
    with repo.lock:
        conn=repo.conn
        exports=[dict(x) for x in conn.execute('SELECT id,path FROM exports WHERE job_id=?',(ident,))]
        protected={_resolved(x[0]) for sql in (
            'SELECT local_path FROM sources WHERE local_path<>""',
            'SELECT path FROM exports WHERE job_id<>?',
            'SELECT output_path FROM jobs WHERE id<>? AND output_path<>""')
            for x in conn.execute(sql,() if '?' not in sql else (ident,))}
        protected.discard(None)
        tokens=[ident,*[e['id'] for e in exports]]
        for r in conn.execute("SELECT options FROM jobs WHERE id<>? AND status IN ('queued','running')",(ident,)):
            if any(token in str(r['options']) for token in tokens):
                raise ValueError('Результат этой работы используется в активной задаче. Дождитесь её завершения.')
        recorded=[Path(v) for v in [job.get('output_path'),*[e['path'] for e in exports]] if v]
        root=Path(repo.settings['output_dir']).resolve()
        folders={root/name for name in owned_names}
        # Only known exports can establish ownership of a specific retry.
        # Do not search for other folders with a similar prefix.
        retries={p.parent for p in recorded if retry_folder(p.parent.name,ident)
                 and p.is_absolute() and p.suffix.lower()=='.mp4'}
        owned_names.update(p.name for p in retries)
        standalone=[]
        for item in recorded:
            if item.parent.name in owned_names:
                folders.add(item.parent)
            elif job['kind']=='compilation' and item.is_absolute() and f'_{ident}_' in item.stem and item.suffix.lower()=='.mp4':
                standalone.append(item)
            elif item.exists():
                raise ValueError('Путь одного из результатов не относится к этой работе. Удаление остановлено.')
        candidates=set()
        dirs=set()
        def add(p):
            # Never follow redirects or directories in a file slot.
            if not p.exists() and not p.is_symlink():return
            if _link(p) or p.resolve()!=p.parent.resolve()/p.name or not p.is_file():
                raise ValueError('В папке результатов обнаружена ссылка или необычный файл. Удаление остановлено.')
            if p.resolve() in protected:
                raise ValueError('Один из файлов используется в медиатеке или другой работе. Удаление остановлено.')
            candidates.add(p)
        for folder in folders:
            if not folder.exists() and not folder.is_symlink():continue
            if not _safe_dir(folder):raise ValueError('Папка результатов перенаправлена. Удаление остановлено.')
            dirs.add(folder)
            for child in folder.iterdir():
                if MEDIA.fullmatch(child.name) or child.name in META or re.fullmatch(r'\.compilation_[a-f0-9]{12}\.partial\.mp4',child.name) or child.name==f'.{ident}.partial.mp4':
                    add(child)
            for name in ('.editor','.previous_subtitles'):
                sub=folder/name
                if not sub.exists() and not sub.is_symlink():continue
                if not _safe_dir(sub):raise ValueError('В папке монтажа обнаружена ссылка. Удаление остановлено.')
                dirs.add(sub)
                for child in sub.iterdir():
                    if MEDIA.fullmatch(child.name) or name=='.previous_subtitles' and re.fullmatch(r'(?:short_\d{1,4}|compilation|long_compilation|conversation)_[a-f0-9]{12}\.srt',child.name):
                        add(child)
        # Interrupted renders can leave dedicated temp folders. Limit cleanup
        # to the application's known media/manifest patterns in these folders.
        temp_name=re.compile(r'(?:clipper_|short_publish_|short_parts_|conversation_parts_)[a-z0-9_]{8}$|\.publish_recovery_[a-f0-9]{12}$',re.I)
        temp_file=re.compile(r'(?:scene_\d+|part_\d+|chapter_\d+|combined|short_\d{1,4}|compilation|conversation|long_compilation)\.(?:mp4|srt|report\.json|censor\.json)$|(?:\d+_)?(?:short_\d{1,4}|long_compilation|compilation|conversation)\.(?:mp4|srt|report\.json|censor\.json)$|(?:factory|folder|parts)\.ffconcat$|scenes\.txt$|caption\.ass$',re.I)
        def clean_temp(folder,depth=0):
            if depth>4 or not _safe_dir(folder):return
            dirs.add(folder)
            for child in folder.iterdir():
                if child.name=='.editor' or temp_name.fullmatch(child.name):
                    clean_temp(child,depth+1)
                elif temp_file.fullmatch(child.name):add(child)
        for folder in tuple(dirs):
            if folder.name in owned_names:
                for child in folder.iterdir():
                    if temp_name.fullmatch(child.name):clean_temp(child)
        if job['kind']=='compilation':add(root/f'.{ident}.partial.mp4')
        for item in recorded:
            if item.parent.name in owned_names and item.parent in dirs and item.suffix.lower()=='.mp4':
                for suffix in ('.mp4','.srt','.report.json','.censor.json','.captions.json'):
                    add(item.with_suffix(suffix))
                    master=item.parent/'.editor'/item.name
                    if master.parent in dirs:add(master.with_suffix(suffix))
        for item in standalone:
            for suffix in ('.mp4','.srt','.report.json','.censor.json','.captions.json'):
                add(item.with_suffix(suffix))
        # The selection and Ollama log are specific to the job; source-level
        # analysis, transcripts, presets and plans remain intact.
        for p in (repo.root/'production_jobs'/f'{ident}.json',repo.root/'logs'/f'ollama_{ident}.log'):
            if p.exists() and _safe_dir(p.parent):add(p)
        # Rename first, on the same filesystem. If a file is still open or
        # permission is denied, restore every previous rename and keep the job.
        staged=[]
        try:
            for index,p in enumerate(sorted(candidates,key=str)):
                tmp=p.parent/f'.deleting_{ident}_{uuid.uuid4().hex[:8]}_{index}'
                size=p.stat().st_size
                p.replace(tmp);staged.append((p,tmp,size))
            with conn:
                conn.execute('DELETE FROM exports WHERE job_id=?',(ident,))
                conn.execute('DELETE FROM jobs WHERE id=?',(ident,))
        except Exception:
            for original,tmp,_ in reversed(staged):
                if tmp.exists():tmp.replace(original)
            raise
        count=0;freed=0;left=[]
        for original,tmp,size in staged:
            try:tmp.unlink(missing_ok=True);count+=1;freed+=size
            except OSError:left.append(str(tmp))
        for folder in sorted(dirs,key=lambda p:len(p.parts),reverse=True):
            try:folder.rmdir() # never remove unrelated files
            except OSError:pass
        return {'deleted_files':count,'freed_bytes':freed,'remaining_files':left}
