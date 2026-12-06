// Pure preview scheduling, matching project_transitions.py.
// Does not mutate the project. Qt playback itself remains a draft.
function transitionPlan(tracks,fps,config,sourceLookup){
    let frame=1/fps,tolerance=frame*.51,incoming={},hold={},outgoing={}
    let solo=tracks.some(t=>t.type==="video"&&t.solo&&!t.muted)
    const span=c=>Math.max(frame,Math.round((c.source_out-c.source_in)*fps)*frame)
    const end=c=>c.timeline_start+span(c)
    const reveal=["dissolve","slideleft","slideright","wipeleft","wiperight"],dips=["dip_black","dip_white"]
    for(let track of tracks){
        if(track.type!=="video"||track.muted||(solo&&!track.solo))continue
        let rows=track.clips.filter(c=>!c.muted).slice().sort((a,b)=>a.timeline_start-b.timeline_start||String(a.id).localeCompare(String(b.id)))
        for(let i=0;i<rows.length;i++){
            let c=rows[i],prev=rows[i-1],start=c.timeline_start
            let linked=!!prev&&prev.timeline_start<start-tolerance&&end(prev)>=start-tolerance
            let kind=c.transition||"cut",seconds=c.transition_seconds||.35
            if(c.transition_auto===true){
                let meta=sourceLookup(c.source_id)||{},srcFrame=(meta.fps_den||1)/(meta.fps_num||30)
                let same=linked&&prev.source_id===c.source_id&&Math.abs(prev.source_out-c.source_in)<=Math.max(srcFrame,tolerance)+.001&&Math.abs(end(prev)-start)<=tolerance
                kind=config.enabled&&linked&&!same?(config.preset||"dissolve"):"cut"
                seconds=Math.min(1.5,Math.max(.1,config.seconds||.25))
            }
            if(kind==="cut")continue
            let limit=Math.min(seconds,span(c)*.45)
            if(linked)limit=Math.min(limit,span(prev)*.45)
            let frames=Math.floor((limit+1e-8)/frame)
            if(frames<1)continue
            let actual=frames*frame
            if(dips.includes(kind)&&linked&&Math.abs(end(prev)-start)<=tolerance){
                actual=Math.max(frame,Math.floor(frames/2)*frame)
                outgoing[prev.id]={kind:kind,seconds:actual}
            }else if(reveal.includes(kind)&&linked){
                let extension=start+actual-end(prev)
                if(extension>tolerance)hold[prev.id]=Math.max(hold[prev.id]||0,extension)
            }
            incoming[c.id]={kind:kind,seconds:actual}
        }
    }
    return {incoming:incoming,hold:hold,outgoing:outgoing}
}
function maskAt(mask,elapsed){
    let keys=mask.keyframes||[]
    if(!keys.length)return mask
    let a=keys[0],b=keys[keys.length-1]
    for(let i=1;i<keys.length;i++){if(elapsed<=keys[i].t){a=keys[i-1];b=keys[i];break}a=keys[i]}
    let p=a===b?0:Math.max(0,Math.min(1,(elapsed-a.t)/Math.max(.0001,b.t-a.t))),out=Object.assign({},mask)
    for(let k of ["x","y","w","h"])out[k]=a[k]+(b[k]-a[k])*p
    return out
}
function trackPeaks(voices){
    let result={}
    for(let id of Object.keys(voices)){
        let v=voices[id],p=result[v.track]||[0,0]
        // Sum of peaks is an upper bound, not a measured mixed waveform.
        result[v.track]=[Math.min(1,p[0]+v.left),Math.min(1,p[1]+v.right)]
    }
    return result
}

function boundedGeometry(g){let w=Math.max(.01,Math.min(1,Number(g.w)||.01)),h=Math.max(.01,Math.min(1,Number(g.h)||.01));return {x:Math.max(0,Math.min(1-w,Number(g.x)||0)),y:Math.max(0,Math.min(1-h,Number(g.y)||0)),w:w,h:h}}

// Keep recognition metadata only for unchanged words and equal-duration moves.
function editedCue(original,next){
    let out=Object.assign({},next)
    if(!original||String(original.text)!==String(next.text))return out
    let shift=next.start-original.start
    if(Math.abs((next.end-next.start)-(original.end-original.start))>.005)return out
    if(Math.abs(shift)<.000001&&Math.abs(next.end-original.end)<.000001)return Object.assign({},original,next)
    if(Array.isArray(original.words))out.words=original.words.map(w=>Object.assign({},w,{start:w.start+shift,end:w.end+shift})).filter(w=>Number.isFinite(w.start)&&Number.isFinite(w.end)&&w.start>=next.start-.005&&w.end<=next.end+.005&&w.end>w.start)
    if(out.words&&out.words.length!==original.words.length)delete out.words
    return out
}
function captionParts(text,words,time,highlight){
    let parts=String(text||"").match(/\S+|\s+/g)||[],tokens=parts.filter(s=>/\S/.test(s)),valid=highlight&&Array.isArray(words)&&words.length>0&&words.length===tokens.length,active=valid?words.findIndex(w=>time>=w.start&&time<w.end):-1,n=0
    return parts.map(s=>({text:s,active:/\S/.test(s)?n++===active:false}))
}

 // Group edits are planned on a copy; either all clips fit or none are committed.
function groupPlacement(tracks,ids,delta,fps,duplicate,newIds,trackShift){
    let out=JSON.parse(JSON.stringify(tracks)),picked=new Set(ids),rows=[]
    for(let tr of out)for(let c of tr.clips)if(picked.has(c.id))rows.push({track:tr,clip:c})
    if(!rows.length||rows.length!==picked.size||rows.some(r=>r.track.locked))return null
    if(duplicate&&out.reduce((n,t)=>n+t.clips.length,0)+rows.length>600)return null
    if(!duplicate)for(let tr of out)tr.clips=tr.clips.filter(c=>!picked.has(c.id))
    let assigned=[]
    for(let i=0;i<rows.length;i++){
        let r=rows[i],c=Object.assign({},r.clip),start=Math.round((c.timeline_start+delta)*fps)/fps
        let dest=out[out.indexOf(r.track)+(trackShift||0)]
        if(!dest||dest.locked||dest.type!==r.track.type)return null
        if(duplicate){if(!newIds||!newIds[i])return null;c.id=newIds[i]}
        c.timeline_start=start
        let end=start+c.source_out-c.source_in
        if(start<-.00001||end>14400.01||end<=start||dest.clips.length>=300||dest.clips.some(x=>x.timeline_start<end-.0001&&x.timeline_start+x.source_out-x.source_in>start+.0001))return null
        dest.clips.push(c);assigned.push(c.id)
    }
    return {tracks:out,ids:assigned}
}

function censorBounds(center,duration,length){
    if(!Number.isFinite(center)||!Number.isFinite(duration)||duration<.025||!Number.isFinite(length)||length<.025)return null
    let span=Math.min(duration,length),start=Math.max(0,Math.min(duration-span,center-span/2))
    return {start:Math.round(start*1000)/1000,end:Math.min(duration,Math.round((start+span)*1000)/1000)}
}
function editedCensor(ranges,index,row,duration){
    if(!row||!Number.isFinite(row.start)||!Number.isFinite(row.end)||row.start<0||row.end>duration+.00001||row.end-row.start<.025||index>=ranges.length||index< -1||index<0&&ranges.length>=20000)return null
    let out=ranges.slice()
    if(index<0)out.push(row);else out[index]=row
    return out.sort((a,b)=>a.start-b.start||a.end-b.end)
}

function clipboardPlacement(tracks,clipboard,cursor,fps,newIds,activeTrack,sourceExists){
    if(!clipboard||!Array.isArray(clipboard.rows)||!clipboard.rows.length||!Number.isFinite(cursor)||!Number.isFinite(fps)||fps<=0)return null
    let out=JSON.parse(JSON.stringify(tracks)),rows=clipboard.rows,ids=[],origin=clipboard.origin
    if(!Number.isFinite(origin)||out.reduce((n,t)=>n+t.clips.length,0)+rows.length>600)return null
    // Prefer original track IDs. If a single source track is copied, allow paste onto
    // the selected compatible track; mixed groups retain their relative original lanes.
    let one=rows.every(r=>r.trackId===rows[0].trackId),active=out.find(t=>t.id===activeTrack)
    for(let i=0;i<rows.length;i++){
        let r=rows[i],c=JSON.parse(JSON.stringify(r.clip)),dest=one&&active&&active.type===r.kind?active:out.find(t=>t.id===r.trackId&&t.type===r.kind)
        if(!dest||dest.locked||!newIds[i]||r.kind!=="effects"&&!sourceExists(c.source_id))return null
        c.id=newIds[i];c.timeline_start=Math.round((cursor+c.timeline_start-origin)*fps)/fps
        let end=c.timeline_start+c.source_out-c.source_in
        if(!Number.isFinite(end)||c.timeline_start<0||end>14400.01||end<=c.timeline_start||dest.clips.length>=300||dest.clips.some(x=>x.timeline_start<end-.0001&&x.timeline_start+x.source_out-x.source_in>c.timeline_start+.0001))return null
        dest.clips.push(c);ids.push(c.id)
    }
    return {tracks:out,ids:ids}
}

function visibleTiles(width,left,right,from,to,tileWidth,maxTiles){
    if(![width,left,right,from,to,tileWidth,maxTiles].every(Number.isFinite)||width<=0||right<=left||to<=from||tileWidth<=0||maxTiles<1)return []
    left=Math.max(0,left);right=Math.min(width,right);if(right<=left)return []
    // Stable grid relative to the clip, never allocate based on the full duration.
    let stride=tileWidth*Math.max(1,Math.ceil((right-left)/(tileWidth*Math.max(1,maxTiles-1))))
    let first=Math.floor(left/stride),last=Math.min(Math.ceil(right/stride),first+maxTiles),rows=[]
    for(let i=first;i<last;i++){
        let x=i*stride,w=Math.min(stride,width-x)
        if(w<=0)continue
        let seconds=from+(to-from)*(x+w/2)/width
        rows.push({x:x,w:w,t:Math.round(Math.min(to,Math.max(from,seconds))*10)/10})
    }
    return rows
}
