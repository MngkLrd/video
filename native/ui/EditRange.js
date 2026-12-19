// An edit is planned on copies. No partial movement is allowed on failure.
function finish(c){return c.timeline_start+c.source_out-c.source_in}
function seconds(s) {
    if(typeof s!=="string")return NaN
    let fields=s.trim().replace(",",".").split(":")
    if(fields.length>3)return NaN
    let t=0
    for(let i=0;i<fields.length;++i){
        if(!/^\d+(\.\d+)?$/.test(fields[i])||(i&&Number(fields[i])>=60))return NaN
        t=t*60+Number(fields[i])
    }
    return t
}
function stamp(t){
    let ms=Math.round(Math.max(0,t)*1000)
    return String(Math.floor(ms/60000)).padStart(2,"0")+":"+String(Math.floor(ms/1000)%60).padStart(2,"0")+"."+String(ms%1000).padStart(3,"0")
}
function sliceRows(rows,a,b,join,spoken){
    let result=[]
    function keep(row,start,end,offset){
        if(end-start<.001)return
        let part=Object.assign({},row,{start:start-offset,end:end-offset})
        if(spoken&&row.words&&row.words.length){
            let words=row.words.filter(w=>w.end>start+.00001&&w.start<end-.00001)
            if(!words.length)return
            if(words.length!==row.words.length)part.text=words.map(w=>String(w.text||w.word||"").trim()).join(" ")
            part.words=words.map(w=>Object.assign({},w,{start:Math.max(w.start,start)-offset,end:Math.min(w.end,end)-offset}))
        }
        result.push(part)
    }
    for(let row of rows||[]){
        if(row.end<=a)result.push(row)
        else if(row.start>=b&&!join)result.push(row)
        else if(row.start<a&&row.end>b&&join&&!spoken)result.push(Object.assign({},row,{end:row.end-(b-a)}))
        else{
            keep(row,row.start,Math.min(row.end,a),0)
            keep(row,Math.max(row.start,b),row.end,join?b-a:0)
        }
    }
    return result
}
// A trim from Results is a new, zero-based view of the same master. Clip the
// trailing edge before translating the leading edge, including word times.
function resultWindow(edit,selection,source){
    const fps=Number(source.fps_num||30)/Number(source.fps_den||1)
    const frame=t=>Math.round(t*fps)/fps
    const start=frame(selection.start)
    const end=Math.min(source.duration,frame(selection.end))
    if(!Number.isFinite(start+end+fps)||fps<=0||start<0||end-start<1/fps-.00001||end-start>14400)return null
    function keep(rows,spoken){
        const head=sliceRows(rows,end,Infinity,false,spoken)
        return start>0?sliceRows(head,0,start,true,spoken):head
    }
    return {start:start,end:end,edit:edit&&Object.assign({},edit,{
        cues:keep(edit.cues,true),censor_ranges:keep(edit.censor_ranges,false)
    })}
}
function plan(ts,tid,a,b,join,fps,uid){
    const eps=.00001,frame=1/fps
    let lane=ts.find(t=>t.id===tid)
    if(!lane||lane.type==="effects")return {error:"Выберите видео или звук на шкале."}
    if(lane.locked)return {error:"Снимите замок с дорожки «"+lane.name+"»."}
    if(!Number.isFinite(a+b)||a<0||b-a<frame-eps)return {error:"Выделите хотя бы один кадр."}
    let hit=lane.clips.filter(c=>finish(c)>a+eps&&c.timeline_start<b-eps)
    if(!hit.length||!hit.some(c=>c.timeline_start<=a+eps)||!hit.some(c=>finish(c)>=b-eps))
        return {error:"Обе границы должны попадать в клипы выбранной дорожки."}
    let move=new Set(), links=new Map(), pairIds=new Map()
    for(let c of lane.clips)if(finish(c)>a+eps&&(join||c.timeline_start<b-eps)){
        move.add(c.id)
        if(c.link_id)links.set(c.link_id,c)
    }
    for(let track of ts)for(let c of track.clips){
        let ref=links.get(c.link_id)
        if(!ref)continue
        if(track.locked)return {error:"Снимите замок со связанной дорожки «"+track.name+"»."}
        if(Math.abs(ref.timeline_start-c.timeline_start)>eps||Math.abs(ref.source_in-c.source_in)>eps||Math.abs(ref.source_out-c.source_out)>eps)
            return {error:"Границы связанного звука расходятся с видео. Проверьте пару на шкале."}
        move.add(c.id)
    }
    let duration=0,count=0,tracks=[],focus="",independent=false
    for(let track of ts){
        let next=[]
        for(let c of track.clips){
            let start=c.timeline_start,end=finish(c)
            if(!move.has(c.id)){
                if(track!==lane&&end>a+eps)independent=true
                next.push(c);continue
            }
            if(start>=b-eps){
                next.push(Object.assign({},c,{timeline_start:start-(join?b-a:0)}));continue
            }
            let left=start<a-eps,right=end>b+eps
            if((left&&a-start<frame-eps)||(right&&end-b<frame-eps))
                return {error:"Останется меньше кадра. Подвиньте границу до края клипа."}
            if(right&&(c.masks||[]).some(m=>(m.keyframes||[]).length))
                return {error:"На клипе есть анимация маски. Сначала измените её ключевые кадры."}
            if(left){
                let before=Object.assign({},c,{source_out:c.source_in+(a-start)})
                if(c.audio_envelope)before.audio_envelope=Object.assign({},c.audio_envelope,{fade_out:0,fade_in:Math.min(a-start,c.audio_envelope.fade_in||0)})
                next.push(before)
                if(track===lane)focus=before.id
            }
            if(right){
                let after=Object.assign({},c,{source_in:c.source_in+(b-start),timeline_start:join?a:b,
                       transition_auto:false,transition:"cut",transition_seconds:.35})
                if(left){
                    after.id=uid("clip")
                    if(c.link_id){
                        if(!pairIds.has(c.link_id))pairIds.set(c.link_id,uid("link"))
                        after.link_id=pairIds.get(c.link_id)
                    }
                }
                if(c.audio_envelope)after.audio_envelope=Object.assign({},c.audio_envelope,{fade_in:0,fade_out:Math.min(end-b,c.audio_envelope.fade_out||0)})
                next.push(after)
                if(track===lane)focus=after.id
            }
        }
        let sorted=next.slice().sort((x,y)=>x.timeline_start-y.timeline_start)
        for(let i=0;i<sorted.length;++i){
            if(i&&finish(sorted[i-1])>sorted[i].timeline_start+eps)
                return {error:"Сдвиг перекроет клип на дорожке «"+track.name+"». Выберите «Оставить паузу»."}
            duration=Math.max(duration,finish(sorted[i]))
        }
        count+=next.length
        if(count>600||next.length>300)return {error:"Слишком много клипов. Освободите место на дорожке."}
        tracks.push(Object.assign({},track,{clips:next}))
    }
    return {tracks:tracks,focus:focus,duration:duration,independent:independent}
}
