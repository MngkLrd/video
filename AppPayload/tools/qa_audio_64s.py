import sys,tempfile,subprocess,time,json,array,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from clipper.project import validate_project
from clipper.project_render import build_project_command,project_audio_range
from clipper.core import probe_video
from clipper.quality import verify_mp4
with tempfile.TemporaryDirectory() as td:
    d=Path(td);src=d/'source.mp4';out=d/'result.mp4'
    # Distinct audio in the two selected intervals. A mixed or truncated result
    # can no longer pass merely because a stream exists.
    subprocess.run(['ffmpeg','-hide_banner','-v','error','-y','-f','lavfi','-i','color=blue:s=160x90:r=24:d=90','-f','lavfi','-i',r"aevalsrc=0.25*sin(2*PI*if(lt(t\,50)\,440\,880)*t):s=48000:d=90",'-c:v','libx264','-preset','ultrafast','-c:a','aac','-shortest',str(src)],check=True)
    meta=probe_video(src);meta['local_path']=str(src)
    raw={'version':2,'fps':{'num':24,'den':1},'aspect':'16:9','quality':'fast','framing':'contain','tracks':[{'id':'video','type':'video','clips':[{'id':'one','source_id':'a','source_in':15,'source_out':47,'timeline_start':0},{'id':'two','source_id':'a','source_in':55,'source_out':87,'timeline_start':32}]}]}
    p=validate_project(raw,{'a':meta},'a')
    c=build_project_command(p,{'a':src},out,{'a':meta})
    t=time.monotonic();subprocess.run(c,check=True,stdout=subprocess.DEVNULL);secs=time.monotonic()-t
    audit=verify_mp4(out,64,'16:9',True,expected_audio_range=project_audio_range(p,{'a':meta}),sample_decode=True,expected_fps=(24,1))
    def freq(at):
        raw=subprocess.check_output(['ffmpeg','-v','error','-ss',str(at),'-i',str(out),'-t','1','-vn','-ac','1','-ar','48000','-f','s16le','-'])
        a=array.array('h',raw);return sum(a[i-1]<0<=a[i] for i in range(1,len(a)))
    f1,f2=freq(10),freq(48)
    assert abs(f1-440)<10 and abs(f2-880)<10,(f1,f2)
    print(json.dumps({'elapsed_seconds':round(secs,2),'duration':64,'audio_tones':[f1,f2],'audit':audit},ensure_ascii=False),flush=True)
