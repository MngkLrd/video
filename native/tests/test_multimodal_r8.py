"""One-pass camera motion, VOD chat alignment and short nonverbal event controls."""
import json
import sqlite3
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))
from clipper import storyboard, vision
from clipper.episode_engine import episode_candidates
from clipper.live_scout import LiveScoutManager
from clipper.multimodal import ReactionEvidence, context_for
from clipper.remote import ranged_shorts


def rectangle(width, height):
    return bytes(90 if x < width//4 and y < height//4 else 0
                 for y in range(height) for x in range(width))


def camera(x=0):
    return context_for(None, {}, {'webcam_mode':'auto', 'webcam_crop':dict(x=x,y=0,w=.25,h=.25)})


def micro(pool):
    return [c for c in pool if c['signals'].get('micro_moment')]


def audio(t):
    levels = [-28.] * 35
    levels[t] = -7.
    return levels


class ReactionEvidenceTest(unittest.TestCase):
    def test_analysis_reuses_raw_signals_after_live_history_changes(self):
        from clipper import jobs
        with tempfile.TemporaryDirectory() as root:
            video = Path(root) / 'fixture.mp4'
            video.write_bytes(b'fixture')
            manager = jobs.JobManager.__new__(jobs.JobManager)
            manager.repo = Mock(root=Path(root))
            manager.live_scout = Mock()
            manager.stop = threading.Event()
            manager.repo.get.return_value = dict(id='vod',kind='vod',duration=160,local_path=str(video),genre='gaming')
            meta = dict(duration=160,audio=True,width=320,height=180,size=video.stat().st_size)
            opts = dict(backend='visual',min_seconds=3,range_start_seconds=100,range_end_seconds=135)
            job = dict(kind='analyze',id='fixture',source_id='vod',options=json.dumps(opts))
            def analyze(peaks):
                manager.live_scout.aligned_chat_peaks.return_value = peaks
                manager._analyze(job,threading.Event())
                return micro(manager.repo.save_analysis.call_args.args[1])
            with patch.object(jobs,'probe_video',return_value=meta), \
                 patch.object(jobs,'audio_loudness',return_value=audio(9)) as sound, \
                 patch.object(jobs,'scan_frames',return_value=[]) as video_scan:
                self.assertFalse(analyze([]))
                item, = analyze([[109.5,1.]])
                self.assertLess(item['start'],109.5)
                self.assertGreater(item['end'],109.5)
                self.assertEqual(analyze([[109.5,1.]]),[item])
                self.assertEqual(sound.call_count,1)
                self.assertEqual(video_scan.call_count,1)

    def test_incomplete_project_or_unavailable_history_are_optional(self):
        source = dict(kind='vod',id='old')
        opts = dict(webcam_mode='auto',webcam_crop={'x': None})
        self.assertEqual(context_for(object(),source,opts),{})
        opts['webcam_crop'] = dict(x=0,y=0,w=.25,h=.25)
        scout = Mock()
        scout.aligned_chat_peaks.side_effect = sqlite3.OperationalError('unavailable')
        self.assertEqual(context_for(scout,source,opts),camera())
        self.assertEqual(context_for(None,source,dict(opts,webcam_mode='off')),{})

    def test_existing_decoded_luma_plane_gives_spatial_motion_without_second_scan(self):
        off = bytes(96*54)
        on = rectangle(96,54)
        with patch.object(vision.shutil, 'which', return_value='ffmpeg'), \
             patch.object(vision, 'launch', return_value=Mock(proc=Mock())) as decoder, \
             patch.object(vision, 'read_blocks', return_value=[off]*14+[on]*21):
            frames = vision.scan_frames(Path('fixture.mp4'), lambda:False, 1)
        self.assertEqual(decoder.call_count,1)
        self.assertLess(frames[14]['motion'], .025)  # too subtle in a full-frame average
        self.assertTrue(ReactionEvidence(frames,camera(),0).camera)
        self.assertFalse(ReactionEvidence(frames,camera(.75),0).camera)
        self.assertFalse(ReactionEvidence(frames,{},0).camera)
        pool = episode_candidates(35,audio(14),[],visual_samples=frames,multimodal=camera())
        item, = micro(pool)
        self.assertGreater(item['signals']['camera_motion'],.45)
        self.assertNotIn('смех',item['reason'])
        self.assertFalse(micro(episode_candidates(35,audio(14),[],visual_samples=frames,multimodal=camera(.75))))
        selected, = ranged_shorts([item],1,5,15,15,0,35,[],combine=False)
        self.assertLess(selected['start'],14)
        self.assertGreater(selected['end'],14)
        self.assertLessEqual(selected['seconds'],15)

    def test_storyboard_preview_reuses_motion_grid_and_rejects_full_frame_flash(self):
        board = dict(rows=1,cols=8,fps=1,urls=['fixture'],count=8)
        off, on, white = bytes(256), rectangle(16,16), bytes([255])*256
        with patch.object(storyboard, '_image', return_value=([off]*3+[on]*3+[white]*2, 1024)) as image:
            frames, _ = storyboard.scout(board,0,8,lambda:False,lambda *a:None)
        self.assertEqual(image.call_count,1)
        self.assertEqual([t for t,_ in ReactionEvidence(frames,camera(),0).camera],[3.])
        legacy = [{k:v for k,v in f.items() if k != 'motion_grid'} for f in frames]
        self.assertFalse(ReactionEvidence(legacy,camera(),0).camera)

    def test_requires_two_independent_peaks_and_unoccupied_speech_window(self):
        frames=[dict(time=t,motion=.12 if t==15 else .001,changed=.27) for t in range(35)]
        def detect(levels, rows=()):
            return micro(episode_candidates(35,levels,rows,visual_samples=frames))
        self.assertTrue(detect(audio(14)))
        self.assertFalse(detect([-30.]*35))
        self.assertFalse(detect(audio(5)))
        self.assertFalse(detect(audio(14),[dict(start=12,end=18,text='Обсуждаем новый учебный год.')]))
        def watch():
            return micro(episode_candidates(35,[-30.]*35,[],visual_samples=frames,
                                             multimodal={'chat':[[15.,.75]]}))
        silent, = watch()
        self.assertEqual(silent['signals']['chat_burst'],.75)
        self.assertIn('движение и всплеск чата', silent['reason'])
        frames[15]['cut']=True
        self.assertFalse(detect(audio(14)))
        self.assertFalse(watch())

    def test_aligned_chat_reinforces_only_same_source_and_range(self):
        with tempfile.TemporaryDirectory() as root:
            scout = LiveScoutManager(Path(root))
            try:
                align = {'mode':'manual','offset_seconds':90,'uncertainty_seconds':0,
                         'vod_duration_seconds':300}
                with scout.conn:
                    scout.conn.execute("INSERT INTO live_sessions(id,profile,status,started_at,vod_source_id,alignment_json,chat_messages) VALUES ('sid','gaming','stopped','today','vod',?,18)",
                                       (json.dumps(align),))
                    scout.conn.executemany("INSERT INTO live_buckets(session_id,bucket,chat_new,chat_unique) VALUES ('sid',?,?,?)",
                                           [(0,1,1),(1,1,1),(2,1,1),(3,7,1),(4,8,4)])
                def context(source='vod'):
                    return context_for(scout,dict(id=source,kind='vod'),{})
                self.assertEqual(context('other'),{})
                self.assertEqual(context(),{'chat':[[109.5,1.]]})
                self.assertFalse(micro(episode_candidates(35,audio(9),[],multimodal=context())))
                detected, = micro(episode_candidates(35,audio(9),[],multimodal=context(), time_origin=100))
                self.assertEqual(detected['signals']['chat_burst'],1)
                self.assertFalse(episode_candidates(35,[-26.]*35,[],multimodal=context(),time_origin=100))
                with scout.conn:
                    scout.conn.execute("UPDATE live_sessions SET alignment_json=?",
                                       (json.dumps(dict(align,mode='wallclock_estimate',uncertainty_seconds=30)),))
                self.assertEqual(context(),{})
            finally:
                scout.close()
