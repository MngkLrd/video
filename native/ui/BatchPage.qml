import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
Rectangle{
    id:root
    signal backToEditor()
    property var crop:null
    color:"#20242b";radius:6;border.color:"#343b45"
    FileDialog{id:importFile;title:"Добавить видео";nameFilters:["Видео (*.mp4 *.mkv *.mov *.webm *.avi *.ts)"];onAccepted:backend.importLocal(selectedFile)}
    ColumnLayout{anchors.fill:parent;anchors.margins:16;spacing:12
        RowLayout{Layout.fillWidth:true;Label{text:"Пакетная нарезка";font.pixelSize:22;font.bold:true;Layout.fillWidth:true}StudioButton{text:"Редактор";onClicked:root.backToEditor()}}
        Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Разделите локальную запись или Twitch VOD на части заданной длительности или количества."}
        RowLayout{Layout.fillWidth:true;StudioCombo{id:src;Layout.fillWidth:true;model:backend.sources.filter(s=>s.kind==="vod"||(s.local_path&&s.duration>0&&!["editor_audio","editor_image"].includes(s.kind)));textRole:"name";valueRole:"id";onCurrentValueChanged:root.crop=null}StudioButton{text:"Импорт";enabled:backend.connected&&!backend.busy;onClicked:importFile.open()}}
        GridLayout{Layout.fillWidth:true;columns:2
            Label{text:"Способ разделения"}StudioCombo{id:mode;Layout.fillWidth:true;model:["По длительности","По количеству"]}
            Label{text:"Минут на часть";visible:mode.currentIndex===0}SpinBox{id:mins;visible:mode.currentIndex===0;from:1;to:240;value:5;editable:true}
            Label{text:"Количество частей";visible:mode.currentIndex===1}SpinBox{id:count;visible:mode.currentIndex===1;from:1;to:120;value:10;editable:true}
            Label{text:"Перекрытие, сек."}SpinBox{id:overlap;from:0;to:10;value:0;editable:true}
            Label{text:"Начало, сек."}StudioField{id:start;Layout.fillWidth:true;text:"0";validator:DoubleValidator{bottom:0;top:1000000;locale:"C"}}
            Label{text:"Конец, сек. (пусто — до конца)"}StudioField{id:end;Layout.fillWidth:true;validator:DoubleValidator{bottom:0;top:1000000;locale:"C"}}
            Label{text:"Формат"}StudioCombo{id:aspect;Layout.fillWidth:true;model:["16:9","9:16","1:1"]}
            Label{text:"Качество"}StudioCombo{id:quality;Layout.fillWidth:true;model:["Быстро","Баланс","Высокое"];currentIndex:1}
        }
        RowLayout{Layout.fillWidth:true;Label{text:"Кадрирование"}StudioCombo{id:layoutMode;Layout.fillWidth:true;model:["Исходное","Вписать","Заполнить","Размытый фон"];currentIndex:1}}
        RowLayout{Layout.fillWidth:true;Label{text:"Субтитры"}StudioCombo{id:subs;Layout.fillWidth:true;model:["Нет","Отдельный SRT","Вшить в видео"]}StudioCombo{id:style;visible:subs.currentIndex>0;model:["clean","bold","boxed"]}StudioCombo{id:wh;visible:subs.currentIndex>0;model:["tiny","base","small","medium"]}}
        RowLayout{visible:subs.currentIndex>0;Layout.fillWidth:true;Label{text:"Язык / положение"}StudioCombo{id:lang;model:["auto","ru","en","uk","de","es","fr"]}StudioCombo{id:pos;model:["bottom","center","top"]}}
        RowLayout{CheckBox{id:mirror;text:"Отзеркалить видео"}CheckBox{id:gray;text:"Серый эффект"}SpinBox{id:strength;visible:gray.checked;from:1;to:100;value:20;editable:true}}
        CameraDialog{id:camera;onCropConfirmed:function(key,crop){if(key===String(src.currentValue))root.crop=crop}}
        RowLayout{CheckBox{id:web;enabled:!!src.currentValue;text:"Перенос вебки"}StudioButton{text:"Выделить вебку";visible:web.checked;enabled:backend.connected&&!backend.busy;onClicked:camera.start(String(src.currentValue),{source_id:src.currentValue},Number(start.text)||0,"top-right",root.crop)}StudioCombo{id:webPos;visible:web.checked;model:["top-left","top-right","bottom-left","bottom-right","top-center"]}SpinBox{id:webSize;visible:web.checked;from:12;to:90;value:28;editable:true}}
        StudioButton{text:"Нарезать запись";enabled:backend.connected&&!backend.busy&&!!src.currentValue;onClicked:{
            let a=Number(start.text),b=end.text.trim()?Number(end.text):null
            if(!Number.isFinite(a)||a<0||(b!==null&&(!Number.isFinite(b)||b<=a))){status.text="Проверьте диапазон.";return}
            let opts={source_id:src.currentValue,split_mode:mode.currentIndex?"count":"duration",segment_seconds:mins.value*60,segment_count:count.value,overlap_seconds:overlap.value,range_start_seconds:a,aspect:aspect.currentText,quality:["fast","balanced","high"][quality.currentIndex],mirror:mirror.checked}
            if(b!==null)opts.range_end_seconds=b
            if(web.checked&&!root.crop){status.text="Сначала выделите область вебки.";return}
            Object.assign(opts,{layout:["original","contain","crop","blur"][layoutMode.currentIndex],subtitle_mode:["none","sidecar","burn"][subs.currentIndex],subtitle_style:style.currentText,whisper_model:wh.currentText,language:lang.currentText,subtitle_position:pos.currentText,gray_tint:gray.checked?strength.value/10:0,webcam:{enabled:web.checked,crop:root.crop,position:webPos.currentText,size:webSize.value/100,mask_original:true}})
            status.text="Отправка задачи в очередь";backend.segmentBatch(opts)
        }}
        Label{id:status;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:"#a1a9b5";text:backend.notice}
        ListView{Layout.fillWidth:true;Layout.fillHeight:true;clip:true;model:backend.jobs.filter(j=>j.kind==="segment_batch");delegate:RowLayout{required property var modelData;width:ListView.view.width;Label{Layout.fillWidth:true;text:modelData.message||modelData.status||"";elide:Text.ElideRight}ProgressBar{from:0;to:100;value:Number(modelData.progress||0)}StudioButton{text:"Папка";enabled:modelData.status==="completed";onClicked:backend.openFolder("job",modelData.id)}StudioButton{text:"Отмена";enabled:["queued","running"].includes(modelData.status);onClicked:backend.cancel(modelData.id)}}}
    }
}
