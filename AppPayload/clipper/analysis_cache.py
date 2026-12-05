"""Persistent, independently keyed analysis features; never cache media bytes.

Cache keys describe actual inputs/algorithms, not export length, number, genre,
caption style or resolution. A hit is only valid for an identical feature key.
"""
from __future__ import annotations
import hashlib,json,time,os
from pathlib import Path
from .core import atomic_write_json

REVISION=1
MAX_BYTES=256*1024*1024
MAX_ENTRIES=12000

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def source_identity(source):
    source=source or {}
    local=source.get('local_path')
    if local:
        p=Path(local).resolve()
        try:
            st=p.stat()
            return {'local':str(p),'size':st.st_size,'mtime_ns':st.st_mtime_ns,'ctime_ns':st.st_ctime_ns}
        except OSError:return None
    if source.get('kind')=='vod' and source.get('original') and source.get('duration'):
        return {'vod':source['original'],'duration':float(source['duration'])}
    return None

def whisper_identity(name):
    """No hashing multi-GB weights on every run; fingerprint their filesystem identity."""
    from .whisper_delivery import cached_model_path
    path=cached_model_path(name)
    if path is None:return None
    root=Path(path)
    try:
        files=[]
        for p in sorted(root.iterdir()):
            if p.is_file():
                st=p.stat();files.append([p.name,st.st_size,st.st_mtime_ns,st.st_ctime_ns])
        return {'name':name,'path':str(root.resolve()),'files':files} if files else None
    except OSError:return None

def ollama_identity(model):
    """Use the local manifest digest, without starting Ollama for cache-only work."""
    name,sep,tag=model.partition(':');tag=tag if sep else 'latest'
    if not name or '/' in name or '\\' in name or '/' in tag or '\\' in tag:return None
    root=Path(os.environ.get('OLLAMA_MODELS') or Path.home()/'.ollama'/'models')
    roots=[root]
    if os.name=='nt':
        # Standard location and an optional explicitly configured directory.
        roots.append(Path.home()/'.ollama'/'models')
    for base in roots:
        p=base/'manifests'/'registry.ollama.ai'/'library'/name/tag
        try:
            raw=p.read_bytes()
            if len(raw)<=2*1024*1024:
                return {'model':model,'manifest':hashlib.sha256(raw).hexdigest()}
        except OSError:pass
    # Nonstandard model stores can still be identified from a running local API.
    # Never launch the daemon just to look for a cached result.
    try:
        from .components import _bounded_local_call,local_ollama_request
        def lookup():
            with local_ollama_request('/api/tags',timeout=1.5) as response:
                return json.loads(response.read(2*1024*1024))
        data=_bounded_local_call(lookup,timeout=2.)
        for row in data.get('models',[]):
            if row.get('name') in {model,model+':latest'} or row.get('model') in {model,model+':latest'}:
                value=str(row.get('digest') or '').removeprefix('sha256:')
                if len(value)==64 and all(c in '0123456789abcdef' for c in value.lower()):
                    return {'model':model,'manifest':value.lower()}
    except Exception:pass
    return None

class FeatureCache:
    def __init__(self,root,*,refresh=False):
        self.root=Path(root)/'analysis_features'
        self.refresh=bool(refresh)
        self.hits=0;self.writes=0
        self.hit_stages={}
        self._written=set()
    def key(self,kind,identity,config):
        if identity is None:return None
        return {'revision':REVISION,'kind':kind,'identity':identity,'config':config}
    def _path(self,key):
        ident=digest(key)
        return self.root/ident[:2]/(ident+'.json')
    def get(self,key):
        if key is None:return None
        try:
            ident=digest(key)
            if self.refresh and ident not in self._written:return None
            p=self._path(key)
            if p.stat().st_size>MAX_BYTES:return None
            doc=json.loads(p.read_text(encoding='utf-8'))
            if not isinstance(doc,dict) or doc.get('key')!=key or 'value' not in doc:return None
            self.hits+=1;kind=key['kind'];self.hit_stages[kind]=self.hit_stages.get(kind,0)+1
            try:os.utime(p,None)
            except OSError:pass
            return doc['value']
        except (OSError,ValueError,TypeError,OverflowError):return None
    def put(self,key,value):
        if key is None:return
        try:
            ident=digest(key)
            atomic_write_json(self._path(key),{'key':key,'value':value},compact=True)
            self._written.add(ident);self.writes+=1
        except (OSError,ValueError,TypeError,OverflowError):pass
    def prune(self):
        try:
            files=[]
            for p in self.root.glob('*/*.json'):
                try:
                    st=p.stat();files.append((st.st_mtime_ns,st.st_size,p))
                except OSError:pass
            total=sum(x[1] for x in files);count=len(files)
            for _,size,p in sorted(files):
                if total<=MAX_BYTES and count<=MAX_ENTRIES:break
                try:p.unlink();total-=size;count-=1
                except OSError:pass
        except OSError:pass
