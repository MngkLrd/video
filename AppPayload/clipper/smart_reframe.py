"""Optional local face tracking for dynamic portrait reframing and webcam discovery.

This is deliberately a lightweight, offline helper based on OpenCV's bundled Haar
cascade. It is not identity recognition and it does not understand game events.
"""
from __future__ import annotations

import math
import statistics
import subprocess
from pathlib import Path


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def _smooth(values: list[float], radius: int = 2) -> list[float]:
    out=[]
    for i in range(len(values)):
        part=values[max(0,i-radius):min(len(values),i+radius+1)]
        out.append(sum(part)/max(1,len(part)))
    return out


def _in_webcam_zone(cx,cy,hint):
    if hint in ('auto',None,'off'):return True
    xok=(cx<=.42 if hint.endswith('left') else cx>=.58 if hint.endswith('right') else .25<=cx<=.75)
    yok=(cy<=.43 if hint.startswith('top') else cy>=.57 if hint.startswith('bottom') else .18<=cy<=.82)
    return xok and yok


def _cluster_faces(detections: list[dict], sample_count: int, width: int, height: int, *, webcam_focus: bool=False, boundary_frames=None, webcam_hint="auto", preferred_crop=None) -> dict | None:
    """Find a stable face location; a fixed facecam is usually more stationary than game faces."""
    clusters=[]
    for face in detections:
        cx,cy=face['cx'],face['cy']
        best=None;best_dist=1.0
        for cluster in clusters:
            dx=cx-cluster['cx'];dy=cy-cluster['cy']
            dist=math.hypot(dx,dy)
            if dist<(.065 if webcam_focus else .105) and dist<best_dist:
                best,best_dist=cluster,dist
        if best is None:
            clusters.append({'cx':cx,'cy':cy,'faces':[face]})
        else:
            best['faces'].append(face)
            best['cx']=sum(x['cx'] for x in best['faces'])/len(best['faces'])
            best['cy']=sum(x['cy'] for x in best['faces'])/len(best['faces'])
    if not clusters:
        return None
    def frame_hits(c):
        return len({f.get('sample',i) for i,f in enumerate(c['faces'])})
    if webcam_focus:
        clusters=[c for c in clusters if _in_webcam_zone(c['cx'],c['cy'],webcam_hint)]
        if not clusters:return None
    def rank(c):
        peripheral=min(c['cx'],1-c['cx'],c['cy'],1-c['cy'])
        if not webcam_focus:return len(c['faces'])*(1.25 if peripheral<.20 else 1.)+min(2.,statistics.median(x['area'] for x in c['faces'])*40)
        stability=statistics.median(math.hypot(f['cx']-c['cx'],f['cy']-c['cy']) for f in c['faces'])
        return frame_hits(c)*(1.6 if webcam_focus and min(c['cx'],1-c['cx'])<.28 else 1.25 if peripheral<.20 else 1.)/(1+12*stability)+min(1.,statistics.median(x['area'] for x in c['faces'])*30)
    clusters.sort(key=rank,reverse=True)
    if webcam_focus:
        from .webcam_bounds import estimate_bounds
        candidates=[]
        for cluster in clusters[:5]:
            hits=frame_hits(cluster)
            if hits<max(2,math.ceil(sample_count*.25)):continue
            faces=cluster['faces']
            face={k:statistics.median(f[k] for f in faces) for k in ('cx','cy','w','h')}
            # A close-up on the broadcast itself is not a webcam inset.
            if face['w']>.24 or face['h']>.42:continue
            region=estimate_bounds(boundary_frames or [],face)
            if not region:continue
            overlap=0.
            if preferred_crop:
                q=preferred_crop
                overlap=max(0.,min(q['x']+q['w'],region['x']+region['w'])-max(q['x'],region['x']))*max(0.,min(q['y']+q['h'],region['y']+region['h'])-max(q['y'],region['y']))
                overlap/=max(.0001,q['w']*q['h']+region['w']*region['h']-overlap)
            # Reuse a known position only when the current frames independently
            # confirm a matching camera rectangle. Prefer strong border evidence.
            value=rank(cluster)*(1+min(.9,overlap*1.1))*(.7+.3*region.get('boundaries',3)/4)
            candidates.append((value,region,hits,overlap))
        if not candidates:return None
        candidates.sort(key=lambda x:x[0],reverse=True)
        value,region,hits,overlap=candidates[0]
        ambiguous=len(candidates)>1 and candidates[1][0]>=value*.88 and overlap<.65
        return {**region,'hits':hits,'coverage':round(hits/max(1,sample_count),4),
                'confidence':'ambiguous' if ambiguous else 'medium' if hits>=max(3,sample_count*.42) else 'low',
                'layout_reconfirmed':overlap>=.65}
    chosen=clusters[0]
    hits=frame_hits(chosen)
    if hits<(max(2,math.ceil(sample_count*.25)) if webcam_focus else max(4,math.ceil(sample_count*.06))):
        return None
    faces=chosen['faces']
    cx=statistics.median(x['cx'] for x in faces)
    cy=statistics.median(x['cy'] for x in faces)
    fw=statistics.median(x['w'] for x in faces)*width
    fh=statistics.median(x['h'] for x in faces)*height
    # Webcam frame commonly contains shoulders and head around a detected face.
    crop_w=min(width*.55,max(fw*3.2,fh*2.6))
    crop_h=min(height*.55,max(fh*2.4,crop_w/(16/9)))
    crop_w=min(crop_w,crop_h*(16/9))
    crop_h=crop_w/(16/9)
    x=_clamp(cx*width-crop_w/2,0,width-crop_w)
    y=_clamp(cy*height-crop_h/2,0,height-crop_h)
    region={'x':float(round(x/width,5)),'y':float(round(y/height,5)),
            'w':float(round(crop_w/width,5)),'h':float(round(crop_h/height,5))}
    return {
        **region,
        'hits':hits,'coverage':round(hits/max(1,sample_count),4),
        'confidence':'ambiguous' if len(clusters)>1 and rank(clusters[1])>=rank(chosen)*.87 else ('medium' if hits>=max(4,sample_count*.42) else 'low')
    }


def analyze_faces(video: str | Path, *, start: float=0., end: float|None=None,
                  sample_interval: float=2., cancelled=lambda:False, progress=None,
                  max_samples: int=1800, status=None, webcam_focus: bool=False, webcam_hint="auto", preferred_crop=None, include_preview=False) -> dict:
    from .local_worker import run_local_stage
    return run_local_stage('faces',{'path':str(video),'start':start,'end':end,
              'sample_interval':sample_interval,'max_samples':max_samples,'webcam_focus':webcam_focus,'webcam_hint':webcam_hint,'preferred_crop':preferred_crop,'include_preview':include_preview},
              cancelled=cancelled,progress=progress,status=status)


def _analyze_faces_native(video: str | Path, *, start: float = 0.0, end: float | None = None,
                  sample_interval: float = 2.0, cancelled=lambda:False, progress=None,
                  max_samples: int = 1800, webcam_focus: bool=False, webcam_hint="auto", preferred_crop=None, include_preview=False) -> dict:
    """Sample a local video, return face-follow keyframes and a stable webcam crop suggestion."""
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError('Для Smart Reframing установи OpenCV через install_vision_windows.bat.') from exc
    path=Path(video)
    if not path.is_file():
        raise ValueError('Локальный исходник для Smart Reframing не найден.')
    try:
        start=float(start);sample_interval=float(sample_interval)
        end=None if end is None else float(end)
    except (TypeError,ValueError):
        raise ValueError('Неверные границы анализа Smart Reframing.') from None
    if not math.isfinite(start) or start<0 or not math.isfinite(sample_interval) or not 1<=sample_interval<=10:
        raise ValueError('Интервал анализа должен быть от 1 до 10 секунд.')
    cap=cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError('OpenCV не смог открыть исходное видео.')
    fps=float(cap.get(cv2.CAP_PROP_FPS) or 0)
    frame_count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    duration=frame_count/fps if fps>0 and frame_count>0 else 0
    if width<64 or height<64 or duration<=0:
        cap.release();raise RuntimeError('Не удалось определить параметры исходного видео.')
    end=duration if end is None else min(duration,end)
    if not math.isfinite(end) or end-start<1:
        cap.release();raise ValueError('Диапазон Smart Reframing должен быть не короче секунды.')
    sample_interval=max(sample_interval,(end-start)/max_samples)
    samples=max(1,int(math.ceil((end-start)/sample_interval)))
    cascade_path=str(Path(cv2.data.haarcascades)/'haarcascade_frontalface_default.xml')
    cascade=cv2.CascadeClassifier(cascade_path)
    if cascade.empty():
        cap.release();raise RuntimeError('Не найдена локальная модель Haar Cascade для лиц.')
    profile=cv2.CascadeClassifier(str(Path(cv2.data.haarcascades)/'haarcascade_profileface.xml')) if webcam_focus else None
    track=[];all_detections=[];processed=0;last_center=None;boundary_frames=[];preview={}
    try:
        for index in range(samples):
            if cancelled():raise InterruptedError('Smart Reframing отменён.')
            timestamp=start+index*sample_interval
            if timestamp>=end:break
            cap.set(cv2.CAP_PROP_POS_MSEC,timestamp*1000)
            ok,frame=cap.read()
            if not ok or frame is None:
                track.append({'time':round(timestamp,3),'face':None});processed+=1;continue
            fh,fw=frame.shape[:2]
            if include_preview and not preview:
                import base64
                sw=min(1280,fw)
                ok_jpg,buf=cv2.imencode('.jpg',cv2.resize(frame,(sw,max(1,round(fh*sw/fw)))),[cv2.IMWRITE_JPEG_QUALITY,86])
                if ok_jpg:preview={'preview_image':base64.b64encode(buf.tobytes()).decode('ascii'),'preview_width':sw,'preview_height':max(1,round(fh*sw/fw))}
            if webcam_focus and len(boundary_frames)<18:
                sw=min(fw,960);sh=max(1,round(fh*sw/fw))
                boundary_frames.append(cv2.cvtColor(cv2.resize(frame,(sw,sh),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY))
            normalized=[]
            # Auto covers the entire picture; directional choice restricts
            # the source search rather than imposing a fixed crop.
            regions=[(0,0,fw,fh)]
            if webcam_focus:
                if webcam_hint=='auto':
                    # Full picture plus high-resolution peripheral strips for
                    # faces smaller than the full-frame detector's minimum.
                    regions=[(0,0,fw,fh),(0,0,int(fw*.38),fh),(int(fw*.62),0,fw,fh)]
                else:
                    x0,x1=(0,.46) if webcam_hint.endswith('left') else (.54,1) if webcam_hint.endswith('right') else (.18,.82)
                    y0,y1=(0,.48) if webcam_hint.startswith('top') else (.52,1) if webcam_hint.startswith('bottom') else (.12,.88)
                    regions=[(int(fw*x0),int(fh*y0),int(fw*x1),int(fh*y1))]
                if preferred_crop and index<4:
                    q=preferred_crop;pad=.035
                    regions.insert(0,(int(max(0,q['x']-pad)*fw),int(max(0,q['y']-pad)*fh),
                        int(min(1,q['x']+q['w']+pad)*fw),int(min(1,q['y']+q['h']+pad)*fh)))
            for x0,y0,x1,y1 in regions:
                roi=frame[y0:y1,x0:x1]
                scale=min(2.,(1280 if roi.shape[1]>.8*fw else 820)/max(1,roi.shape[1])) if webcam_focus else min(1.,960/max(1,roi.shape[1]))
                if abs(scale-1)>.05:
                    roi=cv2.resize(roi,(max(1,round(roi.shape[1]*scale)),max(1,round(roi.shape[0]*scale))),
                                   interpolation=cv2.INTER_CUBIC if scale>1 else cv2.INTER_AREA)
                gray=cv2.cvtColor(roi,cv2.COLOR_BGR2GRAY)
                if webcam_focus:gray=cv2.equalizeHist(gray)
                faces=list(cascade.detectMultiScale(gray,scaleFactor=1.1,minNeighbors=4,minSize=(18,18) if webcam_focus else (24,24)))
                if profile is not None and not profile.empty():
                    faces.extend(profile.detectMultiScale(gray,scaleFactor=1.1,minNeighbors=4,minSize=(18,18)))
                    faces.extend((gray.shape[1]-x-w,y,w,h) for x,y,w,h in profile.detectMultiScale(cv2.flip(gray,1),scaleFactor=1.1,minNeighbors=4,minSize=(18,18)))
                sx=(x1-x0)/gray.shape[1];sy=(y1-y0)/gray.shape[0]
                for x,y,w,h in faces:
                    item={'cx':(x0+(x+w/2)*sx)/fw,'cy':(y0+(y+h/2)*sy)/fh,
                          'w':w*sx/fw,'h':h*sy/fh,'area':w*h*sx*sy/(fw*fh),'sample':index}
                    if webcam_focus and not _in_webcam_zone(item['cx'],item['cy'],webcam_hint):continue
                    if any(math.hypot(item['cx']-f['cx'],item['cy']-f['cy'])<.025 for f in normalized):continue
                    normalized.append(item);all_detections.append(item)
            chosen=None
            if normalized:
                if last_center is None:
                    chosen=max(normalized,key=lambda f:f['area'])
                else:
                    chosen=min(normalized,key=lambda f:math.hypot(f['cx']-last_center[0],f['cy']-last_center[1])-.08*f['area'])
                last_center=(chosen['cx'],chosen['cy'])
            track.append({'time':round(timestamp,3),'face':chosen})
            processed+=1
            if progress and (webcam_focus or processed%10==0 or processed==samples):progress(processed,samples)
    finally:
        cap.release()
    valid=[r for r in track if r['face']]
    if not valid:
        return {**preview,'ok':True,'source':str(path.resolve()),'duration':duration,'range':{'start':start,'end':end},
                'sample_interval':round(sample_interval,3),'samples':processed,'faces_found':0,
                'coverage':0.0,'keyframes':[],'suggested_webcam_crop':None,
                'message':'Лица не обнаружены. Можно использовать ручное выделение вебки.'}
    # Fill short gaps by nearest detections and smooth movement to avoid jitter.
    centers=[]
    for row in track:
        face=row['face']
        if face:centers.append((face['cx'],face['cy']))
        elif centers:centers.append(centers[-1])
        else:centers.append((valid[0]['face']['cx'],valid[0]['face']['cy']))
    if centers:
        xs=_smooth([p[0] for p in centers],2);ys=_smooth([p[1] for p in centers],2)
        centers=list(zip(xs,ys))
    step=max(1,math.ceil(len(track)/180))
    keyframes=[]
    for i in range(0,len(track),step):
        keyframes.append({'time':float(track[i]['time']),'cx':float(round(_clamp(centers[i][0],0,1),5)),
                          'cy':float(round(_clamp(centers[i][1],0,1),5))})
    if keyframes[-1]['time']<track[-1]['time']:
        keyframes.append({'time':float(track[-1]['time']),'cx':float(round(centers[-1][0],5)),'cy':float(round(centers[-1][1],5))})
    suggestion=_cluster_faces(all_detections,processed,width,height,webcam_focus=webcam_focus,boundary_frames=boundary_frames,webcam_hint=webcam_hint,preferred_crop=preferred_crop)
    coverage=round(len(valid)/max(1,processed),4)
    return {**preview,'ok':True,'source':str(path.resolve()),'duration':duration,'range':{'start':start,'end':end},
            'sample_interval':round(sample_interval,3),'samples':processed,'faces_found':len(valid),
            'coverage':coverage,'keyframes':keyframes,'suggested_webcam_crop':suggestion,
            'message':f'Обнаружено лицо в {round(coverage*100)}% выборочных кадров.'}


def _piecewise_expression(points: list[tuple[float,float]]) -> str:
    if not points:return '0'
    if len(points)==1:return f'{points[0][1]:.3f}'
    expr=f'{points[-1][1]:.3f}'
    for index in range(len(points)-2,-1,-1):
        t0,v0=points[index];t1,v1=points[index+1]
        if t1<=t0:continue
        interpolated=f'({v0:.3f}+({v1-v0:.3f})*(t-{t0:.3f})/{t1-t0:.3f})'
        expr=f'if(lt(t,{t1:.3f}),{interpolated},{expr})'
    return expr


def smart_crop_filter(width_src: int, height_src: int, output_width: int, output_height: int,
                      keyframes: list[dict], *, time_offset: float = 0.0) -> str:
    """Create a bounded FFmpeg crop+scale filter with interpolated face-follow coordinates."""
    if width_src<2 or height_src<2 or output_width<2 or output_height<2:
        raise ValueError('Неверные размеры для Smart Reframing.')
    if not isinstance(keyframes,list) or not 1<=len(keyframes)<=180:
        raise ValueError('Smart Reframing требует от 1 до 180 ключевых кадров.')
    aspect=output_width/output_height
    if width_src/height_src>aspect:
        crop_h=height_src;crop_w=int(round(crop_h*aspect/2)*2)
    else:
        crop_w=width_src;crop_h=int(round(crop_w/aspect/2)*2)
    crop_w=max(2,min(width_src,crop_w));crop_h=max(2,min(height_src,crop_h))
    max_x=width_src-crop_w;max_y=height_src-crop_h
    normalized=[];before=None
    for row in keyframes:
        try:
            t=float(row['time'])-float(time_offset)
            cx=float(row['cx']);cy=float(row['cy'])
        except (KeyError,TypeError,ValueError):continue
        if not all(math.isfinite(v) for v in (t,cx,cy)):continue
        x=_clamp(cx*width_src-crop_w/2,0,max_x)
        y=_clamp(cy*height_src-crop_h/2,0,max_y)
        if t<0:
            if before is None or t>before[0]:before=(t,x,y)
            continue
        normalized.append((t,x,y))
    normalized.sort(key=lambda p:p[0])
    if before is not None:
        normalized.insert(0,(0.0,before[1],before[2]))
    elif normalized and normalized[0][0]>.05:
        normalized.insert(0,(0.0,normalized[0][1],normalized[0][2]))
    if not normalized:raise ValueError('В Smart Reframing нет пригодных координат лица для этого сегмента.')
    # Keep expressions compact even for long recordings.
    if len(normalized)>180:
        stride=math.ceil(len(normalized)/180);normalized=normalized[::stride]
    xexpr=_piecewise_expression([(t,x) for t,x,y in normalized]).replace(',', r'\,')
    yexpr=_piecewise_expression([(t,y) for t,x,y in normalized]).replace(',', r'\,')
    return f'crop={crop_w}:{crop_h}:x={xexpr}:y={yexpr},scale={output_width}:{output_height},setsar=1'
