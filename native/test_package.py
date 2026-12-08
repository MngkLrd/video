"""Verify the assembled Windows product, not just development executables."""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AppPayload'))
from clipper.project_render import build_project_command
pkg=ROOT/'native/build/package'
runtime=pkg/'runtime'
with tempfile.TemporaryDirectory(prefix='native-qa-') as temp:
    temp=Path(temp)
    env={**os.environ,'CLIPPER_ROOT':str(pkg),'CLIPPER_DATA_DIR':str(temp/'data'),'CLIPPER_SHARED_LIBRARY':str(temp/'library'),
         'CLIPPER_PYTHON':str(runtime/'python.exe'),'CLIPPER_QT_LOG':str(temp/'qt.log'),
         'QT_QPA_PLATFORM':'offscreen','QT_QUICK_BACKEND':'software',
         'PATH':str(runtime/'ffmpeg')+os.pathsep+str(runtime)+os.pathsep+os.environ.get('PATH','')}
    # Verify that a system proxy cannot hijack native loopback requests.
    env['HTTP_PROXY']='http://127.0.0.1:1';env['HTTPS_PROXY']='http://127.0.0.1:1';env['NO_PROXY']=''
    # Native Rust launcher -> actual packaged backend -> Qt async connection.
    p=subprocess.run([str(pkg/'ClipperNative.exe'),'--package-smoke'],env=env,cwd=pkg,timeout=55,capture_output=True,text=True)
    print(p.stdout,p.stderr)
    if (temp/'qt.log').is_file():print((temp/'qt.log').read_text(encoding='utf-8',errors='replace')[-4000:])
    if p.returncode:
        log=temp/'data/native-backend.log'
        if log.is_file():print(log.read_text(encoding='utf-8',errors='replace')[-5000:])
        raise RuntimeError(f'Native package startup failed: {p.returncode}')
    ff=runtime/'ffmpeg/ffmpeg.exe';probe=runtime/'ffmpeg/ffprobe.exe'
    src=temp/'source.mp4';out=temp/'export.mp4'
    subprocess.run([str(ff),'-v','error','-y','-f','lavfi','-i','testsrc2=size=320x240:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=16000','-t','4','-c:v','libx264','-c:a','aac',str(src)],check=True,timeout=40)
    subprocess.run([str(ff),'-v','error','-y','-i',str(src),'-vf','scale=240:320','-af','afftdn=nf=-25,acompressor,alimiter','-c:v','libx264','-c:a','aac',str(out)],check=True,timeout=40)
    meta=json.loads(subprocess.check_output([str(probe),'-v','error','-show_streams','-show_format','-of','json',str(out)]))
    assert {s['codec_type'] for s in meta['streams']}=={'audio','video'}
    assert 3.8<float(meta['format']['duration'])<4.2
    # Regression: a 993-frame source allocated 995 project frames must render
    # a CFR file with the exact project frame count, holding the final frame.
    project_src=temp/'project-source.mp4';project_out=temp/'project-export.mp4'
    subprocess.run([str(ff),'-v','error','-y','-f','lavfi','-i','testsrc2=size=320x240:rate=30',
                    '-frames:v','993','-c:v','libx264','-pix_fmt','yuv420p','-an',str(project_src)],
                   check=True,timeout=40)
    frame_count=995;duration=frame_count/30
    clip={'id':'project-clip','source_id':'fixture','source_in':0.0,'source_out':duration,
          'duration':duration,'duration_frames':frame_count,'timeline_start':0.0,
          'opacity':1.0,'audio_enabled':False,'masks':[]}
    project={'fps':{'num':30,'den':1},'aspect':'16:9','framing':'contain','quality':'fast',
             'duration_ticks':frame_count*4000,'duration_frames':frame_count,
             'tracks':[{'id':'video-1','type':'video','clips':[clip]}]}
    command=build_project_command(project,{'fixture':project_src},project_out,{'fixture':{'audio':False}},ffmpeg=str(ff))
    subprocess.run(command,env=env,check=True,timeout=90,capture_output=True)
    project_meta=json.loads(subprocess.check_output(
        [str(probe),'-v','error','-select_streams','v:0','-count_frames',
         '-show_entries','stream=nb_read_frames,avg_frame_rate','-of','json',str(project_out)],env=env))
    project_stream=project_meta['streams'][0]
    assert int(project_stream['nb_read_frames'])==frame_count, f"Project render produced {project_stream.get('nb_read_frames')} frames, expected {frame_count}"
    assert project_stream['avg_frame_rate']=='30/1', f"Project render FPS mismatch: {project_stream.get('avg_frame_rate')}"
    encoders=subprocess.check_output([str(ff),'-hide_banner','-encoders'],env=env,stderr=subprocess.STDOUT,text=True,errors='replace')
    hwaccels=subprocess.check_output([str(ff),'-hide_banner','-hwaccels'],env=env,stderr=subprocess.STDOUT,text=True,errors='replace')
    for name in ('h264_amf','h264_nvenc'):
        if name not in encoders:raise RuntimeError(f'Packaged FFmpeg lacks required hardware encoder: {name}')
    if 'd3d11va' not in hwaccels:raise RuntimeError('Packaged FFmpeg lacks vendor-pinned D3D11VA decoding')
    # Real Tiny model load and transcription on a short synthetic audio track.
    script="from faster_whisper import WhisperModel; import sys; m=WhisperModel(sys.argv[1],device='cpu',compute_type='int8'); s,i=m.transcribe(sys.argv[2],language='en',vad_filter=True); list(s); print('Whisper Tiny inference OK')"
    subprocess.run([str(runtime/'python.exe'),'-X','utf8','-c',script,str(pkg/'AppPayload/models/whisper/tiny'),str(src)],env=env,check=True,timeout=90)
print('Critical package gate OK: launcher/backend/Qt, FFmpeg render, Tiny inference.')
