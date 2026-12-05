"""Find the actual, persistent rectangular insert surrounding a tracked face.

Runs only on the same small sample of frames used for webcam discovery.
Coordinates are normalized relative to the source video, not to the face.
"""
from __future__ import annotations
import math
from functools import lru_cache


def estimate_bounds(frames, face):
    """Return a tight rectangular border when several sampled frames support it."""
    import numpy as np
    if len(frames)<2:return None
    h,w=frames[0].shape
    cx,cy=face['cx']*w,face['cy']*h
    fw,fh=max(5,face['w']*w),max(5,face['h']*h)
    # Persistent boundary gradient across sampled frames, not a single game frame.
    stack=np.stack(frames)
    gx=np.pad(np.median(np.abs(np.diff(stack.astype(np.int16),axis=2)),axis=0),((0,0),(1,0)))
    gy=np.pad(np.median(np.abs(np.diff(stack.astype(np.int16),axis=1)),axis=0),((1,0),(0,0)))
    # Sum strengths and line coverage using integral prefixes.
    def prefixes(a,axis):
        return (np.pad(np.cumsum(a,axis=axis),((1,0),(0,0)) if axis==0 else ((0,0),(1,0))),
                np.pad(np.cumsum(a>=9,axis=axis),((1,0),(0,0)) if axis==0 else ((0,0),(1,0))))
    # An inset has different frame-to-frame motion from its background.
    # Combine that discontinuity with persistent spatial edges (works without a drawn border).
    motion=np.median(np.abs(np.diff(stack.astype(np.int16),axis=0)),axis=0)
    mx=np.pad(np.abs(np.diff(motion,axis=1)),((0,0),(1,0)))
    my=np.pad(np.abs(np.diff(motion,axis=0)),((1,0),(0,0)))
    gx=gx+.5*mx;gy=gy+.5*my
    vx,vs=prefixes(gx,0);hy,hs=prefixes(gy,1)
    def axis_peaks(arr,lo,hi,maximum):
        lo=max(0,int(math.floor(lo)));hi=min(maximum,int(math.ceil(hi)))
        if hi<lo:return []
        candidates=[]
        if lo<=0:candidates.append(0)
        if hi>=maximum:candidates.append(maximum)
        for q in range(max(1,lo),min(hi,maximum-1)+1):
            # Prefer line peaks rather than selecting several pixels of the same edge.
            if arr[q]>=arr[max(0,q-1)] and arr[q]>=arr[min(maximum-1,q+1)]:
                candidates.append(q)
        candidates=sorted(candidates,key=lambda q:1000 if q in (0,maximum) else float(arr[q]),reverse=True)
        selected=[]
        for q in candidates:
            if all(abs(q-x)>3 for x in selected):selected.append(q)
            if len(selected)>=11:break
        return selected
    y0=max(0,int(cy-.75*fh));y1=min(h,int(cy+.75*fh)+1)
    x0=max(0,int(cx-.75*fw));x1=min(w,int(cx+.75*fw)+1)
    xs=gx[y0:y1].mean(axis=0);ys=gy[:,x0:x1].mean(axis=1)
    left=axis_peaks(xs,cx-min(5.3*fw,w*.43),cx-.55*fw,w)
    right=axis_peaks(xs,cx+.55*fw,cx+min(5.3*fw,w*.43),w)
    top=axis_peaks(ys,cy-min(3.0*fh,h*.39),cy-.52*fh,h)
    bottom=axis_peaks(ys,cy+.52*fh,cy+min(4.0*fh,h*.43),h)
    @lru_cache(maxsize=20000)
    def side_score(coord,a,b,limit,vertical):
        integ,support=(vx,vs) if vertical else (hy,hs)
        if coord<=0 or coord>=limit:return (1.65,True)
        # Edges may be 2-3 pixels thick. Compare peak to adjacent non-boundary lines.
        length=max(1,b-a)
        def val(p):
            if vertical:return (float(integ[b,p]-integ[a,p])/length,float(support[b,p]-support[a,p])/length)
            return (float(integ[p,b]-integ[p,a])/length,float(support[p,b]-support[p,a])/length)
        best=max((val(p) for p in range(max(1,coord-1),min(limit-1,coord+1)+1)),key=lambda z:z[0])
        nearby=[val(p)[0] for p in (coord-7,coord-4,coord+4,coord+7) if 0<p<limit]
        base=sum(nearby)/max(1,len(nearby))
        strength,coverage=best
        ratio=strength/(base+3.)
        return (min(4.,ratio)*.65+min(1.,coverage)*1.05,ratio>=1.40 and strength>=6 and coverage>=.22)
    best=None
    for l in left:
      for r in right:
        rw=r-l
        if not max(w*.065,fw*1.6)<=rw<=min(w*.48,fw*8.):continue
        for t in top:
          for b in bottom:
            rh=b-t
            if not max(h*.065,fh*1.35)<=rh<=min(h*.46,fh*5.):continue
            ratio=rw/rh
            if not .85<=ratio<=2.8:continue
            # Webcam contains the head and shoulders, including off-center faces.
            if not l+.43*fw<=cx<=r-.43*fw or not t+.44*fh<=cy<=b-.44*fh:continue
            scores=[side_score(l,t,b,w,True),side_score(r,t,b,w,True),side_score(t,l,r,h,False),side_score(b,l,r,h,False)]
            confirmed=sum(z[1] for z in scores)
            if confirmed<3 or not any(z[1] for z in scores[:2]) or not any(z[1] for z in scores[2:]):continue
            if sum((l>0 and scores[0][1],r<w and scores[1][1],t>0 and scores[2][1],b<h and scores[3][1]))<2:continue
            # Reward four consistent sides; prefer normal widescreen shape; penalize tiny head-only regions.
            size_prior=.65*abs(math.log(max(1.,rh/fh)/2.7))+.5*abs(math.log(ratio/1.78))
            penalties=sum(max(0,.95-z[0]) for z in scores)*.9
            score=sum(z[0] for z in scores)+confirmed*1.4-size_prior-penalties
            if best is None or score>best[0]:best=(score,l,t,r,b,confirmed)
    if best is None:return None
    _,l,t,r,b,hits=best
    # Trim one sample pixel inside the detected boundary to avoid surrounding game pixels.
    l+=int(l>0);t+=int(t>0);r-=int(r<w);b-=int(b<h)
    if r-l<max(8,w*.02) or b-t<max(8,h*.02):return None
    return {'x':round(l/w,6),'y':round(t/h,6),'w':round((r-l)/w,6),'h':round((b-t)/h,6),
            'bounds_confidence':'border','boundaries':hits}


def approximate_bounds(face, width, height):
    """Conservative rectangular fallback, with an edge anchor if suitable."""
    cx,cy=face['cx']*width,face['cy']*height
    fw,fh=face['w']*width,face['h']*height
    ch=min(height*.32,max(fh*2.65,fw*1.45,height*.10))
    cw=min(width*.38,ch*16/9)
    ch=cw*9/16
    x=max(0,min(width-cw,cx-cw*.56))
    y=max(0,min(height-ch,cy-ch*.40))
    if cx>width-cw*.55:x=width-cw
    elif cx<cw*.55:x=0
    if cy<ch*.38:y=0
    elif cy>height-ch*.45:y=height-ch
    return {'x':round(x/width,6),'y':round(y/height,6),'w':round(cw/width,6),'h':round(ch/height,6),'bounds_confidence':'estimated'}
