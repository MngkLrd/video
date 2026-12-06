"""Focused long-form coverage, bounded overlap and real A/V guard regression."""
import json,threading,time,tempfile,subprocess,shutil,unittest
from pathlib import Path
from unittest.mock import patch
from clipper.stream_digest import select_digest
from clipper.render_pipeline import Lookahead
from clipper.conversation_semantics import review_conversation,semantic_context
from clipper.hardware import decoder_args,choose_long_decoder
from clipper.quality import verify_mp4
from clipper.jobs import JobManager
from clipper.storage import Repository
from clipper.core import probe_video


def chapter(a,b,text,kind='monologue',score=83):
    return {'start':a,'end':b,'seconds':b-a,'title':kind,'score':score,'transcript':text,
      'conversation':{'kind':kind,'scope':'transcript_heuristic','features':{'unique':12}},'cut_points':[a+5,b]}

class LongPipeline(unittest.TestCase):
    def test_long_digest_full_coverage_and_no_quota_chop(self):
        # 36 ten-minute windows, with a meaningful 50s chapter in each.
        rows=[];words=[]
        for i in range(36):
            a=i*600+20;phrase=' '.join('topic'+chr(97+i%26)+chr(97+i//26)+chr(97+j) for j in range(13))
            rows.append(chapter(a,a+50,phrase,score=95 if i<4 else 66))
            words.append({'start':a+1,'end':a+49,'text':phrase})
            rows.append(chapter(a+100,a+130,'промокод ссылка в описании',kind='advert',score=99))
            rows.append(chapter(a+200,a+220,'повтор пустой фон',kind='filler',score=85))
        for target in (1200,2400):
            result=select_digest(rows,words,[],[],0,21600,target,'talk')
            self.assertTrue(result['scenes'])
            self.assertGreaterEqual(result['metrics']['represented_windows'],24)
            self.assertLessEqual(result['metrics']['duration_seconds'],target)
            self.assertGreaterEqual(result['metrics']['duration_seconds'],min(1800,target)*.95)
            self.assertTrue(all(c['seconds']==50 for c in result['scenes']))
            self.assertTrue(all(c['start']%600==20 for c in result['scenes']))
            self.assertEqual(result['mode'],'stream_digest_v2')
            self.assertNotIn('промокод',' '.join(c['transcript'] for c in result['scenes']))

    def test_linked_bridge_and_no_false_text(self):
        p='Обсуждаем стратегию команды, контроль карты, важный выбор героев'
        rows=[chapter(0,17,p),chapter(18,20,'Да',kind='filler',score=18),chapter(22,40,p+' и развитие атаки'),
              chapter(45,62,'Следующая уникальная идея о другом раунде и предметах')]
        result=select_digest(rows,[],[],[],0,100,42,'talk')
        self.assertEqual(result['metrics']['context_bridges'],1)
        self.assertEqual(result['scenes'][0]['end'],40)
        self.assertIn('Да',result['scenes'][0]['transcript'])
        # A partial fit is legal only at a full chapter boundary.
        result=select_digest(rows[:3],[],[],[],0,100,21,'talk')
        self.assertLessEqual(result['metrics']['duration_seconds'],21)
        self.assertTrue(all(c['end'] in (17,20) for c in result['scenes']))
        self.assertNotIn('развитие атаки',' '.join(c['transcript'] for c in result['scenes']))

    def test_context_and_batch(self):
        rows=[chapter(i*10,i*10+8,'тема номер '+str(i)) for i in range(5)]
        contexts=[semantic_context(rows,i) for i in (0,2,4)]
        self.assertIn('номер 1',contexts[1]['before'])
        seen=[]
        def fake(model,prompt,details,*args,**kw):
            seen.append(details)
            return {r['id']:{'kind':'monologue','score':79,'confidence':'medium','continues_previous':False,'reason':'ok','topic':'тема'} for r in details},'',False
        with patch('clipper.ollama_review.request_records',side_effect=fake):
            out=review_conversation([rows[i] for i in (0,2,4)],'qwen',lambda:False,digest=True,contexts=contexts)
        self.assertEqual(len(seen),1);self.assertEqual(len(out),3)
        self.assertEqual(seen[0][1]['before'],contexts[1]['before'])

    def test_bounded_parallel_download_and_cancel(self):
        start=threading.Event();release=threading.Event();parent=threading.Event()
        calls=[]
        def load(index,token):
            calls.append(index);start.set()
            while not release.wait(.01):
                if token.is_set():raise InterruptedError()
            return index
        q=Lookahead(parent,load)
        try:
            self.assertTrue(q.schedule(1));self.assertTrue(start.wait(1))
            self.assertFalse(q.schedule(2))
            release.set();self.assertEqual(q.take(1),1)
            self.assertTrue(q.schedule(2));self.assertEqual(q.take(2),2)
            self.assertEqual(calls,[1,2]);self.assertEqual(q.metrics()['prefetch_used'],2)
            release.clear();self.assertTrue(q.schedule(3));parent.set()
            with self.assertRaises(InterruptedError):q.take(3)
        finally:q.close()

    def test_cpu_and_decoder_insertion(self):
        cmd=['ffmpeg','-ss','2','-i','sample.mp4','-c:v','libx264','out.mp4']
        self.assertEqual(decoder_args(cmd,'cpu'),cmd)
        self.assertEqual(decoder_args(cmd,'d3d11va'),cmd)  # No unpinned/default adapter is allowed.
        pinned=decoder_args(cmd,'d3d11va','amd')
        self.assertIn('d3d11va=clipper_d3d11:,vendor_id=0x1002',pinned)
        self.assertIn('clipper_d3d11',pinned)
        self.assertEqual(choose_long_decoder('ffmpeg','not-needed.mp4',0,lambda:False,preference='cpu')['decoder'],'cpu')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_real_long_path_and_truncated_audio(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src=root/'input.mp4'
            subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30',
                 '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','12','-c:v','libx264',
                 '-pix_fmt','yuv420p','-c:a','aac',str(src)],check=True)
            bad=root/'bad.mp4'
            subprocess.run(['ffmpeg','-y','-v','error','-i',str(src),'-f','lavfi','-t','2','-i','sine=frequency=220:sample_rate=48000',
                 '-map','0:v:0','-map','1:a:0','-vf','scale=1280:720','-c:v','libx264','-c:a','aac',str(bad)],check=True)
            with self.assertRaisesRegex(RuntimeError,'аудио и видео'):
                verify_mp4(bad,12,'16:9',True,strict_av=True)
            repo=Repository(root/'data');manager=JobManager(repo)
            manager.encoder_preference='cpu';manager.job_encoder='libx264'
            try:
                # Exercise the production 20-minute-target path with a small
                # real source, not a 20-minute runtime benchmark.
                clips=[chapter(1,4,'part one'),chapter(7,11,'part two')]
                plan={'scenes':clips,'metrics':{'target_seconds':1200},'warnings':[],'mode':'stream_digest_v2'}
                opts={'production':True,'aspect':'16:9','framing':'contain','resolution':720,'quality':'fast','assembly_mode':'legacy'}
                dest=root/'long.mp4'
                audit=manager._render_compilation({'id':'fixture'},threading.Event(),{'id':'src','local_path':str(src)},opts,plan,dest)
                self.assertAlmostEqual(probe_video(dest)['duration'],7,delta=.3)
                self.assertTrue(audit['technical']['audio'])
                self.assertIsNotNone(audit['join_integrity'])
            finally:manager.shutdown();repo.close()

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_remote_pipeline_integration(self):
        from clipper.core import timestamp
        from clipper.episode_engine import REVISION
        from clipper.fast_scan import StreamSource
        with tempfile.TemporaryDirectory() as td:
         root=Path(td);repo=Repository(root/'data');repo.settings['output_dir']=str(root/'output')
         manager=JobManager(repo);manager._production_timings={};manager.job_encoder='libx264';manager.encoder_preference='cpu'
         source=root/'fixture.mp4'
         subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','4','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(source)],check=True)
         repo.add_source({'id':'vod','kind':'vod','name':'Fixture','original':'https://www.twitch.tv/videos/123456','local_path':'','genre':'mixed','status':'ready','duration':60.,'width':320,'height':180,'size':0,'audio':1,'added_at':timestamp(),'updated_at':timestamp()})
         options={'production':True,'episode_revision':REVISION,'scan_mode':'fast_audio','backend':'audio','genre':'gaming','min_seconds':3,'max_seconds':120,'include_long':True,'short_count':0,'review_ollama':False,'quality':'fast','resolution':720,'target_minutes':20,'assembly_mode':'auto'}
         job={'id':'remote','kind':'remote_auto','source_id':'vod','options':json.dumps(options)}
         repo.add_job({**job,'status':'running','progress':0,'message':'','output_path':'','error':'','created_at':timestamp(),'updated_at':timestamp()})
         levels=[-30. if i%9 else -9. for i in range(60)]
         def fake_scan(source,**kw):
          kw['on_chunk'](0,60.,[],[],{'speed_x':100.,'audio_levels_dbfs':levels[:]})
          return {'chunks':1,'elapsed_seconds':.1}
         clips=[chapter(1,5,'part one'),chapter(15,19,'part two'),chapter(40,44,'part three')]
         plan={'scenes':clips,'metrics':{'target_seconds':1200,'duration_seconds':12.0,'candidate_count':3,'selected_count':3},'warnings':[],'mode':'episode_plan'}
         calls=[]
         def fetch(src,folder,start,end,job,event,prefix,quality='best',*,background=False):
          calls.append((prefix,background));p=folder/(prefix+'.mp4');shutil.copyfile(source,p);return p
         try:
          with patch('clipper.jobs.resolve_twitch_stream',return_value=StreamSource('mock',60.,'Fixture',{},None,'fixture')),patch('clipper.jobs.scan_pcm_source_isolated',side_effect=fake_scan),patch('clipper.jobs.build_episode_plan',return_value=plan),patch.object(manager,'_section_download',side_effect=fetch):
           out=manager._remote_auto(job,threading.Event())
           self.assertEqual([b for _,b in calls],[False,True,True])
          dest=Path(out[0]['path'])
          audit=json.loads(dest.with_suffix('.report.json').read_text())
          self.assertEqual(audit['phase_seconds']['prefetch_used'],2);self.assertEqual(len(calls),3)
          self.assertAlmostEqual(probe_video(dest)['duration'],12,delta=.3)
         finally:manager.shutdown();repo.close()

if __name__=='__main__':unittest.main()
