import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "StudioTheme.js" as Theme

ScrollView {
    id:root
    required property var timeline
    readonly property var design:timeline.subtitles.design||({})
    readonly property var whisperModels:backend.components.whisper_models||[]
    readonly property string recommendedWhisper:whisperModels.includes("medium")?"medium":whisperModels.includes("small")?"small":whisperModels.includes("base")?"base":"tiny"
    property string selectedWhisper:""
    function whisperHelp(name){return ({tiny:"Tiny · 39 млн параметров · 75 МБ. Быстрее, но чаще ошибается.",base:"Base · 74 млн · 145 МБ. Минимальная рабочая точность.",small:"Small · 244 млн · 484 МБ. Баланс скорости и качества.",medium:"Medium · 769 млн · 1,53 ГБ. Точнее на сложной речи, но заметно медленнее."})[name]||""}
    property int editIndex:-1
    property string cueSearch:""
    readonly property var filteredCues:(timeline.subtitles.cues||[]).map((c,i)=>({cue:c,index:i})).filter(r=>String(r.cue.text||"").toLowerCase().includes(cueSearch.trim().toLowerCase()))
    property var builtins:[
        {name:"Классика",design:{font_id:"legacy",style:"clean",size:100,color:"#ffffff",accent:"#ffdb35",outline_color:"#000000",outline:6.5,shadow:0,position:"bottom",highlight:false,animation:"none"}},
        {name:"Shorts · акцент",design:{font_id:"open-sans-heavy",style:"clean",size:100,color:"#ffffff",accent:"#ffdb35",outline_color:"#000000",outline:9,shadow:3,position:"bottom",highlight:true,animation:"pop"}},
        {name:"Чистые",design:{font_id:"noto-sans",style:"clean",size:100,outline:4,animation:"fade"}},
        {name:"Кино",design:{font_id:"noto-serif",style:"clean",size:85,outline:3,shadow:2}},
        {name:"Подложка",design:{font_id:"noto-sans",style:"boxed",size:100,outline:5}}
    ]
    clip:true;rightPadding:14;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
    readonly property var fonts:backend.captionFonts.length?backend.captionFonts:[{id:"legacy",name:"Arial"},{id:"open-sans-heavy",name:"Open Sans"},{id:"noto-sans",name:"Noto Sans"},{id:"noto-serif",name:"Noto Serif"}]
    readonly property var presets:backend.captionPresets.length?backend.captionPresets:builtins
    onVisibleChanged:if(visible&&backend.connected)backend.refreshCaptionCatalog()
    Connections {
        target:backend
        function onCaptionFontImported(id){if(root.visible)root.change({font_id:id})}
        function onStateChanged(){if(root.visible&&backend.connected&&!backend.captionFonts.length)backend.refreshCaptionCatalog()}
    }
    FileDialog {id:srtImport;title:"Импорт SRT";nameFilters:["Субтитры (*.srt)"];onAccepted:{
        let rows=backend.importSrt(selectedFile,root.timeline.duration)
        if(rows.length){root.timeline.checkpoint();root.timeline.subtitles=Object.assign({},root.timeline.subtitles,{cues:rows});root.timeline.captionAnchor=root.timeline.timingSignature()}
    }}
    FileDialog {id:srtExport;title:"Экспорт SRT";fileMode:FileDialog.SaveFile;defaultSuffix:"srt";nameFilters:["Субтитры (*.srt)"];onAccepted:backend.exportSrt(selectedFile,root.timeline.subtitles.cues)}
    StudioDialog {id:replaceSrt;title:"Заменить текущие субтитры?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onAccepted:srtImport.open();StudioLabel{text:"Текущие реплики будут заменены; отмена доступна через Ctrl+Z."}}
    FileDialog {id:fontDialog;title:"Добавить шрифт";nameFilters:["Шрифты (*.ttf *.otf)"];onAccepted:backend.importCaptionFont(selectedFile)}
    StudioDialog {
        id:presetDialog;title:"Сохранить пресет";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel
        onAccepted:backend.saveCaptionPreset(presetName.text,root.design)
        StudioField {id:presetName;placeholderText:"Название пресета";maximumLength:60;width:250}
    }
    function change(p){timeline.setSubtitles({design:Object.assign({},design,p)})}
    function edit(i){
        editIndex=i
        let c=i>=0?timeline.subtitles.cues[i]:{start:Math.min(timeline.cursor,Math.max(0,timeline.duration-.1)),end:Math.min(timeline.duration,timeline.cursor+2),text:""}
        cueStart.text=c.start.toFixed(3);cueEnd.text=c.end.toFixed(3);cueText.text=c.text;cueDialog.open()
    }
    StudioDialog{
        id:cueDialog;title:"Субтитр";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel
        onAccepted:root.timeline.setCue(root.editIndex,{start:Number(cueStart.text),end:Number(cueEnd.text),text:cueText.text.trim()})
        ColumnLayout{
            width:320
            StudioField {id:cueStart;Layout.fillWidth:true;placeholderText:"Начало, сек."}
            StudioField {id:cueEnd;Layout.fillWidth:true;placeholderText:"Конец, сек."}
            TextArea{id:cueText;Layout.fillWidth:true;Layout.preferredHeight:100;wrapMode:TextEdit.WordWrap;placeholderText:"Текст"}
        }
    }
    ColumnLayout {
        width:parent.width;spacing:7
        StudioLabel{text:"Субтитры";font.bold:true;font.pixelSize:17}
        StudioCombo {id:whisper;Layout.fillWidth:true;model:["tiny","base","small","medium"];currentIndex:Math.max(0,["tiny","base","small","medium"].indexOf(root.selectedWhisper||root.recommendedWhisper));help:root.whisperHelp(currentText);onActivated:root.selectedWhisper=currentText}
        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.whisperHelp(whisper.currentText);color:(Theme.color("muted",backend.lightTheme))}
        RowLayout{
            StudioButton {text:root.whisperModels.includes(whisper.currentText)?"Модель установлена":"Скачать "+whisper.currentText;enabled:backend.connected&&!backend.busy&&!root.whisperModels.includes(whisper.currentText);onClicked:backend.installComponent("whisper",whisper.currentText)}
            StudioCombo{id:language;Layout.fillWidth:true;model:["Авто","Русский","English","Українська"];help:"Если язык речи известен, укажите его вручную: это уменьшает ошибки определения языка."}
        }
        RowLayout{
            StudioButton {text:"Создать субтитры";enabled:backend.connected&&!root.timeline.speechToken&&root.timeline.duration>0&&root.whisperModels.includes(whisper.currentText);onClicked:root.timeline.requestSpeech("captions",whisper.currentText,["auto","ru","en","uk"][language.currentIndex])}
            StudioButton {text:"Автоцензура";enabled:backend.connected&&!root.timeline.speechToken&&root.timeline.duration>0&&root.whisperModels.includes(whisper.currentText);onClicked:root.timeline.requestSpeech("censor",whisper.currentText,["auto","ru","en","uk"][language.currentIndex])}
        }
        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.timeline.speechStatus||"Автоматически распознаёт речь на всех активных аудиодорожках проекта.";color:(Theme.color("muted",backend.lightTheme))}
        StudioButton {text:"Отменить анализ";visible:!!root.timeline.speechJob;onClicked:backend.cancel(root.timeline.speechJob)}
        RowLayout{
            StudioButton {text:"Импорт SRT";enabled:root.timeline.duration>0;onClicked:(root.timeline.subtitles.cues||[]).length?replaceSrt.open():srtImport.open()}
            StudioButton {text:"Экспорт SRT";enabled:(root.timeline.subtitles.cues||[]).length>0&&root.timeline.captionAnchor===root.timeline.timingSignature();onClicked:srtExport.open()}
        }
        StudioLabel{text:"Оформление";font.bold:true}
        StudioCombo {Layout.fillWidth:true;model:root.presets;textRole:"name";onActivated:if(root.presets[currentIndex])root.timeline.setSubtitles({design:root.presets[currentIndex].design})}
        RowLayout{
            StudioButton {text:"Сохранить стиль";enabled:backend.connected;onClicked:presetDialog.open()}
            StudioButton {text:"Импорт TTF/OTF";enabled:backend.connected;onClicked:fontDialog.open()}
        }
        GridLayout{
            columns:2;Layout.fillWidth:true
            StudioLabel{text:"Шрифт"}
            StudioCombo {Layout.fillWidth:true;model:root.fonts;textRole:"name";currentIndex:Math.max(0,root.fonts.findIndex(f=>f.id===(root.design.font_id||"legacy")));onActivated:if(root.fonts[currentIndex])root.change({font_id:root.fonts[currentIndex].id})}
            StudioLabel{text:"Размер, %"}
            StudioSpinBox{from:50;to:150;value:Math.round(root.design.size||100);editable:true;onValueModified:root.change({size:value})}
            StudioLabel{text:"Положение"}
            StudioCombo {Layout.fillWidth:true;model:["Низ","Центр","Верх"];currentIndex:Math.max(0,["bottom","center","top"].indexOf(root.design.position||"bottom"));onActivated:root.change({position:["bottom","center","top"][currentIndex]})}
            StudioLabel{text:"Обводка"}
            StudioSpinBox{from:0;to:15;value:Math.round(root.design.outline===undefined?6.5:root.design.outline);editable:true;onValueModified:root.change({outline:value})}
            StudioLabel{text:"Тень"}
            StudioSpinBox{from:0;to:10;value:Math.round(root.design.shadow||0);editable:true;onValueModified:root.change({shadow:value})}
            StudioLabel{text:"Цвет"}
            StudioField {Layout.fillWidth:true;text:root.design.color||"#ffffff";maximumLength:7
                validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}
                onEditingFinished:if(acceptableInput)root.change({color:text})}
            StudioLabel{text:"Акцент"}
            StudioField {Layout.fillWidth:true;text:root.design.accent||"#ffdb35";maximumLength:7
                validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}
                onEditingFinished:if(acceptableInput)root.change({accent:text})}
            StudioLabel{text:"Анимация"}
            StudioCombo {Layout.fillWidth:true;model:["Нет","Появление","Pop"];currentIndex:Math.max(0,["none","fade","pop"].indexOf(root.design.animation||"none"));onActivated:root.change({animation:["none","fade","pop"][currentIndex]})}
            StudioLabel{text:"Обводка: цвет"}
            StudioField{Layout.fillWidth:true;text:root.design.outline_color||"#000000";maximumLength:7;validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}
 onEditingFinished:if(acceptableInput)root.change({outline_color:text})}
            StudioLabel{text:"Стиль"}
            StudioCombo{Layout.fillWidth:true;model:["Обычный","Жирный","Подложка"];currentIndex:Math.max(0,["clean","bold","boxed"].indexOf(root.design.style||"clean"));onActivated:root.change({style:["clean","bold","boxed"][currentIndex]})}
            StudioCheckBox{text:"Подсветка слова";checked:!!root.design.highlight;Layout.columnSpan:2;onClicked:root.change({highlight:checked})}
            StudioCheckBox{text:"Цензура текста при экспорте";checked:!!root.timeline.subtitles.censor_text;Layout.columnSpan:2;onClicked:root.timeline.setSubtitles({censor_text:checked})}
        }
        RowLayout{
            StudioLabel{text:"Реплики ("+(root.timeline.subtitles.cues||[]).length+")";font.bold:true;Layout.fillWidth:true}
            StudioButton {text:"+";enabled:root.timeline.duration>0;onClicked:root.edit(-1)}
            StudioButton {text:"Очистить";enabled:(root.timeline.subtitles.cues||[]).length>0;onClicked:root.timeline.clearCaptions()}
        }
        StudioField{Layout.fillWidth:true;placeholderText:"Найти реплику";text:root.cueSearch;onTextEdited:root.cueSearch=text}
        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;visible:root.filteredCues.length===0;text:root.cueSearch?"Нет совпадений":"Распознайте речь или добавьте реплику."}
        ListView{
            Layout.fillWidth:true;Layout.preferredHeight:180;clip:true;spacing:4;model:root.filteredCues
            delegate:RowLayout{
                required property var modelData
                required property int index
                width:ListView.view.width
                ColumnLayout{
                    Layout.fillWidth:true
                    StudioLabel{text:modelData.cue.start.toFixed(2)+"–"+modelData.cue.end.toFixed(2)+" с";font.pixelSize:11;color:(Theme.color("muted",backend.lightTheme))}
                    StudioLabel{text:modelData.cue.text;Layout.fillWidth:true;elide:Text.ElideRight}
                }
                StudioButton {text:"К реплике";onClicked:{root.timeline.pauseRequested();root.timeline.cursor=Math.min(root.timeline.duration,root.timeline.frame(modelData.cue.start))}}
                StudioButton {text:"Правка";onClicked:root.edit(modelData.index)}
                StudioButton {text:"×";onClicked:root.timeline.deleteCue(modelData.index)}
            }
        }
        RowLayout{
            StudioLabel{text:"Цензура звука ("+root.timeline.censorRanges.length+")";font.bold:true;Layout.fillWidth:true}
            StudioButton {text:"+ 0,2 с";enabled:root.timeline.censorEditable;onClicked:root.timeline.addCensor()}
            StudioButton {text:"Очистить";onClicked:root.timeline.clearCensor()}
        }
        ListView{
            Layout.fillWidth:true;Layout.preferredHeight:110;model:root.timeline.censorRanges;clip:true
            delegate:RowLayout{
                required property var modelData
                required property int index
                width:ListView.view.width
                StudioLabel{text:modelData.start.toFixed(2)+"–"+modelData.end.toFixed(2)+" с";Layout.fillWidth:true}
                StudioButton {text:"К интервалу";onClicked:{root.timeline.pauseRequested();root.timeline.cursor=Math.min(root.timeline.duration,root.timeline.frame(modelData.start))}}
                StudioButton {text:"×";onClicked:root.timeline.removeCensor(index)}
            }
        }
    }
}
