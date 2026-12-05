"""Editor-only imports; audio remains audio, photos become lightweight editable stills."""
from __future__ import annotations
import json,math,subprocess
from pathlib import Path
from .core import SUPPORTED_EXTENSIONS,probe_video,new_id,timestamp
from .supervision import capture as guarded_capture

AUDIO_EXT={'.wav','.mp3','.m4a','.aac','.flac','.ogg','.opus','.wma','.aiff','.aif'}
IMAGE_EXT={'.png','.jpg','.jpeg','.webp','.bmp','.tif','.tiff'}
EDITOR_EXT=SUPPORTED_EXTENSIONS|AUDIO_EXT|IMAGE_EXT

def probe_editor_media(path,kind='file'):
    path=Path(path)
    if kind!='editor_audio':return probe_video(path)
    if not path.is_file() or path.suffix.lower() not in AUDIO_EXT:raise ValueError('Аудиофайл отсутствует.')
    run=guarded_capture(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=45,cancelled=lambda:False)
    if run.returncode:raise ValueError('Не удалось прочитать звук.')
    data=json.loads(run.stdout)
    audio=next((s for s in data.get('streams',[]) if s.get('codec_type')=='audio'),None)
    if not audio:raise ValueError('Аудиодорожка не найдена.')
    try:duration=float(data.get('format',{}).get('duration') or audio.get('duration') or 0)
    except (ValueError,TypeError):duration=0
    if not math.isfinite(duration) or not 0<duration<=14400:raise ValueError('Звук должен длиться не более 4 часов.')
    return {'duration':duration,'width':0,'height':0,'size':path.stat().st_size,'fps_num':30,'fps_den':1,'fps':30,'audio':True,'codec_name':audio.get('codec_name','')}

def _run(command,timeout):
    result=guarded_capture(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout,cancelled=lambda:False)
    if result.returncode:raise ValueError('Не удалось импортировать медиа: '+result.stderr[-300:])

def import_editor_media(app,path,name=None,force_audio=False):
    p=Path(path).expanduser().resolve()
    if not p.is_file() or p.suffix.lower() not in EDITOR_EXT:raise ValueError('Неподдерживаемый файл редактора.')
    ext=p.suffix.lower();label=(name or p.name)[:180]
    if ext in SUPPORTED_EXTENSIONS and not force_audio:
        # WebM may contain voice-only audio. Inspect only when video probe fails.
        try:return app.add_local(str(p))
        except ValueError:
            if ext not in {'.webm','.mp4','.mkv','.mov'}:raise
            force_audio=True
    root=app.repo.root/'editor_media';root.mkdir(exist_ok=True)
    ident=new_id();kind='editor_image' if ext in IMAGE_EXT and not force_audio else 'editor_audio'
    dest=root/(ident+('.mp4' if kind=='editor_image' else '.m4a'))
    try:
        cmd=['ffmpeg','-hide_banner','-nostdin','-v','error','-y','-threads','1']
        if kind=='editor_image':
            # One-frame source, 60 seconds of adjustable still media; 5s on insertion.
            # 1fps is intentional: tiny file, no animated image surprise.
            cmd+=['-i',str(p),'-map','0:v:0','-an','-frames:v','1','-vf',"scale=w='min(iw,1920)':h='min(ih,1920)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",'-c:v','libx264','-preset','fast','-crf','17','-pix_fmt','yuv420p','-r','1',str(root/(ident+'.frame.mp4'))]
            frame=root/(ident+'.frame.mp4')
            try:
                _run(cmd,90)
                _run(['ffmpeg','-hide_banner','-nostdin','-v','error','-y','-stream_loop','59','-i',str(frame),'-t','60','-c','copy','-movflags','+faststart',str(dest)],90)
            finally:frame.unlink(missing_ok=True)
        else:
            _run(cmd+['-i',str(p),'-map','0:a:0','-vn','-t','14400','-ar','48000','-c:a','aac','-b:a','192k','-movflags','+faststart',str(dest)],900)
        meta=probe_editor_media(dest,kind)
        now=timestamp();app.repo.add_source({'id':ident,'kind':kind,'name':label,'original':str(p),'local_path':str(dest),'genre':'auto','status':'ready','error':'','added_at':now,'updated_at':now,**{k:meta[k] for k in ('duration','width','height','size','fps_num','fps_den','audio')}})
        return app.repo.get('sources',ident)
    except BaseException:
        dest.unlink(missing_ok=True);raise
