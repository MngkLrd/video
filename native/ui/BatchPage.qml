import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
Rectangle{
    id:root
    signal backToEditor()
    property var crop:null
    property bool active:false
    readonly property var selectedPreset:backend.exportPresets.find(p=>p.id===preset.currentValue)||null
    onActiveChanged:if(active)backend.refreshExportPresets(String(src.currentValue||""))
    function exportOptions(){return {aspect:aspect.currentText,quality:["fast","balanced","high"][quality.currentIndex],layout:["original","contain","crop","blur"][layoutMode.currentIndex],subtitle_mode:["none","sidecar","burn"][subs.currentIndex],subtitle_style:style.currentText,whisper_model:wh.currentText,language:lang.currentText,subtitle_position:pos.currentText,gray_tint:gray.checked?strength.value/10:0,mirror:mirror.checked,webcam:{enabled:web.checked,crop:root.crop,position:webPos.currentText,size:webSize.value/100,mask_original:maskOriginal.checked,split_screen:split.checked}}}
    function choose(box,values,value){let i=values.indexOf(value);if(i>=0)box.currentIndex=i}
    function applyPreset(p){
        if(!p||!p.options)return
        let o=p.options
        if(o.layout==="smart_crop"){status.text="Этот пресет использует Smart Crop; сначала нужен инструмент анализа лица.";return}
        choose(aspect,["16:9","9:16","1:1"],o.aspect);choose(quality,["fast","balanced","high"],o.quality)
        choose(layoutMode,["original","contain","crop","blur"],o.layout);choose(subs,["none","sidecar","burn"],o.subtitle_mode)
        choose(style,style.model,o.subtitle_style);choose(wh,wh.model,o.whisper_model);choose(lang,lang.model,o.language);choose(pos,pos.model,o.subtitle_position)
        mirror.checked=!!o.mirror;gray.checked=Number(o.gray_tint||0)>0;strength.value=Math.max(1,Math.round(Number(o.gray_tint||0)*10))
        let cam=o.webcam||{};web.checked=!!cam.enabled;root.crop=cam.crop||null;choose(webPos,webPos.model,cam.position);webSize.value=Math.round((cam.size||.28)*100)
        split.checked=!!cam.split_screen;maskOriginal.checked=cam.mask_original!==false
        status.text="Пресет применён. Проверьте диапазон нарезки."
    }
    function savePreset(update){
        if(web.checked&&!root.crop){status.text="Сначала выделите область вебки.";return}
        let old=update?selectedPreset:null,scope=old?old.source_id:(sourceScope.checked||web.checked?String(src.currentValue||""):"")
        if(web.checked&&!scope){status.text="Вебка требует пресета для конкретного источника.";return}
        if(presetName.text.trim().length<2){status.text="Введите название пресета.";return}
        backend.saveExportPreset(presetName.text.trim(),scope,exportOptions(),old?old.id:"",makeDefault.checked)
    }
    Dialog{id:deletePreset;title:"Удалить выбранный пресет?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;property string targetId:"";onAccepted:backend.deleteExportPreset(targetId)}
    Dialog{id:savePresetDialog;title:"Сохранить параметры экспорта";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;property bool update:false
        onOpened:{presetName.text=update&&root.selectedPreset?root.selectedPreset.name:"";sourceScope.checked=web.checked||(update&&root.selectedPreset&&!!root.selectedPreset.source_id);makeDefault.checked=false}
        onAccepted:root.savePreset(update)
        ColumnLayout{width:360;StudioField{id:presetName;Layout.fillWidth:true;placeholderText:"Название";maximumLength:40}CheckBox{id:sourceScope;text:"Для выбранного источника";enabled:!web.checked&&!savePresetDialog.update&&!!src.currentValue}CheckBox{id:makeDefault;text:"По умолчанию"}}
    }
    color:(backend.lightTheme ? "#ffffff" : "#20242b");radius:6;border.color:(backend.lightTheme ? "#c6cfdd" : "#343b45")
    FileDialog{id:importFile;title:"Добавить видео";nameFilters:["Видео (*.mp4 *.mkv *.mov *.webm *.avi *.ts)"];onAccepted:backend.importLocal(selectedFile)}
    ColumnLayout{anchors.fill:parent;anchors.margins:16;spacing:12
        RowLayout{Layout.fillWidth:true;Label{text:"Пакетная нарезка";font.pixelSize:22;font.bold:true;Layout.fillWidth:true}StudioButton{text:"Редактор";onClicked:root.backToEditor()}}
        Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Разделите локальную запись или Twitch VOD на части заданной длительности или количества."}
        RowLayout{Layout.fillWidth:true;StudioCombo{id:src;Layout.fillWidth:true;model:backend.sources.filter(s=>s.kind==="vod"||(s.local_path&&s.duration>0&&!["editor_audio","editor_image"].includes(s.kind)));textRole:"name";valueRole:"id";onCurrentValueChanged:{root.crop=null;if(root.active)backend.refreshExportPresets(String(currentValue||""))}}StudioButton{text:"Импорт";enabled:backend.connected&&!backend.busy;onClicked:importFile.open()}}
        RowLayout{Layout.fillWidth:true;StudioCombo{id:preset;Layout.fillWidth:true;model:backend.exportPresets;textRole:"name";valueRole:"id";currentIndex:-1;displayText:currentIndex<0?"Пресеты экспорта":currentText}StudioButton{text:"Применить";enabled:!!root.selectedPreset;onClicked:root.applyPreset(root.selectedPreset)}StudioButton{text:"Сохранить";enabled:backend.connected&&!backend.busy;onClicked:{savePresetDialog.update=false;savePresetDialog.open()}}StudioButton{text:"Обновить";enabled:!!root.selectedPreset&&!backend.busy;onClicked:{savePresetDialog.update=true;savePresetDialog.open()}}StudioButton{text:"По умолчанию";enabled:!!root.selectedPreset&&!backend.busy;onClicked:backend.defaultExportPreset(root.selectedPreset.id)}StudioButton{text:"Удалить";enabled:!!root.selectedPreset&&!backend.busy;onClicked:{deletePreset.targetId=root.selectedPreset.id;deletePreset.open()}}}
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
        RowLayout{visible:web.checked;CheckBox{id:maskOriginal;checked:true;text:"Скрыть исходную вебку"}CheckBox{id:split;text:"Split Screen";enabled:aspect.currentText==="9:16"&&webPos.currentText==="top-center";onEnabledChanged:if(!enabled)checked=false}}
        StudioButton{text:"Нарезать запись";enabled:backend.connected&&!backend.busy&&!!src.currentValue;onClicked:{
            let a=Number(start.text),b=end.text.trim()?Number(end.text):null
            if(!Number.isFinite(a)||a<0||(b!==null&&(!Number.isFinite(b)||b<=a))){status.text="Проверьте диапазон.";return}
            let opts={source_id:src.currentValue,split_mode:mode.currentIndex?"count":"duration",segment_seconds:mins.value*60,segment_count:count.value,overlap_seconds:overlap.value,range_start_seconds:a,aspect:aspect.currentText,quality:["fast","balanced","high"][quality.currentIndex],mirror:mirror.checked}
            if(b!==null)opts.range_end_seconds=b
            if(web.checked&&!root.crop){status.text="Сначала выделите область вебки.";return}
            Object.assign(opts,root.exportOptions())
            status.text="Отправка задачи в очередь";backend.segmentBatch(opts)
        }}
        Label{id:status;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:(backend.lightTheme ? "#4a566a" : "#a1a9b5");text:backend.notice}
        ListView{Layout.fillWidth:true;Layout.fillHeight:true;clip:true;model:backend.jobs.filter(j=>j.kind==="segment_batch");delegate:RowLayout{required property var modelData;width:ListView.view.width;Label{Layout.fillWidth:true;text:modelData.message||modelData.status||"";elide:Text.ElideRight}ProgressBar{from:0;to:100;value:Number(modelData.progress||0)}StudioButton{text:"Папка";enabled:modelData.status==="completed";onClicked:backend.openFolder("job",modelData.id)}StudioButton{text:"Отмена";enabled:["queued","running"].includes(modelData.status);onClicked:backend.cancel(modelData.id)}}}
    }
}
