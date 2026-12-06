import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme

StudioDialog {
    id:root
    objectName:"productionCamera"
    title:"Выбор области веб-камеры"
    width:Math.min(820,parent?parent.width-40:820)
    standardButtons:Dialog.Ok|Dialog.Cancel
    property string key:""
    property string token:""
    property string jobId:""
    property bool loading:false
    property bool reading:false
    property bool requestPending:false
    property bool requestSent:false
    property bool requestInFlight:false
    property string status:""
    property var crop:null
    property var suggestedCrop:null
    property var requestSource:({})
    property string requestHint:"auto"
    property real frameSeconds:0
    property string imageData:""
    signal cropConfirmed(string key,var crop)
    function valid(c){return c&&[c.x,c.y,c.w,c.h].every(Number.isFinite)&&c.x>=0&&c.y>=0&&c.w>=.02&&c.h>=.02&&c.x+c.w<=1.000001&&c.y+c.h<=1.000001}
    function requestFrame(){
        if(!visible||!token||!requestPending||requestSent||requestInFlight)return
        requestPending=false;requestSent=true;requestInFlight=true
        status="Запрашиваем кадр…"
        backend.requestCamera(Object.assign({},requestSource,{start_seconds:frameSeconds,webcam_hint:requestHint}),token)
    }
    function start(k,source,at,hint,old){
        if(jobId&&loading)backend.cancelCamera(jobId)
        key=k;token=Date.now().toString()+":"+k;jobId="";loading=true;reading=false;requestPending=true;requestSent=false
        crop=old;suggestedCrop=null;imageData="";requestSource=source;requestHint=hint;frameSeconds=at;frameAt.text=String(at);status="Подготавливаем предпросмотр…"
        if(visible)requestFrame()
        else open()
    }
    function clamp(v){return Math.max(0,Math.min(1,v))}
    function checkJob(){
        if(!visible||!jobId||reading)return
        let j=backend.jobs.find(x=>x.id===jobId)
        if(!j)return
        if(j.status==="queued"){status="Предпросмотр ждёт текущую задачу. Окно можно оставить открытым.";return}
        if(j.status==="running"){status=(j.message||"Поиск веб-камеры")+" · "+(j.progress||0)+"%";return}
        if(j.status==="completed"){reading=true;backend.cameraResult(jobId,token);return}
        loading=false;requestSent=false;jobId=""
        status=j.status==="cancelled"?"Предпросмотр отменён. Нажмите «Другой кадр», чтобы повторить.":j.error||j.message||"Не удалось получить кадр."
    }
    onOpened:{standardButton(Dialog.Ok).enabled=false;Qt.callLater(function(){root.requestFrame()})}
    onClosed:{if(jobId&&loading)backend.cancelCamera(jobId);requestPending=false;requestSent=false;token="";jobId="";loading=false;reading=false}
    onAccepted:if(valid(crop)&&image.status===Image.Ready)cropConfirmed(key,crop)
    onCropChanged:if(visible)standardButton(Dialog.Ok).enabled=!!valid(crop)&&image.status===Image.Ready&&!loading
    onLoadingChanged:if(visible)standardButton(Dialog.Ok).enabled=!!valid(crop)&&image.status===Image.Ready&&!loading
    Connections {
        target:backend
        function onCameraQueued(t,id){
            root.requestInFlight=false;
            if(t!==root.token||!root.visible){
                backend.cancelCamera(id);
                if(root.visible&&root.requestPending)Qt.callLater(function(){root.requestFrame()})
                return
            }
            root.jobId=id;root.requestSent=false;root.checkJob()
        }
        function onCameraReady(t,result){
            if(t!==root.token||!root.visible)return
            root.loading=false;root.jobId="";root.reading=false;root.requestSent=false
            root.imageData=result.preview_image?"data:image/jpeg;base64,"+result.preview_image:""
            root.suggestedCrop=result.suggested_webcam_crop||null
            if(!root.valid(root.crop))root.crop=root.suggestedCrop
            root.status=root.imageData?"Проверьте область или выделите вебку мышью.":"Кадр не получен."
        }
        function onCameraFailed(t,error){
            root.requestInFlight=false;
            if(t!==root.token||!root.visible){
                if(root.visible&&root.requestPending)Qt.callLater(function(){root.requestFrame()})
                return
            }
            root.loading=false;root.jobId="";root.reading=false;root.requestSent=false;root.status=error
        }
        function onStateChanged(){root.checkJob()}
    }
    ColumnLayout {
        width:parent.width;spacing:8
        StudioLabel{text:root.status;Layout.fillWidth:true;wrapMode:Text.WordWrap}
        RowLayout{
            Layout.fillWidth:true
            StudioLabel{text:"Кадр, сек."}
            StudioField {
                id:frameAt
                Layout.preferredWidth:110
                validator: DoubleValidator { bottom:0; top:1000000; locale:"C" }
                help:"Укажи секунду исходного видео, из которой нужно взять кадр для выбора веб-камеры."
            }
            StudioButton{text:"Другой кадр";glyph:"refresh";help:"Загружает другой кадр исходника для ручного выделения веб-камеры.";enabled:!root.loading&&frameAt.acceptableInput&&!!frameAt.text;onClicked:root.start(root.key,root.requestSource,Number(frameAt.text),root.requestHint,root.crop)}
            StudioButton{text:"Авторамка";glyph:"wand";help:"Подставляет рамку, которую автоматический анализатор предложил для этого кадра.";enabled:!root.loading&&root.valid(root.suggestedCrop);onClicked:root.crop=root.suggestedCrop}
            Item{Layout.fillWidth:true}
        }
        BusyIndicator{running:root.loading;visible:running;Layout.alignment:Qt.AlignHCenter}
        Rectangle {
            Layout.fillWidth:true;Layout.preferredHeight:360;color:Theme.color("window",backend.lightTheme);clip:true
            Image {
                id:image;anchors.fill:parent;anchors.margins:4
                source:root.imageData;fillMode:Image.PreserveAspectFit;cache:false
                onStatusChanged:if(root.visible)root.standardButton(Dialog.Ok).enabled=!!root.valid(root.crop)&&status===Image.Ready&&!root.loading
                Rectangle {
                    visible:root.valid(root.crop)&&image.status===Image.Ready
                    x:(image.width-image.paintedWidth)/2+(root.crop?root.crop.x:0)*image.paintedWidth
                    y:(image.height-image.paintedHeight)/2+(root.crop?root.crop.y:0)*image.paintedHeight
                    width:(root.crop?root.crop.w:0)*image.paintedWidth;height:(root.crop?root.crop.h:0)*image.paintedHeight
                    color:"#3383b6ff";border.width:2;border.color:Theme.color("accent",backend.lightTheme)
                }
                MouseArea {
                    anchors.fill:parent;enabled:image.status===Image.Ready&&!root.loading;cursorShape:Qt.CrossCursor
                    property real sx:0;property real sy:0;property var previous:null
                    function nx(v){return root.clamp((v-(image.width-image.paintedWidth)/2)/Math.max(1,image.paintedWidth))}
                    function ny(v){return root.clamp((v-(image.height-image.paintedHeight)/2)/Math.max(1,image.paintedHeight))}
                    onPressed:m=>{previous=root.crop;sx=nx(m.x);sy=ny(m.y)}
                    onPositionChanged:m=>{if(pressed){let x=nx(m.x),y=ny(m.y);root.crop={x:Math.min(sx,x),y:Math.min(sy,y),w:Math.abs(x-sx),h:Math.abs(y-sy)}}}
                    onReleased:m=>{let x=nx(m.x),y=ny(m.y);if(Math.abs(x-sx)>=.02&&Math.abs(y-sy)>=.02)root.crop={x:Math.min(sx,x),y:Math.min(sy,y),w:Math.abs(x-sx),h:Math.abs(y-sy)};else root.crop=previous}
                    onCanceled:root.crop=previous
                }
            }
        }
        StudioLabel{text:root.valid(root.crop)?("Область: X "+(root.crop.x*100).toFixed(1)+"% · Y "+(root.crop.y*100).toFixed(1)+"% · "+(root.crop.w*100).toFixed(1)+"% × "+(root.crop.h*100).toFixed(1)+"%"):"Выделите прямоугольник вокруг веб-камеры мышью";color:Theme.color("muted",backend.lightTheme)}
    }
}
