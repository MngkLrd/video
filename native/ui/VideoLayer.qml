import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtMultimedia
import "PreviewMath.js" as PreviewMath
import "StudioTheme.js" as Theme

Item {
    id:root
    signal picked()
    signal frameMoved(real px,real py)
    property bool frameSelected:false
    property bool cameraSelected:false
    property bool cameraLocked:false
    property int cancelEpoch:0
    signal cameraPicked()
    signal cameraEdited(var properties)
    onCancelEpochChanged:{camera.abandon();panImage.dragging=false}
    property var entry:null
    property var metadata:null
    property real clock:0
    property real projectFps:30
    property bool running:false
    readonly property var clipData:entry?entry.clip:({})
    readonly property real elapsed:Math.max(0,clock-(clipData.timeline_start||0))
    readonly property real length:entry?entry.length:0
    readonly property real transitionDuration:entry&&entry.incoming?Math.max(.001,entry.incoming.seconds):.001
    readonly property real phase:Math.min(1,elapsed/transitionDuration)
    readonly property string transition:entry&&entry.incoming?entry.incoming.kind:"cut"
    readonly property var outro:entry?entry.outgoing:null
    readonly property real outroPhase:outro?Math.max(0,Math.min(1,(elapsed-Math.max(0,length-outro.seconds-1/projectFps))/outro.seconds)):0
    readonly property var webcam:clipData.webcam||({})
    readonly property var crop:webcam.crop||{x:0,y:0,w:.25,h:.25}
    readonly property real sourceRatio:metadata&&metadata.width&&metadata.height?metadata.width/metadata.height:16/9
    readonly property real targetMs:Math.max(0,1000*Math.min(Math.max(0,(clipData.source_out||0)-(metadata?(metadata.fps_den||1)/(metadata.fps_num||30):1/projectFps)),(clipData.source_in||0)+elapsed))
    property real lastSeek:-10000
    property bool primed:false
    property bool awaitingFrame:false
    readonly property bool moving:running&&entry&&!entry.held
    clip:true
    readonly property real frameMs:metadata?1000*(metadata.fps_den||1)/(metadata.fps_num||30):1000/projectFps
    property int corrections:0
    // Allow an in-flight long-GOP seek to finish. Reissuing the same seek
    // every few frames can starve the decoder on slow hardware.
    Timer {
        id:checkFrame;interval:1400
        onTriggered:{
            if(root.moving||!root.entry||!player.seekable||root.corrections>=2)return
            let shown=backend.frameTimeMs(rawVideo.videoSink)
            if(shown>=0&&Math.abs(shown-root.targetMs)<root.frameMs*.75)return
            root.awaitingFrame=false
            player.pause()
            root.corrections++
            player.position=Math.round(root.targetMs+Math.min(5+root.corrections,root.frameMs*.35))
            if(root.corrections<2)checkFrame.restart()
        }
    }
    function sync(force){
        if(!entry||!player.seekable||player.mediaStatus===MediaPlayer.LoadingMedia)return
        if(!moving&&!awaitingFrame&&player.playbackState===MediaPlayer.PlayingState)player.pause()
        let drift=Math.abs(player.position-targetMs)
        if(force||(!moving&&Math.abs(lastSeek-targetMs)>Math.max(1,450/projectFps))||moving&&drift>Math.max(150,4500/projectFps)&&Math.abs(lastSeek-targetMs)>250){
            lastSeek=targetMs
            if(!moving){corrections=0;checkFrame.restart()}
            player.position=Math.round(targetMs+Math.min(5,frameMs*.15))
            if(!moving&&player.playbackState===MediaPlayer.StoppedState){awaitingFrame=true;player.play()}
        }
        if(moving&&player.playbackState!==MediaPlayer.PlayingState){awaitingFrame=false;player.play()}
    }
    // Coalesce pointer moves. Reading the target after all bindings
    // have settled also avoids chasing the previous clip at a cut.
    Timer{id:seekDelay;interval:42;onTriggered:root.sync(true)}
    onClockChanged:if(moving)Qt.callLater(sync,false);else seekDelay.restart()
    onEntryChanged:if(entry)Qt.callLater(sync,true)
    onMovingChanged:{seekDelay.stop();checkFrame.stop();awaitingFrame=false;Qt.callLater(sync,true)}
    MediaPlayer {
        id:player;objectName:"monitorPlayer"
        source:root.entry&&root.metadata?backend.mediaUrl(root.clipData.source_id,false):""
        videoOutput:rawVideo
        audioOutput:AudioOutput{muted:true}
        onSourceChanged:{root.primed=false;root.awaitingFrame=false;root.lastSeek=-10000}
        onSeekableChanged:if(player.seekable)root.sync(true)
        onMediaStatusChanged:if(mediaStatus===MediaPlayer.LoadedMedia||mediaStatus===MediaPlayer.BufferedMedia)root.sync(false)
    }
    Connections {
        target:rawVideo.videoSink
        function onVideoFrameChanged(){
            root.primed=true
            if(root.awaitingFrame&&!root.moving){
                root.awaitingFrame=false;player.pause()
                seekDelay.restart()
            }
        }
    }
    Item {
        id:transitionWindow
        anchors.fill:parent;clip:true
        opacity:root.clipData.opacity===undefined?1:root.clipData.opacity
        layer.enabled:opacity<1
        Item {
            id:reveal
            height:parent.height
            width:root.transition==="wipeleft"||root.transition==="wiperight"?parent.width*root.phase:parent.width
            x:root.transition==="wipeleft"?parent.width-width:0
            clip:true
            Item {
                id:scene
                width:transitionWindow.width;height:transitionWindow.height
                x:root.transition==="wipeleft"?-reveal.x:root.transition==="slideleft"?width*(1-root.phase):root.transition==="slideright"?-width*(1-root.phase):0
                opacity:root.transition==="fade"||root.transition==="dissolve"?root.phase:1
                Item {
                    id:picture
                    anchors.fill:parent;clip:true
                    // A texture copy of the decoded frame is shared by the background and webcam.
                    ShaderEffectSource {
                        id:bgTexture; visible:false; sourceItem:rawVideo; live:true
                        sourceRect: {
                            let w=rawVideo.width,h=rawVideo.height,r=picture.width/Math.max(1,picture.height)
                            let cw=Math.min(w,h*r),ch=Math.min(h,w/r)
                            return Qt.rect((w-cw)/2,(h-ch)/2,cw,ch)
                        }
                        textureSize:Qt.size(Math.max(1,Math.ceil(picture.width/3)),Math.max(1,Math.ceil(picture.height/3)))
                    }
                    MultiEffect {
                        anchors.fill:parent;source:bgTexture
                        visible:root.clipData.framing==="blur_background"&&root.primed
                        blurEnabled:true;blur:0.65;blurMax:32;brightness:-.16;saturation:-.18
                    }
                    Item {
                        id:foreground
                        TapHandler {enabled:!root.frameSelected;onTapped:root.picked()}
                        property bool fill:root.clipData.framing==="crop"
                        property real baseWidth:fill?Math.max(picture.width,picture.height*root.sourceRatio):Math.min(picture.width,picture.height*root.sourceRatio)
                        width:baseWidth*(root.clipData.scale||1)
                        height:width/root.sourceRatio
                        x:(picture.width-width)/2+(panImage.dragging?panImage.dx:root.clipData.position_x||0)*picture.width
                        y:(picture.height-height)/2+(panImage.dragging?panImage.dy:root.clipData.position_y||0)*picture.height
                        transform:Scale{xScale:root.clipData.mirror?-1:1;origin.x:foreground.width/2}
                        VideoOutput {id:rawVideo;objectName:"monitorOutput";anchors.fill:parent;fillMode:VideoOutput.Stretch}
                        ShaderEffectSource {
                            id:patch;visible:false;sourceItem:rawVideo;live:true
                            sourceRect:Qt.rect(root.crop.x*rawVideo.width,root.crop.y*rawVideo.height,root.crop.w*rawVideo.width,root.crop.h*rawVideo.height)
                            textureSize:Qt.size(16,16)
                        }
                        MultiEffect {
                            visible:!!root.webcam.enabled&&!!root.webcam.mask_original&&root.primed
                            x:root.crop.x*foreground.width;y:root.crop.y*foreground.height
                            width:root.crop.w*foreground.width;height:root.crop.h*foreground.height
                            source:patch;blurEnabled:true;blur:.9;blurMax:24
                        }
                    }
                    MouseArea{
                        id:panImage;objectName:"frameDrag"
                        anchors.fill:parent;enabled:root.frameSelected&&!root.cameraLocked&&!root.running
                        preventStealing:true;cursorShape:pressed?Qt.ClosedHandCursor:Qt.OpenHandCursor
                        property bool dragging:false
                        property real dx:0
                        property real dy:0
                        property point origin
                        onPressed:mouse=>{
                            origin=Qt.point(mouse.x,mouse.y)
                            dx=root.clipData.position_x||0;dy=root.clipData.position_y||0
                            dragging=true
                        }
                        onPositionChanged:mouse=>{
                            if(!dragging)return
                            dx=Math.max(-.75,Math.min(.75,(root.clipData.position_x||0)+(mouse.x-origin.x)/width))
                            dy=Math.max(-.75,Math.min(.75,(root.clipData.position_y||0)+(mouse.y-origin.y)/height))
                        }
                        onReleased:{if(dragging){dragging=false;root.frameMoved(dx,dy)}}
                        onCanceled:dragging=false
                        Rectangle{anchors.fill:parent;visible:panImage.enabled;color:"transparent";border.width:1;border.color:"#b7adff"}
                        Repeater{model:panImage.dragging?2:0
                            delegate:Item{required property int index;anchors.fill:parent
                                Rectangle{y:(index+1)*parent.height/3;width:parent.width;height:1;color:"#8affffff"}
                                Rectangle{x:(index+1)*parent.width/3;height:parent.height;width:1;color:"#8affffff"}
                            }}
                    }
                    ShaderEffectSource {
                        id:camera
                        objectName:"webcamObject"
                        property int gesture:-1
                        property bool moved:false
                        property real originX:0
                        property real originY:0
                        property real baseX:0
                        property real baseY:0
                        property real baseW:0
                        property real baseH:0
                        property real liveX:0
                        property real liveY:0
                        property real liveW:0
                        readonly property bool editing: gesture>=0&&moved
                        readonly property var free:root.webcam.free_pos||null
                        readonly property bool framed:(root.cameraSelected||moveCam.containsMouse||editing)&&!root.running
                        function abandon(){gesture=-1;moved=false}
                        function begin(mode,item,mouse){
                            let point=item.mapToItem(picture,mouse.x,mouse.y)
                            originX=point.x;originY=point.y
                            baseX=liveX=x;baseY=liveY=y;baseW=liveW=width;baseH=height
                            moved=false;gesture=mode
                        }
                        function move(item,mouse){
                            if(gesture<0||root.cameraLocked||root.running)return
                            let point=item.mapToItem(picture,mouse.x,mouse.y)
                            let dx=point.x-originX,dy=point.y-originY
                            if(!moved&&Math.hypot(dx,dy)<3)return
                            if(gesture>0){
                                let left=gesture===1||gesture===3,top=gesture<=2
                                let change=Math.abs(dx)>=Math.abs(dy)?(left?-dx:dx):(top?-dy:dy)*camRatio
                                let maxWidth=Math.min(.90*picture.width,.34*picture.height*camRatio)
                                liveW=Math.min(maxWidth,Math.max(.12*picture.width,baseW+change))
                                dx=left?baseW-liveW:0;dy=top?baseH-liveW/camRatio:0
                            }
                            liveX=Math.max(0,Math.min(picture.width-liveW,baseX+dx))
                            liveY=Math.max(0,Math.min(picture.height-liveW/camRatio,baseY+dy))
                            moved=true
                        }
                        function finish(){
                            if(gesture<0)return
                            let update=editing?{size:gesture===0?root.webcam.size||.28:Math.min(.9,Math.max(.12,liveW/picture.width)),
                                free_pos:{x:liveX/Math.max(1,picture.width-liveW),y:liveY/Math.max(1,picture.height-liveW/camRatio)}}:null
                            abandon()
                            if(update&&!root.cameraLocked)root.cameraEdited(update)
                            else root.cameraPicked()
                        }
                        sourceItem:rawVideo; live:true
                        visible:!!root.webcam.enabled&&root.primed
                        property real camRatio:root.sourceRatio*root.crop.w/Math.max(.01,root.crop.h)
                        width:editing?liveW:Math.min(picture.width*(root.webcam.size||.28),picture.height*.34*camRatio)
                        height:width/camRatio
                        x:editing?liveX:free?(picture.width-width)*free.x:root.webcam.position==="top-center"?(picture.width-width)/2:String(root.webcam.position||"top-right").endsWith("left")?picture.width*.025:picture.width-width-picture.width*.025
                        y:editing?liveY:free?(picture.height-height)*free.y:String(root.webcam.position||"top-right").startsWith("top")?picture.width*.025:picture.height-height-picture.width*.025
                        sourceRect:Qt.rect(root.crop.x*rawVideo.width,root.crop.y*rawVideo.height,root.crop.w*rawVideo.width,root.crop.h*rawVideo.height)
                        transform:Scale{xScale:root.clipData.mirror?-1:1;origin.x:camera.width/2}
                    }
                    Item{
                        id:controls;x:camera.x;y:camera.y;width:camera.width;height:camera.height
                        visible:camera.visible
                        Rectangle{anchors.fill:parent;color:"transparent";border.width:2;border.color:"#c6b6ff";visible:camera.framed}
                        MouseArea{
                            id:moveCam;objectName:"cameraDrag"
                            anchors.fill:parent;hoverEnabled:true;preventStealing:true
                            cursorShape:root.cameraLocked?Qt.ForbiddenCursor:pressed?Qt.ClosedHandCursor:Qt.OpenHandCursor
                            onPressed:mouse=>camera.begin(0,moveCam,mouse)
                            onPositionChanged:mouse=>{if(pressed)camera.move(moveCam,mouse)}
                            onReleased:camera.finish()
                            onCanceled:camera.abandon()
                        }
                        Repeater{
                            model:4
                            delegate:Rectangle{
                                id:grip;required property int index
                                visible:root.cameraSelected&&!root.cameraLocked&&!root.running
                                width:10;height:10;radius:3;color:"white";border.color:"#7852d1"
                                x:index%2?controls.width-width+1:-1;y:index>=2?controls.height-height+1:-1
                                MouseArea{
                                    id:resizeCam;objectName:"cameraCorner"+grip.index
                                    anchors.fill:parent;anchors.margins:-4;hoverEnabled:true;preventStealing:true
                                    cursorShape:[0,3].includes(grip.index)?Qt.SizeFDiagCursor:Qt.SizeBDiagCursor
                                    onPressed:mouse=>camera.begin(grip.index+1,resizeCam,mouse)
                                    onPositionChanged:mouse=>{if(pressed)camera.move(resizeCam,mouse)}
                                    onReleased:camera.finish()
                                    onCanceled:camera.abandon()
                                }
                            }
                        }
                        Rectangle{
                            visible:camera.editing;color:"#e60f1015";radius:4
                            x:Math.min(0,picture.width-controls.x-width);y:controls.y>28?-25:controls.height+4
                            width:readout.implicitWidth+12;height:21
                            StudioLabel{id:readout;anchors.centerIn:parent;font.pixelSize:11;color:"white";text:"Камера   "+Math.round(camera.width/picture.width*100)+" %"}
                        }
                    }
                }
                Repeater {
                    model:(root.clipData.masks||[]).filter(m=>m.enabled!==false).map(m=>PreviewMath.maskAt(m,root.elapsed))
                    delegate:Item {
                        id:maskArea
                        required property var modelData
                        x:modelData.x*scene.width;y:modelData.y*scene.height
                        width:modelData.w*scene.width;height:modelData.h*scene.height
                        clip:true
                        ShaderEffectSource {
                            id:sample; visible:false;sourceItem:picture;live:true
                            sourceRect:Qt.rect(maskArea.x,maskArea.y,maskArea.width,maskArea.height)
                            textureSize:Qt.size(Math.max(1,Math.round(maskArea.width/2)),Math.max(1,Math.round(maskArea.height/2)))
                        }
                        MultiEffect {
                            anchors.fill:parent;source:sample;visible:maskArea.modelData.effect==="blur"
                            opacity:maskArea.modelData.opacity===undefined?1:maskArea.modelData.opacity;blurEnabled:true;blur:Math.min(1,(maskArea.modelData.strength||18)/32);blurMax:32
                        }
                        ShaderEffectSource {
                            anchors.fill:parent;sourceItem:picture;live:true;smooth:false
                            visible:maskArea.modelData.effect==="pixelate";opacity:maskArea.modelData.opacity===undefined?1:maskArea.modelData.opacity
                            sourceRect:Qt.rect(maskArea.x,maskArea.y,maskArea.width,maskArea.height)
                            textureSize:Qt.size(Math.max(1,Math.round(maskArea.width/(maskArea.modelData.strength||18))),Math.max(1,Math.round(maskArea.height/(maskArea.modelData.strength||18))))
                        }
                        Rectangle {
                            anchors.fill:parent;visible:["solid","tint"].includes(maskArea.modelData.effect)
                            color:maskArea.modelData.color||"#111111";opacity:maskArea.modelData.opacity===undefined?1:maskArea.modelData.opacity
                            radius:maskArea.modelData.shape==="ellipse"?Math.min(width,height)/2:0
                        }
                    }
                }
                Rectangle { anchors.fill:parent;visible:["dip_black","dip_white"].includes(root.transition)&&root.phase<1;color:root.transition==="dip_white"?"white":"black";opacity:1-root.phase }
                Rectangle{anchors.fill:parent;visible:root.outroPhase>0;color:root.outro&&root.outro.kind==="dip_white"?"white":"black";opacity:root.outroPhase}
            }
        }
    }
    StudioLabel { anchors.centerIn:parent; visible:player.error!==MediaPlayer.NoError; text:player.errorString; color:"#e8b17b";wrapMode:Text.WordWrap;width:parent.width-12 }
}
