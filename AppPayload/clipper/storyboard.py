"""Experimental Twitch visual scout: use seek-preview image sheets, not the VOD video."""
from __future__ import annotations
import math
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
from . import process as subprocess
from .remote import bounded_twitch_info
from .short_review import frame_layout
from .multimodal import motion_grid

CDN=('jtvnw.net','ttvnw.net','twitch.tv','twitchcdn.net','cloudfront.net')
def _safe(url):
    u=urlsplit(str(url))
    h=u.hostname or ''
    return u.scheme=='https' and not (u.username or u.password or u.port) and any(h==x or h.endswith('.'+x) for x in CDN)

class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not _safe(newurl):raise RuntimeError('Twitch вернул неподдерживаемый адрес превью.')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def _fetch_once(url,headers=None):
    if not _safe(url):raise RuntimeError('Twitch вернул неподдерживаемый адрес превью.')
    opener=urllib.request.build_opener(_Redirect())
    began=time.monotonic()
    with opener.open(urllib.request.Request(url,headers=headers or {}),timeout=7) as response:
        chunks=bytearray()
        while len(chunks)<=8_000_000 and time.monotonic()-began<=12:
            part=response.read1(65536)
            if not part:return bytes(chunks)
            chunks.extend(part)
    raise RuntimeError('Превью Twitch слишком большое или не отвечает.')

def _fetch(url,headers=None):
    try:
        return _fetch_once(url,headers)
    except urllib.error.HTTPError as e:
        if e.code not in (408,429,500,502,503,504):raise
    except (TimeoutError,urllib.error.URLError):
        pass
    return _fetch_once(url,headers)

def resolve_storyboard(url, *, info=None, **kwargs):
    info=bounded_twitch_info(url,mode='storyboard',**kwargs) if info is None else info
    duration=float(info.get('duration') or 0)
    if not math.isfinite(duration) or not 3<=duration<=7*86400 or info.get('is_live'):
        raise RuntimeError('Длительность записи Twitch неизвестна.')
    boards=[]
    for f in info.get('formats',[]):
        if f.get('protocol')!='mhtml' or not str(f.get('format_id','')).startswith('sb'):continue
        try:
            rows,cols,fps=int(f['rows']),int(f['columns']),float(f['fps'])
            urls=[item['url'] for item in f['fragments']]
            cells=rows*cols; count=round(fps*duration)
            if 1<=rows<=40 and 1<=cols<=40 and 2<=count<=150000 and math.ceil(count/cells)==len(urls) and all(_safe(u) for u in urls):
                headers={str(k):str(v) for k,v in {**(info.get('http_headers') or {}),**(f.get('http_headers') or {})}.items()
                         if str(k).lower() in ('user-agent','referer','origin') and '\r' not in str(v) and '\n' not in str(v)}
                boards.append((count,rows,cols,fps,urls,headers))
        except (KeyError,TypeError,ValueError,OverflowError):continue
    if not boards:
        raise RuntimeError('У этой записи Twitch нет пригодной сетки превью. Выберите «Звук и кадры» или «Быстрый анализ звука».')
    count,rows,cols,fps,urls,headers=max(boards,key=lambda b:b[0])
    return {'duration':duration,'name':str(info.get('title') or 'Twitch VOD')[:150],
            'count':count,'rows':rows,'cols':cols,'fps':fps,'urls':urls,'headers':headers}

def _image(url, rows, cols, tile=16, headers=None):
    # FFmpeg supplies a small grayscale grid. No import of native Python
    # extensions (NumPy/OpenCV) is needed for 256-pixel motion comparisons.
    raw=_fetch(url,headers)
    try:
        p=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-loglevel','error','-threads','1',
                         '-i','pipe:0','-frames:v','1','-vf',f'scale={cols*tile}:{rows*tile}:flags=area,format=gray',
                         '-threads','1','-f','rawvideo','-pix_fmt','gray','pipe:1'],
                         input=raw,capture_output=True,timeout=8)
    except subprocess.TimeoutExpired as e:raise RuntimeError('Не удалось прочитать лист превью Twitch за 8 сек.') from e
    if p.returncode or len(p.stdout)!=cols*rows*tile*tile:raise RuntimeError('Twitch прислал нечитаемый лист превью.')
    stride=cols*tile
    image=p.stdout
    grid=[b''.join(image[(r*tile+y)*stride+c*tile:(r*tile+y)*stride+(c+1)*tile]
                   for y in range(tile)) for r in range(rows) for c in range(cols)]
    return grid,len(raw)

def scout(board,start,end,cancelled,progress,*,resume=None,on_commit=None):
    cells=board['rows']*board['cols'];fps=board['fps'];urls=board['urls']
    first=max(0,math.ceil(start*fps));last=min(board['count'],math.ceil(end*fps))
    if last-first<2:raise RuntimeError('В отрезке мало превью Twitch. Увеличьте диапазон или выберите звук.')
    indices=list(range(first//cells,(last-1)//cells+1))
    # Compact checkpoint excludes CDN URLs and image data, retaining only the
    # chronological signals and the last 16x16 grayscale tile for continuity.
    layout=[round(float(start),3),round(float(end),3),board['rows'],board['cols'],fps,board['count']]
    result=[];prev=None;total_bytes=0;done=0;began=time.monotonic()
    if isinstance(resume,dict) and resume.get('layout')==layout:
        try:
            candidate=int(resume['done']);rows=resume['frames'];pixels=resume['last_tile']
            expected=max(0,min(last,(indices[candidate-1]+1)*cells)-first) if candidate else 0
            if not 0<=candidate<=len(indices) or len(rows)!=expected or (candidate and len(pixels)!=256):
                raise ValueError('bad cache')
            done=candidate;result=list(rows);total_bytes=max(0,int(resume['bytes']))
            prev=bytes(pixels) if done else None
        except (KeyError,TypeError,IndexError,ValueError):
            result=[];prev=None;total_bytes=0;done=0
    if progress:progress(done,len(indices),len(result),total_bytes)
    def checkpoint():
        if on_commit:
            on_commit({'layout':layout,'done':done,'frames':result,'bytes':total_bytes,
                       'last_tile':list(prev) if prev is not None else []})
    # Sliding pool: one slow sheet no longer stalls all subsequent downloads.
    # Start with one real sheet before adding concurrency. At most four
    # images are in flight, and commit remains chronological.
    workers=min(4,len(indices)-done)
    deadline=began+min(900,max(90,(len(indices)-done)*3+40))
    if workers:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures={}
            next_item=done
            def submit():
                nonlocal next_item
                if next_item<len(indices):
                    k=indices[next_item]
                    futures[next_item]=pool.submit(_image,urls[k],board['rows'],board['cols'],headers=board.get('headers'))
                    next_item+=1
            for _ in range(1 if done==0 else workers):submit()
            while done<len(indices):
                if cancelled():checkpoint();raise InterruptedError('Поиск по превью отменён.')
                if time.monotonic()>deadline:
                    checkpoint();raise RuntimeError('Twitch слишком долго отдаёт сетку превью.')
                future=futures.pop(done);k=indices[done]
                try:tiles,byte_count=future.result(timeout=min(25,max(1,deadline-time.monotonic())))
                except (OSError,ValueError,RuntimeError,TimeoutError) as exc:
                    checkpoint();raise RuntimeError('Twitch не отдал лист превью: '+str(exc)[:160]) from exc
                total_bytes+=byte_count
                for index in range(max(first,k*cells),min(last,(k+1)*cells)):
                    pix=tiles[index-k*cells]
                    diffs=[abs(a-b) for a,b in zip(pix,prev)] if prev is not None else []
                    motion=sum(diffs)/(256*255) if diffs else 0.
                    changed=sum(v>42 for v in diffs)/256 if diffs else 0.
                    result.append({'time':round(index/fps-start,3),'motion':motion,'changed':changed,
                                   'layout':frame_layout(pix,16,16)})
                    if diffs:
                        result[-1]['motion_grid'] = motion_grid(diffs, 16)
                    prev=pix
                done+=1
                if done==1 or done%5==0 or done==len(indices):checkpoint()
                progress(done,len(indices),len(result),total_bytes)
                while len(futures)<workers and next_item<len(indices):submit()
    return result,{'frames':len(result),'sheets':len(indices),'preview_bytes':total_bytes,
                    'seconds':round(time.monotonic()-began,3)}
