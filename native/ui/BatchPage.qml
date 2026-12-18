import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "StudioTheme.js" as Theme
Rectangle{
    id:root
    signal backToEditor()
    property var crop:null
    property bool active:false
    property string preferredSource:""
    property bool selectingSource:false
    property var planRanges:[]
    property string planKey:""
    property string pendingPlan:""
    property string requestedPlanKey:""
    property int planSerial:0
    property string planNotice:""
    readonly property string currentPlanKey:JSON.stringify([src.currentValue,mode.currentIndex,mins.value,count.value,overlap.value,start.text,end.text])
    readonly property bool planValid:planKey===currentPlanKey&&planRanges.length>0
    readonly property var sourceData:backend.sources.find(s=>s.id===src.currentValue)||({})
    function selectSource(id){preferredSource=String(id||"");syncSource()}
    function syncSource(){if(!preferredSource)return;let i=src.indexOfValue(preferredSource);if(i>=0){selectingSource=true;src.currentIndex=i;selectingSource=false;preferredSource="";backend.refreshExportPresets(String(src.currentValue||""))}}
    function openSource(id){crop=null;web.checked=false;start.text="0";end.text="";planRanges=[];planKey="";planNotice="";pendingPlan="";selectSource(id)}
    function segmentOptions(){let a=Number(start.text),z=end.text.trim()?Number(end.text):null;if(!src.currentValue||!Number.isFinite(a)||a<0||(z!==null&&(!Number.isFinite(z)||z<=a)))return null;let opts={source_id:src.currentValue,split_mode:mode.currentIndex?"count":"duration",segment_seconds:mins.value*60,segment_count:count.value,overlap_seconds:overlap.value,range_start_seconds:a};if(z!==null)opts.range_end_seconds=z;return opts}
    function previewPlan(){let opts=segmentOptions();if(!opts){planNotice="Проверьте диапазон.";return}requestedPlanKey=currentPlanKey;pendingPlan=String(++planSerial);planNotice="Расчёт частей…";backend.previewBatchPlan(opts,pendingPlan)}
    function seconds(n){n=Math.max(0,Math.floor(Number(n)||0));return Math.floor(n/60)+":"+String(n%60).padStart(2,"0")}
    Connections{target:backend;function onStateChanged(){root.syncSource()}function onBatchPlanReady(token,result,error){if(token!==root.pendingPlan)return;root.pendingPlan="";root.planRanges=error?[]:(result.ranges||[]);root.planKey=error?"":root.requestedPlanKey;root.planNotice=error||("Частей: "+root.planRanges.length)}}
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
    StudioDialog{id:deletePreset;title:"Удалить выбранный пресет?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;property string targetId:"";onAccepted:backend.deleteExportPreset(targetId)}
    StudioDialog{id:savePresetDialog;title:"Сохранить параметры экспорта";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;property bool update:false
        onOpened:{presetName.text=update&&root.selectedPreset?root.selectedPreset.name:"";sourceScope.checked=web.checked||(update&&root.selectedPreset&&!!root.selectedPreset.source_id);makeDefault.checked=false}
        onAccepted:root.savePreset(update)
        ColumnLayout{width:360;StudioField{id:presetName;Layout.fillWidth:true;placeholderText:"Название";maximumLength:40}StudioCheckBox{id:sourceScope;text:"Для выбранного источника";enabled:!web.checked&&!savePresetDialog.update&&!!src.currentValue}StudioCheckBox{id:makeDefault;text:"По умолчанию"}}
    }
    color:(Theme.color("panel",backend.lightTheme));radius:6;border.color:(Theme.color("border",backend.lightTheme))
    FileDialog{id:importFile;title:"Добавить видео";nameFilters:["Видео (*.mp4 *.mkv *.mov *.webm *.avi *.ts)"];onAccepted:backend.importLocal(selectedFile)}
    ColumnLayout{anchors.fill:parent;anchors.margins:12;spacing:8
        RowLayout{
            StudioLabel{text:"Пакетная нарезка";font.pixelSize:21;font.weight:Font.DemiBold;Layout.fillWidth:true}
            StudioButton{text:"Редактор";glyph:"back";onClicked:root.backToEditor()}
        }
        RowLayout{Layout.fillWidth:true;StudioCombo{id:src;help:"Выбери исходное видео, которое нужно разделить на отдельные части.";Layout.fillWidth:true;model:backend.sources.filter(s=>s.kind==="vod"||(s.local_path&&s.duration>0&&!["editor_audio","editor_image"].includes(s.kind)));textRole:"name";valueRole:"id";onCurrentValueChanged:{root.crop=null;if(root.active&&!root.selectingSource)backend.refreshExportPresets(String(currentValue||""))}onModelChanged:Qt.callLater(()=>root.syncSource())}StudioButton{text:"Импорт";enabled:backend.connected&&!backend.busy;onClicked:importFile.open()}}
        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;visible:!!root.sourceData.id;text:(root.sourceData.name||"")+" · "+(root.sourceData.duration>0?root.seconds(root.sourceData.duration):"Длительность пока неизвестна")+(root.sourceData.width&&root.sourceData.height?" · "+root.sourceData.width+"×"+root.sourceData.height:"");font.pixelSize:12}
        RowLayout{Layout.fillWidth:true;StudioCombo{id:preset;help:"Выбери сохранённый пресет экспорта, чтобы применить ранее сохранённые параметры.";Layout.fillWidth:true;model:backend.exportPresets;textRole:"name";valueRole:"id";currentIndex:-1;displayText:currentIndex<0?"Пресеты экспорта":currentText}StudioButton{text:"Применить";enabled:!!root.selectedPreset;onClicked:root.applyPreset(root.selectedPreset)}StudioButton{text:"Сохранить";enabled:backend.connected&&!backend.busy;onClicked:{savePresetDialog.update=false;savePresetDialog.open()}}StudioButton{text:"Обновить";enabled:!!root.selectedPreset&&!backend.busy;onClicked:{savePresetDialog.update=true;savePresetDialog.open()}}StudioButton{text:"По умолчанию";enabled:!!root.selectedPreset&&!backend.busy;onClicked:backend.defaultExportPreset(root.selectedPreset.id)}StudioButton{text:"Удалить";enabled:!!root.selectedPreset&&!backend.busy;onClicked:{deletePreset.targetId=root.selectedPreset.id;deletePreset.open()}}}
        RowLayout{Layout.fillWidth:true;Layout.fillHeight:true;spacing:12
            Rectangle{
                Layout.fillWidth:true;Layout.fillHeight:true;Layout.preferredWidth:470;radius:8;color:Theme.color("surface",backend.lightTheme)
                ScrollView{id:cuts;anchors.fill:parent;anchors.margins:14;clip:true;rightPadding:12;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
                    ColumnLayout{
                        width:cuts.availableWidth;spacing:10
                        StudioLabel{text:"Разделение";font.pixelSize:16;font.weight:Font.DemiBold}
                        Image{visible:cuts.height>440&&!!root.sourceData.local_path;source:visible?backend.thumbnailUrlAt(root.sourceData.id,1):"";asynchronous:true;Layout.fillWidth:true;Layout.preferredHeight:120;fillMode:Image.PreserveAspectFit}
        GridLayout{Layout.fillWidth:true;columns:2
            StudioLabel{text:"Способ разделения"}StudioCombo{id:mode;help:"Выбери, делить запись на отрезки одинаковой длительности или на заданное количество частей.";Layout.fillWidth:true;model:["По длительности","По количеству"]}
            StudioLabel{text:"Минут на часть";visible:mode.currentIndex===0}StudioSpinBox{id:mins;visible:mode.currentIndex===0;from:1;to:240;value:5;editable:true}
            StudioLabel{text:"Количество частей";visible:mode.currentIndex===1}StudioSpinBox{id:count;visible:mode.currentIndex===1;from:1;to:120;value:10;editable:true}
            StudioLabel{text:"Перекрытие, сек."}StudioSpinBox{id:overlap;from:0;to:10;value:0;editable:true}
            StudioLabel{text:"Начало, сек."}StudioField{id:start;Layout.fillWidth:true;text:"0";validator:DoubleValidator{bottom:0;top:1000000;locale:"C"}}
            StudioLabel{text:"Конец, сек. (пусто — до конца)"}StudioField{id:end;Layout.fillWidth:true;validator:DoubleValidator{bottom:0;top:1000000;locale:"C"}}
                        }
                        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"После изменения длительности пересчитайте части, чтобы проверить границы.";color:Theme.color("muted",backend.lightTheme)}
                    }
                }
            }
            Rectangle{
                Layout.fillWidth:true;Layout.fillHeight:true;Layout.preferredWidth:500;radius:8;color:Theme.color("surface",backend.lightTheme)
                ScrollView{id:batchLook;anchors.fill:parent;anchors.margins:14;clip:true;rightPadding:12;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
                    ColumnLayout{width:batchLook.availableWidth;spacing:9
                        StudioLabel{text:"Оформление";font.pixelSize:16;font.weight:Font.DemiBold}
                        GridLayout{Layout.fillWidth:true;columns:2
            StudioLabel{text:"Формат"}StudioCombo{id:aspect;help:"Формат кадра для всех частей: горизонтальный, вертикальный или квадратный.";Layout.fillWidth:true;model:["16:9","9:16","1:1"]}
            StudioLabel{text:"Качество"}StudioCombo{id:quality;help:"Баланс скорости и качества экспорта для всех частей.";Layout.fillWidth:true;model:["Быстро","Баланс","Высокое"];currentIndex:1}
        }
        RowLayout{Layout.fillWidth:true;StudioLabel{text:"Кадрирование"}StudioCombo{id:layoutMode;help:"Определяет, как вписать исходное изображение в итоговый кадр.";Layout.fillWidth:true;model:["Исходное","Вписать","Заполнить","Размытый фон"];currentIndex:1}}
        GridLayout{Layout.fillWidth:true;columns:2;StudioLabel{text:"Субтитры"}StudioCombo{id:subs;help:"Выбери, оставить субтитры отдельным SRT-файлом или вшить текст в видео.";Layout.fillWidth:true;model:["Нет","Отдельный SRT","Вшить в видео"]}StudioCombo{id:style;visible:subs.currentIndex>0;model:["clean","bold","boxed"]}StudioCombo{id:wh;visible:subs.currentIndex>0;model:["tiny","base","small","medium"]}}
        RowLayout{visible:subs.currentIndex>0;Layout.fillWidth:true;StudioLabel{text:"Язык / положение"}StudioCombo{id:lang;model:["auto","ru","en","uk","de","es","fr"]}StudioCombo{id:pos;model:["bottom","center","top"]}}
        RowLayout{StudioCheckBox{id:mirror;text:"Отзеркалить видео"}StudioCheckBox{id:gray;text:"Серый эффект"}StudioSpinBox{id:strength;visible:gray.checked;from:1;to:100;value:20;editable:true}}
        CameraDialog{id:camera;requestOwner:"batch";onCropConfirmed:function(key,crop){if(key===String(src.currentValue))root.crop=crop}}
        GridLayout{columns:2;Layout.fillWidth:true;StudioCheckBox{id:web;enabled:!!src.currentValue;text:"Перенос вебки"}StudioButton{text:"Выделить вебку";visible:web.checked;enabled:backend.connected&&!backend.busy;onClicked:camera.start(String(src.currentValue),{source_id:src.currentValue},Number(start.text)||0,"top-right",root.crop)}StudioCombo{id:webPos;visible:web.checked;model:["top-left","top-right","bottom-left","bottom-right","top-center"]}StudioSpinBox{id:webSize;visible:web.checked;from:12;to:90;value:28;editable:true}}
        RowLayout{visible:web.checked;StudioCheckBox{id:maskOriginal;checked:true;text:"Скрыть исходную вебку"}StudioCheckBox{id:split;text:"Split Screen";enabled:aspect.currentText==="9:16"&&webPos.currentText==="top-center";onEnabledChanged:if(!enabled)checked=false}}
                    }
                }
            }
        }
        RowLayout{Layout.fillWidth:true
            StudioButton{text:"Рассчитать части";enabled:backend.connected&&!backend.busy&&!root.pendingPlan&&root.sourceData.duration>0;onClicked:root.previewPlan()}
            StudioButton{text:"Нарезать запись";primary:true;enabled:backend.connected&&!backend.busy&&!!src.currentValue;onClicked:{
                let opts=root.segmentOptions();if(!opts){status.text="Проверьте диапазон.";return}
                if(web.checked&&!root.crop){status.text="Сначала выделите область вебки.";return}
                Object.assign(opts,root.exportOptions());status.text="Отправка задачи в очередь";backend.segmentBatch(opts)
            }}
            Item{Layout.fillWidth:true}
        }
        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;visible:root.planNotice!=="";text:root.planNotice+(root.planKey&&root.planKey!==root.currentPlanKey?" · параметры изменились, пересчитайте":"")}
        ListView{Layout.fillWidth:true;Layout.preferredHeight:Math.min(96,contentHeight);visible:root.planValid;clip:true;model:root.planValid?root.planRanges:[];delegate:StudioLabel{required property var modelData;required property int index;width:ListView.view.width;text:(index+1)+". "+root.seconds(modelData.start)+" – "+root.seconds(modelData.end);font.pixelSize:12}}
        StudioLabel{id:status;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:(Theme.color("muted",backend.lightTheme));text:backend.notice}
        ListView{Layout.fillWidth:true;visible:count>0;Layout.preferredHeight:Math.min(90,contentHeight);clip:true;model:backend.jobs.filter(j=>j.kind==="segment_batch");delegate:RowLayout{required property var modelData;width:ListView.view.width;StudioLabel{Layout.fillWidth:true;text:modelData.message||modelData.status||"";elide:Text.ElideRight}ProgressBar{from:0;to:100;value:Number(modelData.progress||0)}StudioButton{text:"Папка";enabled:modelData.status==="completed";onClicked:backend.openFolder("job",modelData.id)}StudioButton{text:"Отмена";enabled:["queued","running"].includes(modelData.status);onClicked:backend.cancel(modelData.id)}}}
    }
}
