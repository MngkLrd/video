"""Exercise the actual production entry point and incremental results."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))
from clipper.jobs import JobManager
from clipper.production import production_options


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

    def test_invalid_settings(self):
        for values in (dict(mixed_shorts=1),dict(analysis='semantic'),dict(output='long')):
            with self.assertRaises(ValueError):self.options(**values)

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
