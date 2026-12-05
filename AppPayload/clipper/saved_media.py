"""Explicitly pinned production Shorts, independent of version-local SQLite and export folders."""
from __future__ import annotations
import hashlib,json,os,re,shutil,tempfile,threading,subprocess
from pathlib import Path
from .core import atomic_write_json,probe_video,timestamp
from .short_captions import editable_master
from .caption_design import read_sidecar

def library_root(repo_root):
    override=os.environ.get('CLIPPER_SHARED_LIBRARY')
    if override:return Path(override).expanduser().resolve()
    if os.name=='nt':
        home=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData'/'Local')
        return home/'Twitch AI Clipper'/'MediaLibrary'
    return Path(repo_root)/'saved_media'

def _read(p):
    if p.stat().st_size>8_000_000:raise ValueError('Слишком большой файл метаданных.')
    return json.loads(p.read_text(encoding='utf-8'))

def edit_data(path,duration):
    path=Path(path);cues=[];design=None;censor=None;ranges=[]
    subtitle=path.with_suffix('.srt')
    if subtitle.is_file() and subtitle.stat().st_size<=8_000_000:
        try:cues,design,censor=read_sidecar(subtitle)
        except (OSError,ValueError,TypeError):pass
    sidecar=path.with_suffix('.censor.json')
    if sidecar.is_file():
        from .profanity import normalize_mute_ranges
        try:ranges=normalize_mute_ranges(_read(sidecar).get('ranges',[]),duration)
        except (OSError,ValueError,TypeError):pass
    return {'cues':cues,'caption_design':design,'caption_censor':censor,'censor_ranges':ranges}

class SavedMedia:
    def __init__(self,repo):
        self.repo=repo;self.root=library_root(repo.root);self.lock=threading.RLock()
    def _register(self,folder,meta):
        ident=folder.name
        if not re.fullmatch(r'[a-f0-9]{12}',ident):raise ValueError('Некорректный ID медиатеки.')
        path=folder/'master.mp4'
        if not path.is_file() or path.stat().st_size!=meta['size']:raise ValueError('Сохранённый мастер отсутствует или повреждён.')
        now=meta['added_at']
        record={'id':ident,'kind':'saved_short','name':meta['name'],'original':'saved:'+meta['export_id'],'local_path':str(path),'genre':'auto','status':'ready','error':'','added_at':now,'updated_at':now,**{k:meta[k] for k in ('duration','width','height','size','fps_num','fps_den','audio')}}
        with self.repo.lock:
            old=self.repo.get('sources',ident)
            if old and old['kind']!='saved_short':
                if old['local_path']!=str(path):raise ValueError('Совпадение ID в медиатеке.')
                self.repo.execute("UPDATE sources SET kind='saved_short',original=? WHERE id=?",(record['original'],ident))
            if not old:self.repo.add_source(record)
            elif old['local_path']!=str(path) or old['status']!='ready':self.repo.update_source(ident,local_path=str(path),status='ready',error='')
        # Imported caption fonts are small and needed after application upgrades.
        font=meta.get('font_id','')
        if re.fullmatch(r'custom-[0-9a-f]{24}',font):
            origin=folder/'font';target=self.repo.root/'caption_fonts'/font
            if origin.is_dir() and not target.exists():
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copytree(origin,target)
        return self.repo.get('sources',ident)
    def restore(self):
        with self.lock:
            self.root.mkdir(parents=True,exist_ok=True)
            for folder in self.root.iterdir():
                if not folder.is_dir() or not re.fullmatch(r'[a-f0-9]{12}',folder.name):continue
                try:self._register(folder,_read(folder/'asset.json'))
                except (OSError,ValueError,KeyError,TypeError):continue
    def save_one(self,export_id):
        if not re.fullmatch(r'[a-f0-9]{12}',str(export_id)):raise ValueError('Некорректный результат.')
        ident=hashlib.sha256(('saved-short:'+export_id).encode()).hexdigest()[:12]
        with self.lock:
            self.root.mkdir(parents=True,exist_ok=True)
            final=self.root/ident
            if final.is_dir():
                if not (final/'asset.json').is_file() and (final/'asset.unpinned.json').is_file():(final/'asset.unpinned.json').replace(final/'asset.json')
                return self._register(final,_read(final/'asset.json'))
            artifact=self.repo.get_export(export_id)
            if not artifact or artifact['kind']!='short':raise ValueError('Выбранный Shorts не найден.')
            published=Path(artifact['path'])
            if published.suffix.lower()!='.mp4' or not published.is_file():raise ValueError('Файл Shorts отсутствует.')
            master=editable_master(published)
            source=master if master.is_file() else published
            meta=probe_video(source)
            data=edit_data(source,meta['duration'])
            font=(data['caption_design'] or {}).get('font_id','')
            entry={'export_id':export_id,'name':str(artifact['title'] or published.stem)[:180],'added_at':timestamp(),'font_id':font,
                   **{k:meta[k] for k in ('duration','width','height','size','fps_num','fps_den','audio')}}
        # Do not block job-state polling while copying a file across disks.
        with self.lock:
            if final.is_dir():
                if not (final/'asset.json').is_file() and (final/'asset.unpinned.json').is_file():(final/'asset.unpinned.json').replace(final/'asset.json')
                return self._register(final,_read(final/'asset.json'))
            temp=Path(tempfile.mkdtemp(prefix='.saving-',dir=self.root))
            try:
                # Generated media is immutable; hardlink saves space when possible.
                dest=temp/'master.mp4'
                try:os.link(source,dest)
                except OSError:shutil.copy2(source,dest)
                if dest.stat().st_size!=entry['size']:raise ValueError('Размер сохранённого мастера не совпадает.')
                for suffix in ('.srt','.captions.json','.censor.json'):
                    side=source.with_suffix(suffix)
                    if source==master and side.is_file() and side.stat().st_size<=8_000_000:shutil.copy2(side,dest.with_suffix(suffix))
                if re.fullmatch(r'custom-[0-9a-f]{24}',font):
                    origin=self.repo.root/'caption_fonts'/font
                    if origin.is_dir():shutil.copytree(origin,temp/'font')
                atomic_write_json(temp/'asset.json',entry)
                temp.replace(final)
            finally:
                if temp.exists():shutil.rmtree(temp)
            return self._register(final,entry)
    def save_selected(self,ids):
        if not isinstance(ids,list) or not 1<=len(ids)<=100:raise ValueError('Выбери от 1 до 100 Shorts.')
        saved=[];errors=[]
        for ident in dict.fromkeys(str(i) for i in ids):
            try:saved.append(self.save_one(ident))
            except (OSError,ValueError,KeyError,subprocess.TimeoutExpired) as exc:errors.append({'id':ident,'error':str(exc)[:240]})
        return {'saved':saved,'errors':errors}

    def unpin(self,source_id):
        if not re.fullmatch(r'[a-f0-9]{12}',str(source_id)):raise ValueError('Некорректный материал.')
        with self.lock,self.repo.lock:
            source=self.repo.get('sources',source_id)
            if not source or source['kind']!='saved_short':raise ValueError('Материал не закреплён.')
            # Keep the media and all sidecars. Current projects and backups can still use it.
            folder=self.root/source_id
            manifest=folder/'asset.json'
            if manifest.is_file():manifest.replace(folder/'asset.unpinned.json')
            self.repo.execute("UPDATE sources SET kind='saved_short_unpinned',original=local_path WHERE id=?",(source_id,))
            return self.repo.get('sources',source_id)
