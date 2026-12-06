import QtQuick

Item{
    id:root
    property string sourceId:""
    property real fromSeconds:0
    property real toSeconds:0
    property bool video:false
    property bool audio:false
    property bool active:false
    property bool showWaveform:true
    property bool showThumbnail:true
    readonly property var waveData:backend.waveforms[sourceId]||({})
    function requestWave(){if(active&&showWaveform&&audio&&sourceId)backend.loadWaveform(sourceId)}
    onActiveChanged:requestWave()
    onShowWaveformChanged:requestWave()
    onSourceIdChanged:requestWave()
    Component.onCompleted:requestWave()
    Image{anchors.left:parent.left;anchors.top:parent.top;anchors.bottom:parent.bottom;width:Math.min(parent.width,72);visible:root.active&&root.video&&root.showThumbnail&&parent.width>35;source:visible?backend.thumbnailUrl(root.sourceId):"";fillMode:Image.PreserveAspectCrop;asynchronous:true;cache:true;opacity:.65}
    Canvas{
        id:wave
        anchors.left:parent.left;anchors.right:parent.right;anchors.bottom:parent.bottom;height:root.video?parent.height*.48:parent.height*.70
        visible:root.active&&root.audio&&root.showWaveform
        onWidthChanged:requestPaint()
        onHeightChanged:requestPaint()
        onVisibleChanged:requestPaint()
        onPaint:{
            let ctx=getContext("2d");ctx.clearRect(0,0,width,height)
            let bins=root.waveData.bins||[],duration=Number(root.waveData.duration||0)
            if(!bins.length||!duration||width<=0||height<=0)return
            let count=Math.min(900,Math.max(1,Math.floor(width/2))),step=width/count
            ctx.fillStyle=root.video?"#b5d7fa":"#b3eed3"
            for(let i=0;i<count;i++){
                let a=Math.floor((root.fromSeconds+(root.toSeconds-root.fromSeconds)*i/count)/duration*bins.length)
                let b=Math.ceil((root.fromSeconds+(root.toSeconds-root.fromSeconds)*(i+1)/count)/duration*bins.length)
                let peak=0;for(let j=Math.max(0,a);j<Math.min(bins.length,Math.max(a+1,b));j++)peak=Math.max(peak,Number(bins[j])||0)
                let h=Math.max(1,Math.min(height,peak*height));ctx.fillRect(i*step,(height-h)/2,Math.max(1,step-1),h)
            }
        }
        Connections{target:root;function onWaveDataChanged(){wave.requestPaint()}function onFromSecondsChanged(){wave.requestPaint()}function onToSecondsChanged(){wave.requestPaint()}}
    }
}
