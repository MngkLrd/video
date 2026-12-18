import QtQuick
import "PreviewMath.js" as PreviewMath
import "StudioTheme.js" as Theme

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
    property real viewportLeft:0
    property real viewportRight:width
    readonly property real paintLeft:Math.max(0,Math.min(width,viewportLeft))
    readonly property real paintRight:Math.max(paintLeft,Math.min(width,viewportRight))
    property var tiles:[]
    function updateTiles(){let next=active&&video&&showThumbnail&&width>35?PreviewMath.visibleTiles(width,paintLeft,paintRight,fromSeconds,toSeconds,84,24):[];if(JSON.stringify(next)!==JSON.stringify(tiles))tiles=next}
    function scheduleTiles(){if(!tileTimer)return;if(!active||!video||!showThumbnail){tiles=[];tileTimer.stop()}else tileTimer.restart()}
    Timer{id:tileTimer;interval:140;repeat:false;onTriggered:root.updateTiles()}
    onPaintLeftChanged:{scheduleTiles();if(wave)wave.requestPaint()}
    onPaintRightChanged:{scheduleTiles();if(wave)wave.requestPaint()}
    onWidthChanged:scheduleTiles()
    onFromSecondsChanged:scheduleTiles()
    onToSecondsChanged:scheduleTiles()
    onShowThumbnailChanged:scheduleTiles()
    onVideoChanged:scheduleTiles()
    readonly property var waveData:backend.waveforms[sourceId]||({})
    function requestWave(){if(active&&showWaveform&&audio&&sourceId)backend.loadWaveform(sourceId)}
    onActiveChanged:{requestWave();scheduleTiles()}
    onShowWaveformChanged:requestWave()
    onSourceIdChanged:{requestWave();tiles=[];scheduleTiles()}
    Component.onCompleted:{requestWave();scheduleTiles()}
    Repeater{model:root.tiles
        delegate:Image{required property var modelData;x:modelData.x;width:modelData.w;height:root.height;visible:root.active&&root.showThumbnail;source:visible?backend.thumbnailUrlAt(root.sourceId,modelData.t):"";sourceSize.width:Math.min(160,Math.max(1,Math.ceil(width)));sourceSize.height:Math.min(90,Math.max(1,Math.ceil(height)));fillMode:Image.PreserveAspectCrop;asynchronous:true;cache:true;opacity: status === Image.Ready ? 0.78 : 0
            Behavior on opacity{NumberAnimation{duration:180;easing.type:Easing.OutCubic}}}
    }
    Canvas{
        id:wave
        x:root.paintLeft;width:Math.min(4096,Math.max(0,root.paintRight-root.paintLeft));anchors.bottom:parent.bottom;height:root.video?parent.height*.48:parent.height*.70
        visible:root.active&&root.audio&&root.showWaveform
        onXChanged:requestPaint()
        onWidthChanged:requestPaint()
        onHeightChanged:requestPaint()
        onVisibleChanged:requestPaint()
        onPaint:{
            let ctx=getContext("2d");ctx.clearRect(0,0,width,height)
            let bins=root.waveData.bins||[],duration=Number(root.waveData.duration||0)
            if(!bins.length||!duration||width<=0||height<=0)return
            let count=Math.min(900,Math.max(1,Math.floor(width/2))),step=width/count
            ctx.fillStyle=Qt.lighter(Theme.trackColor(root.video?"video":"audio",0,backend.lightTheme),backend.lightTheme?1.85:1.55)
            for(let i=0;i<count;i++){
                let a=Math.floor((root.fromSeconds+(root.toSeconds-root.fromSeconds)*(x+i*step)/Math.max(1,root.width))/duration*bins.length)
                let b=Math.ceil((root.fromSeconds+(root.toSeconds-root.fromSeconds)*(x+(i+1)*step)/Math.max(1,root.width))/duration*bins.length)
                let peak=0;for(let j=Math.max(0,a);j<Math.min(bins.length,Math.max(a+1,b));j++)peak=Math.max(peak,Number(bins[j])||0)
                let h=Math.max(1,Math.min(height,peak*height));ctx.globalAlpha=.18;ctx.fillRect(i*step,(height-h)/2,Math.max(1,step),h);ctx.globalAlpha=.92;ctx.fillRect(i*step,(height-h)/2,Math.max(1,step-1),h)
            }
        }
        Connections{target:root;function onWaveDataChanged(){wave.requestPaint()}function onFromSecondsChanged(){wave.requestPaint()}function onToSecondsChanged(){wave.requestPaint()}}
    }
}
