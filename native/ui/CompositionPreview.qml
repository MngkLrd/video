import QtQuick
import QtQuick.Controls

Item {
    id: root
    required property var timeline
    property bool active: false
    property bool playing: false
    property double lastTick: 0
    property var layerKeys: []
    property var layerData: ({})
    property int activeCount: 0
    property var audioKeys: []
    property var audioData: ({})
    property int audioCount: 0
    function collectAudio() {
        let entries=[],t=timeline.cursor,tracks=timeline.tracks
        let sv=tracks.some(x=>x.type==="video"&&x.solo&&!x.muted),sa=tracks.some(x=>x.type==="audio"&&x.solo&&!x.muted)
        for(let tr of tracks) {
            if(!["video","audio"].includes(tr.type)||tr.muted||((sv||sa)&&!(tr.solo&&(tr.type==="video"?sv:sa))))continue
            for(let c of tr.clips){
                let meta=timeline.source(c.source_id)
                if(!c.muted&&c.audio_enabled!==false&&meta&&meta.audio&&t>=c.timeline_start&&t<timeline.endOf(c))entries.push({clip:c,trackId:tr.id,gain:tr.gain_db||0})
            }
        }
        audioCount=entries.length
        let keep=entries.slice(0,8),keys=keep.map(x=>x.clip.id),data={}
        for(let e of keep)data[e.clip.id]=e
        if(JSON.stringify(data)!==JSON.stringify(audioData))audioData=data
        if(JSON.stringify(keys)!==JSON.stringify(audioKeys))audioKeys=keys
    }
    readonly property real ratio: timeline.aspect==="16:9"?16/9:timeline.aspect==="1:1"?1:9/16
    function stop(){playing=false}
    function toggle(){
        if(playing){stop();return}
        if(timeline.duration<=0)return
        if(timeline.cursor>=timeline.duration)timeline.cursor=0
        lastTick=Date.now();playing=true
    }
    function collect() {
        let entries=[],t=timeline.cursor,tracks=timeline.tracks
        let solo=tracks.some(x=>x.type==="video"&&x.solo&&!x.muted)
        for(let track of tracks) {
            if(track.type!=="video"||track.muted||(solo&&!track.solo))continue
            let clips=track.clips.filter(c=>!c.muted).slice().sort((a,b)=>a.timeline_start-b.timeline_start)
            for(let i=0;i<clips.length;i++){
                let c=clips[i], end=timeline.endOf(c), next=clips[i+1], hold=0
                if(next && ["dissolve","slideleft","slideright","wipeleft","wiperight"].includes(next.transition) && Math.abs(next.timeline_start-end)<.05)
                    hold=Math.min(next.transition_seconds||.35,(end-c.timeline_start)*.45,(timeline.endOf(next)-next.timeline_start)*.45)
                if(t>=c.timeline_start&&t<end+hold)entries.push({clip:c,held:t>=end})
            }
        }
        collectAudio()
        activeCount=entries.length
        let keep=entries.slice(-4),keys=keep.map(x=>x.clip.id),data={}
        for(let e of keep)data[e.clip.id]=e
        if(JSON.stringify(data)!==JSON.stringify(layerData))layerData=data
        if(JSON.stringify(keys)!==JSON.stringify(layerKeys))layerKeys=keys
    }
    onActiveChanged: {if(!active){stop();layerKeys=[];layerData={};activeCount=0;audioKeys=[];audioData={};audioCount=0;timeline.audioLevels={}}else collect()}
    Connections {
        target:root.timeline
        function onCursorChanged(){if(root.active)root.collect()}
        function onTracksChanged(){if(root.active){root.stop();root.collect()}}
    }
    Timer {
        interval:33;repeat:true;running:root.active&&root.playing
        onTriggered:{
            let now=Date.now(), delta=Math.min(.15,(now-root.lastTick)/1000);root.lastTick=now
            let t=root.timeline.cursor+delta
            if(t>=root.timeline.duration){root.timeline.cursor=root.timeline.duration;root.stop()}else root.timeline.cursor=t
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
        id:frame
        anchors.centerIn:parent
        width:Math.min(parent.width,parent.height*root.ratio)
        height:width/root.ratio
        color:"black";clip:true
        Repeater {
            model:root.layerKeys
            delegate:VideoLayer {
                required property string modelData
                required property int index
                anchors.fill:parent
                z:index
                entry:root.layerData[modelData]||null
                metadata:entry?root.timeline.source(entry.clip.source_id):null
                clock:root.timeline.cursor
                running:root.playing
            }
        }
        CaptionOverlay {anchors.fill:parent;timeline:root.timeline;z:30}
        Label {anchors.centerIn:parent;visible:root.layerKeys.length===0;text:"Нет видео на курсоре";color:"#a1a9b5"}
    }
    Label {
        anchors.top:parent.top;anchors.right:parent.right
        visible:root.activeCount>4||root.audioCount>8
        text:"Лимит предпросмотра: "+Math.min(4,root.activeCount)+"/"+root.activeCount+" видео · "+Math.min(8,root.audioCount)+"/"+root.audioCount+" аудио"
        color:"#e8b17b"
        background:Rectangle{color:"#252930";radius:4}
        padding:6
    }
}
