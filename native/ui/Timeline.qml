import "EditRange.js" as EditRange
import "PreviewMath.js" as PreviewMath
import "StudioTheme.js" as Theme
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

Rectangle {
    id: root
    color: Theme.color("window",backend.lightTheme)
    radius:0
    property real gestureAt:0
    property real gestureDelta:0
    border.color: (Theme.color("border",backend.lightTheme))
    signal previewRequested(string sourceId, string name, real seconds)
    // The points live on the project clock. All changes are committed together.
    signal showProject()
    signal playJoin(real seconds)
    signal inspectClip(int tool)
    signal watchSource(string id, string name, real t)
    property int resolution:720
    property bool marking:false
    property real markA:-1
    property real markB:-1
    property bool closeGap:true
    property real lastJoin:-1
    property bool contextOpen:true
    property string gestureHint:""
    property int gestureEpoch:0
    property real gestureStart:-1
    property bool readingFile:false
    property var waitingSource:null
    property bool addingAtEnd:false
    readonly property real rangeStart:Math.min(markA,markB)
    readonly property real rangeEnd:Math.max(markA,markB)
    readonly property bool completeRange:markA>=0&&markB>=0&&rangeEnd-rangeStart>=.9999/fpsValue
    readonly property var lane:tracks.find(t=>t.id===activeTrack)||null
    readonly property var rangePlan:{
        if(!marking||!completeRange)return {error:"Потяните по линейке времени или укажите начало и конец в секундах."}
        if(sidecarsStale)return {error:"Сначала восстановите таймкоды субтитров и заглушения."}
        if(recoveryPending||backend.recording)return {error:"Сначала завершите запись или восстановление."}
        let n=0
        let p=EditRange.plan(tracks,activeTrack,rangeStart,rangeEnd,closeGap,fpsValue,prefix=>prefix+"-preview-"+(++n))
        if(!p.error&&closeGap&&(p.independent||(lane&&lane.type==="audio"&&!lane.clips.some(c=>c.link_id&&endOf(c)>rangeStart&&c.timeline_start<rangeEnd)))&&((subtitles.cues||[]).length||textOverlays.length||censorRanges.length))
            return {error:"Есть общие надписи или заглушение поверх других дорожек. Выберите «Оставить паузу»."}
        return p
    }
    readonly property string cannotExport:!backend.connected?"Дождитесь подключения к движку.":backend.recording?"Остановите запись.":exportToken?"Сохранение видео уже идёт.":backend.busy?"Дождитесь завершения запроса.":sidecarsStale?"Проверьте время субтитров и заглушения.":!tracks.some(t=>t.type==="video"&&!t.muted&&t.clips.some(c=>!c.muted))?"Добавьте видео и включите видеодорожку.":""
    function fitTime(){
        let scale=(scroll.availableWidth-141)/Math.max(1,duration)
        pixelsPerSecond=Math.max(.02,Math.min(160,scale>=1?Math.floor(scale):scale))
        scroll.contentItem.contentX=0
    }
    function clearMarks(){marking=false;markA=-1;markB=-1}
    function cancelGesture(){
        if(gestureStart<0)gestureEpoch++
        if(gestureStart>=0){cursor=gestureStart;gestureEpoch++;gestureStart=-1;gestureHint="";showProject();return}
        if(marking){clearMarks();message="Выделение снято. Монтаж не изменён.";return}
        if(contextOpen){contextOpen=false;waitingSource=null;lastJoin=-1;return}
        selectOnly("")
    }
    function markPoint(left,value){
        if(!Number.isFinite(value)||value<0||value>duration+.001){if(left)markA=-1;else markB=-1;message="Укажите время внутри проекта. Например, 10 или 00:10.000.";return}
        pauseRequested();showProject();marking=true;contextOpen=true
        cursor=frame(value)
        if(left)markA=cursor;else markB=cursor
        if(completeRange)message=""
    }
    function applyRange(){
        if(!marking||rangePlan.error){message=rangePlan.error;return}
        let a=rangeStart,b=rangeEnd
        let plan=EditRange.plan(tracks,activeTrack,a,b,closeGap,fpsValue,p=>uid(p))
        if(plan.error){message=plan.error;return}
        // Project-wide layers follow a single edit. In a multitrack mix
        // their absolute clock is preserved unless no other lane is affected.
        let timed=(subtitles.cues||[]).length||textOverlays.length||censorRanges.length
        let isVideo=lane.type==="video" || lane.clips.some(c=>c.link_id&&endOf(c)>a&&c.timeline_start<b)
        if(timed&&(plan.independent||!isVideo)&&closeGap){
            message="Проверьте общие надписи и заглушения. Чтобы сохранить их время, оставьте паузу.";return
        }
        let follow=isVideo&&!plan.independent
        let captions=follow?EditRange.sliceRows(subtitles.cues,a,b,closeGap,true):subtitles.cues
        let effects=follow?EditRange.sliceRows(censorRanges,a,b,closeGap,false):censorRanges
        let overlays=follow?EditRange.sliceRows(textOverlays,a,b,closeGap,false):textOverlays
        if(follow&&!closeGap){
            let seen=new Set()
            overlays=overlays.map(r=>{if(seen.has(r.id))return Object.assign({},r,{id:uid("text")});seen.add(r.id);return r})
        }
        pauseRequested();checkpoint()
        tracks=plan.tracks
        if(follow){subtitles=Object.assign({},subtitles,{cues:captions});censorRanges=effects;textOverlays=overlays}
        sidecarAnchor=timingSignature();captionAnchor=sidecarAnchor;censorAnchor=sidecarAnchor
        selectOnly(plan.focus)
        clearMarks();lastJoin=closeGap&&a>0&&a<duration?a:-1;cursor=frame(Math.min(a,Math.max(0,duration-1/fpsValue)))
        contextOpen=true;showProject();forceActiveFocus()
        message="Убрано "+(b-a).toFixed(2)+" с. "+(closeGap?"Части соединены.":"Пауза сохранена.")+" Отменить — Ctrl+Z."
    }
    function startMedia(url){
        if(!backend.connected||backend.busy||recoveryPending){message="Завершите текущую операцию и повторите открытие.";return}
        readingFile=true;message="Открываю файл…";backend.importEditor(url)
    }
    function appendWaiting(){
        let src=waitingSource
        if(!src)return
        addingAtEnd=true
        try{addSource(src,false,false)}finally{addingAtEnd=false}
    }
    function focusProject(){
        let tr=tracks.find(t=>t.type==="video"&&t.clips.length)
        if(tr){activeTrack=tr.id;let first=tr.clips.slice().sort((x,y)=>x.timeline_start-y.timeline_start)[0];selectOnly(first.id);cursor=first.timeline_start}
        clearMarks();showProject();forceActiveFocus();Qt.callLater(fitTime)
    }
    function gestureFrame(c,edge,delta){
        let src=source(c.source_id)
        if(!src)return
        let left=c.source_in,right=c.source_out,pos=c.timeline_start
        if(edge==="left"){left=sourceFrame(c,Math.min(right-1/fpsValue,Math.max(0,left+Math.max(delta,-pos))));pos+=left-c.source_in}
        else if(edge==="right")right=sourceFrame(c,Math.min(src.duration,Math.max(left+1/fpsValue,right+delta)))
        else pos=snapTime(pos+delta,c.id)
        gestureAt=edge==="right"?pos+right-left:pos
        gestureDelta=edge==="left"?left-c.source_in:edge==="right"?right-c.source_out:pos-c.timeline_start
        gestureHint=(edge==="right"?"Конец  ":"Начало  ")+EditRange.stamp(edge==="right"?pos+right-left:pos)+"   ·   Длина "+(right-left).toFixed(3)+" с   ·   Esc — отменить"
        let dt=(src.fps_den||1)/(src.fps_num||fpsValue)
        watchSource(c.source_id,c.title,edge==="right"?Math.max(left,right-dt):left)
        return gestureDelta
    }
    function endGesture(){gestureHint="";gestureStart=-1;showProject()}
    function outputName(id){
        let item=backend.exports.find(f=>f.job_id===id)
        return item&&item.path?item.path.split(/[\\/]/).pop():"MP4"
    }
    function openMovie(){
        let result=backend.exports.find(f=>f.job_id===finishedJob)
        if(!result||!backend.openRenderedMovie(result.id))message="Видео не найдено. Проверьте папку результата."
    }
    property string finishedJob:""
    property string failedExport:""
    readonly property var currentExport: exportJob?backend.jobs.find(j=>j.id===exportJob)||null:null
    function requestExport(){
        if(!canExport){message=cannotExport;return}
        let t=tracks.find(x=>x.type==="video"&&x.clips.length)
        pauseRequested();exportToken=uid("export");exportSignature=snapshot()
        clearAfterExport=clearExport.checked;finishedJob="";failedExport=""
        backend.exportProjectWithId(project(),t.clips[0].source_id,exportName.text.trim(),exportToken)
    }

    readonly property bool canExport:cannotExport===""
    function openImport(){if(backend.connected&&!backend.busy)mediaDialog.open()}
    property url waitingProject:""
    function askProject(url){waitingProject=url;if(dirty)confirmOpen.open();else openProject(url)}
    function openSaved(){waitingProject="";if(dirty)confirmOpen.open();else loadDialog.open()}
    function saveCurrent(){saveDialog.open()}
    function openExport(){if(canExport)exportDialog.open();else message=cannotExport}
    property var tracks: [
        {id:"video-1", type:"video", name:"Видео 1", clips:[]},
        {id:"audio-1", type:"audio", name:"Аудио 1", clips:[]},
        {id:"effects-1", type:"effects", name:"Эффекты 1", clips:[]}
    ]
    property var undoStack: []
    property var redoStack: []
    property string selected: ""
    property var groupIds:[]
    property string selectionAnchor:""
    property real groupDragOffset:0
    property int groupTrackShift:0
    property var clipClipboard:null
    readonly property bool canPaste:!recoveryPending&&clipClipboard!==null&&clipClipboard.rows.length>0
    function copySelection(){
        if(!selectedRows.length||recoveryPending)return false
        let ids=new Set(selectionIds)
        for(let row of selectedRows)if(row.clip.link_id)for(let tr of tracks)for(let c of tr.clips)if(c.link_id===row.clip.link_id)ids.add(c.id)
        let rows=[];for(let tr of tracks)for(let c of tr.clips)if(ids.has(c.id))rows.push({trackId:tr.id,kind:tr.type,clip:c})
        clipClipboard={origin:Math.min(...rows.map(r=>r.clip.timeline_start)),rows:clone(rows)}
        message="Скопировано клипов: "+clipClipboard.rows.length;return true
    }
    function cutSelection(){if(!canGroupEdit)return;if(copySelection())removeSelected()}
    function pasteSelection(){
        if(!canPaste)return
        let data=clone(clipClipboard),links={}
        for(let row of data.rows)if(row.clip.link_id){let old=row.clip.link_id;links[old]=links[old]||uid("link");row.clip.link_id=links[old]}
        let plan=PreviewMath.clipboardPlacement(tracks,data,frame(cursor),fpsValue,data.rows.map(()=>uid("clip")),activeTrack,id=>!!source(id))
        if(!plan){message="Вставка невозможна: пересечение, исходник или дорожка недоступны.";return}
        pauseRequested();checkpoint();tracks=plan.tracks;selectGroup(plan.ids,plan.ids[0]);message="Вставлено клипов: "+plan.ids.length
    }
    function trackShiftFor(y,tid){return Math.floor((y-27)/48)-tracks.findIndex(t=>t.id===tid)}
    readonly property var selectionIds:groupIds.includes(selected)?groupIds:(selected?[selected]:[])
    readonly property var selectedRows: { let rows=[];for(let tr of tracks)for(let c of tr.clips)if(selectionIds.includes(c.id))rows.push({track:tr,clip:c});return rows }
    readonly property var linkedIds:{
        let links=new Set(selectedRows.map(r=>r.clip.link_id).filter(Boolean)),ids=[]
        for(let tr of tracks)for(let c of tr.clips)if(selectionIds.includes(c.id)||links.has(c.link_id))ids.push(c.id)
        return ids
    }
    readonly property bool canGroupEdit:selectedRows.length>0&&selectedRows.length===selectionIds.length&&!tracks.some(t=>t.locked&&t.clips.some(c=>linkedIds.includes(c.id)))&&!recoveryPending
    property bool keyboardAllowed:false
    onSelectedChanged:{if(!groupIds.includes(selected))groupIds=[];if(selected){contextOpen=true;finishedJob=""}}
    function selectOnly(id){selectedCensor=-1;selectedCue=-1;selectedTextOverlay=-1;groupIds=[];selected=id||"";selectionAnchor=selected}
    function selectGroup(ids,primary){selectedCensor=-1;selectedCue=-1;selectedTextOverlay=-1;groupIds=Array.from(new Set(ids));selected=groupIds.includes(primary)?primary:(groupIds[groupIds.length-1]||"");if(!selected)groupIds=[]}
    function selectClip(tid,id,modifiers){
        let tr=tracks.find(t=>t.id===tid);if(!tr)return;activeTrack=tid
        if(modifiers&Qt.ShiftModifier){
            let ordered=tr.clips.slice().sort((a,b)=>a.timeline_start-b.timeline_start),a=ordered.findIndex(c=>c.id===selectionAnchor),b=ordered.findIndex(c=>c.id===id)
            if(a>=0&&b>=0){let ids=ordered.slice(Math.min(a,b),Math.max(a,b)+1).map(c=>c.id);selectGroup((modifiers&Qt.ControlModifier)?selectionIds.concat(ids):ids,id);return}
        }
        if(modifiers&Qt.ControlModifier){let ids=selectionIds.slice();if(ids.includes(id))ids=ids.filter(x=>x!==id);else ids.push(id);selectGroup(ids,ids.includes(id)?id:ids[ids.length-1]);selectionAnchor=id;return}
        selectOnly(id)
    }
    function selectAll(){let ids=[];for(let tr of tracks)for(let c of tr.clips)ids.push(c.id);selectGroup(ids,selected);selectionAnchor=selected}
    function groupSnap(delta){
        if(!selection||!snap)return delta
        let proposed=selection.clip.timeline_start+delta,best=proposed,threshold=9/pixelsPerSecond
        for(let tr of tracks)for(let c of tr.clips)if(!linkedIds.includes(c.id))for(let edge of [c.timeline_start,endOf(c)])if(Math.abs(edge-proposed)<threshold){best=edge;threshold=Math.abs(edge-proposed)}
        let cursorInside=selectedRows.some(r=>cursor>=r.clip.timeline_start-.0001&&cursor<=endOf(r.clip)+.0001)
        if(!cursorInside&&Math.abs(cursor-proposed)<threshold)best=cursor
        return Math.round((best-selection.clip.timeline_start)*fpsValue)/fpsValue
    }
    function moveGroup(delta,shift){
        if(!canGroupEdit)return
        shift=shift||0;delta=groupSnap(delta);if(Math.abs(delta)<.00001&&!shift)return
        let plan=PreviewMath.groupPlacement(tracks,linkedIds,delta,fpsValue,false,[],shift)
        if(!plan){message="Группа не помещается: пересечение, границы или несовместимые дорожки.";return}
        let destination=tracks.findIndex(t=>t.id===activeTrack)+shift
        pauseRequested();checkpoint();tracks=plan.tracks;if(tracks[destination])activeTrack=tracks[destination].id;message=""
    }
    function duplicateGroup(){
        if(!canGroupEdit)return
        let start=Math.min(...selectedRows.map(r=>r.clip.timeline_start)),end=Math.max(...selectedRows.map(r=>endOf(r.clip))),delta=Math.ceil((end-start)*fpsValue-.00001)/fpsValue
        let newIds=linkedIds.map(r=>uid("clip")),plan=PreviewMath.groupPlacement(tracks,linkedIds,delta,fpsValue,true,newIds)
        if(!plan){message="Недостаточно места для копии группы.";return}
        let links={}
        for(let id of plan.ids)for(let tr of plan.tracks)for(let c of tr.clips)if(c.id===id&&c.link_id){let old=c.link_id;links[old]=links[old]||uid("link");c.link_id=links[old]}
        pauseRequested();checkpoint();tracks=plan.tracks;selectGroup(plan.ids,plan.ids[0]);message=""
    }
    property string activeTrack: "video-1"
    property real cursor: 0
    property real pixelsPerSecond: 20
    readonly property int rulerStep:[1,2,5,10,15,30,60,120,300,600,1200,1800,3600].find(x=>x*pixelsPerSecond>=56)||3600
    function zoomAt(next,anchor){
        let flick=scroll.contentItem
        let old=pixelsPerSecond
        let at=Math.max(0,(flick.contentX+anchor-125)/old)
        pixelsPerSecond=Math.max(.02,Math.min(160,next))
        Qt.callLater(()=>{flick.contentX=Math.max(0,Math.min(Math.max(0,scroll.contentWidth-scroll.availableWidth),125+at*pixelsPerSecond-anchor))})
    }
    function rulerTime(s){let n=Math.max(0,Math.floor(s));let h=Math.floor(n/3600),m=Math.floor(n/60)%60;return (h?h+":"+String(m).padStart(2,"0"):String(Math.floor(n/60)))+":"+String(n%60).padStart(2,"0")}
    function destinationTrack(y,kind){let i=Math.floor((y-27)/48);let target=tracks[i];return target&&target.type===kind&&!target.locked?target.id:""}
    function trimClip(tid,cid,edge,delta){
        let tr=tracks.find(x=>x.id===tid),c=tr&&tr.clips.find(x=>x.id===cid);if(!c||tr.locked)return
        let src=source(c.source_id),minimum=1/fpsValue
        if(tr.type==="effects"){if(edge==="left"){let change=Math.max(-c.timeline_start,Math.min(c.source_out-minimum,delta));updateClip(tid,cid,c.timeline_start+change,0,c.source_out-change)}else updateClip(tid,cid,c.timeline_start,0,Math.max(minimum,c.source_out+delta));return}
        if(!src)return
        if(edge==="left"){let a=sourceFrame(c,Math.max(0,Math.min(c.source_out-minimum,c.source_in+Math.max(delta,-c.timeline_start))));updateClip(tid,cid,c.timeline_start+a-c.source_in,a,c.source_out)}
        else {let b=sourceFrame(c,Math.max(c.source_in+minimum,Math.min(src.duration,c.source_out+delta)));updateClip(tid,cid,c.timeline_start,c.source_in,b)}
    }
    property string aspect: "9:16"
    property string projectQuality:"balanced"
    property string projectFps:"30"
    property bool visualActive:false
    property bool showWaveforms:true
    property bool showThumbnails:true
    property string menuTrack:""
    function removeEmptyTrack(id){let row=tracks.find(t=>t.id===id);if(!row||row.locked||row.clips.length||tracks.length<=1)return;checkpoint();tracks=tracks.filter(t=>t.id!==id);if(activeTrack===id)activeTrack=tracks[0].id}
    readonly property var fpsLabels:["23.976","24","25","29.97","30","50","59.94","60"]
    readonly property real fpsValue:projectFps==="23.976"?24000/1001:projectFps==="29.97"?30000/1001:projectFps==="59.94"?60000/1001:Number(projectFps)
    readonly property bool emptyProject:tracks.every(t=>!t.clips.length)&&!(subtitles.cues||[]).length&&!textOverlays.length&&!censorRanges.length
    property var autoTransitions:({enabled:true,preset:"dissolve",seconds:.25})
    function normalizedAuto(v){v=v||{};return {enabled:v.enabled!==false,preset:v.preset||v.type||"dissolve",seconds:v.seconds||.25}}
    function clearProject(){pauseRequested();checkpoint();tracks=tracks.map(t=>Object.assign({},t,{clips:[]}));selected="";selectedCue=-1;selectedTextOverlay=-1;cursor=0;subtitles={cues:[]};textOverlays=[];censorRanges=[];captionAnchor="";censorAnchor="";message="Шкала очищена. Ctrl+Z отменяет действие."}
    function markAutomaticTransitions(){checkpoint();let ts=clone(tracks);for(let tr of ts)if(tr.type==="video"&&!tr.locked)for(let clip of tr.clips)if(!clip.transition||clip.transition==="cut")clip.transition_auto=true;tracks=ts}
    function applyTransitions(){if(!selection||selection.track.type!=="video"||selection.track.locked)return;checkpoint();let ts=clone(tracks),tr=ts.find(x=>x.id===selection.track.id);for(let clip of tr.clips){clip.transition=selection.clip.transition||"fade";clip.transition_seconds=selection.clip.transition_seconds||.35;clip.transition_auto=false}tracks=ts}
    function renameTrack(id,name){if(name.trim())patchTrack(id,{name:name.trim().slice(0,80)})}
    property bool snap: true
    property bool dirty: false
    property string message: ""
    property int serial: 0
    property var pendingSidecars: ({})
    property var subtitles: ({cues:[]})
    property var textOverlays: []
    property int selectedCue:-1
    property int selectedTextOverlay:-1
    property int textEditIndex:-1
    property var censorRanges: []
    property int selectedCensor:-1
    readonly property bool captionLaneVisible:(subtitles.cues||[]).length>0
    readonly property bool textLaneVisible:textOverlays.length>0
    readonly property bool censorLaneVisible:true
    readonly property bool censorEditable:!recoveryPending&&duration>=.025&&(!censorRanges.length||censorAnchor===timingSignature())
    signal censorPreviewRequested()
    function selectCensor(i){if(i<0||i>=censorRanges.length)return;selectOnly("");selectedCensor=i;pauseRequested();cursor=frame(Math.min(duration,censorRanges[i].start));censorPreviewRequested()}
    function editCensor(i,row){if(!censorEditable)return;let next=PreviewMath.editedCensor(censorRanges,i,row,duration);if(!next){message="Проверьте границы интервала.";return}
        pauseRequested();checkpoint();censorRanges=next;censorAnchor=timingSignature();selectOnly("");selectedCensor=next.findIndex(c=>c.start===row.start&&c.end===row.end);censorPreviewRequested();message="Интервал цензуры обновлён."
    }
    function editCensorDialog(i){if(!censorEditable||i<0||i>=censorRanges.length)return;selectCensor(i);censorDialog.targetIndex=i;censorDialog.anchor=snapshot();censorStart.text=censorRanges[i].start.toFixed(3);censorEnd.text=censorRanges[i].end.toFixed(3);censorDialog.open()}
    function selectCue(i){if(i<0||i>=(subtitles.cues||[]).length)return;selectOnly("");selectedCue=i;pauseRequested();cursor=frame(Math.min(duration,subtitles.cues[i].start))}
    function editCueDialog(i){if(i<0||i>=(subtitles.cues||[]).length||captionAnchor!==timingSignature())return;selectCue(i);cueDialog.targetIndex=i;cueDialog.anchor=snapshot();cueStart.text=subtitles.cues[i].start.toFixed(3);cueEnd.text=subtitles.cues[i].end.toFixed(3);cueText.text=subtitles.cues[i].text;cueDialog.open()}
    function defaultTextDesign(){return {font_id:"open-sans-heavy",style:"bold",position:"center",size:100,color:"#ffffff",accent:"#ffdb35",outline_color:"#000000",outline:8,shadow:2,highlight:false,animation:"none"}}
    function selectTextOverlay(i){if(i<0||i>=textOverlays.length)return;selectOnly("");selectedTextOverlay=i;pauseRequested();cursor=frame(Math.min(duration,textOverlays[i].start))}
    function editTextOverlay(i){
        if(i>=textOverlays.length)return
        textEditIndex=i
        let c=i>=0?textOverlays[i]:{start:frame(Math.min(cursor,Math.max(0,duration-.1))),end:frame(Math.min(duration,cursor+3)),text:"",design:defaultTextDesign()}
        if(c.end<=c.start)c.end=Math.min(duration,c.start+1)
        let d=Object.assign(defaultTextDesign(),c.design||{})
        textStart.text=Number(c.start).toFixed(3);textEnd.text=Number(c.end).toFixed(3);textBody.text=c.text||""
        textSize.value=Math.round(d.size||100);textColor.text=d.color||"#ffffff"
        textPosition.currentIndex=Math.max(0,["bottom","center","top"].indexOf(d.position||"center"))
        textStyle.currentIndex=Math.max(0,["clean","bold","boxed"].indexOf(d.style||"bold"))
        textDialog.open()
    }
    function commitTextOverlay(){
        let a=Number(textStart.text),b=Number(textEnd.text),value=textBody.text.trim()
        if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||b<=a||b>duration+.001||b-a>120||!value||value.length>500){message="Проверьте текст и границы его показа.";return}
        if(!/^#[0-9a-fA-F]{6}$/.test(textColor.text)){message="Цвет текста должен быть в формате #RRGGBB.";return}
        let rows=clone(textOverlays),old=textEditIndex>=0?rows[textEditIndex]:null
        let item={id:old?old.id:uid("text"),start:frame(a),end:frame(b),text:value,design:Object.assign(defaultTextDesign(),old?old.design||{}:{},{size:textSize.value,color:textColor.text.toLowerCase(),position:["bottom","center","top"][textPosition.currentIndex],style:["clean","bold","boxed"][textStyle.currentIndex]})}
        if(item.end<=item.start){message="Текст должен отображаться хотя бы один кадр.";return}
        if(old)rows[textEditIndex]=item;else rows.push(item)
        rows.sort((x,y)=>x.start-y.start)
        checkpoint();textOverlays=rows;selectedTextOverlay=rows.findIndex(x=>x.id===item.id);message="Текст добавлен на дорожку."
    }
    function moveTextOverlay(i,delta){
        if(i<0||i>=textOverlays.length)return
        let c=textOverlays[i],length=c.end-c.start,start=frame(Math.max(0,Math.min(duration-length,c.start+delta)))
        let rows=clone(textOverlays);rows[i].start=start;rows[i].end=frame(Math.min(duration,start+length))
        checkpoint();textOverlays=rows;selectedTextOverlay=i
    }
    function removeTextOverlay(i){if(i<0||i>=textOverlays.length)return;let rows=clone(textOverlays);rows.splice(i,1);checkpoint();textOverlays=rows;selectedTextOverlay=-1}
    function deleteSelection(){if(selectedCensor>=0&&selectedCensor<censorRanges.length){removeCensor(selectedCensor);return}if(selectedCue>=0&&selectedCue<(subtitles.cues||[]).length){deleteCue(selectedCue);selectedCue=-1;return}if(selectedTextOverlay>=0&&selectedTextOverlay<textOverlays.length){removeTextOverlay(selectedTextOverlay);return}removeSelected()}

    property string sidecarAnchor: ""
    property bool draftLoaded:false
    property string savedDraft:""
    property bool recoveryPending:false
    onVisualActiveChanged:if(visualActive&&recoveryPending&&!recoverDialog.visible)recoverDialog.open()
    function initDraft(){
        if(draftLoaded||!backend.connected)return
        draftLoaded=true;savedDraft=backend.readNativeDraft()
        if(savedDraft&&tracks.every(t=>!t.clips.length)){
            try{let s=JSON.parse(JSON.parse(savedDraft).snapshot);if((s.tracks||[]).some(t=>(t.clips||[]).length)||(s.subtitles?.cues||[]).length||(s.text_overlays||[]).length||(s.censor_ranges||[]).length){recoveryPending=true;if(visualActive)recoverDialog.open()}}catch(e){message="Черновик повреждён."}
        }
    }
    function persistDraft(){
        if(!draftLoaded||recoveryPending)return
        let value=JSON.stringify({snapshot:snapshot(),cursor:cursor,active:activeTrack})
        if(value===savedDraft)return
        if(backend.writeNativeDraft(value))savedDraft=value
        else message="Не удалось сохранить черновик."
    }
    StudioDialog {
        id:recoverDialog;objectName:"restoreDraft";title:"Восстановить предыдущий монтаж?";modal:true;standardButtons:Dialog.Yes|Dialog.No
        StudioLabel{text:"Сохранён локальный черновик нативного редактора.";wrapMode:Text.WordWrap;width:330}
        onAccepted:{
            try{
                let p=JSON.parse(root.savedDraft),s=JSON.parse(p.snapshot)
                if(!Array.isArray(s.tracks)||!s.tracks.length||s.tracks.length>32||s.tracks.reduce((n,t)=>n+(Array.isArray(t.clips)?t.clips.length:10000),0)>600)throw Error("Черновик повреждён.")
                root.restore(p.snapshot);root.cursor=Math.max(0,Math.min(root.duration,Number(p.cursor)||0))
                if(root.tracks.some(t=>t.id===p.active))root.activeTrack=p.active
                root.message="Черновик восстановлен.";root.showProject();Qt.callLater(root.fitTime)
            }catch(e){root.message=String(e)}
            root.recoveryPending=false
        }
        onRejected:{root.recoveryPending=false;root.persistDraft()}
    }
    Timer {id:draftTimer;interval:650;repeat:false;onTriggered:root.persistDraft()}
    onTracksChanged:{lastJoin=-1;clearMarks();if(draftLoaded&&!recoveryPending)draftTimer.restart()}
    onSubtitlesChanged:if(draftLoaded&&!recoveryPending)draftTimer.restart()
    onTextOverlaysChanged:if(draftLoaded&&!recoveryPending)draftTimer.restart()
    onCensorRangesChanged:{selectedCensor=-1;if(draftLoaded&&!recoveryPending)draftTimer.restart()}
    onAspectChanged:if(draftLoaded&&!recoveryPending)draftTimer.restart()
    onSnapChanged:if(draftLoaded&&!recoveryPending)draftTimer.restart()
    onProjectQualityChanged:if(draftLoaded&&!recoveryPending)draftTimer.restart()
    onProjectFpsChanged:if(draftLoaded&&!recoveryPending)draftTimer.restart()
    onAutoTransitionsChanged:if(draftLoaded&&!recoveryPending)draftTimer.restart()
    Component.onDestruction:if(draftLoaded&&!recoveryPending)persistDraft()
    property string captionAnchor: sidecarAnchor
    property string censorAnchor: sidecarAnchor
    property var recordAnchor: null
    property var pendingSourceRequest: null
    property var resultImportAnchor: null
    function importResult(id,replaceProject){
        return requestResult(id,replaceProject,null)
    }
    function requestResult(id,replaceProject,selection){
        if(!backend.connected||backend.busy||pendingSourceRequest||resultImportAnchor||recoveryPending){message="Сначала завершите текущую операцию или восстановление черновика.";return}
        resultImportAnchor={signature:snapshot(),cursor:cursor,track:activeTrack,replaceProject:!!replaceProject,selection:selection}
        message="Импорт результата…"
        backend.resultToSource(id)
        return true
    }
    property string speechJob: ""
    property string speechToken: ""
    property string speechAction: ""
    property string speechSignature: ""
    property bool speechReading: false
    property string speechStatus: ""
    property var audioLevels: ({})
    property var voiceLevels: ({})
    property string exportJob: ""
    property string exportToken: ""
    property string exportSignature: ""
    property bool clearAfterExport: true
    signal pauseRequested()
    function patchTrack(id, changes) {
        let copy=clone(tracks),t=copy.find(x=>x.id===id);if(!t)return
        let next=Object.assign({},t,changes)
        if(JSON.stringify(next)===JSON.stringify(t))return
        checkpoint();copy[copy.indexOf(t)]=next;tracks=copy
    }
    function setSubtitles(changes) {checkpoint();subtitles=Object.assign({},subtitles,changes)}
    function setCue(index,cue) {
        if((subtitles.cues||[]).length&&captionAnchor!==timingSignature()){message="Таймкоды субтитров устарели: пересоздайте или очистите субтитры.";return}
        if(!Number.isFinite(cue.start)||!Number.isFinite(cue.end)||cue.start<0||cue.end<=cue.start||cue.end>duration+.001||cue.end-cue.start>120||!cue.text.trim()){message="Проверьте таймкод и текст субтитра.";return}
        let cues=clone(subtitles.cues||[])
        if(index<0)cues.push(cue);else if(cues[index])cues[index]=PreviewMath.editedCue(cues[index],cue);else return
        if(cues.length>10000)return
        cues.sort((a,b)=>a.start-b.start)
        checkpoint();subtitles=Object.assign({},subtitles,{cues:cues});captionAnchor=timingSignature()
    }
    function deleteCue(index) {let cues=clone(subtitles.cues||[]);cues.splice(index,1);checkpoint();subtitles=Object.assign({},subtitles,{cues:cues});selectedCue=-1}
    function clearCaptions(){checkpoint();subtitles=Object.assign({},subtitles,{cues:[]});captionAnchor=timingSignature()}
    function clearCensor(){if(!censorRanges.length)return;pauseRequested();checkpoint();censorRanges=[];censorAnchor=timingSignature()}
    function requestSpeech(action,model,language) {
        if(speechToken||!backend.connected)return
        let t=tracks.find(x=>x.type==="video"&&x.clips.length);if(!t){speechStatus="Добавьте видео.";return}
        pauseRequested();speechAction=action;speechSignature=JSON.stringify(project());speechToken=uid("speech");speechStatus="Подготовка распознавания…";speechReading=false
        let p=project();p.subtitles={cues:[],design:subtitles.design||{}};p.censor_ranges=[];p.language=language||"auto"
        backend.requestSpeech(p,t.clips[0].source_id,model,action,p.language,speechToken)
    }
    function pollSpeech() {
        if(!speechJob||speechReading)return
        let j=backend.jobs.find(x=>x.id===speechJob);if(!j)return
        speechStatus=(j.message||j.status)+" · "+(j.progress||0)+"%"
        if(j.status==="completed"){speechReading=true;backend.speechResult(speechJob,speechToken)}
        else if(!["queued","running"].includes(j.status)){speechStatus=j.error||j.message||"Распознавание остановлено.";speechJob="";speechToken=""}
    }
    function addCensor() {
        if(!censorEditable){message="Сначала обновите интервалы цензуры или добавьте видео.";return}
        let row=PreviewMath.censorBounds(cursor,duration,.4)
        if(row)editCensor(-1,row)
    }
    function removeCensor(i) {if(i<0||i>=censorRanges.length||recoveryPending)return;pauseRequested();checkpoint();let a=clone(censorRanges);a.splice(i,1);censorRanges=a;if(!a.length)censorAnchor=timingSignature()}
    function beginRecording() {
        if(backend.recording||backend.busy||recordAnchor)return
        let t=tracks.find(x=>x.id===activeTrack&&x.type==="audio"&&!x.locked)
        if(!t)t=tracks.find(x=>x.type==="audio"&&!x.locked)
        if(!t){addTrack("audio");t=tracks.find(x=>x.id===activeTrack&&x.type==="audio")}
        if(!t){message="Нет свободной аудиодорожки.";return}
        pauseRequested();recordAnchor={track:t.id,at:frame(cursor),path:""};backend.startRecording()
        if(!backend.recording)recordAnchor=null
    }
    function reportAudio(id,track,l,r){let next=Object.assign({},voiceLevels);next[id]={track:track,left:l,right:r};voiceLevels=next;audioLevels=PreviewMath.trackPeaks(next)}
    function removeAudioVoice(id){let next=Object.assign({},voiceLevels);delete next[id];voiceLevels=next;audioLevels=PreviewMath.trackPeaks(next)}
    function resetAudioLevels(){voiceLevels={};audioLevels={}}
    function duplicateSelected() {
        if(selectionIds.length>1){duplicateGroup();return}
        if(!canGroupEdit)return
        let rows=[{track:selection.track,clip:selection.clip}],c=selection.clip
        if(c.link_id)for(let tr of tracks)for(let clip of tr.clips)if(clip.link_id===c.link_id&&clip.id!==c.id)rows.push({track:tr,clip:clip})
        if(tracks.reduce((n,t)=>n+t.clips.length,0)+rows.length>600){message="Лимит 600 клипов.";return}
        let copy=clone(tracks),delta=Math.ceil((endOf(c)-c.timeline_start)*fpsValue-.00001)/fpsValue,newLink=c.link_id?uid("link"):"",newIds=[]
        for(let row of rows){
            let n=Object.assign({},clone(row.clip),{id:uid("clip"),timeline_start:frame(c.timeline_start+delta)})
            if(newLink)n.link_id=newLink
            let target=placementTrack(copy,row.track.type,n,row.track.id,false)
            if(!target||target.clips.length>=300){message="Нет свободной дорожки для копии.";return}
            target.clips.push(n);newIds.push(n.id)
        }
        checkpoint();tracks=copy;selected=newIds[0];activeTrack=selection.track.id;message=""
    }
    function extractAudio() {
        if(selectionIds.length!==1||!selection||selection.track.type!=="video"||selection.track.locked)return
        let c=selection.clip,meta=source(c.source_id);if(!meta||!meta.audio){message="В клипе нет аудио.";return}
        if(c.link_id)for(let tr of tracks)if(tr.type==="audio"){let existing=tr.clips.find(x=>x.link_id===c.link_id);if(existing){selected=existing.id;activeTrack=tr.id;message="Звук уже находится на отдельной аудиодорожке.";return}}
        let copy=clone(tracks),link=c.link_id||uid("link"),n=Object.assign({},clone(c),{id:uid("audio"),link_id:link,audio_enabled:true,masks:[],effects:[],transition:"cut",webcam:null})
        let video=copy.find(x=>x.id===selection.track.id).clips.find(x=>x.id===c.id);video.link_id=link;video.audio_enabled=false
        let t=placementTrack(copy,"audio",n,activeTrack,false)
        if(!t||t.clips.length>=300||tracks.reduce((v,x)=>v+x.clips.length,0)>=600){message="Нет свободной аудиодорожки.";return}
        checkpoint();t.clips.push(n);tracks=copy;selected=n.id;activeTrack=t.id
    }

        function pollExport(){
        if(!exportJob)return
        let j=backend.jobs.find(x=>x.id===exportJob);if(!j||["queued","running"].includes(j.status))return
        if(j.status==="completed"&&clearAfterExport&&exportSignature===snapshot()){
            checkpoint();tracks=[{id:"video-1",type:"video",name:"Видео 1",clips:[]},{id:"audio-1",type:"audio",name:"Аудио 1",clips:[]},{id:"effects-1",type:"effects",name:"Эффекты 1",clips:[]}];subtitles={cues:[]};textOverlays=[];censorRanges=[];captionAnchor="";censorAnchor="";selected="";selectedCue=-1;selectedTextOverlay=-1;activeTrack="video-1";cursor=0;message="Экспорт готов. Очистку можно отменить Ctrl+Z."
        }else message=j.status==="completed"?"Видео сохранено. Монтаж остался на шкале.":j.status==="cancelled"?"Экспорт отменён. Монтаж не изменён.":j.error||"Экспорт прерван."
        finishedJob=j.status==="completed"?j.id:""
        failedExport=["completed","cancelled"].includes(j.status)?"":message
        exportJob="";exportToken=""
    }
    readonly property bool sidecarsStale: ((subtitles.cues||[]).length>0 && captionAnchor!==timingSignature()) || (censorRanges.length>0 && censorAnchor!==timingSignature())
    readonly property real duration: {
        let d = 0
        for (let t of tracks) for (let c of t.clips) d = Math.max(d, c.timeline_start + c.source_out - c.source_in)
        return d
    }
    readonly property var selection: {
        for (let t of tracks) for (let c of t.clips) if (c.id === selected) return {track:t,clip:c}
        return null
    }
    function clone(o) { return JSON.parse(JSON.stringify(o)) }
    function uid(prefix) { return prefix + "-" + Date.now().toString(36) + "-" + (++serial) }
    readonly property string timingCache: JSON.stringify(tracks.filter(t=>t.type!=="effects").map(t=>[t.id,t.clips.map(c=>[c.id,c.source_id,c.timeline_start,c.source_in,c.source_out])]))
    function timingSignature() { return timingCache }
    function snapshot() { return JSON.stringify({resolution:resolution,tracks:tracks,aspect:aspect,snap:snap,subtitles:subtitles,text_overlays:textOverlays,censor_ranges:censorRanges,sidecar_anchor:sidecarAnchor,caption_anchor:captionAnchor,censor_anchor:censorAnchor,quality:projectQuality,fps:projectFps,auto_transitions:autoTransitions}) }
    function restore(s) {
        let p=JSON.parse(s);resolution=p.resolution===1080?1080:720;projectFps=fpsLabels.includes(String(p.fps))?String(p.fps):"30";autoTransitions=normalizedAuto(p.auto_transitions);let restored=normalizeAudioTracks(p.tracks);for(let tr of restored)if(tr.type==="video")for(let c of tr.clips)if(!Object.prototype.hasOwnProperty.call(c,"transition_auto")&&(!c.transition||c.transition==="cut"))c.transition_auto=autoTransitions.enabled;tracks=restored;aspect=p.aspect;snap=p.snap;projectQuality=["fast","balanced","high"].includes(p.quality)?p.quality:"balanced"
        subtitles=p.subtitles || {cues:[]};textOverlays=Array.isArray(p.text_overlays)?p.text_overlays:[];censorRanges=p.censor_ranges || []; sidecarAnchor=p.sidecar_anchor||"";captionAnchor=p.caption_anchor||sidecarAnchor;censorAnchor=p.censor_anchor||sidecarAnchor
        if (!tracks.some(t=>t.id===activeTrack)) activeTrack=tracks[0].id
        selectOnly(selection?selected:"")
        dirty=true
    }
    function checkpoint() { undoStack=undoStack.concat([snapshot()]).slice(-60); redoStack=[]; dirty=true }
    function undo() {
        if (!undoStack.length||recoveryPending) return
        pauseRequested();
        redoStack=redoStack.concat([snapshot()]); let s=undoStack[undoStack.length-1]; undoStack=undoStack.slice(0,-1); restore(s);cursor=Math.min(cursor,duration);message="Действие отменено. Длина "+EditRange.stamp(duration);showProject()
    }
    function redo() {
        if (!redoStack.length||recoveryPending) return
        pauseRequested();
        undoStack=undoStack.concat([snapshot()]); let s=redoStack[redoStack.length-1]; redoStack=redoStack.slice(0,-1); restore(s);cursor=Math.min(cursor,duration);message="Действие повторено. Длина "+EditRange.stamp(duration);showProject()
    }
    function source(id) { return backend.sources.find(s=>s.id===id) || null }
    function frame(v) { return Math.max(0,Math.round(v*fpsValue)/fpsValue) }
    function sourceFrame(c,v) {
        let s=source(c.source_id), fps=s ? (s.fps_num||30)/(s.fps_den||1) : fpsValue
        return Math.max(0,Math.round(v*fps)/fps)
    }
    function freshTracks(){return [{id:"video-1",type:"video",name:"Видео 1",clips:[]},{id:"audio-1",type:"audio",name:"Аудио 1",clips:[]},{id:"effects-1",type:"effects",name:"Эффекты 1",clips:[]}]}
    function createTrack(copy,kind){
        let rows=copy.filter(t=>t.type===kind),limit=kind==="video"?16:8
        if(rows.length>=limit)return null
        let name=(kind==="video"?"Видео ":kind==="audio"?"Аудио ":"Эффекты ")+(rows.length+1)
        let row={id:uid(kind),type:kind,name:name,clips:[]};copy.push(row);return row
    }
    function placementTrack(copy,kind,clip,preferredId,strictPreferred){
        let preferred=copy.find(t=>t.id===preferredId&&t.type===kind&&!t.locked)
        if(preferred&&preferred.clips.length<300&&fits(preferred,clip))return preferred
        if(strictPreferred)return null
        for(let row of copy)if(row.type===kind&&!row.locked&&row.clips.length<300&&fits(row,clip))return row
        return createTrack(copy,kind)
    }
    function normalizeAudioTracks(input){
        let copy=clone(input)
        for(let videoTrack of copy){
            if(videoTrack.type!=="video")continue
            for(let c of videoTrack.clips){
                if(c.audio_enabled===false)continue
                let meta=source(c.source_id);if(!meta)continue
                if(!meta.audio){c.audio_enabled=false;continue}
                let partner=null
                for(let audioTrack of copy)if(audioTrack.type==="audio"){
                    partner=audioTrack.clips.find(a=>(c.link_id&&a.link_id===c.link_id)||(!c.link_id&&a.source_id===c.source_id&&Math.abs(a.timeline_start-c.timeline_start)<.001&&Math.abs(a.source_in-c.source_in)<.001&&Math.abs(a.source_out-c.source_out)<.001))
                    if(partner)break
                }
                if(partner){let link=c.link_id||partner.link_id||uid("link");c.link_id=link;partner.link_id=link;c.audio_enabled=false;partner.audio_enabled=true;continue}
                let link=c.link_id||uid("link")
                let audio=Object.assign({},clone(c),{id:uid("clip"),link_id:link,audio_enabled:true,masks:[],effects:[],transition:"cut",webcam:null})
                let target=placementTrack(copy,"audio",audio,"",false)
                if(target){c.link_id=link;c.audio_enabled=false;target.clips.push(audio)}
            }
        }
        return copy
    }
    function endOf(c) { return c.timeline_start + c.source_out - c.source_in }
    function snapTime(v, exclude) {
        v=frame(v); if (!snap) return v
        let best=v, delta=9/pixelsPerSecond,moving=null,linked=""
        if(exclude)for(let t of tracks)for(let c of t.clips)if(c.id===exclude){moving=c;linked=c.link_id||""}
        for (let t of tracks) for (let c of t.clips) if(c.id!==exclude&&(!linked||c.link_id!==linked)) {
            for(let edge of [c.timeline_start,endOf(c)]) if(Math.abs(edge-v)<delta) {delta=Math.abs(edge-v);best=edge}
        }
        let cursorInside=!!moving&&cursor>=moving.timeline_start-.0001&&cursor<=endOf(moving)+.0001
        if(!cursorInside&&Math.abs(cursor-v)<delta) best=cursor
        return frame(best)
    }
    function fits(t,c) {
        return c.timeline_start>=0 && endOf(c)<=14400.01 && c.source_out>c.source_in &&
            !t.clips.some(x=>x.id!==c.id && x.timeline_start<endOf(c)-0.0001 && endOf(x)>c.timeline_start+0.0001)
    }
    function addTrack(kind) {
        if(tracks.filter(t=>t.type===kind).length >= (kind==="video"?16:8)) {message="Лимит дорожек.";return}
        checkpoint(); let t={id:uid(kind),type:kind,name:(kind==="video"?"Видео ":kind==="audio"?"Аудио ":"Эффекты ")+(tracks.filter(x=>x.type===kind).length+1),clips:[]}
        tracks=tracks.concat([t]);activeTrack=t.id
    }
    function addGlobalMask(){
        let at=frame(cursor),last=tracks.filter(t=>t.type==="video").reduce((n,t)=>t.clips.reduce((a,c)=>Math.max(a,endOf(c)),n),0)
        let length=Math.min(5,last-at);if(length<1/fpsValue||tracks.reduce((n,t)=>n+t.clips.length,0)>=600){message="Поставьте курсор внутри видеопроекта.";return}
        let copy=clone(tracks),c={id:uid("effect"),source_id:"",title:"Общая маска",source_in:0,source_out:frame(length),timeline_start:at,audio_enabled:false,masks:[{id:uid("mask"),effect:"blur",shape:"rect",x:.25,y:.25,w:.25,h:.25,feather:.02,strength:18,color:"#111111",opacity:1,enabled:true,keyframes:[]}]}
        let target=copy.find(t=>t.type==="effects"&&t.id===activeTrack&&!t.locked&&fits(t,c)&&t.clips.length<300)||copy.find(t=>t.type==="effects"&&!t.locked&&fits(t,c)&&t.clips.length<300)
        if(!target){if(copy.filter(t=>t.type==="effects").length>=8){message="Нет свободной дорожки эффектов.";return}target={id:uid("effects"),type:"effects",name:"Эффекты "+(copy.filter(t=>t.type==="effects").length+1),clips:[]};copy.push(target)}
        checkpoint();target.clips.push(c);tracks=copy;activeTrack=target.id;selected=c.id;message="Общая маска добавлена. Границы и параметры можно изменить."
    }
    function addSegment(s,a,b,preferAudio,at,targetId) {
        if(!s||!s.local_path||!(s.duration>0)||!Number.isFinite(a)||!Number.isFinite(b)){message="Нужен локальный материал.";return}
        if(["saved_short","saved_short_unpinned"].includes(s.kind)){message="Сначала добавьте сохранённый Shorts целиком для восстановления субтитров и цензуры.";return}
        a=Math.max(0,a);b=Math.min(b,s.duration)
        if(b-a<1/fpsValue){message="Неверные границы отрезка.";return}
        let kind=preferAudio||s.kind==="editor_audio"?"audio":"video"
        if(kind==="audio"&&!s.audio){message="В источнике нет звука.";return}
        let count=kind==="video"&&s.audio?2:1
        if(tracks.reduce((n,t)=>n+t.clips.length,0)+count>600){message="Лимит 600 клипов.";return}
        let start=frame(at===undefined?cursor:at),sourceIn=sourceFrame({source_id:s.id},a),sourceOut=Math.min(s.duration,sourceFrame({source_id:s.id},b))
        let copy=clone(tracks),link=kind==="video"&&s.audio?uid("link"):""
        let c={id:uid("clip"),source_id:s.id,title:s.name,source_in:sourceIn,source_out:sourceOut,timeline_start:start,audio_enabled:kind==="audio",link_id:link,transition_auto:kind==="video"&&!!autoTransitions.enabled}
        let t=placementTrack(copy,kind,c,targetId||activeTrack,!!targetId)
        if(!t||t.clips.length>=300){message="Выберите свободную дорожку нужного типа.";return}
        t.clips.push(c)
        if(kind==="video"&&s.audio){
            let audio=Object.assign({},clone(c),{id:uid("clip"),audio_enabled:true,masks:[],effects:[],transition:"cut",webcam:null})
            let audioTrack=placementTrack(copy,"audio",audio,"",false)
            if(!audioTrack||audioTrack.clips.length>=300){message="Нет свободной аудиодорожки для связанного звука.";return}
            audioTrack.clips.push(audio)
        }
        checkpoint();tracks=copy;activeTrack=t.id;selected=c.id;cursor=start;previewRequested(s.id,s.name,sourceIn)
    }
    function addSource(s,preferAudio,replaceExisting) {
        placeSource(s,preferAudio,replaceExisting,null)
    }
    function placeSource(s,preferAudio,replaceExisting,selection) {
        if(recoveryPending){message="Сначала восстановите или отклоните черновик.";return}
        if(!s||!s.local_path||!(s.duration>0)){message="Нужен локальный материал.";return}
        let kind=preferAudio||s.kind==="editor_audio"?"audio":"video"
        if(kind==="audio"&&!s.audio){message="В источнике нет звука.";return}
        if(["saved_short","saved_short_unpinned"].includes(s.kind)&&!Object.prototype.hasOwnProperty.call(pendingSidecars,s.id)){
            if(pendingSourceRequest)return
            let token=uid("load");pendingSourceRequest={token:token,id:s.id,audio:preferAudio,replaceExisting:!!replaceExisting,signature:snapshot(),cursor:cursor,track:activeTrack,selection:selection};message="Загружаем данные сохранённого Shorts…";backend.loadEditData(s.id,token);return
        }
        let edit=pendingSidecars[s.id],projectWasEmpty=tracks.every(t=>!t.clips.length)&&!(subtitles.cues||[]).length&&!censorRanges.length
        if(edit&&kind==="audio"&&(edit.censor_ranges||[]).length){message="Сначала откройте мастер как видео, чтобы сохранить интервалы цензуры.";return}
        let start=frame(replaceExisting||projectWasEmpty?0:addingAtEnd?duration:cursor)
        if(edit&&((edit.cues||[]).length||(edit.censor_ranges||[]).length)&&(start!==0||(!projectWasEmpty&&!replaceExisting))){message="Материал с субтитрами или цензурой откройте в пустом проекте, чтобы не потерять таймкоды.";return}
        let count=kind==="video"&&s.audio?2:1
        if((replaceExisting?0:tracks.reduce((n,t)=>n+t.clips.length,0))+count>600){message="Лимит 600 клипов.";return}
        let copy=replaceExisting?freshTracks():clone(tracks),link=kind==="video"&&s.audio?uid("link"):""
        let c={id:uid("clip"),source_id:s.id,title:s.name,source_in:0,source_out:Math.min(s.kind==="editor_image"?5:14400,s.duration),timeline_start:start,audio_enabled:kind==="audio",link_id:link,transition_auto:kind==="video"&&!!autoTransitions.enabled}
        c.source_out=Math.min(s.duration,sourceFrame(c,c.source_out))
        if(selection){
            let trimmed=EditRange.resultWindow(edit,selection,s)
            if(!trimmed){message="Не удалось применить границы. Проверьте длительность исходника.";return}
            c.source_in=trimmed.start
            c.source_out=trimmed.end
            edit=trimmed.edit
        }
        let t=placementTrack(copy,kind,c,kind==="video"&&replaceExisting?"video-1":activeTrack,false)
        if(!t||t.clips.length>=300){message="Нет свободной дорожки нужного типа.";return}
        t.clips.push(c)
        if(kind==="video"&&s.audio){
            let audio=Object.assign({},clone(c),{id:uid("clip"),audio_enabled:true,masks:[],effects:[],transition:"cut",webcam:null})
            let audioTrack=placementTrack(copy,"audio",audio,"",false)
            if(!audioTrack||audioTrack.clips.length>=300){message="Нет аудиодорожки для связанного звука.";return}
            audioTrack.clips.push(audio)
        }
        checkpoint()
        if(kind==="video"&&(projectWasEmpty||replaceExisting)){
            if(s.width>0&&s.height>0){
                let ratio=s.width/s.height
                aspect=ratio>1.3?"16:9":ratio<.77?"9:16":"1:1"
                resolution=Math.min(s.width,s.height)>=1080?1080:720
            }
            let rate=Number(s.fps_num||30)/Number(s.fps_den||1)
            projectFps=fpsLabels.find(v=>Math.abs(Number(v)-rate)<.01)||"30"
        }
        let ca=captionAnchor===timingSignature(),ma=censorAnchor===timingSignature()
        tracks=copy;activeTrack=t.id;selectOnly(c.id);cursor=start;waitingSource=null
        if(addingAtEnd){if(ca)captionAnchor=timingSignature();if(ma)censorAnchor=timingSignature()}
        message=kind==="video"?"Видео на шкале. Потяните по линейке времени, чтобы выделить фрагмент.":"Звук добавлен на дорожку."
        if(replaceExisting){textOverlays=[];subtitles={cues:[]};censorRanges=[];sidecarAnchor="";captionAnchor="";censorAnchor=""}
        if(edit&&kind==="video"&&start===0&&(projectWasEmpty||replaceExisting)){
            subtitles={cues:edit.cues||[],design:edit.caption_design||{},censor_text:!!edit.caption_censor}
            censorRanges=edit.censor_ranges||[];sidecarAnchor=timingSignature();captionAnchor=sidecarAnchor;censorAnchor=sidecarAnchor
            if(subtitles.cues.length||censorRanges.length)message="Субтитры и интервалы цензуры исходного мастера доступны для редактирования."
        }else if(replaceExisting)message="Открыт новый Shorts. Предыдущий монтаж можно вернуть через Ctrl+Z."
        if(selection)message="Выделенный отрезок открыт в монтаже. Ctrl+Z вернёт предыдущий проект."
        previewRequested(s.id,s.name,c.source_in)
        if(kind==="video"){showProject();forceActiveFocus();Qt.callLater(fitTime)}
    }

        function updateClip(tid,cid,start,from,to,targetId) {
        let copy=clone(tracks),t=copy.find(x=>x.id===tid),dest=copy.find(x=>x.id===(targetId||tid))
        if(!t||!dest||t.locked||dest.locked||t.type!==dest.type)return
        let c=t.clips.find(x=>x.id===cid);if(!c)return
        let meta=source(c.source_id);if(!meta&&t.type!=="effects"){message="Исходник не найден.";return}
        let next=Object.assign({},c,{timeline_start:frame(start),source_in:t.type==="effects"?0:sourceFrame(c,from),source_out:t.type==="effects"?frame(to-from):Math.min(meta.duration,sourceFrame(c,to))})
        if(c.audio_envelope){let e=clone(c.audio_envelope);if(next.source_in!==c.source_in)e.fade_in=0;if(next.source_out!==c.source_out)e.fade_out=0;next.audio_envelope=e}
        t.clips=t.clips.filter(x=>x.id!==cid)
        if(next.source_out-next.source_in<1/fpsValue-.0001||!fits(dest,next)){message="Границы клипа или пересечение дорожки недопустимы.";return}
        dest.clips.push(next)
        if(c.link_id){
            for(let partnerTrack of copy)for(let partner of partnerTrack.clips.slice())if(partner.link_id===c.link_id&&partner.id!==cid){
                if(partnerTrack.locked){message="Связанная аудиодорожка заблокирована.";return}
                let linked=Object.assign({},partner,{timeline_start:next.timeline_start,source_in:next.source_in,source_out:next.source_out})
                if(partner.audio_envelope){let e=clone(partner.audio_envelope);if(linked.source_in!==partner.source_in)e.fade_in=0;if(linked.source_out!==partner.source_out)e.fade_out=0;linked.audio_envelope=e}
                partnerTrack.clips=partnerTrack.clips.filter(x=>x.id!==partner.id)
                if(!fits(partnerTrack,linked)){message="Связанный звук не помещается на аудиодорожке.";return}
                partnerTrack.clips.push(linked)
            }
        }
        checkpoint();tracks=copy;selected=cid;activeTrack=dest.id;message=""
    }

        function moveSelected(direction) {
        if(selectionIds.length!==1||!selection)return
        let t=selection.track,c=selection.clip, n=tracks.findIndex(x=>x.id===t.id)+direction
        while(n>=0&&n<tracks.length&&tracks[n].type!==t.type)n+=direction
        if(n>=0&&n<tracks.length) updateClip(t.id,c.id,c.timeline_start,c.source_in,c.source_out,tracks[n].id)
    }
    function removeSelected() {
        if(!canGroupEdit)return
        pauseRequested();let ids=new Set(selectionIds)
        for(let row of selectedRows)if(row.clip.link_id)for(let tr of tracks)for(let c of tr.clips)if(c.link_id===row.clip.link_id)ids.add(c.id)
        checkpoint();let copy=clone(tracks);for(let t of copy)t.clips=t.clips.filter(c=>!ids.has(c.id));tracks=copy;selectOnly("");message=""
    }
    function splitSelected() {
        if(selectionIds.length!==1||!selection||selection.track.locked)return
        let c=selection.clip,splitAt=frame(cursor),offset=splitAt-c.timeline_start,rows=[{track:selection.track,clip:c}]
        if(c.link_id)for(let tr of tracks)for(let clip of tr.clips)if(clip.link_id===c.link_id&&clip.id!==c.id)rows.push({track:tr,clip:clip})
        if(rows.some(r=>r.track.locked||Math.abs(r.clip.timeline_start-c.timeline_start)>1/fpsValue||Math.abs(r.clip.source_in-c.source_in)>1/fpsValue||Math.abs(r.clip.source_out-c.source_out)>1/fpsValue)){message="Связанные дорожки не совпадают по таймкодам.";return}
        if(tracks.reduce((n,t)=>n+t.clips.length,0)+rows.length>600||rows.some(r=>r.track.clips.length>=300))return
        let leftLink=c.link_id?uid("link"):"",rightLink=c.link_id?uid("link"):"",plans=[]
        for(let row of rows){
            let clip=row.clip,cut=sourceFrame(clip,clip.source_in+offset)
            if(cut-clip.source_in<1/fpsValue||clip.source_out-cut<1/fpsValue){message="Поставьте курсор внутри клипа.";return}
            let auto=clip.transition_auto===true||(!Object.prototype.hasOwnProperty.call(clip,"transition_auto")&&root.autoTransitions.enabled&&(!clip.transition||clip.transition==="cut"))
            let left=Object.assign({},clip,{source_out:cut}),right=Object.assign({},clip,{id:uid("clip"),source_in:cut,timeline_start:clip.timeline_start+cut-clip.source_in})
            if(row.track.type==="video"){left.transition_auto=auto;right.transition_auto=auto}
            if(row.track.type==="effects"){right.source_in=0;right.source_out=clip.source_out-cut;left.source_in=0}
            if(clip.link_id){left.link_id=leftLink;right.link_id=rightLink}
            if(clip.audio_envelope){left.audio_envelope=Object.assign({},clip.audio_envelope,{fade_out:0,fade_in:Math.min(clip.audio_envelope.fade_in||0,cut-clip.source_in)});right.audio_envelope=Object.assign({},clip.audio_envelope,{fade_in:0,fade_out:Math.min(clip.audio_envelope.fade_out||0,clip.source_out-cut)})}
            if((clip.masks||[]).some(m=>(m.keyframes||[]).length)){message="Сначала удалите ключевые кадры масок.";return}
            plans.push({trackId:row.track.id,oldId:clip.id,left:left,right:right})
        }
        let ca=captionAnchor===timingSignature(),ma=censorAnchor===timingSignature()
        checkpoint();let copy=clone(tracks)
        for(let plan of plans){let tr=copy.find(x=>x.id===plan.trackId);tr.clips=tr.clips.filter(x=>x.id!==plan.oldId).concat([plan.left,plan.right])}
        tracks=copy;selected=plans[0].right.id;activeTrack=selection.track.id
        if(ca)captionAnchor=timingSignature()
        if(ma)censorAnchor=timingSignature()
        message="Клип разделён. Вернуть целый клип — Ctrl+Z."
    }

        function patchClip(id, changes) {
        let copy=clone(tracks),t=copy.find(x=>x.clips.some(c=>c.id===id))
        if(!t||t.locked)return
        let n=t.clips.findIndex(c=>c.id===id), next=Object.assign({},t.clips[n],changes)
        if(JSON.stringify(next)===JSON.stringify(t.clips[n]))return
        checkpoint();t.clips[n]=next;tracks=copy;message=""
    }
    function toggleTrack(id,key) {
        checkpoint();let copy=clone(tracks),t=copy.find(x=>x.id===id);t[key]=!t[key];tracks=copy
    }
    function seek(v) {
        pauseRequested();cursor=frame(Math.min(14400,Math.max(0,v)))
        let t=tracks.find(x=>x.id===activeTrack),c=t?t.clips.find(x=>cursor>=x.timeline_start&&cursor<endOf(x)):null
        if(c) {if(selectionIds.length<=1)selectOnly(c.id);previewRequested(c.source_id,c.title,c.source_in+cursor-c.timeline_start)}
    }
    function project() {
        let ts=clone(tracks);for(let tr of ts)if(tr.type==="effects")for(let c of tr.clips)c.duration=c.source_out-c.source_in
        return {version:2,resolution:resolution,fps:projectFps,aspect:aspect,framing:"contain",snap:snap,quality:projectQuality,tracks:ts,subtitles:subtitles,text_overlays:textOverlays,censor_ranges:censorRanges,auto_transitions:autoTransitions}
    }
    function openProject(url) {
        try {
            let raw=backend.readProject(url);if(!raw){message=backend.notice+" Выберите файл .clipper.json.";return}
            let file=JSON.parse(raw),p=file.project
            if(file.format!=="clipper-native-project-1"||!p||p.version!==2||!Array.isArray(p.tracks)||!p.tracks.length||p.tracks.length>32)throw Error("Неподдерживаемый формат проекта")
            let ts=p.tracks,ids=new Set(),clipIds=new Set(),count=0
            for(let t of ts) {
                if(typeof t.id!=="string"||ids.has(t.id)||!["video","audio","effects"].includes(t.type)||!Array.isArray(t.clips)||t.clips.length>300)throw Error("Неверная дорожка")
                ids.add(t.id)
                for(let c of t.clips) {
                    if(++count>600||typeof c.id!=="string"||clipIds.has(c.id)||typeof c.source_id!=="string"||![c.source_in,c.source_out,c.timeline_start].every(Number.isFinite)||c.source_in<0||!fits(t,c))throw Error("Неверный клип")
                    clipIds.add(c.id)
                }
            }
            checkpoint()
            resolution=p.resolution===1080?1080:720
            projectFps=fpsLabels.includes(String(p.fps))?String(p.fps):"30"
            autoTransitions=normalizedAuto(p.auto_transitions)
            tracks=normalizeAudioTracks(p.tracks)
            projectQuality=["fast","balanced","high"].includes(p.quality)?p.quality:"balanced"
            aspect=["9:16","16:9","1:1"].includes(p.aspect)?p.aspect:"9:16"
            snap=p.snap!==false
            subtitles=p.subtitles&&Array.isArray(p.subtitles.cues)?p.subtitles:{cues:[]}
            textOverlays=Array.isArray(p.text_overlays)?p.text_overlays:[]
            censorRanges=Array.isArray(p.censor_ranges)?p.censor_ranges:[]
            sidecarAnchor=file.sidecar_anchor||""
            captionAnchor=file.caption_anchor||sidecarAnchor
            censorAnchor=file.censor_anchor||sidecarAnchor
            pauseRequested();dirty=false;focusProject();waitingSource=null
            message=tracks.some(t=>t.type!=="effects"&&t.clips.some(c=>!source(c.source_id)))?"Некоторые исходники отсутствуют в текущей медиатеке.":"Проект открыт."
        } catch(e){message=String(e)}
    }
    FileDialog {id:saveDialog;objectName:"saveDialog";title:"Сохранить проект";fileMode:FileDialog.SaveFile;nameFilters:["Clipper (*.clipper.json)"];defaultSuffix:"clipper.json";onAccepted:root.saveTo(selectedFile)}
    FileDialog { id: loadDialog;objectName:"loadDialog"; title:"Открыть проект"; nameFilters:["Clipper (*.clipper.json)","JSON (*.json)"]; onAccepted:root.openProject(selectedFile) }
    FileDialog { id: mediaDialog;objectName:"mediaDialog"; title:"Открыть видео или аудио"; nameFilters:["Медиа (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts *.wav *.mp3 *.m4a *.aac *.flac *.ogg *.png *.jpg *.jpeg *.webp)","Все файлы (*)"]; onAccepted:root.startMedia(selectedFile) }
    StudioDialog{id:renameTrackDialog;title:"Название дорожки";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onOpened:trackName.text=(root.tracks.find(t=>t.id===root.menuTrack)||{}).name||"";onAccepted:root.renameTrack(root.menuTrack,trackName.text);StudioField{id:trackName;width:280;maximumLength:80}}
    Menu{id:trackMenu
        MenuItem{text:"Переименовать";onTriggered:renameTrackDialog.open()}
        MenuItem{text:"Удалить пустую дорожку";enabled:root.tracks.length>1&&root.tracks.some(t=>t.id===root.menuTrack&&!t.locked&&!t.clips.length);onTriggered:root.removeEmptyTrack(root.menuTrack)}
    }
    StudioDialog{id:cueDialog;title:"Редактировать субтитр";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;property int targetIndex:-1;property string anchor:"";onAccepted:if(anchor===root.snapshot())root.setCue(targetIndex,{start:Number(cueStart.text),end:Number(cueEnd.text),text:cueText.text.trim()});else root.message="Монтаж изменился; повторите правку субтитра."
        ColumnLayout{width:320;StudioLabel{text:"Начало, сек."}StudioField{id:cueStart;Layout.fillWidth:true;validator:DoubleValidator{bottom:0;top:14400;decimals:3;locale:"C"}}StudioLabel{text:"Конец, сек."}StudioField{id:cueEnd;Layout.fillWidth:true;validator:DoubleValidator{bottom:0;top:14400;decimals:3;locale:"C"}}TextArea{id:cueText;Layout.fillWidth:true;Layout.preferredHeight:100;wrapMode:TextEdit.WordWrap;placeholderText:"Текст субтитра"}}
    }
    StudioDialog{id:textDialog;title:"Текст на видео";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onAccepted:root.commitTextOverlay()
        ColumnLayout{width:340
            StudioLabel{text:"Текст"}
            TextArea{id:textBody;Layout.fillWidth:true;Layout.preferredHeight:100;wrapMode:TextEdit.WordWrap;placeholderText:"Введите надпись"}
            RowLayout{Layout.fillWidth:true;StudioLabel{text:"Начало, сек."}StudioField{id:textStart;Layout.fillWidth:true;validator:DoubleValidator{bottom:0;top:14400;decimals:3;locale:"C"}}StudioLabel{text:"Конец, сек."}StudioField{id:textEnd;Layout.fillWidth:true;validator:DoubleValidator{bottom:0;top:14400;decimals:3;locale:"C"}}}
            GridLayout{columns:2;Layout.fillWidth:true
                StudioLabel{text:"Положение"}StudioCombo{id:textPosition;Layout.fillWidth:true;model:["Снизу","По центру","Сверху"]}
                StudioLabel{text:"Стиль"}StudioCombo{id:textStyle;Layout.fillWidth:true;model:["Обычный","Жирный","Подложка"]}
                StudioLabel{text:"Размер"}StudioSpinBox{id:textSize;from:50;to:150;value:100;editable:true}
                StudioLabel{text:"Цвет"}StudioField{id:textColor;Layout.fillWidth:true;text:"#ffffff";maximumLength:7;validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}}
            }
            StudioButton{text:"Удалить надпись";visible:root.textEditIndex>=0;onClicked:{root.removeTextOverlay(root.textEditIndex);textDialog.close()}}
        }
    }
    StudioDialog{id:censorDialog;title:"Интервал запикивания";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;property int targetIndex:-1;property string anchor:"";onAccepted:if(anchor===root.snapshot())root.editCensor(targetIndex,{start:Number(censorStart.text),end:Number(censorEnd.text)})
        ColumnLayout{width:280;StudioLabel{text:"Начало, сек."}StudioField{id:censorStart;Layout.fillWidth:true;validator:DoubleValidator{bottom:0;top:14400;decimals:3;locale:"C"}}StudioLabel{text:"Конец, сек."}StudioField{id:censorEnd;Layout.fillWidth:true;validator:DoubleValidator{bottom:0;top:14400;decimals:3;locale:"C"}}}
    }
    Menu{id:censorMenu;MenuItem{text:"Изменить границы";enabled:root.censorEditable&&root.selectedCensor>=0;onTriggered:root.editCensorDialog(root.selectedCensor)}MenuItem{text:"Удалить интервал";enabled:root.selectedCensor>=0;onTriggered:root.removeCensor(root.selectedCensor)}}
    Menu{id:clipMenu
        MenuItem{text:"Копировать";enabled:root.selectedRows.length>0;onTriggered:root.copySelection()}
        MenuItem{text:"Вырезать";enabled:root.canGroupEdit;onTriggered:root.cutSelection()}
        MenuItem{text:"Вставить на курсор";enabled:root.canPaste;onTriggered:root.pasteSelection()}
        MenuSeparator{}
        MenuItem{text:"Разделить по курсору";enabled:root.selectionIds.length===1&&root.canGroupEdit;onTriggered:root.splitSelected()}
        MenuItem{text:root.selectionIds.length>1?"Дублировать группу":"Дублировать";enabled:root.canGroupEdit;onTriggered:root.duplicateSelected()}
        MenuItem{text:"Извлечь звук";enabled:root.selectionIds.length===1&&root.canGroupEdit&&!!root.selection&&root.selection.track.type==="video";onTriggered:root.extractAudio()}
        MenuItem{text:"Построить аудиоволну";enabled:!!root.selection&&root.selection.track.type!=="effects";onTriggered:backend.loadWaveform(root.selection.clip.source_id,true)}
        MenuSeparator{}
        MenuItem{text:root.selectionIds.length>1?"Удалить группу":"Удалить клип";enabled:root.canGroupEdit;onTriggered:root.removeSelected()}
    }
    StudioDialog{id:clearProjectDialog;title:"Очистить монтажную шкалу?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onAccepted:root.clearProject();StudioLabel{text:"Исходники сохранятся. Действие можно отменить."}}
    StudioDialog{id:projectOptions;title:"Настройки проекта";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel
        onOpened:{fpsChoice.currentIndex=Math.max(0,root.fpsLabels.indexOf(root.projectFps));autoEnabled.checked=!!root.autoTransitions.enabled;autoType.currentIndex=Math.max(0,["fade","dissolve","dip_black","dip_white"].indexOf(root.autoTransitions.preset));autoMs.value=Math.round((root.autoTransitions.seconds||.35)*1000)}
        onAccepted:{root.checkpoint();if(root.emptyProject)root.projectFps=fpsChoice.currentText;root.autoTransitions={enabled:autoEnabled.checked,preset:["fade","dissolve","dip_black","dip_white"][autoType.currentIndex],seconds:autoMs.value/1000}}
        ColumnLayout{width:350;StudioLabel{text:"Частота кадров проекта"}StudioCombo{id:fpsChoice;Layout.fillWidth:true;model:root.fpsLabels;enabled:root.emptyProject}StudioLabel{visible:!root.emptyProject;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"FPS меняется до добавления клипов, чтобы сохранить таймкоды существующего монтажа."}StudioCheckBox{id:autoEnabled;text:"Автоматические переходы"}StudioCombo{id:autoType;Layout.fillWidth:true;model:["Появление","Растворение","Через чёрный","Через белый"]}RowLayout{StudioLabel{text:"Длительность, мс"}StudioSpinBox{id:autoMs;from:100;to:1500;stepSize:50;editable:true}}StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Автоматические переходы рассчитываются при экспорте."}StudioButton{text:"Назначить авто на склейки без эффекта";onClicked:root.markAutomaticTransitions()}}
    }
    StudioDialog { id: confirmOpen; title:"Открыть другой проект?"; modal:true; standardButtons:Dialog.Ok|Dialog.Cancel; onAccepted:root.waitingProject.toString()?root.openProject(root.waitingProject):loadDialog.open(); StudioLabel{text:"Несохранённые изменения останутся только в истории."} }
    StudioDialog {
        id: clearSidecars
        title:"Удалить субтитры и интервалы цензуры из проекта?"
        modal:true; standardButtons:Dialog.Ok|Dialog.Cancel
        onAccepted:{root.checkpoint();root.subtitles={cues:[]};root.censorRanges=[];root.sidecarAnchor="";root.captionAnchor="";root.censorAnchor="";root.message="Субтитры и цензура удалены только из проекта."}
        StudioLabel{text:"Исходные файлы и sidecar остаются. В экспорт попадёт нецензурированный звук.";wrapMode:Text.WordWrap;width:360}
    }
    StudioDialog {
        id:exportDialog; width:506;title:"Сохранить видео"; objectName:"exportDialog"
        onOpened:{
            backend.refreshSettings()
            if(!exportName.text)exportName.text="Монтаж "+Qt.formatDateTime(new Date(),"yyyy-MM-dd hh-mm-ss")
        }
        ColumnLayout{
            width:456;spacing:10
            StudioLabel{text:"Готовый файл   ·   MP4 (H.264)   ·   "+root.projectFps+" кадр/с   ·   "+EditRange.stamp(root.duration);font.bold:true}
            StudioField {id:exportName;Layout.fillWidth:true;maximumLength:100;placeholderText:"Название видео"}
            StudioLabel{Layout.fillWidth:true;wrapMode:Text.WrapAnywhere;color:Theme.color("muted",backend.lightTheme)
                text:backend.settings.output_dir?backend.projectOutputPath(backend.settings.output_dir,exportName.text):"Проверяю папку для сохранения…"}
            StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Оригинал останется на месте. Если имя занято, к нему добавится номер."}
            RowLayout{
                StudioLabel{text:"Разрешение"}
                StudioCombo{Layout.fillWidth:true;model:root.aspect==="9:16"?["720 × 1280","1080 × 1920"]:root.aspect==="1:1"?["720 × 720","1080 × 1080"]:["1280 × 720","1920 × 1080"];currentIndex:root.resolution===1080?1:0;onActivated:{root.checkpoint();root.resolution=currentIndex===1?1080:720}}
                StudioLabel{text:"Качество"}
                StudioCombo {Layout.fillWidth:true;model:["Быстро","Баланс","Высокое"];currentIndex:Math.max(0,["fast","balanced","high"].indexOf(root.projectQuality));onActivated:{root.checkpoint();root.projectQuality=["fast","balanced","high"][currentIndex]}}
            }
            StudioCheckBox{id:clearExport;checked:false;text:"Очистить монтаж после успешного экспорта"}
            RowLayout{Layout.fillWidth:true
                StudioButton{text:"Назад";onClicked:exportDialog.close()}
                Item{Layout.fillWidth:true}
                StudioButton{objectName:"startRender";text:"Сохранить MP4";primary:true;enabled:root.canExport&&!!backend.settings.output_dir&&!!exportName.text.trim()
                    onClicked:{exportDialog.close();root.requestExport()}}
            }
        }
    }
    function saveTo(url){
        if(!backend.writeProject(url,JSON.stringify({format:"clipper-native-project-1",project:project(),sidecar_anchor:sidecarAnchor,caption_anchor:captionAnchor,censor_anchor:censorAnchor}))){
            message=backend.notice+" Выберите другое имя или папку.";return false
        }
        dirty=false;message="Проект сохранён. Чтобы получить MP4, выберите «Сохранить видео»."
        return true
    }

    Connections {
        target:backend
        function onSourceEditData(token,id,data,error){
            let p=root.pendingSourceRequest;if(!p||p.token!==token)return;root.pendingSourceRequest=null
            if(error){root.message=error;return}
            root.pendingSidecars=Object.assign({},root.pendingSidecars,{[id]:data})
            if(p.signature!==root.snapshot()||p.cursor!==root.cursor||p.track!==root.activeTrack){root.message="Монтаж изменился; повторите добавление материала.";return}
            root.placeSource(root.source(id),p.audio,p.replaceExisting,p.selection)
        }
        function onRecordingSaved(file) {
            if(root.recordAnchor&&!backend.busy){root.recordAnchor=Object.assign({},root.recordAnchor,{path:backend.localFolder(file)});backend.importEditor(file)}
            else {root.recordAnchor=null;root.message="WAV сохранён. Импортируйте его из папки Recordings."}
        }
        function onRecordingDiscarded(){root.recordAnchor=null}
        function onBusyChanged(){if(!backend.busy){let pending=root.resultImportAnchor;Qt.callLater(()=>{if(root.readingFile){root.readingFile=false;root.message=backend.notice+" Выберите другой файл. Монтаж не изменён."}if(!backend.recording&&root.recordAnchor&&root.recordAnchor.path)root.recordAnchor=null;if(pending&&root.resultImportAnchor===pending){root.resultImportAnchor=null;root.message=backend.notice}})}}
        function onEditorImported(s,editData) {
            root.pendingSidecars=Object.assign({},root.pendingSidecars,{[s.id]:editData})
            if(root.readingFile){
                root.readingFile=false
                if(!root.emptyProject){root.waitingSource=s;root.clearMarks();root.message="Файл добавлен в медиатеку. Монтаж остался без изменений.";return}
            }
            let replaceProject=false,selection=root.resultImportAnchor?.selection
            if(root.resultImportAnchor){let a=root.resultImportAnchor;root.resultImportAnchor=null;if(a.signature!==root.snapshot()||a.cursor!==root.cursor||a.track!==root.activeTrack||root.recoveryPending){root.message="Результат сохранён в медиатеке. Монтаж изменился; добавьте материал вручную.";return}replaceProject=!!a.replaceProject}
            if(root.recordAnchor&&s.kind==="editor_audio"&&root.recordAnchor.path){
                let a=root.recordAnchor;root.recordAnchor=null
                let t=root.tracks.find(x=>x.id===a.track&&!x.locked&&x.type==="audio")
                let c={id:root.uid("voice"),source_id:s.id,title:"Запись голоса",source_in:0,source_out:s.duration,timeline_start:a.at,audio_enabled:true}
                if(!t||!root.fits(t,c)||t.clips.length>=300||root.tracks.reduce((n,x)=>n+x.clips.length,0)>=600){root.message="Запись сохранена в медиатеке, но выбранное место занято.";return}
                root.checkpoint();let ts=root.clone(root.tracks);ts.find(x=>x.id===t.id).clips.push(c);root.tracks=ts;root.selected=c.id;root.activeTrack=t.id
            } else if(selection)root.placeSource(s,false,replaceProject,selection)
            else root.addSource(s,false,replaceProject)
        }
        function onSpeechQueued(token,id){if(token!==root.speechToken)return;root.speechJob=id;root.pollSpeech()}
        function onSpeechFailed(token,error){if(token!==root.speechToken)return;root.speechStatus=error;root.speechToken="";root.speechJob="";root.speechReading=false}
        function onSpeechReady(token,result){
            if(token!==root.speechToken)return
            if(root.speechSignature!==JSON.stringify(root.project()))root.speechStatus="Проект изменился. Результат не применён; запустите распознавание повторно."
            else {
                root.checkpoint()
                if(root.speechAction==="censor"){root.censorRanges=result.censor_ranges||[];root.censorAnchor=root.timingSignature()}
                else {root.subtitles=Object.assign({},root.subtitles,{cues:result.cues||[]});root.captionAnchor=root.timingSignature()}
                root.speechStatus="Готово. Результат применён."
            }
            root.speechToken="";root.speechJob="";root.speechReading=false
        }
        function onExportQueued(token,id,error){if(token!==root.exportToken)return;if(error){root.message=error;root.failedExport=error;root.exportToken=""}else{root.exportJob=id;root.pollExport()}}
        function onStateChanged(){root.initDraft();root.pollSpeech();root.pollExport()}
    }
    Shortcut { sequences:[StandardKey.Undo]; enabled:root.visible&&root.undoStack.length>0; onActivated:root.undo() }
    Shortcut { sequences:[StandardKey.Redo]; enabled:root.visible&&root.redoStack.length>0; onActivated:root.redo() }
    Shortcut { sequence:"Ctrl+D"; enabled:root.visible&&root.keyboardAllowed&&root.canGroupEdit; onActivated:root.duplicateSelected() }
    Shortcut { sequence:"Ctrl+A"; enabled:root.visible&&root.keyboardAllowed; onActivated:root.selectAll() }
    Shortcut { sequence:"Ctrl+C"; enabled:root.visible&&root.keyboardAllowed&&root.selectedRows.length>0; onActivated:root.copySelection() }
    Shortcut { sequence:"Ctrl+X"; enabled:root.visible&&root.keyboardAllowed&&root.canGroupEdit; onActivated:root.cutSelection() }
    Shortcut { sequence:"Ctrl+V"; enabled:root.visible&&root.keyboardAllowed&&root.canPaste; onActivated:root.pasteSelection() }
    Shortcut { sequence:"Delete"; enabled:root.visible&&root.keyboardAllowed&&(root.canGroupEdit||root.selectedCensor>=0||root.selectedCue>=0||root.selectedTextOverlay>=0); onActivated:root.deleteSelection() }
    Shortcut { sequence:"Ctrl+B"; enabled:root.visible&&root.keyboardAllowed&&root.censorEditable; onActivated:root.addCensor() }
    Shortcut {sequence:"Escape";enabled:root.visualActive&&root.keyboardAllowed;onActivated:root.cancelGesture()}
    Shortcut {sequence:"Ctrl+K";enabled:root.visualActive&&root.keyboardAllowed;onActivated:root.splitSelected()}
    Shortcut {sequence:"Shift+Delete";enabled:root.visualActive&&root.keyboardAllowed&&root.marking;onActivated:root.applyRange()}
    Shortcut {sequence:"Ctrl+E";enabled:root.visualActive&&root.keyboardAllowed;onActivated:root.openExport()}
    Shortcut { sequence:StandardKey.Save; enabled:root.visible; onActivated:saveDialog.open() }
    ColumnLayout {
        anchors.fill:parent;anchors.margins:5;spacing:4
        RowLayout {
            visible:!root.marking
            Layout.fillWidth:true;Layout.preferredHeight:37;spacing:3
            StudioButton {iconOnly:true;quiet:true;objectName:"undoEdit";text:"Отменить";glyph:"undo";help:"Вернуть предыдущее состояние · Ctrl+Z";enabled:root.undoStack.length>0;onClicked:root.undo()}
            StudioButton {iconOnly:true;quiet:true;objectName:"redoEdit";text:"Повторить";glyph:"redo";help:"Повторить действие · Ctrl+Y";enabled:root.redoStack.length>0;onClicked:root.redo()}
            StudioButton {objectName:"beginRange";iconOnly:root.width<880;text:root.marking?"Снять выделение":"Убрать фрагмент";glyph:"cut";primary:false;enabled:root.duration>0;help:"Выделите участок на линейке или задайте время · I и O";onClicked:{
                if(root.marking){root.clearMarks();return}
                root.showProject();root.pauseRequested();root.marking=true;root.contextOpen=true;root.forceActiveFocus()
            }}
            StudioButton {text:"Разрезать";help:"Разделить выбранный клип по курсору · Ctrl+K";iconOnly:root.width<1100;enabled:root.selectionIds.length===1&&root.canGroupEdit;onClicked:root.splitSelected()}
            StudioButton {text:"Дорожки";glyph:"layers";iconOnly:root.width<1200;help:"Дорожки, привязка и волны";onClicked:laneTools.open()
                Menu{id:laneTools
                    MenuItem{text:"Добавить видеодорожку";onTriggered:root.addTrack("video")}
                    MenuItem{text:"Добавить аудиодорожку";onTriggered:root.addTrack("audio")}
                    MenuItem{text:"Добавить дорожку эффектов";onTriggered:root.addTrack("effects")}
                    MenuSeparator{}
                    MenuItem{text:"Привязка к краям";checkable:true;checked:root.snap;onTriggered:{root.checkpoint();root.snap=checked}}
                    MenuItem{text:"Звуковые волны";checkable:true;checked:root.showWaveforms;onTriggered:root.showWaveforms=checked}
                    MenuItem{text:"Кадры на шкале";checkable:true;checked:root.showThumbnails;onTriggered:root.showThumbnails=checked}
                    MenuItem{text:"Применить переходы на дорожке";enabled:!!root.selection&&root.selection.track.type==="video";onTriggered:root.applyTransitions()}
                    MenuItem{text:"Очистить шкалу…";onTriggered:clearProjectDialog.open()}
                }
            }
            StudioButton {text:"Ещё";glyph:"more";iconOnly:true;help:"Дополнительные команды";onClicked:extraTools.open()
                Menu{id:extraTools
                    MenuItem{text:"Параметры проекта и переходы";onTriggered:projectOptions.open()}
                    MenuItem{text:"Добавить материал…";onTriggered:addDialog.open()}
                    MenuItem{text:"Добавить надпись";enabled:root.duration>0;onTriggered:root.editTextOverlay(-1)}
                    MenuItem{text:"Приглушить на 0,4 с   Ctrl+B";enabled:root.censorEditable;onTriggered:root.addCensor()}
                    MenuItem{text:"Обрезать по времени…";enabled:!!root.selection&&root.canGroupEdit;onTriggered:trimDialog.open()}
                    MenuItem{text:"Разрезать   Ctrl+K";enabled:!!root.selection&&root.canGroupEdit;onTriggered:root.splitSelected()}
                    MenuItem{text:"Извлечь звук";enabled:!!root.selection&&root.selection.track.type==="video"&&root.canGroupEdit;onTriggered:root.extractAudio()}
                    MenuItem{text:"Переместить выше";enabled:root.canGroupEdit;onTriggered:root.moveSelected(-1)}
                    MenuItem{text:"Переместить ниже";enabled:root.canGroupEdit;onTriggered:root.moveSelected(1)}
                    MenuItem{text:"Дублировать   Ctrl+D";enabled:root.canGroupEdit;onTriggered:root.duplicateSelected()}
                    MenuItem{text:"Выделить все   Ctrl+A";onTriggered:root.selectAll()}
                    MenuItem{text:"Копировать   Ctrl+C";enabled:root.selectedRows.length>0;onTriggered:root.copySelection()}
                    MenuItem{text:"Вставить   Ctrl+V";enabled:root.canPaste;onTriggered:root.pasteSelection()}
                    MenuItem{text:"Удалить выбранное   Del";enabled:root.canGroupEdit;onTriggered:root.deleteSelection()}
                }
            }
            Item{Layout.fillWidth:true}
            Rectangle{
                id:contextBar
                visible:!!root.waitingSource||(!root.exportToken&&!root.finishedJob&&!root.failedExport&&(root.contextOpen&&!!root.selection||root.lastJoin>=0))
                Layout.preferredWidth:Math.min(Math.max(198,root.width-(root.width>1199?755:root.width>1099?694:566)),488)
                Layout.preferredHeight:36;radius:8
                color:Theme.color("raised",backend.lightTheme);border.color:Theme.color("borderStrong",backend.lightTheme)
                onVisibleChanged:if(visible)contextAppear.restart()
                NumberAnimation{id:contextAppear;target:contextBar;property:"opacity";from:.35;to:1;duration:110}
                RowLayout{
                    anchors.fill:parent;anchors.margins:3;spacing:2
                StudioLabel{visible:root.width>1230&&!root.waitingSource&&root.lastJoin<0;Layout.fillWidth:true;Layout.leftMargin:6;font.pixelSize:11;elide:Text.ElideMiddle;text:root.waitingSource?"В медиатеке   ·   "+root.waitingSource.name:root.selection?root.selection.clip.title+"    ·    "+(root.selection.clip.source_out-root.selection.clip.source_in).toFixed(2)+" с":root.message}
                StudioButton{visible:!!root.waitingSource;text:"Добавить в конец";help:root.waitingSource?root.waitingSource.name:"";onClicked:root.appendWaiting()}
                StudioButton{objectName:"reviewJoin";visible:root.lastJoin>=0;text:"Посмотреть стык";primary:true;onClicked:root.playJoin(root.lastJoin)}
                StudioButton{visible:!!root.selection&&!root.waitingSource;text:"Обрезать";glyph:"crop";iconOnly:root.width<1300;quiet:true;help:"Точные границы исходного клипа";enabled:root.canGroupEdit;onClicked:trimDialog.open()}
                StudioButton{visible:!!root.selection&&!root.waitingSource&&root.lastJoin<0;text:"Звук";glyph:"audio";iconOnly:true;quiet:true;onClicked:root.inspectClip(2)}
                StudioButton{visible:!!root.selection&&!root.waitingSource;text:"Приглушить";glyph:"audio";quiet:true;iconOnly:root.width<1150||root.lastJoin>=0;help:"Приглушить 0,4 с возле курсора · Ctrl+B";enabled:root.censorEditable;onClicked:root.addCensor()}
                StudioButton{visible:!!root.selection&&!root.waitingSource;text:"Удалить клип";iconOnly:true;glyph:"trash";quiet:true;enabled:root.canGroupEdit;onClicked:root.deleteSelection()}
                StudioButton{visible:!root.waitingSource&&root.width>1110&&root.lastJoin<0;text:"+ Текст";iconOnly:true;glyph:"text";quiet:true;onClicked:root.editTextOverlay(-1)}
                StudioButton{text:"Закрыть";iconOnly:true;glyph:"close";quiet:true;help:"Закрыть панель · Esc";onClicked:{root.contextOpen=false;root.waitingSource=null;root.lastJoin=-1}}
            }
            }
            Item{Layout.fillWidth:true}
            StudioCombo {Layout.preferredWidth:86;model:["9:16","16:9","1:1"];currentIndex:model.indexOf(root.aspect);onActivated:{root.checkpoint();root.aspect=currentText}}
            StudioButton {text:"−";glyph:"";help:"Отдалить шкалу · Ctrl и колесо";onClicked:root.zoomAt(root.pixelsPerSecond/1.35,scroll.availableWidth/2)}
            StudioScrub{Accessible.name:"Масштаб шкалы";visible:root.width>1100;from:.02;to:160;value:root.pixelsPerSecond;Layout.preferredWidth:85;onMoved:root.zoomAt(value,scroll.availableWidth/2)}
            StudioButton {text:"+";glyph:"";help:"Приблизить шкалу · Ctrl и колесо";onClicked:root.zoomAt(root.pixelsPerSecond*1.35,scroll.availableWidth/2)}
            StudioButton {text:"Вписать";glyph:"focus";iconOnly:true;help:"Вписать весь монтаж в ширину шкалы";onClicked:root.fitTime()}
        }
        Rectangle{
            id:rangeBubble
            visible:root.marking
            readonly property real midpoint:125+(root.completeRange?(root.rangeStart+root.rangeEnd)/2:root.cursor)*root.pixelsPerSecond-scroll.contentItem.contentX
            Layout.preferredWidth:Math.min(root.width-12,844)
            Layout.leftMargin:Math.max(0,Math.min(root.width-width-10,midpoint-width/2))
            Layout.preferredHeight:37;radius:8
            color:Theme.color("selected",backend.lightTheme);border.color:Theme.color("accent",backend.lightTheme)
            RowLayout{
                anchors.fill:parent;anchors.margins:3;spacing:4
                StudioLabel{text:"С"}
                StudioField {id:fromMark;objectName:"rangeFrom";Layout.preferredWidth:94;Layout.preferredHeight:29;placeholderText:"Начало";selectByMouse:true
                    Binding on text {when:!fromMark.activeFocus;value:root.markA<0?"":EditRange.stamp(root.markA)}
                    onEditingFinished:if(root.marking&&text.trim()!=="")root.markPoint(true,EditRange.seconds(text))
                    onTextEdited:{let t=EditRange.seconds(text);root.markA=Number.isFinite(t)&&t<=root.duration+.001?root.frame(t):-1}
                    onAccepted:root.forceActiveFocus()
                    Keys.onEscapePressed:{root.forceActiveFocus();root.cancelGesture()}}
                StudioButton {text:"Начало";glyph:"";help:"Запомнить позицию курсора · I";onClicked:root.markPoint(true,root.cursor)}
                StudioLabel{text:"по"}
                StudioField {id:toMark;objectName:"rangeTo";Layout.preferredWidth:94;Layout.preferredHeight:29;placeholderText:"Конец";selectByMouse:true
                    Binding on text {when:!toMark.activeFocus;value:root.markB<0?"":EditRange.stamp(root.markB)}
                    onEditingFinished:if(root.marking&&text.trim()!=="")root.markPoint(false,EditRange.seconds(text))
                    onTextEdited:{let t=EditRange.seconds(text);root.markB=Number.isFinite(t)&&t<=root.duration+.001?root.frame(t):-1}
                    onAccepted:root.forceActiveFocus()
                    Keys.onEscapePressed:{root.forceActiveFocus();root.cancelGesture()}}
                StudioButton {text:"Конец";glyph:"";help:"Запомнить позицию курсора · O";onClicked:root.markPoint(false,root.cursor)}
                StudioCombo {objectName:"gapChoice";Layout.preferredWidth:146;Layout.preferredHeight:29;model:["Соединить","Оставить паузу"];currentIndex:root.closeGap?0:1;onActivated:root.closeGap=currentIndex===0}
                StudioLabel{Layout.fillWidth:true;elide:Text.ElideRight;text:root.rangePlan.error?"":("Итог  "+EditRange.stamp(root.rangePlan.duration))}
                StudioButton {objectName:"applyRange";text:"Убрать";glyph:"";primary:true;enabled:!root.rangePlan.error;help:"Удалить участок · Shift+Delete";onClicked:root.applyRange()}
                StudioButton {text:"×";glyph:"";help:"Снять выделение · Esc";onClicked:root.clearMarks()}
            }
        }
        StudioDialog{id:addDialog;title:"Добавить в монтаж"
            ColumnLayout{width:380
                StudioCombo {id:media;Layout.fillWidth:true;model:backend.sources.filter(s=>s.local_path&&s.duration>0);textRole:"name";valueRole:"id"}
                RowLayout{
                    StudioButton {text:"+ Видео";enabled:!!media.currentValue;onClicked:{root.addSource(root.source(media.currentValue),false);addDialog.close()}}
                    StudioButton {text:"+ Звук";enabled:!!media.currentValue;onClicked:{root.addSource(root.source(media.currentValue),true);addDialog.close()}}
                    StudioButton {text:"Закрыть";onClicked:addDialog.close()}
                }
            }
        }
        StudioDialog{id:trimDialog;title:"Обрезать клип"
            onOpened:if(root.selection){inField.text=root.selection.clip.source_in.toFixed(3);outField.text=root.selection.clip.source_out.toFixed(3)}
            ColumnLayout{width:345
                StudioLabel{text:"Границы в исходном файле, с"}
                RowLayout{
                    StudioField{id:inField;Layout.fillWidth:true;placeholderText:"Начало"}
                    StudioField{id:outField;Layout.fillWidth:true;placeholderText:"Конец"}
                }
                StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.message}
                RowLayout{
                    StudioButton{text:"Отмена";onClicked:trimDialog.close()}
                    StudioButton{text:"Применить";primary:true;enabled:!!root.selection&&root.canGroupEdit;onClicked:{
                        let x=root.selection,a=EditRange.seconds(inField.text),b=EditRange.seconds(outField.text)
                        if(!Number.isFinite(a+b)||b<=a){root.message="Укажите начало и конец в секундах.";return}
                        root.message="";root.updateClip(x.track.id,x.clip.id,x.clip.timeline_start,a,b)
                        if(!root.message)trimDialog.close()
                    }}
                }
            }
        }
        RowLayout{
            visible:!!root.exportToken||!!root.finishedJob||!!root.failedExport;Layout.fillWidth:true
            StudioLabel{Layout.fillWidth:true;elide:Text.ElideRight;text:root.failedExport||(root.finishedJob?"Видео сохранено  ·  "+root.outputName(root.finishedJob):root.currentExport?(root.currentExport.message||"В очереди")+"  "+Math.round(root.currentExport.progress||0)+"%":"Отправляю в очередь…")}
            ProgressBar{visible:!!root.exportToken;from:0;to:100;indeterminate:!root.currentExport||root.currentExport.status==="queued";value:root.currentExport?Number(root.currentExport.progress||0):0}
            StudioButton{objectName:"cancelRender";text:"Отменить экспорт";visible:!!root.exportJob;onClicked:backend.cancel(root.exportJob)}
            StudioButton{visible:!!root.failedExport;text:"Проверить настройки";onClicked:root.openExport()}
            StudioButton{objectName:"openMovie";visible:!!root.finishedJob;text:"Открыть видео";primary:true;onClicked:root.openMovie()}
            StudioButton{visible:!!root.finishedJob;text:"Показать в папке";onClicked:backend.openFolder("job",root.finishedJob)}
            StudioButton{visible:!root.exportToken;text:"×";glyph:"";help:"Скрыть результат";onClicked:{root.finishedJob="";root.failedExport=""}}
        }
        ScrollView {
            id: scroll
            Layout.fillWidth:true;Layout.fillHeight:true;clip:true
            contentWidth: Math.max(availableWidth,125+(Math.max(root.duration+5,30))*root.pixelsPerSecond)
            contentHeight: 27+(root.tracks.length+(root.captionLaneVisible?1:0)+(root.textLaneVisible?1:0)+(root.censorLaneVisible?1:0))*48
            WheelHandler{target:null;acceptedModifiers:Qt.ControlModifier;onWheel:event=>{root.zoomAt(root.pixelsPerSecond*(event.angleDelta.y>0?1.18:1/1.18),point.position.x);event.accepted=true}}
            Item {
                id:timelineCanvas
                width:scroll.contentWidth;height:scroll.contentHeight
                Rectangle {
                    Repeater{
                        model:Math.min(800,Math.ceil(parent.width*5/(root.pixelsPerSecond*root.rulerStep)))
                        delegate:Rectangle{required property int index;x:index*root.rulerStep*root.pixelsPerSecond/5;y:parent.height-height;width:1;height:index%5===0?8:4;color:Theme.color("borderStrong",backend.lightTheme)}
                    }
                    x:125;width:parent.width-125;height:25;color:Theme.color("raised",backend.lightTheme)
                    Repeater {
                        model:Math.min(2000,Math.ceil(parent.width/(root.pixelsPerSecond*(root.rulerStep))))
                        delegate:StudioLabel {
                            required property int index
                        property int step:root.rulerStep
                            x:index*step*root.pixelsPerSecond+2;y:3;text:root.rulerTime(index*step);font.pixelSize:11;color:(Theme.color("muted",backend.lightTheme))
                        }
                    }
                    MouseArea {
                        objectName:"timeRuler";anchors.fill:parent;preventStealing:true;cursorShape:Qt.CrossCursor
                        property real origin:0
                        property bool dragged:false
                        property int epoch:0
                        onPressed:mouse=>{
                            root.forceActiveFocus();root.pauseRequested();root.showProject()
                            origin=mouse.x;dragged=false;epoch=root.gestureEpoch;root.gestureStart=root.cursor
                            root.seek(Math.min(root.duration,origin/root.pixelsPerSecond))
                        }
                        onPositionChanged:mouse=>{
                            if(!pressed||epoch!==root.gestureEpoch||Math.abs(mouse.x-origin)<4)return
                            if(!dragged){root.markPoint(true,Math.min(root.duration,origin/root.pixelsPerSecond));dragged=true}
                            root.markPoint(false,Math.max(0,Math.min(root.duration,mouse.x/root.pixelsPerSecond)))
                        }
                        onReleased:{if(root.marking&&!dragged&&epoch===root.gestureEpoch){if(root.completeRange){root.markA=-1;root.markB=-1}root.markPoint(root.markA<0,root.cursor)};root.gestureStart=-1}
                        onCanceled:root.gestureStart=-1
                    }
                }
                Repeater {
                    model:root.tracks
                    delegate:Item {
                        id: row
                        required property int index
                        required property var modelData
                        x:0;y:27+index*48;width:parent.width;height:46
                        Rectangle {
                            width:123;height:46;color:root.activeTrack===row.modelData.id?Theme.color("selected",backend.lightTheme):Theme.color("panel",backend.lightTheme);radius:4
                            MouseArea{anchors.fill:parent;acceptedButtons:Qt.LeftButton|Qt.RightButton;onClicked:mouse=>{root.activeTrack=row.modelData.id;if(mouse.button===Qt.RightButton){root.menuTrack=row.modelData.id;trackMenu.popup()}}}
                            Column {
                                anchors.fill:parent;anchors.margins:4
                                StudioLabel{text:row.modelData.name;font.pixelSize:11}
                                Row {
                                    spacing:3
                                    StudioButton {text:row.modelData.muted?"M*":"M";width:32;leftPadding:1;rightPadding:1;glyph:"";help:"Отключить или включить дорожку";checked:!!row.modelData.muted;height:23;onClicked:root.toggleTrack(row.modelData.id,"muted")}
                                    StudioButton {text:row.modelData.solo?"S*":"S";width:32;leftPadding:1;rightPadding:1;glyph:"";help:"Слушать или смотреть только эту дорожку";checked:!!row.modelData.solo;height:23;onClicked:root.toggleTrack(row.modelData.id,"solo")}
                                    StudioButton {text:row.modelData.locked?"L*":"L";width:32;leftPadding:1;rightPadding:1;glyph:"";help:"Заблокировать дорожку от правок";checked:!!row.modelData.locked;height:23;onClicked:root.toggleTrack(row.modelData.id,"locked")}
                                }
                            }
                        }
                        Rectangle {
                            id: lane
                            x:125;width:parent.width-125;height:46;color:(Theme.color("panel",backend.lightTheme));radius:3
                            StudioLabel{anchors.left:parent.left;anchors.leftMargin:8;anchors.verticalCenter:parent.verticalCenter;visible:row.modelData.clips.length===0;text:row.modelData.type==="effects"?"Добавьте общую маску":"Выберите материал и добавьте на дорожку";font.pixelSize:11;color:(backend.lightTheme ? "#627088" : "#8994a4")}
                            DropArea{anchors.fill:parent;enabled:!row.modelData.locked&&row.modelData.type!=="effects";onDropped:function(drop){let id=drop.getDataAsString("application/x-clipper-source-id");let s=root.source(id);if(!s)return;root.addSegment(s,0,Math.min(s.duration,s.kind==="editor_image"?5:14400),row.modelData.type==="audio",root.snapTime(drop.x/root.pixelsPerSecond,""),row.modelData.id);drop.acceptProposedAction()}}
                            MouseArea{anchors.fill:parent;onClicked:mouse=>{root.forceActiveFocus();root.selectOnly("");root.activeTrack=row.modelData.id;root.seek(mouse.x/root.pixelsPerSecond)}}
                            Repeater {
                                model:row.modelData.clips
                                delegate:Rectangle {
                                    id:clipBox
                                    required property var modelData
                                    property real offset:0
                                    property real trimLeft:0
                                    property real trimRight:0
                                    x:modelData.timeline_start*root.pixelsPerSecond+offset+trimLeft+(root.selectionIds.length>1&&root.selectionIds.includes(modelData.id)?root.groupDragOffset:0)
                                    width:Math.max(3,(modelData.source_out-modelData.source_in)*root.pixelsPerSecond-trimLeft+trimRight)
                                    height:40;y:3;radius:4;clip:true
                                    color:row.modelData.type==="audio"?Qt.darker(Theme.trackColor(row.modelData.type,row.index,backend.lightTheme),backend.lightTheme?1.55:2.55):Theme.trackColor(row.modelData.type,row.index,backend.lightTheme)
                                    border.color:root.selectionIds.includes(modelData.id)?Theme.color("accent",backend.lightTheme):Theme.color("borderStrong",backend.lightTheme);border.width:root.selectionIds.includes(modelData.id)?2:1
                                    HoverHandler{id:clipHover}
                                    Behavior on border.color{ColorAnimation{duration:130}}
                                    ClipVisual{
                                        anchors.fill:parent;anchors.margins:2
                                        sourceId:clipBox.modelData.source_id
                                        fromSeconds:clipBox.modelData.source_in;toSeconds:clipBox.modelData.source_out
                                        video:row.modelData.type==="video"
                                        audio:row.modelData.type==="audio"&&!!(root.source(sourceId)||{}).audio
                                        active:root.visualActive&&125+clipBox.x+clipBox.width>=scroll.contentItem.contentX-84&&125+clipBox.x<=scroll.contentItem.contentX+scroll.availableWidth+84&&row.y+row.height>=scroll.contentItem.contentY&&row.y<=scroll.contentItem.contentY+scroll.availableHeight
                                        viewportLeft:scroll.contentItem.contentX-125-clipBox.x-84
                                        viewportRight:scroll.contentItem.contentX+scroll.availableWidth-125-clipBox.x+84
                                        showWaveform:root.showWaveforms
                                        showThumbnail:root.showThumbnails
                                    }
                                    Rectangle{
                                        x:9;y:3;height:15;radius:3;color:"#be0c1123"
                                        width:Math.max(0,Math.min(clipBox.width-18,clipLabel.implicitWidth+10))
                                        visible:width>20
                                        StudioLabel{id:clipLabel;anchors.centerIn:parent;width:parent.width-8;text:(clipBox.modelData.title||"Клип")+"  ·  "+(clipBox.modelData.source_out-clipBox.modelData.source_in).toFixed(2)+" с";elide:Text.ElideRight;font.pixelSize:10;color:"white"}
                                    }
                                    MouseArea {
                                        anchors.fill:parent;acceptedButtons:Qt.LeftButton;preventStealing:true;cursorShape:row.modelData.locked?Qt.ArrowCursor:Qt.OpenHandCursor
                                        property real startGlobal:0
                                        property real startY:0
                                        property bool modifierClick:false
                            property int epoch:0
                                        onPressed:mouse=>{root.forceActiveFocus();root.showProject();root.contextOpen=true;epoch=root.gestureEpoch;root.gestureStart=root.cursor;root.pauseRequested();modifierClick=!!(mouse.modifiers&(Qt.ControlModifier|Qt.ShiftModifier));if(modifierClick||!root.selectionIds.includes(clipBox.modelData.id))root.selectClip(row.modelData.id,clipBox.modelData.id,mouse.modifiers);else {root.selected=clipBox.modelData.id;root.activeTrack=row.modelData.id}startGlobal=mapToItem(lane,mouse.x,mouse.y).x;startY=mapToItem(timelineCanvas,mouse.x,mouse.y).y}
                                        onPositionChanged:mouse=>{if(!pressed||epoch!==root.gestureEpoch||modifierClick||!root.canGroupEdit)return;let dx=mapToItem(lane,mouse.x,mouse.y).x-startGlobal;if(root.selectionIds.length>1){root.groupDragOffset=dx;root.groupTrackShift=root.trackShiftFor(mapToItem(timelineCanvas,mouse.x,mouse.y).y,row.modelData.id)}else {clipBox.offset=dx;if(Math.abs(dx)>2)root.gestureFrame(clipBox.modelData,'move',dx/root.pixelsPerSecond)}}
                                        onReleased:mouse=>{
                                if(epoch!==root.gestureEpoch){clipBox.offset=0;root.groupDragOffset=0;root.groupTrackShift=0;return}
                                root.endGesture()
                                if(modifierClick)return
                                            let c=clipBox.modelData,dx=root.selectionIds.length>1?root.groupDragOffset:clipBox.offset;let y=mapToItem(timelineCanvas,mouse.x,mouse.y).y,dy=y-startY,target=root.destinationTrack(y,row.modelData.type);clipBox.offset=0;root.groupDragOffset=0
                                            if(root.selectionIds.length>1){let shift=root.trackShiftFor(y,row.modelData.id);root.groupTrackShift=0;if(Math.abs(dx)>2||shift)root.moveGroup(dx/root.pixelsPerSecond,shift);return}
                                            if(row.modelData.locked)return
                                            if(Math.abs(dx)>2||Math.abs(dy)>12){if(target)root.updateClip(row.modelData.id,c.id,root.snapTime(c.timeline_start+dx/root.pixelsPerSecond,c.id),c.source_in,c.source_out,target);else root.message="Выберите незаблокированную дорожку того же типа."}
                                else {root.cursor=root.frame(Math.min(root.endOf(c)-1/root.fpsValue,c.timeline_start+Math.max(0,mouse.x/root.pixelsPerSecond)));root.previewRequested(c.source_id,c.title,c.source_in+root.cursor-c.timeline_start)}
                                        }
                                        onCanceled:{root.endGesture();clipBox.offset=0;root.groupDragOffset=0;root.groupTrackShift=0}
                                    }
                                    MouseArea{anchors.fill:parent;acceptedButtons:Qt.RightButton;onClicked:{if(!root.selectionIds.includes(clipBox.modelData.id))root.selectOnly(clipBox.modelData.id);else root.selected=clipBox.modelData.id;root.activeTrack=row.modelData.id;clipMenu.popup()}}
                                    Repeater{model:["left","right"];delegate:Rectangle{id:edgeHandle;required property string modelData;visible:clipBox.width>=16&&!row.modelData.locked&&root.selectionIds.length<=1;width:8;height:clipBox.height;x:modelData==="left"?0:clipBox.width-width;color:edgeDrag.containsMouse||edgeDrag.pressed?"#ffe0aa":root.selectionIds.includes(clipBox.modelData.id)?Theme.color("accent",backend.lightTheme):clipHover.hovered?"#99ffffff":"#33ffffff";z:4;radius:2
                                        Rectangle{anchors.centerIn:parent;width:2;height:13;radius:1;color:"#322852"}
                                        MouseArea{id:edgeDrag;anchors.fill:parent;hoverEnabled:true;preventStealing:true;cursorShape:Qt.SizeHorCursor;property real origin:0;property int epoch:0;onPressed:mouse=>{root.forceActiveFocus();epoch=root.gestureEpoch;root.gestureStart=root.cursor;root.pauseRequested();root.selected=clipBox.modelData.id;root.activeTrack=row.modelData.id;origin=mapToItem(lane,mouse.x,mouse.y).x}
                                            onPositionChanged:mouse=>{
                                                if(!pressed||epoch!==root.gestureEpoch)return
                                                let d=mapToItem(lane,mouse.x,mouse.y).x-origin
                                                let applied=root.gestureFrame(clipBox.modelData,edgeHandle.modelData,d/root.pixelsPerSecond)
                                                if(!Number.isFinite(applied))applied=d/root.pixelsPerSecond
                                                if(edgeHandle.modelData==="left")clipBox.trimLeft=applied*root.pixelsPerSecond
                                                else clipBox.trimRight=applied*root.pixelsPerSecond
                                            }
                                            onReleased:{let d=(edgeHandle.modelData==="left"?clipBox.trimLeft:clipBox.trimRight)/root.pixelsPerSecond;clipBox.trimLeft=0;clipBox.trimRight=0;root.endGesture();if(epoch===root.gestureEpoch&&Math.abs(d)>0.001)root.trimClip(row.modelData.id,clipBox.modelData.id,edgeHandle.modelData,d)}
                                            onCanceled:{root.endGesture();clipBox.trimLeft=0;clipBox.trimRight=0}
                                        }
                                    }}
                                }
                            }
                        }
                    }
                }
                Item{id:captionLane;visible:root.captionLaneVisible;x:0;y:27+root.tracks.length*48;width:parent.width;height:46
                    Rectangle{width:123;height:46;radius:4;color:Theme.color("raised",backend.lightTheme);border.color:Theme.color("subtitleTrack",backend.lightTheme)
                        Column{anchors.fill:parent;anchors.margins:4;spacing:0
                            StudioLabel{text:"Субтитры · "+(root.subtitles.cues||[]).length;font.pixelSize:11;font.bold:true}
                            StudioLabel{text:"Двойной клик: правка";font.pixelSize:10;color:Theme.color("muted",backend.lightTheme)}
                        }
                    }
                    Rectangle{id:captionBody;x:125;width:parent.width-125;height:46;radius:3;color:Theme.color("surface",backend.lightTheme);clip:true
                        MouseArea{anchors.fill:parent;onClicked:mouse=>{root.selectOnly("");root.pauseRequested();root.cursor=root.frame(Math.min(root.duration,Math.max(0,mouse.x/root.pixelsPerSecond))) }}
                        Repeater{model:root.subtitles.cues||[]
                            delegate:Rectangle{id:cueSpan;required property var modelData;required property int index;property real dragOffset:0
                                x:modelData.start*root.pixelsPerSecond+dragOffset;y:5;height:36;width:Math.max(6,(modelData.end-modelData.start)*root.pixelsPerSecond);radius:3
                                color:"#8a6a2c";border.color:root.selectedCue===index?Theme.color("accent",backend.lightTheme):"#c39a4c";border.width:root.selectedCue===index?2:1
                                StudioLabel{anchors.fill:parent;anchors.margins:3;text:cueSpan.modelData.text;elide:Text.ElideRight;font.pixelSize:10;color:"white"}
                                MouseArea{id:cueMouse;anchors.fill:parent;hoverEnabled:true;preventStealing:true;cursorShape:Qt.OpenHandCursor;property real origin:0
                                    onPressed:mouse=>{root.selectCue(cueSpan.index);origin=mapToItem(captionBody,mouse.x,mouse.y).x}
                                    onPositionChanged:mouse=>{if(pressed)cueSpan.dragOffset=Math.max(-cueSpan.modelData.start*root.pixelsPerSecond,Math.min((root.duration-cueSpan.modelData.end)*root.pixelsPerSecond,mapToItem(captionBody,mouse.x,mouse.y).x-origin))}
                                    onReleased:{let dx=cueSpan.dragOffset;cueSpan.dragOffset=0;if(Math.abs(dx)>2){let shift=dx/root.pixelsPerSecond;root.setCue(cueSpan.index,{start:root.frame(cueSpan.modelData.start+shift),end:root.frame(cueSpan.modelData.end+shift),text:cueSpan.modelData.text})}}
                                    onCanceled:cueSpan.dragOffset=0
                                    onDoubleClicked:root.editCueDialog(cueSpan.index)
                                }
                                ToolTip.visible:cueMouse.containsMouse&&!cueMouse.pressed;ToolTip.delay:350;ToolTip.text:cueSpan.modelData.start.toFixed(2)+"–"+cueSpan.modelData.end.toFixed(2)+" с · "+cueSpan.modelData.text
                            }
                        }
                    }
                }
                Item{id:textLane;visible:root.textLaneVisible;x:0;y:27+(root.tracks.length+(root.captionLaneVisible?1:0))*48;width:parent.width;height:46
                    Rectangle{width:123;height:46;radius:4;color:"#315967"
                        Column{anchors.fill:parent;anchors.margins:4;spacing:0
                            StudioLabel{text:"Текст · "+root.textOverlays.length;font.pixelSize:11;font.bold:true;color:"white"}
                            StudioLabel{text:"Двойной клик: правка";font.pixelSize:10;color:Theme.color("muted",backend.lightTheme)}
                        }
                    }
                    Rectangle{id:textTrackBody;x:125;width:parent.width-125;height:46;radius:3;color:Theme.color("surface",backend.lightTheme);clip:true
                        MouseArea{anchors.fill:parent;onClicked:mouse=>{root.selectOnly("");root.pauseRequested();root.cursor=root.frame(Math.min(root.duration,Math.max(0,mouse.x/root.pixelsPerSecond))) }}
                        Repeater{model:root.textOverlays
                            delegate:Rectangle{id:textSpan;required property var modelData;required property int index;property real dragOffset:0
                                x:modelData.start*root.pixelsPerSecond+dragOffset;y:5;height:36;width:Math.max(6,(modelData.end-modelData.start)*root.pixelsPerSecond);radius:3
                                color:"#315967";border.color:root.selectedTextOverlay===index?Theme.color("accent",backend.lightTheme):"#5d8795";border.width:root.selectedTextOverlay===index?2:1
                                StudioLabel{anchors.fill:parent;anchors.margins:3;text:textSpan.modelData.text;elide:Text.ElideRight;font.pixelSize:10;color:"white"}
                                MouseArea{id:textMouse;anchors.fill:parent;hoverEnabled:true;preventStealing:true;cursorShape:Qt.OpenHandCursor;property real origin:0
                                    onPressed:mouse=>{root.selectTextOverlay(textSpan.index);origin=mapToItem(textTrackBody,mouse.x,mouse.y).x}
                                    onPositionChanged:mouse=>{if(pressed)textSpan.dragOffset=Math.max(-textSpan.modelData.start*root.pixelsPerSecond,Math.min((root.duration-textSpan.modelData.end)*root.pixelsPerSecond,mapToItem(textTrackBody,mouse.x,mouse.y).x-origin))}
                                    onReleased:{let dx=textSpan.dragOffset;textSpan.dragOffset=0;if(Math.abs(dx)>2)root.moveTextOverlay(textSpan.index,dx/root.pixelsPerSecond)}
                                    onCanceled:textSpan.dragOffset=0
                                    onDoubleClicked:root.editTextOverlay(textSpan.index)
                                }
                                ToolTip.visible:textMouse.containsMouse&&!textMouse.pressed;ToolTip.delay:350;ToolTip.text:textSpan.modelData.start.toFixed(2)+"–"+textSpan.modelData.end.toFixed(2)+" с · "+textSpan.modelData.text
                            }
                        }
                    }
                }
                Item{id:censorLane;visible:root.censorLaneVisible;x:0;y:27+(root.tracks.length+(root.captionLaneVisible?1:0)+(root.textLaneVisible?1:0))*48;width:parent.width;height:46
                    Rectangle{width:123;height:46;radius:4;color:Theme.color("raised",backend.lightTheme);border.color:Theme.trackColor("censor",0,backend.lightTheme)
                        Column{anchors.fill:parent;anchors.margins:4;spacing:0
                            StudioLabel{text:"Приглушение · "+root.censorRanges.length;font.pixelSize:11;font.bold:true}
                            StudioButton{text:"0,4 с";glyph:"audio";height:23;width:105;enabled:root.censorEditable;help:"Приглушить исходный звук на 0,4 с · Ctrl+B";onClicked:root.addCensor()}
                        }
                    }
                    Rectangle{id:censorBody;x:125;width:parent.width-125;height:46;radius:3;color:Theme.color("surface",backend.lightTheme);clip:true
                        MouseArea{anchors.fill:parent;onClicked:mouse=>{root.forceActiveFocus();root.selectOnly("");root.pauseRequested();root.cursor=root.frame(Math.min(root.duration,Math.max(0,mouse.x/root.pixelsPerSecond)));root.censorPreviewRequested()}}
                        Repeater{model:root.censorRanges
                            delegate:Rectangle{id:span;required property var modelData;required property int index
                                property real dragOffset:0
                                x:modelData.start*root.pixelsPerSecond+dragOffset;y:5;height:36;width:Math.max(6,(modelData.end-modelData.start)*root.pixelsPerSecond);radius:3
                                color:Theme.trackColor("censor",0,backend.lightTheme);border.color:root.selectedCensor===index?Theme.color("accent",backend.lightTheme):Theme.color("borderStrong",backend.lightTheme);border.width:root.selectedCensor===index?2:1
                                StudioLabel{anchors.centerIn:parent;visible:span.width>34;text:"Пик";font.pixelSize:10;color:"white"}
                                MouseArea{id:spanMouse;anchors.fill:parent;hoverEnabled:true;acceptedButtons:Qt.LeftButton|Qt.RightButton;cursorShape:root.censorEditable?Qt.OpenHandCursor:Qt.ArrowCursor;property real origin:0
                                    onPressed:mouse=>{root.forceActiveFocus();root.selectCensor(span.index);origin=mapToItem(censorBody,mouse.x,mouse.y).x;if(mouse.button===Qt.RightButton)censorMenu.popup()}
                                    onPositionChanged:mouse=>{if(pressed&&pressedButtons===Qt.LeftButton&&root.censorEditable)span.dragOffset=Math.max(-span.modelData.start*root.pixelsPerSecond,Math.min((root.duration-span.modelData.end)*root.pixelsPerSecond,mapToItem(censorBody,mouse.x,mouse.y).x-origin))}
                                    onReleased:mouse=>{let dx=span.dragOffset;span.dragOffset=0;if(mouse.button===Qt.LeftButton&&Math.abs(dx)>2){let length=span.modelData.end-span.modelData.start,center=(span.modelData.start+span.modelData.end)/2+dx/root.pixelsPerSecond;root.editCensor(span.index,PreviewMath.censorBounds(center,root.duration,length))}}
                                    onCanceled:span.dragOffset=0
                                    onDoubleClicked:mouse=>{if(mouse.button===Qt.LeftButton)root.editCensorDialog(span.index)}
                                }
                                ToolTip.visible:spanMouse.containsMouse&&!spanMouse.pressed;ToolTip.delay:350;ToolTip.text:span.modelData.start.toFixed(3)+"–"+span.modelData.end.toFixed(3)+" с · Двойной клик: границы"
                            }
                        }
                    }
                }
                Rectangle{visible:root.marking&&root.completeRange;x:125+Math.max(0,root.rangeStart)*root.pixelsPerSecond;y:0;z:8;width:Math.max(0,root.rangeEnd-root.rangeStart)*root.pixelsPerSecond;height:parent.height;color:"#51a391ff";border.color:"#c6b6ff";border.width:2}
                Rectangle{x:125+root.cursor*root.pixelsPerSecond;y:0;width:1;height:parent.height;color:backend.lightTheme?"#bc4433":"#ffb697";z:10;Rectangle{anchors.horizontalCenter:parent.horizontalCenter;width:9;height:8;radius:2;color:parent.color}}
            }
        }
        Rectangle{
            parent:root;z:30;visible:!!root.gestureHint
            x:Math.max(8,Math.min(root.width-width-8,130+root.gestureAt*root.pixelsPerSecond-scroll.contentItem.contentX-width/2))
            y:scroll.y-38;radius:7;color:"#242031";border.color:"#baaaff"
            width:dragLabel.implicitWidth+22;height:34
            StudioLabel{id:dragLabel;anchors.centerIn:parent;color:"#ffffff";font.pixelSize:12
                text:root.gestureHint.split("   ·   Esc")[0]+"     "+(root.gestureDelta>=0?"+":"")+Math.round(root.gestureDelta*root.fpsValue)+" кадр.   ·   Esc"}
        }
        RowLayout{Layout.fillWidth:true;visible:root.selectedCensor>=0&&root.selectedCensor<root.censorRanges.length
            StudioLabel{Layout.fillWidth:true;text:root.selectedCensor>=0&&root.censorRanges[root.selectedCensor]?"Цензура: "+root.censorRanges[root.selectedCensor].start.toFixed(3)+"–"+root.censorRanges[root.selectedCensor].end.toFixed(3)+" с":""}
            StudioButton{text:"Границы";enabled:root.censorEditable;onClicked:root.editCensorDialog(root.selectedCensor)}StudioButton{text:"Удалить";onClicked:root.removeCensor(root.selectedCensor)}
        }
        RowLayout{Layout.fillWidth:true;visible:root.selectionIds.length>1
            StudioLabel{Layout.fillWidth:true;text:"Выделено: "+root.selectionIds.length+(root.canGroupEdit?" · Перетащите группу по времени или на совместимые дорожки":" · Есть заблокированные дорожки")}
            StudioButton{text:"Снять выделение";onClicked:root.selectOnly("")}
        }
        RowLayout {
            Layout.fillWidth:true
            StudioLabel{Layout.fillWidth:true;text:root.marking?(root.rangePlan.error||((root.lane?root.lane.name:"")+" и связанный звук   ·   "+(root.rangeEnd-root.rangeStart).toFixed(3)+" с   ·   "+(root.closeGap?"Сдвинутся только следующие клипы этой дорожки и их звук":"Другие клипы останутся на месте"))):root.sidecarsStale?"Таймкоды субтитров/цензуры устарели. Отмените правки или удалите эти данные из проекта.":root.message||"Черновой предпросмотр; точные DSP и эффекты при экспорте.";font.pixelSize:11;color:root.sidecarsStale?(Theme.color("warning",backend.lightTheme)):(Theme.color("muted",backend.lightTheme));elide:Text.ElideRight}
            StudioButton {visible:root.sidecarsStale;text:"Убрать субтитры/цензуру";onClicked:clearSidecars.open()}
        }
    }
}
