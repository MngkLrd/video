import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import "PreviewMath.js" as PreviewMath
import "StudioTheme.js" as Theme

Item {
    id: root
    required property var timeline
    property bool frameMode:false
    property bool cameraMode:false
    property bool active: false
    property bool playing: false
    property double playOrigin: 0
    property var inspected:null
    property real edgeTime:0
    function inspectEdge(row,t){
        if(!row||row.track.type!=="video")return
        edgeTime=t
        if(inspected&&inspected.id===row.clip.id)return
        let src=timeline.source(row.clip.source_id)
        if(!src)return
        // Keep the existing decoder even when an edge extends beyond the
        // previous cut or into an empty part of the project.
        inspected={id:row.clip.id,trackId:row.track.id,length:src.duration,
                   clip:Object.assign({},row.clip,{source_in:0,source_out:src.duration,timeline_start:0})}
        collect()
    }
    function endInspection(){
        if(!inspected)return
        inspected=null
        if(active)collect()
    }
    readonly property real ratio: timeline.aspect === "9:16" ? 9/16 : timeline.aspect === "1:1" ? 1 : 16/9
    property var transitions:({incoming:{},hold:{},outgoing:{}})
    function rebuild(){transitions=PreviewMath.transitionPlan(timeline.tracks,timeline.fpsValue,timeline.autoTransitions,id=>timeline.source(id))}
    function stop(){playing=false;backend.stopDsp()}
    function toggle(){
        if(playing){stop();return}
        if(!active||timeline.duration<=0)return
        if(timeline.cursor>=timeline.duration-1/timeline.fpsValue)timeline.cursor=0
        playOrigin=timeline.cursor
        backend.restartPreviewClock()
        playing=true
    }
    property var layerKeys: []
    property var layerData: ({})
    property int activeCount: 0
    property var audioKeys: []
    property var audioData: ({})
    property int audioCount: 0
    property var globalMasks:[]
    function collectAudio() {
        let entries=[],t=timeline.cursor,tracks=timeline.tracks,soloVideoLinks={}
        let soloVideo=tracks.some(x=>x.type==="video"&&x.solo&&!x.muted),soloAudio=tracks.some(x=>x.type==="audio"&&x.solo&&!x.muted)
        if(soloVideo)for(let tr of tracks)if(tr.type==="video"&&tr.solo&&!tr.muted)for(let c of tr.clips)if(c.link_id&&!c.muted)soloVideoLinks[c.link_id]=true
        for(let tr of tracks){
            if(tr.type!=="audio"||tr.muted)continue
            for(let c of tr.clips){
                if((soloVideo||soloAudio)&&!tr.solo&&!(c.link_id&&soloVideoLinks[c.link_id]))continue
                let meta=timeline.source(c.source_id)
                if(!c.muted&&c.audio_enabled!==false&&meta&&meta.audio&&t>=c.timeline_start&&t<timeline.endOf(c))entries.push({clip:c,trackId:tr.id,gain:tr.gain_db||0})
            }
        }
        for(let tr of tracks)if(tr.type==="video"&&!tr.muted&&(!(soloVideo||soloAudio)||tr.solo))for(let c of tr.clips){
            let linked=false
            if(c.link_id)for(let at of tracks)if(at.type==="audio"&&at.clips.some(a=>a.link_id===c.link_id)){linked=true;break}
            let meta=timeline.source(c.source_id)
            if(!linked&&c.audio_enabled!==false&&!c.muted&&meta&&meta.audio&&t>=c.timeline_start&&t<timeline.endOf(c))entries.push({clip:c,trackId:tr.id,gain:tr.gain_db||0})
        }
        audioCount=entries.length
        let keep=entries.slice(0,8),keys=[],data={}
        // Keep the decoder when a hard cut changes the clip on the same source.
        // Overlapping transition layers still receive independent players.
        for(let e of keep){
            let base=e.trackId+"/"+e.clip.source_id,key=base,n=0
            while(data[key])key=base+"/"+(++n)
            keys.push(key);data[key]=e
        }
        if(JSON.stringify(data)!==JSON.stringify(audioData))audioData=data
        if(JSON.stringify(keys)!==JSON.stringify(audioKeys))audioKeys=keys
    }

    function collect() {
        if(inspected){
            let key=inspected.trackId+"/"+inspected.clip.source_id, data={}
            data[key]=inspected
            layerData=data
            if(layerKeys.length!==1||layerKeys[0]!==key)layerKeys=[key]
            globalMasks=[]
            return
        }
        let entries=[],t=timeline.cursor,tracks=timeline.tracks
        let solo=tracks.some(x=>x.type==="video"&&x.solo&&!x.muted)
        for(let track of tracks) {
            if(track.type!=="video"||track.muted||(solo&&!track.solo))continue
            let clips=track.clips.filter(c=>!c.muted).slice().sort((a,b)=>a.timeline_start-b.timeline_start)
            for(let i=0;i<clips.length;i++){
                let c=clips[i],length=Math.max(1,Math.round((c.source_out-c.source_in)*timeline.fpsValue))/timeline.fpsValue,end=c.timeline_start+length,hold=transitions.hold[c.id]||0
                if(t>=c.timeline_start&&t<end+hold)entries.push({clip:c,trackId:track.id,held:t>=end,length:length,incoming:transitions.incoming[c.id]||null,outgoing:transitions.outgoing[c.id]||null})
            }
        }
        let se=tracks.some(x=>x.type==="effects"&&x.solo&&!x.muted),masks=[]
        for(let tr of tracks)if(tr.type==="effects"&&!tr.muted&&(!se||tr.solo))for(let c of tr.clips)if(!c.muted&&t>=c.timeline_start&&t<timeline.endOf(c))masks.push(...(c.masks||[]).filter(m=>m.enabled!==false).map(m=>PreviewMath.maskAt(m,t-c.timeline_start)))
        if(JSON.stringify(masks)!==JSON.stringify(globalMasks))globalMasks=masks
        collectAudio()
        activeCount=entries.length
        let keep=entries.slice(-4),keys=[],data={}
        // Keep the decoder when a hard cut changes the clip on the same source.
        // Overlapping transition layers still receive independent players.
        for(let e of keep){
            let base=e.trackId+"/"+e.clip.source_id,key=base,n=0
            while(data[key])key=base+"/"+(++n)
            keys.push(key);data[key]=e
        }
        if(JSON.stringify(data)!==JSON.stringify(layerData))layerData=data
        if(JSON.stringify(keys)!==JSON.stringify(layerKeys))layerKeys=keys
    }
    onActiveChanged: {if(!active){stop();globalMasks=[];layerKeys=[];layerData={};activeCount=0;audioKeys=[];audioData={};audioCount=0;timeline.resetAudioLevels()}else {rebuild();collect()}}
    Connections {
        target:root.timeline
        function onCursorChanged(){if(root.active)root.collect()}
        function onTracksChanged(){if(root.active){root.stop();root.rebuild();root.collect()}}
        function onAutoTransitionsChanged(){if(root.active){root.stop();root.rebuild();root.collect()}}
        function onProjectFpsChanged(){if(root.active){root.stop();root.rebuild();root.collect()}}
    }
    Timer {
        interval:Math.max(16,Math.floor(1000/root.timeline.fpsValue));repeat:true;running:root.active&&root.playing
        onTriggered:{
            let t=root.playOrigin+backend.previewClockSeconds()
            if(t>=root.timeline.duration){root.timeline.cursor=root.timeline.frame(Math.max(0,root.timeline.duration-1/root.timeline.fpsValue));root.stop()}else root.timeline.cursor=root.timeline.frame(t)
        }
    }
    Repeater {
        model:root.audioKeys
        delegate:AudioLayer {
            required property string modelData
            entry:root.audioData[modelData]||null
            timeline:root.timeline
            clock:root.timeline.cursor
            running:root.active&&root.playing
        }
    }
    Rectangle {
        id:frame;objectName:"monitorFrame"
        anchors.centerIn:parent
        width:Math.min(parent.width,parent.height*root.ratio)
        height:width/root.ratio
        color:"black";clip:true
        Item {id:compositePicture;anchors.fill:parent
        Repeater {
            model:root.layerKeys
            delegate:VideoLayer {
                required property string modelData
                required property int index
                anchors.fill:parent
                z:index
                entry:root.layerData[modelData]||null
                metadata:entry?root.timeline.source(entry.clip.source_id):null
                clock:root.inspected?root.edgeTime:root.timeline.cursor
                projectFps:root.timeline.fpsValue
                running:root.playing
                frameSelected:root.frameMode&&!!entry&&root.timeline.selected===entry.clip.id
                onFrameMoved:(px,py)=>{
                    if(entry&&!cameraLocked)root.timeline.patchClip(entry.clip.id,{position_x:px,position_y:py})
                }
                cameraSelected:!!entry&&root.cameraMode&&root.timeline.selected===entry.clip.id
                cancelEpoch:root.timeline.gestureEpoch
                cameraLocked:!entry||root.timeline.recoveryPending||root.timeline.tracks.some(tr=>tr.locked&&tr.clips.some(c=>c.id===entry.clip.id))
                onCameraPicked:{if(entry){picked();root.timeline.inspectClip(4)}}
                onCameraEdited:properties=>{
                    if(!entry||cameraLocked)return
                    let id=entry.clip.id
                    let cam=Object.assign({},entry.clip.webcam,properties)
                    picked()
                    root.timeline.patchClip(id,{webcam:cam})
                    root.timeline.inspectClip(4)
                }
                onPicked:{
                    if(!entry)return
                    root.stop()
                    let t=root.timeline
                    let tr=t.tracks.find(track=>track.clips.some(c=>c.id===entry.clip.id))
                    if(tr){t.selectOnly(entry.clip.id);t.activeTrack=tr.id;t.contextOpen=true;t.forceActiveFocus()}
                }
            }
        }
        }
        Repeater{
            model:root.globalMasks.slice(0,8)
            delegate:Item{id:maskArea;required property var modelData;x:modelData.x*frame.width;y:modelData.y*frame.height;width:modelData.w*frame.width;height:modelData.h*frame.height;clip:true;z:20
                ShaderEffectSource{id:sample;visible:false;sourceItem:compositePicture;live:true;sourceRect:Qt.rect(maskArea.x,maskArea.y,maskArea.width,maskArea.height);textureSize:Qt.size(Math.max(1,Math.round(maskArea.width/2)),Math.max(1,Math.round(maskArea.height/2)))}
                MultiEffect{anchors.fill:parent;source:sample;visible:maskArea.modelData.effect==="blur";opacity:maskArea.modelData.opacity===undefined?1:maskArea.modelData.opacity;blurEnabled:true;blur:Math.min(1,(maskArea.modelData.strength||18)/32);blurMax:32}
                ShaderEffectSource{anchors.fill:parent;sourceItem:compositePicture;live:true;smooth:false;visible:maskArea.modelData.effect==="pixelate";opacity:maskArea.modelData.opacity===undefined?1:maskArea.modelData.opacity;sourceRect:Qt.rect(maskArea.x,maskArea.y,maskArea.width,maskArea.height);textureSize:Qt.size(Math.max(1,Math.round(maskArea.width/(maskArea.modelData.strength||18))),Math.max(1,Math.round(maskArea.height/(maskArea.modelData.strength||18))))}
                Rectangle{anchors.fill:parent;visible:["solid","tint"].includes(maskArea.modelData.effect);color:maskArea.modelData.color||"#111111";opacity:maskArea.modelData.opacity===undefined?1:maskArea.modelData.opacity;radius:maskArea.modelData.shape==="ellipse"?Math.min(width,height)/2:0}
            }
        }
        CaptionOverlay {anchors.fill:parent;visible:!root.inspected;timeline:root.timeline;z:30}
        Repeater{
            model:root.inspected?[]:(root.timeline.textOverlays||[])
            delegate:TextOverlay{required property var modelData;anchors.fill:parent;overlay:modelData;clock:root.timeline.cursor;z:31}
        }
        StudioLabel {anchors.centerIn:parent;visible:root.layerKeys.length===0;text:"Нет видео на курсоре";color:"#a1a9b5"}
    }
    StudioLabel {
        anchors.top:parent.top;anchors.right:parent.right
        visible:root.activeCount>4||root.audioCount>8
        text:"Лимит предпросмотра: "+Math.min(4,root.activeCount)+"/"+root.activeCount+" видео · "+Math.min(8,root.audioCount)+"/"+root.audioCount+" аудио"
        color:"#e8b17b"
        background:Rectangle{color:"#252930";radius:4}
        padding:6
    }
}
