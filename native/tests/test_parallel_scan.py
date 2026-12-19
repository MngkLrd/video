"""Short local Auto scans use one background decoder and one audio worker."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))

from clipper import jobs, vision
from clipper.analysis_cache import FeatureCache


class ParallelScan(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.video=root/'sample.mp4'
        self.video.write_bytes(b'fixture')
        self.manager=object.__new__(jobs.JobManager)
        self.manager.stop=threading.Event()
        self.manager.repo=Mock(root=root)
        self.manager.repo.get.return_value=dict(id='src',name='sample',local_path=str(self.video),
                                                duration=240.,genre='gaming')
        self.features=self.manager._feature_cache=FeatureCache(root)
        self.options=dict(production=True,requested_analysis='auto',backend='speech',
                          hybrid_visual=True,sparse_visual=True,short_count=2,short_subtitles=True,
                          range_start_seconds=17,range_end_seconds=107)
        self.event=threading.Event()

    def analyze(self,audio,frames,cpus=8,**options):
        meta=dict(duration=240.,width=1280,height=720,audio=True,size=7)
        job=dict(id='test',kind='local_auto',source_id='src',options=json.dumps(self.options|options))
        with patch.object(jobs,'probe_video',return_value=meta), \
                patch('clipper.analysis_cache.whisper_identity',return_value={'model':'tiny'}), \
                patch.object(jobs.os,'cpu_count',return_value=cpus), \
                patch.object(jobs,'scan_frames',side_effect=frames), \
                patch.object(jobs,'scan_pcm_source_isolated',side_effect=audio), \
                patch.object(jobs,'episode_candidates',return_value=[]) as builder:
            self.manager._analyze(job,self.event)
            return builder.call_args.kwargs['visual_samples']

    @staticmethod
    def audio(source,**kw):
        kw['on_chunk'](0,source.duration,[],[],{'speed_x':10.,'audio_levels_dbfs':[-28.]*90})

    def test_overlap_preserves_range_chunking_and_cache(self):
        worker=threading.current_thread()
        ready=threading.Event()
        release=threading.Event()
        samples=[{'time':1.,'motion':.1,'changed':.4,'cut':False}]
        def frames(path,cancelled,interval,**kw):
            self.assertIsNot(threading.current_thread(),worker)
            self.assertEqual((path,interval),(self.video,1))
            self.assertEqual(kw,{'start':17.,'end':107.,'background':True})
            ready.set()
            self.assertTrue(release.wait(3))
            return samples
        def audio(source,**kw):
            self.assertIs(threading.current_thread(),worker)
            self.assertTrue(ready.wait(3))
            self.assertEqual((kw['start_seconds'],source.duration),(17.,107.))
            self.assertEqual((kw['startup_chunk_seconds'],kw['seconds_per_chunk']),(15,120))
            self.assertTrue(kw['word_timestamps'])
            self.audio(source,**kw)
            release.set()
        with patch.object(self.features,'get',wraps=self.features.get) as read:
            self.assertEqual(self.analyze(audio,frames),samples)
            self.assertEqual([x.args[0]['kind'] for x in read.call_args_list],['local_pcm_asr','local_visual_frames'])
        self.assertEqual(self.features.writes,2)
        # Changed editorial limits miss the episode cache, but both inputs are reusable.
        self.assertEqual(self.analyze(self.fail,self.fail,limit=12),samples)
        self.assertEqual(self.features.hits,2)

    def test_empty_cached_frames_and_new_audio_do_not_decode_twice(self):
        self.assertEqual(self.analyze(self.audio,lambda *a,**kw:[]),[])
        audio=Mock(side_effect=self.audio)
        self.assertEqual(self.analyze(audio,self.fail,language='ru'),[])
        audio.assert_called_once()
        self.assertEqual(self.features.hit_stages,{'local_visual_frames':1})

    def test_audio_error_joins_cancelled_decoder_without_writing_frames(self):
        began=threading.Event()
        stopped=threading.Event()
        def frames(path,cancelled,*args,**kw):
            began.set()
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                if cancelled():
                    stopped.set()
                    raise InterruptedError()
                time.sleep(.005)
        def audio(*args,**kw):
            self.assertTrue(began.wait(3))
            raise RuntimeError('invalid audio')
        with self.assertRaisesRegex(RuntimeError,'invalid audio'):
            self.analyze(audio,frames)
        self.assertTrue(stopped.is_set())
        self.assertEqual(self.features.writes,0)

    def test_user_cancel_does_not_publish_partial_samples(self):
        def audio(*args,**kw):
            self.audio(*args,**kw)
            self.event.set()
        with self.assertRaises(jobs.Cancelled):
            self.analyze(audio,lambda *a,**kw:[])
        self.assertEqual(self.features.writes,0)
        self.manager.repo.save_analysis.assert_not_called()

    def test_small_cpu_keeps_serial_decode(self):
        order=[]
        def audio(*args,**kw):
            order.append('audio')
            self.audio(*args,**kw)
        def frames(*args,**kw):
            self.assertFalse(kw.get('background'))
            order.append('video')
            return []
        self.analyze(audio,frames,cpus=2)
        self.assertEqual(order,['audio','video'])

    def test_background_command_limits_threads_without_changing_samples(self):
        with patch.object(vision.shutil,'which',return_value='ffmpeg'), \
                patch.object(vision,'launch',side_effect=lambda factory,**kw:Mock(proc=factory())), \
                patch.object(vision.subprocess,'Popen') as launch, \
                patch.object(vision,'read_blocks',return_value=[bytes(vision.FRAME_BYTES)]):
            expected=vision.scan_frames(self.video,lambda:False,1)
            self.assertEqual(vision.scan_frames(self.video,lambda:False,1,background=True),expected)
            cmd=launch.call_args.args[0]
            i=cmd.index('-i')
            self.assertEqual(cmd[cmd.index('-threads',0,i)+1],'2')
            self.assertEqual(cmd[cmd.index('-filter_threads')+1],'1')
            self.assertEqual(cmd[cmd.index('-threads',i)+1],'1')
