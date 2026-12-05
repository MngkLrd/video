"""Focused regression for optional speech-driven Shorts pacing."""
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from clipper.short_pacing import plan_pacing, remap_words, remap_source_parts
from clipper.production import production_options
from clipper.jobs import JobManager
from clipper.storage import Repository
from clipper.core import probe_video
from clipper.short_captions import editable_master

WORDS = 'важный раунд сейчас команда принимает решение потому что соперники потеряли контроль карты игроки понимают позицию начинают атаку осторожно дальше обсуждают ошибку капитана'.split()

def speech(start, count, offset=0):
    words = [{'start':round(start+i*.45,3),'end':round(start+i*.45+.39,3),
              'word':WORDS[(i+offset)%len(WORDS)]} for i in range(count)]
    return {'start':words[0]['start'],'end':words[-1]['end'],
            'text':' '.join(w['word'] for w in words),'words':words}

class Pacing(unittest.TestCase):
    def test_long_gaps_and_all_words(self):
        rows=[speech(.5,31),speech(42,31,4),speech(84,32,8)]
        p=plan_pacing(rows,117)
        self.assertEqual(p['status'],'applied')
        self.assertTrue(42<=p['output_seconds']<=47,p)
        self.assertGreater(p['removed_seconds'],70)
        mapped=remap_words(rows,p['keep'])
        self.assertEqual([w['word'] for r in rows for w in r['words']],
                         [w['word'] for r in mapped for w in r['words']])
        self.assertLessEqual(mapped[-1]['end'],p['output_seconds'])
        parts=remap_source_parts([{'start':500,'length':60},{'start':800,'length':57}],p['keep'])
        self.assertAlmostEqual(sum(x['length'] for x in parts),p['output_seconds'],places=4)
        self.assertTrue(all(x['start']>=500 for x in parts))

    def test_conservative_defaults(self):
        self.assertEqual(plan_pacing([speech(.2,3)],30)['status'],'skipped')
        self.assertEqual(plan_pacing([speech(.2,20)],30,gameplay=True)['status'],'skipped')
        self.assertEqual(plan_pacing([{'start':0,'end':10,'text':'no timing'}],30)['status'],'skipped')
        incomplete=speech(.2,20);incomplete['words'].pop()
        self.assertEqual(plan_pacing([incomplete],30)['reason'],'incomplete_word_timing')
        self.assertEqual(plan_pacing([speech(.2,20),speech(10.2,20)],20)['status'],'unchanged')
        with patch('clipper.components.cached_whisper_models',return_value=['base']),patch('clipper.components.installed_ollama_models',return_value=[]):
            d={'faster_whisper':True}
            self.assertTrue(production_options({'output':'shorts','short_pacing':True},deps=d)['short_pacing'])
            self.assertFalse(production_options({'output':'long','short_pacing':True},deps=d)['short_pacing'])
            self.assertFalse(production_options({'output':'shorts'},deps=d)['short_pacing'])
            with self.assertRaisesRegex(ValueError,'уплотнения'):
                production_options({'output':'shorts','short_pacing':True},deps={})

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_real_short_captions_censor_and_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'source.mp4'
            subprocess.run(['ffmpeg','-hide_banner','-v','error','-y','-f','lavfi','-i','color=c=blue:s=320x180:r=30',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','16','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(src)],check=True)
            repo=Repository(root/'data')
            manager=JobManager(repo)
            manager.job_encoder='libx264';manager.encoder_preference='cpu'
            job={'id':'pace-fixture','source_id':''}
            opts={'short_pacing':True,'short_subtitles':True,'caption_censor':True,'censor_profanity':True,
                  'quality':'fast','short_aspect':'9:16','resolution':720,'webcam_mode':'off','short_framing':'contain','whisper_model':'base'}
            rows=[speech(.20,10),speech(10.2,12,10)]
            rows[1]['words'][2]['word']='блять'
            rows[1]['text']=' '.join(w['word'] for w in rows[1]['words'])
            scene={'start':0.,'end':16.,'seconds':16.,'title':'Fixture'}
            info=probe_video(src)
            provider=lambda part:(src,info,part)
            try:
                dest=root/'short.mp4'
                with patch('clipper.jobs.transcribe',return_value=(rows,'ru')) as asr:
                    audit=manager._render_production_short_staged(job,threading.Event(),scene,dest,opts,provider)
                    self.assertEqual(asr.call_count,1)
                self.assertEqual(audit['short_pacing']['status'],'applied',audit.get('short_pacing'))
                self.assertAlmostEqual(audit['duration'],audit['short_pacing']['output_seconds'],delta=.20)
                self.assertLess(audit['duration'],11.5)
                self.assertEqual(len(audit['parts']),2)
                master=editable_master(dest)
                self.assertTrue(master.is_file())
                self.assertTrue(master.with_suffix('.srt').is_file())
                self.assertIn('блять',master.with_suffix('.srt').read_text(encoding='utf-8-sig').lower())
                self.assertNotIn('блять',dest.with_suffix('.srt').read_text(encoding='utf-8-sig').lower())
                ranges=json.loads(master.with_suffix('.censor.json').read_text())['ranges']
                self.assertTrue(ranges)
                self.assertLess(ranges[0]['start'],8.)
                # The same source without opt-in retains the original 16 s, no ASR pass.
                with patch('clipper.jobs.transcribe',side_effect=AssertionError('unexpected ASR')):
                    off=manager._render_production_short_staged(job,threading.Event(),scene,root/'off.mp4',
                        {**opts,'short_pacing':False,'short_subtitles':False,'censor_profanity':False},provider)
                self.assertAlmostEqual(off['duration'],16.,delta=.15)
                self.assertNotIn('short_pacing',off)
            finally:
                manager.stop.set();manager.tasks.put(None);manager.thread.join(timeout=2);repo.close()

if __name__=='__main__':
    unittest.main()
