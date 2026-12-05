"""Focused split-screen regression: backward-compatible options and real pixel geometry."""
import json,shutil,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from clipper.creator_tools import build_creator_render_command
from clipper.production import production_options
from clipper.core import probe_video

class SplitScreen(unittest.TestCase):
    def test_option_and_legacy(self):
        with patch('clipper.components.cached_whisper_models',return_value=[]),patch('clipper.components.installed_ollama_models',return_value=[]):
            d={'opencv':True}
            base={'output':'shorts','analysis':'fast','webcam_mode':'off'}
            opt=production_options({**base,'webcam_split_screen':True,'webcam_size':67,'webcam_trim_borders':False},deps=d)
            self.assertTrue(opt['webcam_split_screen']);self.assertEqual(opt['webcam_mode'],'auto')
            self.assertAlmostEqual(opt['webcam_size'],.67);self.assertFalse(opt['webcam_trim_borders'])
            self.assertFalse(production_options(base,deps=d)['webcam_split_screen'])
            self.assertFalse(production_options({**base,'output':'long','webcam_split_screen':True},deps=d)['webcam_split_screen'])
            with self.assertRaises(ValueError):production_options({**base,'webcam_split_screen':'false'},deps=d)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_real_portrait_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'source.mp4'
            subprocess.run(['ffmpeg','-hide_banner','-v','error','-y','-f','lavfi','-i','color=c=0x00ff00:s=640x360:r=30',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','2',
                '-vf','drawbox=x=0:y=0:w=160:h=90:color=red:t=fill','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(src)],check=True)
            info=probe_video(src)
            cam={'enabled':True,'crop':{'x':0.,'y':0.,'w':.25,'h':.25},'position':'top-center','size':.35,'mask_original':True}
            def render(name,res,layout,split):
                path=root/(name+'.mp4')
                opts={'aspect':'9:16','layout':layout,'quality':'fast','webcam':{**cam,'split_screen':split}}
                cmd=build_creator_render_command(src,path,0.,2.,info,opts,resolution=res,production_picture=True)
                graph=cmd[cmd.index('-filter_complex')+1]
                if split:self.assertIn('vstack=inputs=2',graph);self.assertNotIn('drawbox=',graph)
                else:self.assertIn('drawbox=',graph);self.assertNotIn('vstack=',graph)
                subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                meta=probe_video(path);w,h=meta['width'],meta['height']
                self.assertEqual((w,h),(res,round(res*16/9)));self.assertTrue(meta['audio']);self.assertAlmostEqual(meta['duration'],2.,delta=.12)
                raw=subprocess.check_output(['ffmpeg','-v','error','-ss','0.8','-i',str(path),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
                def px(x,y):
                    at=(y*w+x)*3;return tuple(raw[at:at+3])
                if split:
                    top=round(h/6)*2
                    for y in (2,top//2,top-3):
                        for x in (2,w//2,w-3):
                            r,g,b=px(x,y);self.assertTrue(r>210 and g<40 and b<40,(name,x,y,r,g,b))
                    r,g,b=px(w//2,top+4);self.assertTrue(g>200 and r<40,(name,r,g,b))
                return w,h
            render('split_crop',720,'crop',True)
            render('split_contain',1080,'contain',True)
            render('legacy',720,'crop',False)
            # Exercise the actual staged production entry point and its forwarding.
            import threading
            from clipper.jobs import JobManager
            from clipper.storage import Repository
            repo=Repository(root/'data');manager=JobManager(repo)
            manager.job_encoder='libx264';manager.encoder_preference='cpu'
            try:
                scene={'start':0.,'end':2.,'seconds':2.,'title':'Fixture'}
                options={'short_pacing':False,'short_subtitles':False,'censor_profanity':False,
                    'quality':'fast','short_aspect':'9:16','resolution':720,'webcam_mode':'top-left',
                    'webcam_crop':cam['crop'],'webcam_size':.35,'webcam_trim_borders':False,
                    'webcam_split_screen':True,'short_framing':'crop'}
                report=manager._render_production_short_staged({'id':'fixture','source_id':''},threading.Event(),
                    scene,root/'production.mp4',options,lambda p:(src,info,p))
                self.assertEqual(report['webcam'][0]['layout'],'split_screen')
                self.assertTrue(report['webcam'][0]['relocated'])
                self.assertAlmostEqual(report['duration'],2.,delta=.12)
            finally:
                manager.stop.set();manager.tasks.put(None);manager.thread.join(timeout=2);repo.close()
if __name__=='__main__':unittest.main()
