"""Targeted tests for real caption timing, import, design, and render."""
import tempfile,unittest,subprocess,shutil
from pathlib import Path
from clipper.caption_design import (normalize_design,PRESETS,check_words,read_sidecar,write_sidecar,import_font,save_preset,catalog,font_directory,FONT_DIR)
from clipper.creator_tools import compact_caption_cues,write_caption_ass,validate_subtitle_cues,serialize_srt,subtitle_filter
from clipper.profanity import mask_cues
from clipper.short_captions import remap_captions

WORDS={'start':0.,'end':2.4,'text':'ПЕРВОЕ ВТОРОЕ','words':[{'start':.1,'end':1.,'text':'ПЕРВОЕ'},{'start':1.1,'end':2.4,'text':'ВТОРОЕ'}]}

class CaptionDesign(unittest.TestCase):
    def test_timing(self):
        cues=compact_caption_cues([WORDS])
        self.assertEqual(len(cues),1);self.assertEqual(cues[0]['words'],WORDS['words'])
        self.assertNotIn('words',validate_subtitle_cues([{**cues[0],'text':'Новый текст'}],None)[0])
        self.assertNotIn('words',compact_caption_cues([{'start':0,'end':2,'text':'Пример'}])[0])
        self.assertEqual(remap_captions([WORDS],[{'start':0,'length':3}])[0]['words'],WORDS['words'])
        masked=mask_cues([{'start':0,'end':2,'text':'блять тест','words':[{'start':0,'end':1,'text':'блять'},{'start':1,'end':2,'text':'тест'}]}])
        self.assertEqual(masked[0]['words'][0]['text'],'*****')
    def test_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a.srt';cues=compact_caption_cues([WORDS]);d=PRESETS[1]['design']
            p.write_text(serialize_srt(cues),encoding='utf-8')
            write_sidecar(p,cues,d,True)
            self.assertEqual(read_sidecar(p),(cues,d,True))
            p.write_text(serialize_srt([{**cues[0],'text':'Исправлено'}]),encoding='utf-8')
            self.assertNotIn('words',read_sidecar(p)[0][0])
    def test_fonts_and_presets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fid=import_font((FONT_DIR/'OpenSans-ExtraBold.ttf').read_bytes(),root)
            self.assertEqual(fid,import_font((FONT_DIR/'OpenSans-ExtraBold.ttf').read_bytes(),root))
            with self.assertRaises(ValueError):import_font(b'x'*500,root)
            one=save_preset(root,'Мой стиль',{'font_id':fid,'size':999});self.assertEqual(one['design']['size'],150)
            two=save_preset(root,'Мой стиль',{'font_id':fid,'size':75});self.assertEqual(one['id'],two['id'])
            self.assertEqual(len(catalog(root)['presets']),6)
            self.assertTrue(font_directory(two['design'],root).is_dir())
    def test_ass_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a.ass';cues=[{'start':0,'end':1,'text':r'{\pos(1,1)}'}]
            write_caption_ass(cues,p,720,1280,design=PRESETS[1]['design'])
            data=p.read_text(encoding='utf-8-sig')
            self.assertNotIn(r'\pos(1,1)',data);self.assertEqual(data.count('Dialogue:'),1)
            self.assertIn('Open Sans Extrabold',data)
    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg needed')
    def test_real_highlight(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a.ass';d=normalize_design({'font_id':'open-sans-heavy','highlight':True,'outline':6,'animation':'pop'})
            write_caption_ass(compact_caption_cues([WORDS]),p,720,1280,design=d)
            filt=subtitle_filter(p,720,1280,font_directory=font_directory(d))
            def frame(t):
                return subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i','color=black:s=720x1280:r=10:d=3','-vf',filt,'-ss',str(t),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-threads','1','pipe:1'])
            def yellow(data):
                return [(i//3)%720 for i in range(0,len(data),3) if data[i]>160 and data[i+1]>130 and data[i+2]<90]
            a,b=yellow(frame(.6)),yellow(frame(1.6));self.assertGreater(len(a),100);self.assertGreater(len(b),100)
            self.assertGreater(sum(b)/len(b)-sum(a)/len(a),60);self.assertFalse(yellow(frame(2.8)))
if __name__=='__main__':unittest.main()
