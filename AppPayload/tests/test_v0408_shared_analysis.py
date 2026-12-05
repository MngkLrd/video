"""Focused P0 regression: exact feature keys, cache-only Qwen and source reuse."""
import json,tempfile,threading,unittest,shutil,subprocess
from pathlib import Path
from unittest.mock import patch
from clipper.analysis_cache import FeatureCache,source_identity
from clipper.ollama_review import request_records
from clipper.jobs import JobManager
from clipper.storage import Repository
from clipper.core import probe_video,timestamp
from clipper.episode_engine import REVISION
from .test_v0406_short_pacing import speech

class FeatureRegression(unittest.TestCase):
    def test_cache_exact_identity_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);media=root/'input.mp4';media.write_bytes(b'a')
            src={'local_path':str(media)};ident=source_identity(src)
            c=FeatureCache(root);key=c.key('levels',ident,{'range':[0.,30.]})
            c.put(key,[])
            self.assertEqual(FeatureCache(root).get(key),[])
            self.assertIsNone(FeatureCache(root,refresh=True).get(key))
            self.assertIsNone(c.get(c.key('levels',ident,{'range':[0.,31.]})))
            media.write_bytes(b'changed')
            self.assertIsNone(c.get(c.key('levels',source_identity(src),{'range':[0.,30.]})))
            c._path(key).write_text('broken',encoding='utf-8');self.assertIsNone(c.get(key))

    def test_qwen_partial_and_reordered_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=FeatureCache(Path(tmp));identity={'model':'qwen','manifest':'abc'}
            rows=[{'id':0,'text':'analysis A'},{'id':1,'text':'analysis B'}]
            calls=[]
            def fake(payload,*a,**kw):
                details=json.loads(payload['prompt'].split('DATA:')[1]);calls.extend(details)
                return {'response':json.dumps({'clips':[{'id':r['id'],'score':77} for r in details]})}
            validate=lambda r:type(r.get('score')) is int
            with patch('clipper.local_worker.ollama_json',side_effect=fake):
                first=request_records('qwen','DATA:',rows,lambda:False,cache=cache,identity=identity,validator=validate)
                self.assertEqual(len(first[0]),2);self.assertEqual(len(calls),2)
                calls.clear()
                second=request_records('qwen','DATA:',[{'id':9,'text':'analysis B'},{'id':3,'text':'analysis A'}],lambda:False,
                    cache=FeatureCache(Path(tmp)),identity=identity,validator=validate,prepare=lambda: self.fail('cache-only job launched Qwen'))
                self.assertEqual(set(second[0]),{9,3});self.assertFalse(calls)
                third=request_records('qwen','DATA:',[{'id':0,'text':'analysis A'},{'id':1,'text':'changed'}],lambda:False,
                    cache=FeatureCache(Path(tmp)),identity=identity,validator=validate)
                self.assertEqual(len(third[0]),2);self.assertEqual([r['text'] for r in calls],['changed'])
                calls.clear()
                request_records('qwen','DATA:',rows,lambda:False,cache=cache,identity={'model':'qwen','manifest':'other'},validator=validate)
                self.assertEqual(len(calls),2)

    def test_remote_storyboard_reuses_independent_features(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repository(Path(tmp)/'data');manager=JobManager(repo)
            repo.add_source({'id':'vod','kind':'vod','name':'Fixture','original':'https://www.twitch.tv/videos/123456','local_path':'',
                'genre':'mixed','status':'ready','duration':60.,'width':1280,'height':720,'size':0,'audio':1,'added_at':timestamp(),'updated_at':timestamp()})
            options={'production':True,'episode_revision':REVISION,'scan_mode':'storyboard','backend':'audio','genre':'gaming',
                'min_seconds':3,'max_seconds':120,'include_long':False,'short_count':0,'discovery_only':True,'review_ollama':False}
            job={'id':'remote','kind':'remote_auto','source_id':'vod','options':json.dumps(options)}
            frames=[{'time':float(i),'motion':.1 if i%9 else .8,'changed':.2,'cut':i%9==0} for i in range(0,60,3)]
            try:
                with patch('clipper.storyboard.resolve_storyboard',return_value={'duration':60.,'name':'Fixture'}) as board,patch('clipper.local_worker.run_local_stage',return_value=(frames,{'frames':len(frames)})) as scan:
                    manager._remote_auto(job,threading.Event())
                    manager._feature_cache=FeatureCache(repo.root)
                    manager._remote_auto({**job,'options':json.dumps({**options,'genre':'mixed'})},threading.Event())
                    self.assertEqual(board.call_count,1);self.assertEqual(scan.call_count,1)
            finally:
                manager.stop.set();manager.tasks.put(None);manager.thread.join(timeout=2);repo.close()

    def test_remote_pcm_reuses_raw_levels_after_genre_change(self):
        from clipper.fast_scan import StreamSource
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repository(Path(tmp)/'data');manager=JobManager(repo)
            repo.add_source({'id':'vod','kind':'vod','name':'Fixture','original':'https://www.twitch.tv/videos/123456','local_path':'',
                'genre':'mixed','status':'ready','duration':60.,'width':1280,'height':720,'size':0,'audio':1,'added_at':timestamp(),'updated_at':timestamp()})
            options={'production':True,'episode_revision':REVISION,'scan_mode':'fast_audio','backend':'audio','genre':'gaming',
                'min_seconds':3,'max_seconds':120,'include_long':False,'short_count':0,'discovery_only':True,'review_ollama':False}
            job={'id':'remote','kind':'remote_auto','source_id':'vod','options':json.dumps(options)}
            levels=[-30. if i%9 else -9. for i in range(60)]
            def fake_scan(source,**kw):
                kw['on_chunk'](0,60.,[],[],{'speed_x':100.,'audio_levels_dbfs':levels[:]})
                return {'chunks':1,'elapsed_seconds':.1}
            try:
                with patch('clipper.jobs.resolve_twitch_stream',return_value=StreamSource('fixture',60.,'Fixture',{},None,'audio')) as resolve,patch('clipper.jobs.scan_pcm_source_isolated',side_effect=fake_scan) as scan:
                    manager._remote_auto(job,threading.Event())
                    manager._feature_cache=FeatureCache(repo.root)
                    manager._remote_auto({**job,'options':json.dumps({**options,'genre':'mixed'})},threading.Event())
                    self.assertEqual(resolve.call_count,1);self.assertEqual(scan.call_count,1)
            finally:
                manager.stop.set();manager.tasks.put(None);manager.thread.join(timeout=2);repo.close()

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_local_signal_cache_and_selected_words_across_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'source.mp4'
            subprocess.run(['ffmpeg','-hide_banner','-v','error','-y','-f','lavfi','-i','color=c=blue:s=320x180:r=30','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','16','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(src)],check=True)
            info=probe_video(src);repo=Repository(root/'data')
            repo.add_source({'id':'src','kind':'local','name':'Fixture','original':str(src),'local_path':str(src),'genre':'mixed','status':'ready','added_at':timestamp(),'updated_at':timestamp(),**info})
            manager=JobManager(repo);manager.job_encoder='libx264';manager.encoder_preference='cpu'
            opts={'production':True,'episode_revision':REVISION,'backend':'visual','genre':'gaming','min_seconds':3,'max_seconds':120,'limit':20}
            job={'id':'fixture','source_id':'src','kind':'local_auto','options':json.dumps(opts)}
            try:
                with patch('clipper.jobs.audio_loudness',return_value=[-30.,-10.,-30.]*5) as audio,patch('clipper.jobs.scan_frames',return_value=[{'time':3.,'motion':.1,'changed':.2,'cut':True}]) as visual:
                    manager._analyze(job,threading.Event())
                    # The candidate profile changes, but the feature inputs are identical.
                    manager._feature_cache=FeatureCache(repo.root)
                    manager._analyze({**job,'options':json.dumps({**opts,'genre':'talk','limit':30})},threading.Event())
                    self.assertEqual(audio.call_count,1);self.assertEqual(visual.call_count,1)
                # Selected PCM gets precise words once. Turning pacing off and captions on
                # changes the export, not the original audio interval or Whisper settings.
                scene={'start':0.,'end':16.,'seconds':16.,'title':'Fixture'}
                words=[speech(.2,10),speech(10.2,12,10)]
                words[1]['words'][2]['word']='блять';words[1]['text']=' '.join(w['word'] for w in words[1]['words'])
                settings={'short_pacing':True,'short_subtitles':False,'censor_profanity':False,'quality':'fast','short_aspect':'9:16','resolution':720,'webcam_mode':'off','short_framing':'contain','whisper_model':'base'}
                with patch('clipper.analysis_cache.whisper_identity',return_value={'name':'base','files':[['fixture',1,2,3]]}),patch('clipper.jobs.transcribe',return_value=(words,'ru')) as asr:
                    one=manager._render_production_short_staged(job,threading.Event(),scene,root/'one.mp4',settings,lambda p:(src,info,p))
                    manager._feature_cache=FeatureCache(repo.root)
                    two=manager._render_production_short_staged(job,threading.Event(),scene,root/'two.mp4',{**settings,'short_pacing':False,'short_subtitles':True,'censor_profanity':True},lambda p:(src,info,p))
                    self.assertEqual(asr.call_count,1);self.assertTrue(two['performance']['asr_cache_hit'])
                    self.assertEqual(one['short_pacing']['status'],'applied');self.assertNotIn('short_pacing',two)
                    self.assertAlmostEqual(two['duration'],16.,delta=.15)
                    self.assertEqual(two['subtitles']['status'],'burned');self.assertEqual(two['censorship']['status'],'muted')
            finally:
                manager.stop.set();manager.tasks.put(None);manager.thread.join(timeout=2);repo.close()

if __name__=='__main__':unittest.main()
