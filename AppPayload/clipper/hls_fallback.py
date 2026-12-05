"""Independent seek path: resolve a closed VOD manifest in Python and hand FFmpeg
a short, local playlist starting next to the selected timecode. No VOD download.
Reject formats requiring unimplemented HLS state (keys/maps/byte ranges).
"""
from __future__ import annotations

import math
import re
import time
import urllib.request
from urllib.parse import urljoin,urlsplit
from pathlib import Path

HOSTS=('cloudfront.net','ttvnw.net','twitchcdn.net','jtvnw.net')


def _allowed(url, local=False):
    p=urlsplit(url)
    h=p.hostname or ''
    if p.username or p.password or p.fragment:return False
    if local:return p.scheme=='http' and h=='127.0.0.1'
    return p.scheme=='https' and not p.port and any(h==x or h.endswith('.'+x) for x in HOSTS)


def _fetch(url, headers):
    local=(urlsplit(url).hostname=='127.0.0.1')
    if not _allowed(url,local):raise RuntimeError('HLS: неподдерживаемый адрес медиаплейлиста.')
    class SafeRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,hdr,newurl):
            if not _allowed(newurl,local):raise RuntimeError('HLS: недопустимая переадресация CDN.')
            return super().redirect_request(req,fp,code,msg,hdr,newurl)
    opener=urllib.request.build_opener(SafeRedirect())
    deadline=time.monotonic()+16
    req=urllib.request.Request(url,headers=headers)
    data=bytearray()
    with opener.open(req,timeout=9) as resp:
        while len(data)<16_000_000 and time.monotonic()<deadline:
            block=resp.read1(65536)
            if not block:return data.decode('utf-8-sig')
            data.extend(block)
    raise RuntimeError('HLS: медиаплейлист не получен вовремя или слишком велик.')


def slice_manifest(text, url, start, end):
    """Return exact original segment start and local manifest. All media URLs
    remain remote; no media bytes are written here."""
    if not text.lstrip().startswith('#EXTM3U') or not re.search(r'(?m)^#EXT-X-ENDLIST\s*$',text):
        raise RuntimeError('HLS: нужен завершённый медиаплейлист записи.')
    local=urlsplit(url).hostname=='127.0.0.1'
    target=0.;duration=None;seq=0;segments=[];cursor=0.
    for line in text.splitlines():
        line=line.strip()
        if not line:continue
        if line.startswith('#EXT-X-MEDIA-SEQUENCE:'):
            seq=int(line.partition(':')[2])
        elif line.startswith('#EXT-X-TARGETDURATION:'):
            target=float(line.partition(':')[2])
        elif line.startswith('#EXTINF:'):
            duration=float(line.partition(':')[2].split(',',1)[0])
            if not math.isfinite(duration) or not 0<duration<=600:raise RuntimeError('HLS: некорректная длительность сегмента.')
        elif line.startswith(('#EXT-X-MAP:', '#EXT-X-BYTERANGE:')) or line=='#EXT-X-DISCONTINUITY':
            # Do not invent timestamps for discontinuous playlists.
            raise RuntimeError('HLS: сегменты с дополнительным состоянием недоступны резервному пути.')
        elif line.startswith('#EXT-X-KEY:') and 'METHOD=NONE' not in line:
            raise RuntimeError('HLS: этот поток использует отдельное шифрование.')
        elif not line.startswith('#'):
            if duration is None:raise RuntimeError('HLS: плейлист не содержит длительности сегмента.')
            absolute=urljoin(url,line)
            if not _allowed(absolute,local):raise RuntimeError('HLS: недопустимый адрес медиасегмента.')
            if cursor+duration>start+0.000001 and cursor<end:
                segments.append((cursor,duration,absolute,seq))
            cursor+=duration;seq+=1;duration=None
    if not segments or cursor<end-1.0:
        raise RuntimeError('HLS: медиаплейлист не покрывает выбранный отрезок.')
    origin,_,_,first=segments[0]
    target=max(math.ceil(target),max(math.ceil(x[1]) for x in segments),1)
    rows=['#EXTM3U','#EXT-X-VERSION:3',f'#EXT-X-TARGETDURATION:{target}',f'#EXT-X-MEDIA-SEQUENCE:{first}','#EXT-X-PLAYLIST-TYPE:VOD']
    for _,length,absolute,_ in segments:
        rows.extend((f'#EXTINF:{length:.6f},',absolute))
    rows.append('#EXT-X-ENDLIST')
    return origin,'\n'.join(rows)+'\n'


def local_manifest(source, start, path: Path):
    manifest=_fetch(source.url,source.headers)
    origin,local=slice_manifest(manifest,source.url,start,source.duration)
    path.write_text(local,encoding='utf-8')
    return origin
