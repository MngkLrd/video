"""Validated, reusable caption designs and real word timing sidecars."""
from __future__ import annotations
import hashlib,json,math,re,struct,threading
from pathlib import Path
from .storage import atomic_write_json

FONT_DIR=Path(__file__).resolve().parent.parent/'caption_fonts'
BUILTINS={
 'legacy':{'name':'Arial (стандартный)','family':'Arial','bold':False,'file':None},
 'open-sans-heavy':{'name':'Open Sans ExtraBold','family':'Open Sans Extrabold','bold':False,'file':'OpenSans-ExtraBold.ttf'},
 'noto-sans':{'name':'Noto Sans Bold','family':'Noto Sans','bold':True,'file':'NotoSans-Bold.ttf'},
 'noto-serif':{'name':'Noto Serif Bold','family':'Noto Serif','bold':True,'file':'NotoSerif-Bold.ttf'},
}
def normalize_design(raw=None, **legacy):
    raw=raw if isinstance(raw,dict) else {}
    def choice(k,values,default):
        v=raw.get(k,legacy.get(k,default));return v if v in values else default
    def num(k,lo,hi,default):
        try:v=float(raw.get(k,legacy.get(k,default)))
        except (ValueError,TypeError):v=default
        return round(max(lo,min(hi,v)),2) if math.isfinite(v) else default
    def color(k,default):
        v=str(raw.get(k,default));return v.lower() if re.fullmatch(r'#[0-9a-fA-F]{6}',v) else default
    fid=str(raw.get('font_id','legacy'))
    if fid not in BUILTINS and not re.fullmatch(r'custom-[0-9a-f]{24}',fid):fid='legacy'
    return {'font_id':fid,'style':choice('style',('clean','bold','boxed'),'clean'),
            'position':choice('position',('bottom','top','center'),'bottom'),'size':num('size',50,150,100),
            'color':color('color','#ffffff'),'accent':color('accent','#ffdb35'),'outline_color':color('outline_color','#000000'),
            'outline':num('outline',0,15,6.5),'shadow':num('shadow',0,10,0),
            'highlight':raw.get('highlight') is True,'animation':choice('animation',('none','fade','pop'),'none')}
PRESETS=[
 {'id':'classic','name':'Классические','design':normalize_design()},
 {'id':'viral','name':'Shorts · акцент','design':normalize_design({'font_id':'open-sans-heavy','outline':9,'shadow':3,'highlight':True,'animation':'pop'})},
 {'id':'clean','name':'Чистые','design':normalize_design({'font_id':'noto-sans','outline':4,'animation':'fade'})},
 {'id':'cinema','name':'Кино','design':normalize_design({'font_id':'noto-serif','outline':3,'shadow':2,'size':85})},
 {'id':'box','name':'Подложка','design':normalize_design({'font_id':'noto-sans','style':'boxed','outline':5})},
]
LOCK=threading.RLock()
def _read(path):
    try:
        if path.stat().st_size<=8_000_000:return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):pass
    return None
def font_record(fid,root=None):
    if fid in BUILTINS:
        rec=BUILTINS[fid];p=FONT_DIR/rec['file'] if rec['file'] else None
        return {**rec,'path':p,'id':fid}
    if root is None or not re.fullmatch(r'custom-[0-9a-f]{24}',str(fid)):raise ValueError('Шрифт не установлен.')
    folder=Path(root)/'caption_fonts'/fid
    rec=_read(folder/'metadata.json')
    if not isinstance(rec,dict) or rec.get('file') not in ('font.ttf','font.otf'):raise ValueError('Шрифт не установлен.')
    p=folder/rec['file']
    if not p.is_file():raise ValueError('Файл шрифта отсутствует.')
    return {**rec,'id':fid,'path':p}
def font_directory(design,root=None):
    path=font_record(normalize_design(design)['font_id'],root)['path']
    return path.parent if path else None
def validate_font(design,root=None):
    d=normalize_design(design);font_record(d['font_id'],root);return d
def import_font(data,root):
    if not 12<=len(data)<=8*1024*1024 or data[:4] not in (b'\0\1\0\0',b'OTTO'):raise ValueError('Требуется TTF или OTF до 8 МБ.')
    count=struct.unpack_from('>H',data,4)[0]
    if not 1<=count<=128 or 12+16*count>len(data):raise ValueError('Повреждённый файл шрифта.')
    tables={}
    for i in range(count):
        tag,_,offset,length=struct.unpack_from('>4sIII',data,12+i*16)
        if offset+length>len(data):raise ValueError('Повреждённая таблица шрифта.')
        tables[tag]=data[offset:offset+length]
    if not {b'name',b'head',b'cmap',b'maxp'}<=tables.keys():raise ValueError('Некорректный файл шрифта.')
    names=tables[b'name'];family=''
    if len(names)>=6:
        _,n,start=struct.unpack_from('>HHH',names)
        for i in range(min(n,1024)):
            if 6+(i+1)*12>len(names):break
            platform,_,lang,nid,length,offset=struct.unpack_from('>6H',names,6+i*12)
            if nid!=1 or platform not in (0,3) or start+offset+length>len(names):continue
            try:candidate=names[start+offset:start+offset+length].decode('utf-16-be').strip()
            except UnicodeError:continue
            if candidate and len(candidate)<=80 and all(c.isalnum() or c in ' -_.' for c in candidate):
                family=candidate
                if lang==0x409:break
    if not family:raise ValueError('Не удалось прочитать безопасное имя семейства шрифта.')
    weight=struct.unpack_from('>H',tables[b'OS/2'],4)[0] if len(tables.get(b'OS/2',b''))>=6 else 400
    fid='custom-'+hashlib.sha256(data).hexdigest()[:24];base=Path(root)/'caption_fonts'
    with LOCK:
        folder=base/fid
        if not folder.is_dir() and len(list(base.glob('custom-*')))>=40:raise ValueError('Максимум 40 пользовательских шрифтов.')
        folder.mkdir(parents=True,exist_ok=True)
        file='font.otf' if data[:4]==b'OTTO' else 'font.ttf'
        (folder/file).write_bytes(data)
        atomic_write_json(folder/'metadata.json',{'name':family,'family':family,'bold':weight>=650,'file':file})
    return fid
def catalog(root):
    ids=list(BUILTINS)
    ids.extend(p.name for p in (Path(root)/'caption_fonts').glob('custom-*') if p.is_dir())
    fonts=[]
    for fid in ids:
        try:r=font_record(fid,root)
        except ValueError:continue
        fonts.append({k:r[k] for k in ('id','name','family','bold','file')})
    saved=_read(Path(root)/'caption_presets.json')
    return {'fonts':fonts,'presets':PRESETS+(saved if isinstance(saved,list) else [])}
def save_preset(root,name,design):
    name=str(name or '').strip()
    if not name or len(name)>60:raise ValueError('Название пресета: от 1 до 60 символов.')
    design=validate_font(design,root)
    p=Path(root)/'caption_presets.json'
    item={'id':'user-'+hashlib.sha256(name.casefold().encode()).hexdigest()[:16],'name':name,'design':design}
    with LOCK:
        rows=_read(p);rows=rows if isinstance(rows,list) else []
        rows=[r for r in rows if r.get('id')!=item['id']]
        if len(rows)>=40:raise ValueError('Максимум 40 пресетов.')
        atomic_write_json(p,rows+[item])
    return item
def check_words(row):
    words=row.get('words')
    if not isinstance(words,list) or not 1<=len(words)<=150:return []
    out=[];last=float(row['start'])
    for w in words:
        try:
            a,b=float(w['start']),float(w['end']);t=str(w.get('text') or w.get('word') or '').strip()
        except (KeyError,ValueError,TypeError,AttributeError):return []
        if not t or not math.isfinite(a+b) or a<last-.05 or b<=a or b>float(row['end'])+.05:return []
        a=max(a,last);b=min(b,float(row['end']))
        if b<=a:return []
        out.append({'start':round(a,3),'end':round(b,3),'text':t});last=b
    if ' '.join(str(row['text']).split())!=' '.join(w['text'] for w in out):return []
    return out
def write_sidecar(srt,cues,design,censor_text=False):
    from .creator_tools import validate_subtitle_cues
    atomic_write_json(Path(srt).with_suffix('.captions.json'),{'cues':validate_subtitle_cues(cues,None),'caption_design':normalize_design(design),'caption_censor':bool(censor_text)})
def read_sidecar(srt):
    from .creator_tools import parse_srt,validate_subtitle_cues
    cues=parse_srt(Path(srt).read_text(encoding='utf-8-sig'));meta=_read(Path(srt).with_suffix('.captions.json'))
    if isinstance(meta,dict):
        try:
            detailed=validate_subtitle_cues(meta.get('cues',[]),None)
            key=lambda r:(r['start'],r['end'],r['text'])
            if list(map(key,detailed))==list(map(key,cues)):cues=detailed
        except (TypeError,ValueError):pass
        return cues,normalize_design(meta.get('caption_design')),bool(meta.get('caption_censor'))
    return cues,None,None
def ass_color(c):
    return '&H00'+c[5:7]+c[3:5]+c[1:3]
def ass_text(t):
    return t.replace('\\','＼').replace('{','｛').replace('}','｝').replace('\r','').replace('\n',r'\N')
def caption_events(cue,design):
    """Split only at real word boundaries; no guessed timing for SRT."""
    a,b=cue['start'],cue['end'];words=check_words(cue) if design['highlight'] else []
    cuts=sorted({a,b,*[x for w in words for x in (w['start'],w['end'])]})
    for start,end in zip(cuts,cuts[1:]):
        if end-start<.005:continue
        active=next((i for i,w in enumerate(words) if w['start']<=start+.001<w['end']),None)
        text=ass_text(cue['text'])
        if active is not None:
            matches=list(re.finditer(r'\S+',cue['text']))
            if len(matches)==len(words):
                m=matches[active];text=ass_text(cue['text'][:m.start()])+r'{\1c'+ass_color(design['accent'])+'&}'+ass_text(m.group())+r'{\1c'+ass_color(design['color'])+'&}'+ass_text(cue['text'][m.end():])
        elapsed=round((start-a)*1000);remain=max(0,180-elapsed)
        if remain and design['animation']=='fade':
            alpha=round(255*remain/180);text='{\\alpha&H%02X&\\t(0,%d,\\alpha&H00&)}'%(alpha,remain)+text
        elif remain and design['animation']=='pop':
            scale=round(100-15*remain/180);text='{\\fscx%d\\fscy%d\\t(0,%d,\\fscx100\\fscy100)}'%(scale,scale,remain)+text
        yield start,end,text
