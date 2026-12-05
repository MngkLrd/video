"""Focused mixer regression using real PCM, project validation and FFmpeg rendering."""
import math,struct,subprocess,tempfile,unittest,wave
from pathlib import Path
from clipper.editor_audio import audio_filters,normalize_envelope,track_gain_db,envelope_gain,automation_db
from clipper.project import validate_project
from clipper.project_render import build_project_audio_command,build_project_command
from clipper.core import probe_video

def pcm(filt,duration=4,start=0):
    command=['ffmpeg','-hide_banner','-v','error','-f','lavfi','-i',f'sine=frequency=440:sample_rate=48000:duration={duration}','-af',filt,'-f','s16le','-ac','1','-ar','48000','pipe:1']
    result=subprocess.check_output(command,timeout=30)
    return struct.unpack('<'+'h'*(len(result)//2),result)
def rms(samples,a,b,rate=48000):
    r=samples[round(a*rate):round(b*rate)]
    return math.sqrt(sum(v*v for v in r)/max(1,len(r)))

class AudioMixer(unittest.TestCase):
    def test_envelope_validation_and_source_alignment(self):
        e=normalize_envelope({'fade_in':2,'fade_out':2,'keyframes':[{'source_time':12,'db':-12},{'source_time':10,'db':0}]},span=3,source_duration=20)
        self.assertEqual(e['fade_in'],1.5);self.assertEqual(e['fade_out'],1.5)
        self.assertEqual(automation_db(e['keyframes'],11),-6)
        self.assertEqual(envelope_gain(e,3,10,0),(0,0))
        self.assertEqual(envelope_gain(e,3,10,3),(0,-12))
        for bad in ({'fade_in':-1},{'fade_out':float('inf')},{'keyframes':[{'source_time':21,'db':0}]},{'keyframes':[{'source_time':1,'db':13}]}):
            with self.assertRaises(ValueError):normalize_envelope(bad,span=5,source_duration=20)
        with self.assertRaises(ValueError):track_gain_db(float('nan'))
    def test_real_gain_fades_and_offset(self):
        raw=pcm(audio_filters({},1))
        low=pcm(audio_filters({},1,track_db=-6))
        self.assertAlmostEqual(rms(low,.5,.9)/rms(raw,.5,.9),10**(-6/20),delta=.015)
        e={'fade_in':1,'fade_out':1,'keyframes':[{'source_time':10,'db':0},{'source_time':12,'db':-12},{'source_time':13,'db':0}]}
        data=pcm(audio_filters({},1,envelope=e,span=4,source_start=10))
        self.assertLess(rms(data,.05,.15),rms(data,.7,.85)*.35)
        self.assertLess(rms(data,1.95,2.05),rms(raw,1.95,2.05)*.35)
        self.assertLess(rms(data,3.85,3.95),rms(data,2.95,3.05)*.2)
        # Listen from midway through a clip: source-time automation and fade
        # phase must match full render, not restart from zero.
        part=pcm(audio_filters({},1,envelope=e,span=4,source_start=10,offset=.5),duration=2)
        self.assertAlmostEqual(rms(part,.25,.5)/rms(data,.75,1),1,delta=.07)
    def test_mixer_render_and_asr_agree(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'source.mp4'
            subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=red:s=320x180:r=30:d=4','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=4','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-t','4',str(src)],check=True,timeout=30)
            meta=probe_video(src);meta.update(local_path=str(src),kind='file')
            sources={'fixture':meta};paths={'fixture':src}
            raw={'aspect':'16:9','quality':'fast','framing':'contain','tracks':[{'id':'v','type':'video','gain_db':-6,'clips':[{'id':'v1','source_id':'fixture','source_in':0,'source_out':3,'audio_envelope':{'fade_in':.5,'fade_out':.5,'keyframes':[{'source_time':.5,'db':0},{'source_time':1.5,'db':-12},{'source_time':2.5,'db':0}]}}]}]}
            project=validate_project(raw,sources,'fixture');self.assertEqual(project['tracks'][0]['gain_db'],-6)
            out=root/'mix.mp4';wav=root/'mix.wav'
            subprocess.run(build_project_command(project,paths,out,sources),check=True,capture_output=True,timeout=40)
            subprocess.run(build_project_audio_command(project,paths,wav,sources),check=True,capture_output=True,timeout=40)
            m=probe_video(out);self.assertTrue(m['audio']);self.assertAlmostEqual(m['duration'],3,delta=.12)
            result=subprocess.check_output(['ffmpeg','-v','error','-i',str(out),'-vn','-ar','16000','-ac','1','-f','s16le','pipe:1'])
            decoded=struct.unpack('<'+'h'*(len(result)//2),result)
            with wave.open(str(wav)) as f:
                data=f.readframes(f.getnframes());samples=struct.unpack('<'+'h'*(len(data)//2),data)
            for pcm_data in (decoded,samples):
                self.assertGreater(rms(pcm_data,.48,.58,16000),2.5*rms(pcm_data,1.45,1.55,16000))
                self.assertLess(rms(pcm_data,.04,.14,16000),rms(pcm_data,.48,.58,16000)*.45)
            self.assertAlmostEqual(rms(decoded,.48,.58,16000)/rms(samples,.48,.58,16000),1,delta=.15)
if __name__=='__main__':unittest.main()
