"""Focused 0.38.6 regression: no native import on fast audio, deadline and
actual fallback HLS seek/PCM; bundled face detector assets."""
import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from clipper.audio_worker import _run_worker, scan_pcm_source_isolated
from clipper.fast_scan import StreamSource, scan_pcm_source, pcm_levels_bytes
from clipper.hls_fallback import slice_manifest


class AudioAndFaceRegression(unittest.TestCase):
    def test_stalled_worker_recovers_via_local_manifest_and_no_numpy(self):
        # A standard-library PCM pass must never import NumPy.
        writer=[sys.executable,'-u','-c',"import sys;sys.stdout.buffer.write(b'\\x00\\x00'*16000*15)"]
        src=StreamSource('http://127.0.0.1/audio.m3u8',15,'fixture',{},None,'audio')
        blocks=[]
        with patch.dict(sys.modules,{'numpy':None}),patch('clipper.fast_scan.pcm_command',return_value=writer):
            scan_pcm_source(src,seconds_per_chunk=60,speech=False,cancelled=lambda:False,
                            on_chunk=lambda i,e,*rest:blocks.append(e))
        self.assertEqual(blocks,[15.0])
        self.assertAlmostEqual(pcm_levels_bytes(b'\x00\x40'*16000)[0],-6.02,places=2)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',
                '-f','lavfi','-i','testsrc2=size=160x90:rate=15',
                '-f','lavfi','-i','sine=frequency=500:sample_rate=48000',
                '-t','22','-c:v','libx264','-preset','ultrafast','-g','30','-c:a','aac',
                '-f','hls','-hls_time','2','-hls_playlist_type','vod',str(root/'vod.m3u8')],
                check=True,timeout=25)
            class Quiet(http.server.SimpleHTTPRequestHandler):
                def log_message(self,*args):pass
            server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=tmp))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            url=f'http://127.0.0.1:{server.server_port}/vod.m3u8'
            source=StreamSource(url,20.,'fixture',{},200,'160p')
            statuses=[];checkpoints=[];processes=[];transports=[]
            orig=_run_worker
            def run(*args,**kwargs):
                transports.append(kwargs.get('transport','direct'))
                if len(transports)==1:
                    kwargs['command']=[sys.executable,'-u','-c','import time; time.sleep(30)']
                    kwargs['startup_limit']=0.8
                return orig(*args,**kwargs)
            began=time.monotonic()
            try:
                with patch('clipper.audio_worker._run_worker',side_effect=run):
                    stats=scan_pcm_source_isolated(source,start_seconds=3.25,seconds_per_chunk=60,
                        speech=False,cancelled=lambda:False,on_chunk=lambda i,e,*x:checkpoints.append(e),
                        on_status=statuses.append,on_process=lambda p:processes.append(p) if p else None,
                        startup_timeout=5,startup_limit=8,max_retries=0,vod_url='https://www.twitch.tv/videos/12345',full_duration=20.)
                self.assertEqual(transports,['direct','manifest'])
                self.assertEqual(checkpoints,[18.25,20.0])
                self.assertAlmostEqual(stats['decoded_audio_seconds'],16.75,places=2)
                self.assertTrue(any('резервный путь HLS' in x for x in statuses))
                self.assertTrue(all(p.poll() is not None for p in processes))
                self.assertLess(time.monotonic()-began,20)
                origin,manifest=slice_manifest((root/'vod.m3u8').read_text(),url,3.25,20.)
                self.assertEqual(origin,2.)
                self.assertNotIn('vod0.ts',manifest)
                self.assertIn(url.rsplit('/',1)[0]+'/vod1.ts',manifest)
            finally:server.shutdown();server.server_close()

    def test_packaged_face_detector_assets(self):
        # Package check: no installation/download needed. Native execution is
        # not a claim from this Linux regression.
        runtime=Path(os.environ.get('CLIPPER_ROOT') or Path(__file__).resolve().parents[2])/'runtime'
        if not runtime.is_dir():self.skipTest('Package-only: Windows vendor runtime not present in source checkout')
        # Native installs cv2 beside the other bundled modules. Earlier
        # Windows builds used a dedicated vision directory on the same path.
        search=(runtime/'python313._pth').read_text().splitlines()
        vision=next((runtime/name for name in search
                     if name in ('site-packages','vision') and (runtime/name/'cv2').is_dir()),None)
        self.assertIsNotNone(vision,'Bundled cv2 is missing from the Python module search path')
        self.assertTrue((vision/'cv2'/'cv2.pyd').is_file())
        self.assertTrue((vision/'cv2'/'data'/'haarcascade_frontalface_default.xml').is_file())
        self.assertIn(vision.name,search)
