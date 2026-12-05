"""Targeted correctness and work-count checks for the audio-first export."""
import shutil
import subprocess
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from clipper.core import probe_video
from clipper.jobs import JobManager
from clipper.short_pacing import map_keep_to_parts,plan_pacing
from clipper.storage import Repository
from .test_v0406_short_pacing import speech

class Performance(unittest.TestCase):
    def test_mapped_ranges_across_selected_parts(self):
        keep=[{'start':.4,'end':8.0},{'start':12.0,'end':20.0}]
        mapped=map_keep_to_parts([6.,20.],keep)
        self.assertEqual(mapped,[(0,.4,6.),(1,0.,2.),(1,6.,14.)])
        self.assertAlmostEqual(sum(b-a for _,a,b in mapped),15.6)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_audio_first_no_full_encode_or_duplicate_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'source.mp4'
            subprocess.run(['ffmpeg','-hide_banner','-v','error','-y','-f','lavfi','-i','testsrc2=s=320x180:r=30',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','32','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac',str(src)],check=True)
            repo=Repository(root/'data');manager=JobManager(repo)
            manager.job_encoder='libx264';manager.encoder_preference='cpu'
            opts={'short_pacing':True,'short_subtitles':False,'censor_profanity':False,
              'quality':'fast','short_aspect':'9:16','resolution':720,'webcam_mode':'off','short_framing':'crop','whisper_model':'base'}
            scene={'start':1.,'end':31.,'seconds':21.,'title':'Fixture',
                   'parts':[{'start':1.,'end':11.},{'start':20.,'end':31.}]}
            rows=[speech(.2,10),speech(15.2,11,10)]
            expected=plan_pacing(rows,21.)
            self.assertEqual(expected['status'],'applied')
            calls=[];asr_calls=[];encodes=[]
            info=probe_video(src);job={'id':'fixture407','source_id':''}
            def provider(part):
                calls.append(part['start'])
                return src,info,part
            def fake_asr(path,*args,**kwargs):
                self.assertEqual(Path(path).suffix,'.wav')
                with wave.open(str(path),'rb') as f:
                    self.assertEqual((f.getframerate(),f.getnchannels(),f.getsampwidth()),(16000,1,2))
                    self.assertEqual(f.getnframes(),21*16000)
                self.assertFalse(encodes,'Video encoded before speech planning')
                asr_calls.append(1)
                return rows,'ru'
            actual_run=manager._run
            def run(cmd,*args,**kwargs):
                if '-c:v' in cmd and cmd[cmd.index('-c:v')+1]=='libx264':
                    encodes.append(float(cmd[cmd.index('-t')+1]))
                return actual_run(cmd,*args,**kwargs)
            try:
                with patch('clipper.jobs.transcribe',side_effect=fake_asr),patch.object(manager,'_run',side_effect=run):
                    audit=manager._render_production_short_staged(job,threading.Event(),scene,root/'short.mp4',opts,provider)
                self.assertEqual(calls,[1.,20.])
                self.assertEqual(len(asr_calls),1)
                self.assertEqual(audit['short_pacing']['status'],'applied',audit['short_pacing'])
                self.assertAlmostEqual(sum(encodes),expected['output_seconds'],delta=.03)
                self.assertEqual(audit['performance']['render_attempts'],1)
                self.assertAlmostEqual(audit['performance']['rendered_source_seconds'],expected['output_seconds'],delta=.003)
                self.assertTrue(audit['audio'])
                self.assertAlmostEqual(audit['duration'],expected['output_seconds'],delta=.18)
                self.assertTrue(all(p['start']>=1. and p['end']<=31. for p in audit['parts']))
                # A completed ASR with no speech is definitive for this run: captions/censor
                # do not launch a second Whisper session and the source remains unchanged.
                with patch('clipper.jobs.transcribe',return_value=([],'ru')) as no_speech:
                    quiet=manager._render_production_short_staged(job,threading.Event(),scene,root/'quiet.mp4',
                        {**opts,'short_subtitles':True,'censor_profanity':True},provider)
                self.assertEqual(no_speech.call_count,1)
                self.assertEqual(quiet['short_pacing']['status'],'skipped')
                self.assertAlmostEqual(quiet['duration'],21.,delta=.18)
                calls.clear();failed=[False]
                def fail_one_render(cmd,*args,**kwargs):
                    if not failed[0] and '-c:v' in cmd and cmd[cmd.index('-c:v')+1]=='libx264':
                        failed[0]=True
                        raise RuntimeError('Synthetic encoder failure')
                    return actual_run(cmd,*args,**kwargs)
                with patch('clipper.jobs.transcribe',return_value=(rows,'ru')) as asr,patch.object(manager,'_run',side_effect=fail_one_render):
                    recovered=manager._render_production_short_staged(job,threading.Event(),scene,root/'recovered.mp4',opts,provider)
                self.assertEqual(asr.call_count,1)
                self.assertEqual(calls,[1.,20.])
                self.assertEqual(recovered['short_pacing']['status'],'fallback')
                self.assertEqual(recovered['performance']['render_attempts'],2)
                self.assertAlmostEqual(recovered['duration'],21.,delta=.18)
            finally:
                manager.stop.set();manager.tasks.put(None);manager.thread.join(timeout=2);repo.close()

if __name__=='__main__':unittest.main()
