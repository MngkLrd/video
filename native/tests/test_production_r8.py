"""Exercise the actual production entry point and incremental results."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))
from clipper.jobs import JobManager
from clipper.production import production_options
from clipper.fast_assembly import manifest_text,onepass_command
from clipper.core import probe_video


class ProductionR8(unittest.TestCase):
    def options(self,remote=False,**values):
        opts=dict(output='both',mixed_shorts=True,short_min_seconds=20,
                  short_max_seconds=45,short_count=4,short_subtitles=True,
                  censor_profanity=True,webcam_mode='top-left',
                  combine_shorts=True,short_pacing=True,analysis='auto')
        opts.update(values)
        with patch('clipper.components.cached_whisper_models',return_value=['tiny']), \
                patch('clipper.components.installed_ollama_models',side_effect=AssertionError):
            return production_options(opts,remote=remote,deps={'faster_whisper':True,'opencv':True})

    def test_auto_across_local_and_twitch(self):
        for remote in (True,False):
            o=self.options(remote)
            self.assertTrue(o['mixed_shorts'] and o['include_long'])
            self.assertFalse(o['review_ollama'] or o['short_pacing'] or o['combine_shorts'])
            self.assertEqual((o['short_min_seconds'],o['short_max_seconds']),(20,45))
            self.assertTrue(o['short_subtitles'] and o['censor_profanity'])
            self.assertEqual(o['webcam_mode'],'top-left')
            self.assertEqual(o['backend'],'speech' if remote else 'multimodal')
            if remote:self.assertEqual(o['scan_mode'],'fast_audio')
        old=self.options(mixed_shorts=False)
        self.assertTrue(old['combine_shorts'] and old['short_pacing'])

    def test_mixed_keeps_word_boundaries_even_without_subtitles_and_mutes(self):
        for remote in (True,False):
            opts=self.options(remote,short_subtitles=False,censor_profanity=False)
            self.assertTrue(JobManager._needs_word_timing(opts,90))
            self.assertTrue(JobManager._needs_word_timing(opts,10800))
            self.assertFalse(JobManager._needs_word_timing({'short_subtitles':True},10800))

    def test_invalid_settings(self):
        for values in (dict(mixed_shorts=1),dict(analysis='semantic'),dict(output='long')):
            with self.assertRaises(ValueError):self.options(**values)

    def test_long_uses_source_alignment_only_on_matching_clock(self):
        opts={'mixed_shorts':True,'censor_profanity':True}
        words=[dict(start=11,end=12,text='бля',words=[dict(start=11,end=12,word='бля')])]
        scenes=[dict(start=10,end=13)]
        manager=SimpleNamespace(_censor_rendered=lambda *a,rows=None:{'rows':rows})
        with patch('clipper.jobs.atomic_write_json') as save, patch('clipper.jobs.probe_video') as probe:
            for duration,expected in [(3.01,'source'),(3.4,'rendered')]:
                probe.return_value={'duration':duration}
                JobManager._record_long_censor(manager,Path('test.mp4'),opts,None,None,alignment=words,scenes=scenes)
                result=save.call_args.args[1]
                self.assertEqual(result['alignment'],expected)
                if expected=='source':self.assertEqual(result['rows'][0]['words'][0]['start'],1.)
                else:self.assertIsNone(result['rows'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_aac_preroll_never_expands_a_compilation(self):
        # Both requested cuts start between keyframes with unwanted audio before them.
        with tempfile.TemporaryDirectory() as work:
            src=Path(work)/'src.mp4'
            subprocess.run(['ffmpeg','-v','error','-nostdin','-f','lavfi','-i','color=blue:s=320x180:r=30',
                '-f','lavfi','-i','sine=f=800:r=48000','-af',"volume=0:enable='between(t,1.5,4)+between(t,6,9)'",
                '-t','10','-c:v','libx264','-g','150','-c:a','aac',str(src)],check=True)
            manifest=Path(work)/'cuts.ffconcat'
            manifest.write_text(manifest_text([(src,1.6,3.8),(src,6.1,8.7)]),encoding='utf8')
            dest=Path(work)/'ready.mp4'
            cmd=onepass_command(manifest,dest,'16:9','contain','fast',duration=4.8)
            subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL)
            self.assertAlmostEqual(probe_video(dest)['duration'],4.8,delta=.07)
            audio=subprocess.check_output(['ffmpeg','-v','error','-i',str(dest),'-vn','-f','u8','-'])
            self.assertLess(max(abs(n-128) for n in audio),4)

    def test_ready_files_are_independent_snapshots_of_current_run(self):
        manager=SimpleNamespace(_ready_shorts=('run',()),_production_began=0,_production_timings={})
        def append(job,ident):
            return JobManager._short_result(manager,dict(id=job,options=json.dumps(dict(production=True))),
                ident,dict(start=2,end=9,selection_kind='reaction',reason='смех'),Path('clip.mp4'),{'duration':7.03})
        append('stale','old')
        self.assertFalse(manager._ready_shorts[1])
        first=append('run','first')
        before=manager._ready_shorts[1]
        append('run','second')
        self.assertEqual(before,(first,))
        self.assertEqual(first['duration'],7.03)
        self.assertEqual(first['selection_kind'],'reaction')
        self.assertEqual(first['selection_reason'],'смех')
        self.assertEqual([x['id'] for x in manager._ready_shorts[1]],['first','second'])
