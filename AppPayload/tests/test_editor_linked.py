"""Focused editor checks for linked audio selection, older projects and output size."""
import copy
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from clipper.core import probe_video
from clipper.project import validate_project
from clipper.project_render import audible_project_clips,project_audio_range,build_project_command

def project():
    c=dict(source_id='source',source_in=0,source_out=1,timeline_start=0,link_id='pair')
    return {'version':2,'quality':'fast','aspect':'16:9','framing':'contain','tracks':[
        dict(id='video',type='video',solo=True,clips=[dict(c,id='picture',audio_enabled=True)]),
        dict(id='audio',type='audio',clips=[dict(c,id='voice',audio_enabled=True),
            dict(c,id='music',link_id='',timeline_start=1,audio_enabled=True)])]}

class EditorIntegration(unittest.TestCase):
    def test_solo_mute(self):
        meta={'source':dict(duration=3,audio=True,width=320,height=180,fps_num=30,fps_den=1,kind='file',local_path='fixture.mp4')}
        p=validate_project(project(),meta,'source')
        self.assertEqual(p['resolution'],720)
        self.assertEqual([x['id'] for x in audible_project_clips(p,meta)],['voice'])
        self.assertEqual(project_audio_range(p,meta),(0.,1.))
        p['tracks'][1]['muted']=True
        self.assertIsNone(project_audio_range(p,meta))
        p['tracks'][1]['muted']=False
        p['tracks'][0]['solo']=False
        self.assertEqual([x['id'] for x in audible_project_clips(p,meta)],['voice','music'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'needs FFmpeg')
    def test_full_hd(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'av.mp4'
            out=Path(tmp)/'render.mp4'
            subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=blue:s=320x180:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=880:duration=2','-c:v','libx264','-c:a','aac',str(src)],check=True,timeout=30)
            sources={'source':dict(probe_video(src),kind='file',local_path=str(src))}
            raw=project()
            raw['resolution']=1080
            raw['tracks'][1]['clips'].pop()
            validated=validate_project(raw,sources,'source')
            job=validate_project(copy.deepcopy(validated),sources,'source')
            subprocess.run(build_project_command(job,{'source':src},out,sources),check=True,capture_output=True,timeout=45)
            result=probe_video(out)
            self.assertEqual((result['width'],result['height']),(1920,1080))
            self.assertTrue(result['audio'])
            self.assertAlmostEqual(result['duration'],1,places=1)
