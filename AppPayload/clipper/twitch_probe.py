"""Isolated Twitch VOD resolver using the bundled yt-dlp extractor.

Fetch only the network resources required by the active mode.
"""
import json
import sys
import math
import re
import queue
import threading
import time
from urllib.parse import urlsplit

import yt_dlp
from yt_dlp.extractor.twitch import TwitchVodIE
from yt_dlp.utils import ExtractorError

from .core import validate_twitch_vod

STAGE_MARKER = '__CLIPPER_STAGE__:'
ERROR_MARKER = '__CLIPPER_ERROR__:'
def _fetch_video(extractor, vod_id, *, frames=False):
    operations=[{'operationName':'VideoMetadata',
                 'variables':{'channelLogin':'','videoID':vod_id}}]
    if frames:
        operations.append({'operationName':'VideoPlayer_VODSeekbarPreviewVideo',
                           'variables':{'includePrivate':False,'videoID':vod_id}})
    data=extractor._download_gql(vod_id,operations,'Downloading Twitch video metadata')
    if not isinstance(data,list):
        raise RuntimeError('invalid_metadata')
    nodes=[r['data'].get('video') for r in data if isinstance(r,dict) and isinstance(r.get('data'),dict)]
    video=next((v for v in nodes if isinstance(v,dict) and v.get('lengthSeconds')),None)
    if video is None:
        raise RuntimeError('missing_metadata')
    return video,next((v['seekPreviewsURL'] for v in nodes if isinstance(v,dict)
                       and isinstance(v.get('seekPreviewsURL'),str)),None)

def _transient(error):
    cause=getattr(error,'cause',None)
    status=getattr(cause,'status',None)
    return status in (408,429,500,502,503,504) or isinstance(cause,TimeoutError) or 'timed out' in str(error).lower()

def _once_again(fn, on_stage, name):
    try:return fn()
    except Exception as e:
        if not _transient(e):raise
    on_stage(name)
    return fn()

def _loader(timeout=8):
    return yt_dlp.YoutubeDL({'skip_download':True,'quiet':True,'no_warnings':True,
                              'noplaylist':True,'socket_timeout':timeout,'retries':0,'extractor_retries':0})


def _timeline_formats(formats):
    usable=[]
    for f in formats:
        parts=urlsplit(f.get('url',''))
        host=parts.hostname or ''
        if (parts.scheme=='https' and not (parts.username or parts.password or parts.port) and
                any(host==root or host.endswith('.'+root) for root in ('cloudfront.net','ttvnw.net','jtvnw.net','twitchcdn.net'))
                and not f.get('has_drm') and f.get('acodec') not in (None,'none')):
            usable.append(f)
    usable.sort(key=lambda f:(f.get('vcodec')!='none',f.get('height') or 0))
    # One audio-only and one video variant, independently: a failed CDN
    # request for one quality must not hide the already available other one.
    audio=next((f for f in usable if f.get('vcodec')=='none'),None)
    video=next((f for f in usable if f.get('vcodec')!='none'),None)
    return [f for f in (audio,video) if f is not None]


def _playlist_duration(extractor, vod_id, formats):
    for item in _timeline_formats(formats):
        manifest=extractor._download_webpage(item['url'],vod_id,'Downloading media timeline')
        if not manifest or '#EXT-X-ENDLIST' not in manifest or len(manifest)>32_000_000:
            continue
        lengths=[float(v) for v in re.findall(r'(?m)^#EXTINF:([0-9]+(?:\.[0-9]+)?),',manifest)]
        length=sum(lengths)
        if math.isfinite(length) and 3<=length<=7*86400 and len(lengths)<=150000:
            return length
    raise RuntimeError('missing_metadata')


def _background(results, key, fn):
    def task():
        try:results.put((key,fn(),None))
        except Exception as e:results.put((key,None,e))
    threading.Thread(target=task,name='twitch-'+key,daemon=True).start()


def _meta_info(vod_id):
    # Separate loader: yt-dlp's instance and cookie jar aren't shared between threads.
    with _loader(7) as loader:
        ie=TwitchVodIE(loader)
        video,_=_fetch_video(ie,vod_id)
        return ie._extract_info_gql(video,vod_id)


def _timeline_info(vod_id, item):
    with _loader(7) as loader:
        return _playlist_duration(TwitchVodIE(loader),vod_id,[item])


def _choose_duration(vod_id, formats, results, on_stage, wait=18):
    """Race optional GraphQL details against the actual closed HLS timeline."""
    def valid(info):
        try:return isinstance(info,dict) and 3<=float(info.get('duration') or 0)<=7*86400
        except (ValueError,TypeError):return False
    pending=1
    try:
        key,info,error=results.get_nowait()
        if key=='metadata' and valid(info):return info
        pending-=1
    except queue.Empty:pass
    variants=_timeline_formats(formats)
    on_stage('timeline_parallel')
    for i,item in enumerate(variants):
        _background(results,'timeline'+str(i),lambda item=item:_timeline_info(vod_id,item))
    pending+=len(variants)
    deadline=time.monotonic()+wait
    # Do not wait for display-only metadata when an actual duration is known.
    while pending>0 and time.monotonic()<deadline:
        try:key,value,error=results.get(timeout=min(.25,max(0,deadline-time.monotonic())))
        except queue.Empty:continue
        pending-=1
        if key=='metadata' and valid(value):return value
        if key.startswith('timeline') and value is not None and 3<=float(value)<=7*86400:
            return {'id':'v'+vod_id,'title':f'Twitch VOD #{vod_id}','duration':float(value),'is_live':False}
    raise RuntimeError('missing_timeline')

def resolve(url, mode, on_stage, duration_hint=None):
    url=validate_twitch_vod(url)
    vod_id=url.rsplit('/',1)[1]
    if mode not in {'metadata','media','storyboard'}:
        raise ValueError('invalid probe mode')
    if mode=='metadata':
        pending=queue.Queue()
        on_stage('metadata')
        _background(pending,'metadata',lambda:_meta_info(vod_id))
        try:
            _,info,error=pending.get(timeout=10)
            if info and 3<=float(info.get('duration') or 0)<=7*86400:
                return {k:info[k] for k in ('id','duration','title','is_live','timestamp','uploader_id') if info.get(k) is not None}
        except queue.Empty:pass
        # Metadata-only callers also have a real timeline fallback.
        on_stage('timeline_parallel')
        return resolve(url,'media',on_stage)
    with _loader() as loader:
        ie=TwitchVodIE(loader)
        formats=[]
        if mode=='media':
            results=queue.Queue()
            # Resolve title and timeline in parallel with playback authorization.
            # During same-job URL renewal the already verified VOD duration is
            # sufficient: no repeated requests for display-only metadata.
            reusable=duration_hint is not None and 3<=float(duration_hint)<=7*86400
            if not reusable:
                _background(results,'metadata',lambda:_meta_info(vod_id))
            on_stage('access')
            token=_once_again(lambda:ie._download_access_token(vod_id,'video','id'),on_stage,'retry_access')
            if not isinstance(token,dict) or not token.get('value') or not token.get('signature'):
                raise RuntimeError('missing_playback')
            on_stage('playlist')
            formats=_once_again(lambda:ie._extract_twitch_m3u8_formats(
                'vod',vod_id,token['value'],token['signature']),on_stage,'retry_playlist')
            ie._prefer_source(formats)
            if not formats:raise RuntimeError('missing_playback')
            if reusable:
                info={'id':'v'+vod_id,'title':f'Twitch VOD #{vod_id}','duration':float(duration_hint),'is_live':False}
            else:
                info=_choose_duration(vod_id,formats,results,on_stage)
        else:
            on_stage('metadata')
            video,preview=_once_again(lambda:_fetch_video(ie,vod_id,frames=mode=='storyboard'),
                                      on_stage,'retry_metadata')
            info=ie._extract_info_gql(video,vod_id)
            if mode=='storyboard' and preview and info.get('duration'):
                on_stage('storyboard')
                formats=list(ie._extract_storyboard(vod_id,preview,info['duration']))
        result={k:info.get(k) for k in ('id','duration','title','is_live','timestamp','uploader_id') if info.get(k) is not None}
        result.update({'extractor':'twitch:vod','extractor_key':'TwitchVod',
                       'webpage_url':url,'original_url':url})
        fields=('url','protocol','acodec','vcodec','height','width','tbr','format_id',
                'http_headers','rows','columns','fps','fragments','ext','quality','format_note',
                'downloader_options','has_drm','language','format')
        result['formats']=[{k:f[k] for k in fields if k in f} for f in formats][:120]
        # Supply the media header yt-dlp normally sets in process_ie_result.
        if formats:
            headers=loader.params.get('http_headers')
            if headers:result['http_headers']=dict(headers)
        return result

def error_code(exc):
    if str(exc) in {'invalid_metadata','missing_metadata','missing_playback','missing_timeline'}:
        return str(exc)
    if _transient(exc):return 'transport'
    cause=getattr(exc,'cause',None)
    status=getattr(cause,'status',None)
    msg=str(exc).lower()
    if status==403 or 'subscriber-only' in msg or 'unauthorized' in msg or 'logged in' in msg:
        return 'access_denied'
    if status==404:return 'missing_metadata'
    return 'unavailable'

def main():
    try:
        info=resolve(sys.argv[1],sys.argv[2],
                     lambda stage:print(STAGE_MARKER+stage,file=sys.stderr,flush=True),
                     float(sys.argv[3]) if len(sys.argv)>3 else None)
    except Exception as e:
        print(ERROR_MARKER+error_code(e),file=sys.stderr,flush=True)
        return 2
    print(json.dumps(info,ensure_ascii=True),flush=True)
    return 0

if __name__=='__main__':raise SystemExit(main())
