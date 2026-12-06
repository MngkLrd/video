import QtQuick
import Clipper.Native 1.0

Item {
    id:root
    property var entry:null
    required property var timeline
    property real clock:0
    property bool running:false
    property bool ready:false
    function sync(){
        if(!ready||!entry)return
        let c=entry.clip,e=c.audio_envelope||{},local=Math.max(0,clock-c.timeline_start),span=c.source_out-c.source_in
        let sourceTime=c.source_in+local,db=(entry.gain||0)+((c.audio_fx||{}).gain_db||0),points=(e.keyframes||[]).slice().sort((a,b)=>a.source_time-b.source_time)
        if(points.length){
            let v=points[0].db
            if(sourceTime>=points[points.length-1].source_time)v=points[points.length-1].db
            else for(let i=1;i<points.length;i++){let a=points[i-1],b=points[i];if(sourceTime>=a.source_time&&sourceTime<=b.source_time){v=a.db+(b.db-a.db)*(sourceTime-a.source_time)/Math.max(.000001,b.source_time-a.source_time);break}}
            db+=v
        }
        let fi=Math.min(span,e.fade_in||0),fo=Math.min(span,e.fade_out||0)
        if(fi+fo>span){let sum=fi+fo;fi*=span/sum;fo*=span/sum}
        let gain=(c.volume===undefined?1:c.volume)*Math.pow(10,db/20)*(fi?Math.min(1,local/fi):1)*(fo?Math.max(0,Math.min(1,(span-local)/fo)):1)
        if(timeline.censorAnchor===timeline.timingSignature()&&timeline.censorRanges.some(x=>clock>=x.start&&clock<x.end))gain=0
        voice.sync(backend.mediaUrl(c.source_id,false),sourceTime*1000,running,gain)
    }
    NativeAudioVoice {id:voice;onLevelsChanged:if(root.entry)root.timeline.reportAudio(root.entry.clip.id,root.entry.trackId,left,right)}
    onEntryChanged:sync()
    onClockChanged:sync()
    onRunningChanged:sync()
    Connections{target:root.timeline;function onCensorRangesChanged(){root.sync()}function onCensorAnchorChanged(){root.sync()}}
    Component.onCompleted:{ready=true;sync()}
    Component.onDestruction:if(entry&&timeline)timeline.removeAudioVoice(entry.clip.id)
}
