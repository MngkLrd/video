import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "StudioTheme.js" as Theme

Item {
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
    clip:true;objectName:"captionStudio"
    readonly property var fonts:backend.captionFonts.length?backend.captionFonts:[{id:"legacy",name:"Arial"},{id:"open-sans-heavy",name:"Open Sans"},{id:"noto-sans",name:"Noto Sans"},{id:"noto-serif",name:"Noto Serif"}]
    readonly property var presets:backend.captionPresets.length?backend.captionPresets:builtins
    onVisibleChanged:if(visible&&backend.connected)backend.refreshCaptionCatalog()
    Connections {
        target:backend
        function onCaptionFontImported(id){if(root.visible)root.change({font_id:id})}
        function onStateChanged(){if(root.visible&&backend.connected&&!backend.captionFonts.length)backend.refreshCaptionCatalog()}
    }
    Connections{
        target:root.timeline
        function onSubtitlesChanged(){
            if(root.section===1&&(root.timeline.subtitles.cues||[]).length>0)root.section=0
        }
    }
    FileDialog {id:srtImport;title:"Импорт SRT";nameFilters:["Субтитры (*.srt)"];onAccepted:{
        let rows=backend.importSrt(selectedFile,root.timeline.duration)
        if(rows.length){root.timeline.checkpoint();root.section=0;root.cueSearch="";root.timeline.subtitles=Object.assign({},root.timeline.subtitles,{cues:rows});root.timeline.captionAnchor=root.timeline.timingSignature()}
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
        root.timeline.pauseRequested();editIndex=i
        let c=i>=0?timeline.subtitles.cues[i]:{start:Math.min(timeline.cursor,Math.max(0,timeline.duration-.1)),end:Math.min(timeline.duration,timeline.cursor+2),text:""}
        cueStart.text=c.start.toFixed(3);cueEnd.text=c.end.toFixed(3);cueText.text=c.text;cueDialog.open()
    }
    StudioDialog{
        id:cueDialog;objectName:"editCueDialog";onClosed:root.timeline.forceActiveFocus();title:"Субтитр";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel
        onAccepted:root.timeline.setCue(root.editIndex,{start:Number(cueStart.text),end:Number(cueEnd.text),text:cueText.text.trim()})
        ColumnLayout{
            width:320
            StudioField {id:cueStart;Layout.fillWidth:true;placeholderText:"Начало, сек."}
            StudioField {id:cueEnd;Layout.fillWidth:true;placeholderText:"Конец, сек."}
            TextArea{id:cueText;objectName:"cueText";Layout.fillWidth:true;Layout.preferredHeight:100;wrapMode:TextEdit.WordWrap;placeholderText:"Текст"}
        }
    }
    property int section: 0
    component SmallButton: StudioButton {
        glyph:""
        leftPadding:5;rightPadding:5;topPadding:2;bottomPadding:2
        implicitHeight:30;font.pixelSize:12
        Layout.minimumWidth:24
    }
    component TimeRow: Rectangle {
        id:line
        property string label
        property string title
        property string editName:""
        signal jump()
        signal change()
        signal remove()
        color:hot.hovered?Theme.color("hover",backend.lightTheme):Theme.color("raised",backend.lightTheme)
        radius:5
        HoverHandler{id:hot}
        RowLayout{
            anchors.fill:parent;anchors.leftMargin:5;anchors.rightMargin:3;spacing:3
            SmallButton{
                Layout.fillWidth:true;Layout.fillHeight:true
                help:"К этому моменту · "+line.label
                Accessible.name:line.label+" "+line.title
                background:Item{}
                contentItem:Column{
                    spacing:2
                    StudioLabel{width:parent.width;text:line.label;elide:Text.ElideRight;font.pixelSize:11;color:Theme.color("muted",backend.lightTheme)}
                    StudioLabel{width:parent.width;text:line.title;elide:Text.ElideRight;font.pixelSize:13}
                }
                onClicked:line.jump()
            }
            SmallButton{objectName:line.editName;text:"Правка";help:"Изменить текст или границы";onClicked:line.change()}
            SmallButton{text:"×";implicitWidth:26;help:"Удалить строку · Ctrl+Z вернёт её";Accessible.name:"Удалить строку";onClicked:line.remove()}
        }
    }
    ColumnLayout{
        anchors.fill:parent;spacing:5
        RowLayout{
            spacing:3;Layout.fillWidth:true
            Repeater{
                model:["Реплики","Речь","Стиль","Звук"]
                delegate:SmallButton{
                    required property int index
                    required property string modelData
                    text:modelData;primary:root.section===index;Layout.fillWidth:true
                    font.pixelSize:root.width<255?11:12
                    help:["Найти и редактировать реплики","Распознавание и файлы SRT","Оформление субтитров","Интервалы приглушения"][index]
                    onClicked:root.section=index
                }
            }
        }
        StackLayout{
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:0
            currentIndex:root.section
            ColumnLayout{
                spacing:4;Layout.minimumWidth:0;Layout.minimumHeight:0
                RowLayout{
                    Layout.fillWidth:true;spacing:4
                    StudioField{id:cueFilter;objectName:"cueFilter";Layout.fillWidth:true;Layout.minimumWidth:45;Layout.preferredHeight:30;placeholderText:"Найти · "+root.filteredCues.length;text:root.cueSearch;onTextEdited:root.cueSearch=text
                        onAccepted:root.timeline.forceActiveFocus()
                        Keys.onEscapePressed:{root.cueSearch="";root.timeline.forceActiveFocus()}}
                    SmallButton{text:"+ Реплика";enabled:root.timeline.duration>0;onClicked:root.edit(-1)}
                    SmallButton{text:"Очистить";enabled:(root.timeline.subtitles.cues||[]).length>0;help:"Удалить все реплики · Ctrl+Z вернёт их";onClicked:root.timeline.clearCaptions()}
                }
                Rectangle{
                    Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:0
                    radius:7;border.width:1;border.color:Theme.color("borderStrong",backend.lightTheme)
                    color:Theme.color("field",backend.lightTheme);clip:true
                    StableList{
                        id:cueList;objectName:"cueList";anchors.fill:parent;anchors.margins:4
                        rowHeight:48;spacing:4;rows:root.filteredCues;query:root.cueSearch
                        delegate:TimeRow{
                            required property var modelData
                            width:cueList.cardWidth;height:cueList.rowHeight
                            label:modelData.cue.start.toFixed(2)+" – "+modelData.cue.end.toFixed(2)+" с"
                            title:modelData.cue.text;editName:"editCue"+modelData.index
                            onJump:{root.timeline.showProject();root.timeline.selectCue(modelData.index);root.timeline.forceActiveFocus()}
                            onChange:root.edit(modelData.index)
                            onRemove:root.timeline.deleteCue(modelData.index)
                        }
                    }
                    Column{
                        anchors.centerIn:parent;width:Math.max(1,parent.width-30);spacing:4
                        visible:!root.filteredCues.length
                        StudioLabel{width:parent.width;horizontalAlignment:Text.AlignHCenter;elide:Text.ElideRight;text:root.cueSearch?"Нет совпадений":"Реплик пока нет"}
                        SmallButton{anchors.horizontalCenter:parent.horizontalCenter;text:root.cueSearch?"Сбросить поиск":"Распознать или открыть SRT";onClicked:{if(root.cueSearch)root.cueSearch="";else root.section=1}}
                    }
                }
            }
            ScrollView{
                Layout.minimumWidth:0;Layout.minimumHeight:0;clip:true;rightPadding:14
                ScrollBar.vertical.policy:ScrollBar.AlwaysOn
                ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
                ColumnLayout{
                    width:parent.width;spacing:6
                StudioCombo {id:whisper;Layout.fillWidth:true;model:["tiny","base","small","medium"];currentIndex:Math.max(0,["tiny","base","small","medium"].indexOf(root.selectedWhisper||root.recommendedWhisper));help:root.whisperHelp(currentText);onActivated:root.selectedWhisper=currentText}
                StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.whisperHelp(whisper.currentText);color:(Theme.color("muted",backend.lightTheme))}
                RowLayout{
                    SmallButton {text:root.whisperModels.includes(whisper.currentText)?"Модель установлена":"Скачать "+whisper.currentText;enabled:backend.connected&&!backend.busy&&!root.whisperModels.includes(whisper.currentText);onClicked:backend.installComponent("whisper",whisper.currentText)}
                    StudioCombo{id:language;Layout.fillWidth:true;model:["Авто","Русский","English","Українська"];help:"Если язык речи известен, укажите его вручную: это уменьшает ошибки определения языка."}
                }
                RowLayout{
                    SmallButton {text:"Создать субтитры";enabled:backend.connected&&!root.timeline.speechToken&&root.timeline.duration>0&&root.whisperModels.includes(whisper.currentText);onClicked:root.timeline.requestSpeech("captions",whisper.currentText,["auto","ru","en","uk"][language.currentIndex])}
                    SmallButton {text:"Автоцензура";enabled:backend.connected&&!root.timeline.speechToken&&root.timeline.duration>0&&root.whisperModels.includes(whisper.currentText);onClicked:root.timeline.requestSpeech("censor",whisper.currentText,["auto","ru","en","uk"][language.currentIndex])}
                }
                StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.timeline.speechStatus||"Автоматически распознаёт речь на всех активных аудиодорожках проекта.";color:(Theme.color("muted",backend.lightTheme))}
                SmallButton {text:"Отменить анализ";visible:!!root.timeline.speechJob;onClicked:backend.cancel(root.timeline.speechJob)}
                RowLayout{
                    SmallButton {text:"Импорт SRT";enabled:root.timeline.duration>0;onClicked:(root.timeline.subtitles.cues||[]).length?replaceSrt.open():srtImport.open()}
                    SmallButton {text:"Экспорт SRT";enabled:(root.timeline.subtitles.cues||[]).length>0&&root.timeline.captionAnchor===root.timeline.timingSignature();onClicked:srtExport.open()}
                }
                }
            }
            ScrollView{
                Layout.minimumWidth:0;Layout.minimumHeight:0;clip:true;rightPadding:14
                ScrollBar.vertical.policy:ScrollBar.AlwaysOn
                ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
                ColumnLayout{
                    width:parent.width;spacing:6
                StudioLabel{text:"Оформление";font.bold:true}
                StudioCombo {Layout.fillWidth:true;model:root.presets;textRole:"name";onActivated:if(root.presets[currentIndex])root.timeline.setSubtitles({design:root.presets[currentIndex].design})}
                RowLayout{
                    SmallButton {text:"Сохранить стиль";enabled:backend.connected;onClicked:presetDialog.open()}
                    SmallButton {text:"Импорт TTF/OTF";enabled:backend.connected;onClicked:fontDialog.open()}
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
                }
            }
            ColumnLayout{
                spacing:4;Layout.minimumWidth:0;Layout.minimumHeight:0
                RowLayout{
                    spacing:4;Layout.fillWidth:true
                    SmallButton{text:"+ 0,4 с";help:"Приглушить возле курсора · Ctrl+B";enabled:root.timeline.censorEditable;onClicked:root.timeline.addCensor()}
                    StudioLabel{text:"Всего "+root.timeline.censorRanges.length;Layout.fillWidth:true;elide:Text.ElideRight}
                    SmallButton{text:"Очистить";enabled:root.timeline.censorRanges.length>0;onClicked:root.timeline.clearCensor()}
                }
                Rectangle{
                    Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:0;radius:7
                    color:Theme.color("field",backend.lightTheme);border.color:Theme.color("borderStrong",backend.lightTheme)
                    StableList{
                        id:muteList;objectName:"muteList";anchors.fill:parent;anchors.margins:4;spacing:4
                        rowHeight:48;rows:root.timeline.censorRanges
                        delegate:TimeRow{
                            required property var modelData
                            required property int index
                            width:muteList.cardWidth;height:muteList.rowHeight
                            label:modelData.start.toFixed(2)+" – "+modelData.end.toFixed(2)+" с"
                            title:"К интервалу"
                            onJump:{root.timeline.showProject();root.timeline.selectCensor(index);root.timeline.forceActiveFocus()}
                            onChange:root.timeline.editCensorDialog(index)
                            onRemove:root.timeline.removeCensor(index)
                        }
                    }
                    StudioLabel{anchors.centerIn:parent;visible:!root.timeline.censorRanges.length;text:"Добавить интервал · Ctrl+B"}
                }
            }
        }
    }
}
