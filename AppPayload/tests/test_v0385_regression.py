"""Regression for metadata stalls, bounded worker cancellation and ready MP4.
Only the short local HLS fixture stands in for the remote Twitch CDN.
"""
import functools
import http.server
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from clipper import twitch_probe
from clipper.core import timestamp, probe_video
from clipper.fast_scan import StreamSource
from clipper.jobs import JobManager
from clipper.production import production_options
from clipper.remote import _probe_with_status
from clipper.storage import Repository


class TwitchVODRegression(unittest.TestCase):
    def test_metadata_stall_to_ready_short(self):
        vod = 'https://www.twitch.tv/videos/12345'
        stalled = threading.Event()
        audio = {'url':'https://cdn.example.cloudfront.net/audio/index.m3u8','acodec':'mp4a.40.2','vcodec':'none','format_id':'Audio Only','protocol':'m3u8_native','ext':'mp4'}
        video = {'url':'https://cdn.example.cloudfront.net/160p/index.m3u8','acodec':'mp4a.40.2','vcodec':'avc1.64001f','format_id':'160p','protocol':'m3u8_native','ext':'mp4','height':160,'width':284,'tbr':200}
        stages=[]
        def stuck_metadata(_):
            stalled.wait(30)
            raise RuntimeError('metadata unavailable')
        def timeline(_vod, item):
            if item['vcodec']=='none':raise TimeoutError('Audio only manifest unavailable')
            class Loader:
                def _download_webpage(self,*args):
                    return '#EXTM3U\n#EXTINF:10.000,\nx.ts\n#EXTINF:12.000,\ny.ts\n#EXT-X-ENDLIST\n'
            return twitch_probe._playlist_duration(Loader(),'12345',[item])
        start=time.monotonic()
        try:
            with patch.object(twitch_probe,'_meta_info',side_effect=stuck_metadata), \
                 patch.object(twitch_probe,'_timeline_info',side_effect=timeline), \
                 patch.object(twitch_probe.TwitchVodIE,'_download_access_token',return_value={'value':'test','signature':'test'}), \
                 patch.object(twitch_probe.TwitchVodIE,'_extract_twitch_m3u8_formats',return_value=[audio,video]):
                result=twitch_probe.resolve(vod,'media',stages.append)
                self.assertEqual(result['duration'],22)
                self.assertEqual(result['title'],'Twitch VOD #12345')
                self.assertLess(time.monotonic()-start,5)
                self.assertIn('timeline_parallel',stages)
                renewed=twitch_probe.resolve(vod,'media',stages.append,duration_hint=22)
                self.assertEqual(renewed['duration'],22)
        finally:stalled.set()

        slow=[sys.executable,'-u','-c',"import sys,time; print('__CLIPPER_STAGE__:metadata',file=sys.stderr,flush=True); time.sleep(30)"]
        status=[]
        with self.assertRaises(subprocess.TimeoutExpired):
            _probe_with_status(slow,0.7,status.append,lambda:False)
        self.assertTrue(any('название' in s for s in status), status)
        with self.assertRaises(InterruptedError):
            _probe_with_status(slow,20,None,lambda:True)

        # Produce an actual fixture, perform fast audio scan (including the
        # 15s bootstrap), select an episode, download its HLS section, export.
        self.assertTrue(shutil.which('ffmpeg') and shutil.which('ffprobe'))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',
                '-f','lavfi','-i','testsrc2=size=320x180:rate=15',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
                '-t','22','-af',"volume='if(between(t,8,12),6.0,0.04)':eval=frame",
                '-c:v','libx264','-preset','ultrafast','-g','30','-c:a','aac',
                '-f','hls','-hls_time','2','-hls_playlist_type','vod',str(root/'vod.m3u8')],
                check=True,timeout=25)
            class Quiet(http.server.SimpleHTTPRequestHandler):
                def log_message(self,*args):pass
            server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=tmp))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            url=f'http://127.0.0.1:{server.server_port}/vod.m3u8'
            info={**result,'formats':[{**video,'url':url}]}
            stream=StreamSource(url,22,result['title'],{},200,'160p',info)
            repo=Repository(root/'state')
            repo.settings['output_dir']=str(root/'export')
            now=timestamp()
            repo.add_source({'id':'fixture','kind':'vod','name':'Twitch VOD','original':vod,'local_path':'',
                'genre':'gaming','status':'needs_download','duration':0,'width':0,'height':0,'size':0,
                'error':'','added_at':now,'updated_at':now})
            manager=JobManager(repo)
            try:
                opts=production_options({'output':'shorts','short_count':1,'short_min_seconds':5,'short_max_seconds':20,
                    'genre':'gaming','analysis':'fast','encoder':'cpu','min_score':0,'quality':'fast','webcam_mode':'off',
                    'range_start_seconds':2,'range_end_seconds':20},remote=True,audio=True,
                    deps={'ffmpeg':True,'ffprobe':True,'yt_dlp':True,'faster_whisper':False,'opencv':False})
                with patch('clipper.jobs.resolve_twitch_stream',return_value=stream):
                    jid=manager.submit('fixture','remote_auto',opts)
                    deadline=time.monotonic()+60
                    while time.monotonic()<deadline:
                        job=repo.get('jobs',jid)
                        if job['status'] in ('completed','failed','cancelled'):break
                        time.sleep(.15)
                    self.assertEqual(job['status'],'completed',job)
                    exports=repo.exports('fixture')
                    self.assertEqual(len(exports),1)
                    self.assertEqual(exports[0]['kind'],'short')
                    video_info=probe_video(Path(exports[0]['path']))
                    self.assertEqual((video_info['width'],video_info['height']),(720,1280))
                    self.assertTrue(video_info['audio'])
                    self.assertGreaterEqual(video_info['duration'],4.5)
            finally:
                manager.shutdown();server.shutdown();server.server_close();repo.conn.close()
