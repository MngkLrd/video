"""Regression contract: selected library assets, audio DSP, audio-only and still media."""
import json,math,os,subprocess,tempfile,unittest,wave,struct
from pathlib import Path
from unittest.mock import patch
from clipper.editor_media import import_editor_media,probe_editor_media
from clipper.editor_audio import normalize_audio_fx,audio_filters,AUTO_VOICE
from clipper.project import validate_project
from clipper.project_render import build_project_command,build_project_audio_command
from clipper.saved_media import SavedMedia,edit_data
from clipper.storage import Repository
from clipper.core import probe_video,timestamp
from clipper.short_captions import editable_master
from clipper.caption_design import write_sidecar
from clipper.creator_tools import serialize_srt
from clipper.server import Application

def ff(*args):
    subprocess.run(['ffmpeg','-hide_banner','-v','error','-y',*map(str,args)],check=True,timeout=60)

def video(path):
    ff('-f','lavfi','-i','color=red:s=320x180:r=30','-f','lavfi','-i','sine=frequency=440:duration=2','-t',2,'-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',path)

class EditorMedia(unittest.TestCase):
    def test_dsp_validation(self):
        self.assertEqual(normalize_audio_fx(),{'gain_db':0,'denoise':'off','highpass':False,'compress':False,'normalize':False})
        self.assertEqual(audio_filters({},1),'volume=1.00000000')
        for bad in ({'gain_db':float('nan')},{'gain_db':13},{'denoise':'x;anull'},{'compress':'true'}):
            with self.assertRaises(ValueError):normalize_audio_fx(bad)
        self.assertIn('afftdn=nr=12',audio_filters(AUTO_VOICE))
    def test_selected_library_after_upgrade_and_delete(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);old=Repository(root/'old');new=None
            try:
                published=root/'short.mp4';video(published)
                master=editable_master(published);master.parent.mkdir();video(master)
                cues=[{'start':.1,'end':1.2,'text':'тест','words':[{'start':.1,'end':1.2,'text':'тест'}]}]
                master.with_suffix('.srt').write_text(serialize_srt(cues),encoding='utf-8')
                write_sidecar(master.with_suffix('.srt'),cues,{'font_id':'noto-sans'},True)
                master.with_suffix('.censor.json').write_text(json.dumps({'ranges':[{'start':.5,'end':.7}]}))
                ident=old.save_export('a'*12,'b'*12,'short','Выбранный',published)
                other=old.save_export('a'*12,'c'*12,'short','Не выбран',published)
                with patch.dict(os.environ,{'CLIPPER_SHARED_LIBRARY':str(root/'shared')}):
                    saved=SavedMedia(old);r=saved.save_selected([ident,ident]);self.assertEqual(len(r['saved']),1);self.assertFalse(r['errors'])
                    source=r['saved'][0];sp=Path(source['local_path']);self.assertEqual(sp.read_bytes(),master.read_bytes())
                    published.unlink();master.unlink()
                    new=Repository(root/'new');store=SavedMedia(new);store.restore()
                    self.assertEqual(len(new.all('sources')),1);self.assertEqual(new.get('sources',source['id'])['original'],'saved:'+ident)
                    self.assertEqual(edit_data(sp,2)['cues'],cues)
                    self.assertEqual(edit_data(sp,2)['censor_ranges'],[{'start':.5,'end':.7}])
                    self.assertTrue(sp.exists());store.unpin(source['id'])
                    another=Repository(root/'another')
                    try:SavedMedia(another).restore();self.assertEqual(another.all('sources'),[])
                    finally:another.close()
                    self.assertTrue(sp.exists())
            finally:
                old.close()
                if new:new.close()
    def test_audio_and_photo_render(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);app=Application(root/'data')
            try:
                wav=root/'tone.wav';photo=root/'photo.png'
                ff('-f','lavfi','-i','sine=frequency=440:duration=3:sample_rate=48000','-c:a','pcm_s16le',wav)
                ff('-f','lavfi','-i','color=red:s=320x240','-frames:v',1,'-threads',1,photo)
                a=import_editor_media(app,wav);img=import_editor_media(app,photo)
                self.assertEqual(a['kind'],'editor_audio');self.assertEqual(a['width'],0)
                self.assertEqual(img['kind'],'editor_image');self.assertAlmostEqual(img['duration'],60,delta=.05)
                sources={s['id']:s for s in (a,img)}
                paths={k:Path(v['local_path']) for k,v in sources.items()}
                raw={'version':2,'aspect':'16:9','quality':'fast','framing':'contain','tracks':[
                    {'id':'v','type':'video','clips':[{'id':'p','source_id':img['id'],'source_in':0,'source_out':2,'timeline_start':0,'audio_enabled':False}]},
                    {'id':'a','type':'audio','clips':[{'id':'s','source_id':a['id'],'source_in':.25,'source_out':2.25,'timeline_start':0,'audio_fx':{'gain_db':-6}}]}]}
                project=validate_project(raw,sources,img['id'])
                output=root/'result.mp4'
                command=build_project_command(project,paths,output,sources)
                subprocess.run(command,check=True,capture_output=True,timeout=60)
                meta=probe_video(output);self.assertAlmostEqual(meta['duration'],2,delta=.15);self.assertTrue(meta['audio'])
                self.assertEqual((meta['width'],meta['height']),(1280,720))
                pcm=root/'mix.wav';command=build_project_audio_command(project,paths,pcm,sources)
                subprocess.run(command,check=True,capture_output=True,timeout=60)
                with wave.open(str(pcm)) as f:
                    frames=struct.unpack('<'+'h'*f.getnframes(),f.readframes(f.getnframes()))
                rms=math.sqrt(sum(x*x for x in frames)/len(frames));self.assertTrue(500<rms<2500,rms)
                raw['tracks'][1]['clips'][0]['audio_fx']=AUTO_VOICE
                processed=validate_project(raw,sources,img['id'])
                command=build_project_audio_command(processed,paths,root/'auto.wav',sources)
                subprocess.run(command,check=True,capture_output=True,timeout=60)
                raw['tracks'][0]['clips'][0]['source_id']=a['id']
                with self.assertRaises(ValueError):validate_project(raw,sources,img['id'])
                self.assertTrue(wav.is_file() and photo.is_file())
            finally:app.close()
if __name__=='__main__':unittest.main()
