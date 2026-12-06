import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id:root
    property bool active:false
    signal useWhisper(string name)
    signal useQwen(string name)
    readonly property var comp:backend.components
    readonly property var deps:backend.dependencies
    readonly property var browser:backend.browserStatus
    readonly property bool installing:["running","checking"].includes(comp.phase)
    readonly property bool ready:backend.connected&&!backend.busy&&!installing&&comp.supported===true
    readonly property color accent:(backend.lightTheme ? "#2864af" : "#80adf7")
    readonly property color muted:(backend.lightTheme ? "#4a566a" : "#a1a9b5")
    onActiveChanged:if(active)backend.refreshAi()
    Timer{interval:4000;repeat:true;running:root.active;onTriggered:backend.refreshAi()}
    component Hint:Label{color:root.muted;wrapMode:Text.WordWrap;font.pixelSize:13;Layout.fillWidth:true}
    component Card:Rectangle{
        id:card
        default property alias body:content.data
        property string heading:""
        property string detail:""
        Layout.fillWidth:true;implicitHeight:content.implicitHeight+28;radius:7;color:(backend.lightTheme ? "#ffffff" : "#20242b");border.color:(backend.lightTheme ? "#c6cfdd" : "#343b45")
        ColumnLayout{id:content;anchors.fill:parent;anchors.margins:14;spacing:9
            Label{text:card.heading;font.pixelSize:17;font.bold:true;Layout.fillWidth:true}
            Hint{text:card.detail;visible:text!==""}}
    }
    component Action:Button{
        id:btn
        implicitHeight:36
        background:Rectangle{radius:5;color:!btn.enabled?(backend.lightTheme ? "#edf1f7" : "#292d35"):btn.hovered?(backend.lightTheme ? "#dce8fa" : "#3b5275"):(backend.lightTheme ? "#dce8fa" : "#30486a");border.color:btn.enabled?(backend.lightTheme ? "#9babc0" : "#4b6c99"):(backend.lightTheme ? "#dee6f2" : "#353b45")}
        contentItem:Label{text:btn.text;color:btn.enabled?(backend.lightTheme ? "#225da8" : "#dceaff"):(backend.lightTheme ? "#627088" : "#858e9d");horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter;font.pixelSize:13}
    }
    ScrollView {
        anchors.fill:parent;clip:true;contentWidth:availableWidth
        ColumnLayout{
            width:Math.min(parent.width,1550);x:Math.max(0,(parent.width-width)/2);spacing:14
            RowLayout{Layout.fillWidth:true;ColumnLayout{Layout.fillWidth:true;Label{text:"AI-компоненты";font.pixelSize:26;font.bold:true}Hint{text:"Установка движков и моделей на этот компьютер."}}Action{text:"Проверить установку";enabled:backend.connected&&!root.installing&&!backend.busy;onClicked:backend.installComponent("check","")}}
            RowLayout{Layout.fillWidth:true;Repeater{model:[{title:"Whisper",ready:deps.faster_whisper},{title:"Ollama",ready:comp.ollama_installed},{title:"OpenCV",ready:deps.opencv},{title:"Chromium",ready:browser.chromium_installed}];delegate:Rectangle{required property var modelData;Layout.fillWidth:true;Layout.preferredHeight:58;radius:6;color:backend.lightTheme?"#ffffff":"#20242b";border.color:backend.lightTheme?"#c6cfdd":"#343b45";ColumnLayout{anchors.fill:parent;anchors.margins:7;Label{text:modelData.title;font.bold:true}Label{text:modelData.ready===true?"Готов":modelData.ready===false?"Не установлен":"Не проверен";color:modelData.ready===true?(backend.lightTheme?"#23734c":"#7ed4b0"):root.muted;font.pixelSize:12}}}}}
            Hint{visible:!backend.connected;color:(backend.lightTheme ? "#87500c" : "#e8b17b");text:"Нет связи с движком. "+backend.notice}
            GridLayout{
                Layout.fillWidth:true;columns:width>=1100?3:2;columnSpacing:12;rowSpacing:12
                Card{
                    heading:"Совместимость AI";detail:"Модели используются в зависимости от выбранного способа анализа.";Layout.alignment:Qt.AlignTop
                    GridLayout{Layout.fillWidth:true;columns:2
                        Repeater{model:[["Без моделей","Звук и кадры"],["Только Whisper","Речь и субтитры"],["Только Qwen","Оценка готового SRT"],["Whisper + Qwen","Речь и смысл эпизодов"]];delegate:Rectangle{required property var modelData;Layout.fillWidth:true;implicitHeight:65;radius:4;color:(backend.lightTheme ? "#e8edf4" : "#1b2027");border.color:(backend.lightTheme ? "#c6cfdd" : "#343b45");ColumnLayout{anchors.fill:parent;anchors.margins:7;Label{text:modelData[0];font.bold:true;Layout.fillWidth:true;wrapMode:Text.WordWrap}Hint{text:modelData[1]}}}}
                    }
                }
                Card{
                    heading:"Faster Whisper";detail:"Распознавание речи, субтитры и границы эпизодов.";Layout.alignment:Qt.AlignTop
                    Hint{text:deps.faster_whisper===true?"Движок установлен":deps.faster_whisper===false?"Движок не установлен":"Статус не получен";color:deps.faster_whisper===true?(backend.lightTheme ? "#23734c" : "#7ed4b0"):root.muted}
                    StudioCombo {id:wh;Layout.fillWidth:true;model:["tiny","base","small","medium","all"];currentIndex:1}
                    RowLayout{Layout.fillWidth:true;Action{Layout.fillWidth:true;text:(comp.whisper_models||[]).includes(wh.currentText)?"Готово":"Установить";enabled:root.ready&&!(comp.whisper_models||[]).includes(wh.currentText);onClicked:backend.installComponent("whisper",wh.currentText)}
                        Action{Layout.fillWidth:true;text:"Использовать в анализе";enabled:(comp.whisper_models||[]).includes(wh.currentText);onClicked:root.useWhisper(wh.currentText)}}
                    Hint{text:"Скачаны: "+((comp.whisper_models||[]).join(", ")||"нет моделей")}
                }
                Card{
                    heading:"Состояние установки";detail:comp.message||"Нет активной установки";Layout.alignment:Qt.AlignTop
                    ProgressBar{Layout.fillWidth:true;from:0;to:100;value:Number(comp.progress||0);indeterminate:root.installing&&comp.progress==null}
                    Hint{text:"Установка выполняется независимо от выбранной страницы."}
                    Label{text:"Системные инструменты";font.bold:true}
                    Repeater{model:[["FFmpeg","ffmpeg"],["FFprobe","ffprobe"],["yt-dlp","yt_dlp"]];delegate:RowLayout{required property var modelData;Layout.fillWidth:true;Label{text:modelData[0];Layout.fillWidth:true}Label{text:deps[modelData[1]]===true?"Готов":deps[modelData[1]]===false?"Не найден":"Не проверен";color:deps[modelData[1]]===true?(backend.lightTheme ? "#23734c" : "#7ed4b0"):root.muted}}}
                    Hint{text:(comp.log||[]).slice(-3).join("\n");visible:text!==""}
                }
                Card{
                    heading:"Qwen / Ollama";detail:"Локальная смысловая оценка реплик и моментов.";Layout.alignment:Qt.AlignTop
                    StudioCombo {id:qw;Layout.fillWidth:true;model:["qwen2.5:3b","qwen2.5:7b","qwen3.5:2b","qwen3.5:4b","qwen3.5:9b"];currentIndex:1}
                    RowLayout{Layout.fillWidth:true;Action{Layout.fillWidth:true;text:(comp.qwen_models||[]).includes(qw.currentText)?"Готово":"Установить";enabled:root.ready&&!(comp.qwen_models||[]).includes(qw.currentText);onClicked:backend.installComponent("qwen",qw.currentText)}
                        Action{Layout.fillWidth:true;text:"Использовать в анализе";enabled:(comp.qwen_models||[]).includes(qw.currentText);onClicked:root.useQwen(qw.currentText)}}
                    Hint{text:"Локальные модели: "+((comp.qwen_models||[]).join(", ")||"нет")}
                    Hint{text:comp.ollama_running?"Ollama запущена":comp.ollama_installed?"Ollama установлена · запуск по требованию":"Ollama не обнаружена"}
                    Hint{text:"Уже работающий внешний сервер Ollama не останавливается."}
                }
                Card{
                    heading:"OpenCV";detail:"Поиск лиц, вебкамера и автоматическое кадрирование.";Layout.alignment:Qt.AlignTop
                    Hint{text:deps.opencv===true?"В комплекте · готов к работе":deps.opencv===false?"Не установлен":"Статус не проверен";color:deps.opencv===true?(backend.lightTheme ? "#23734c" : "#7ed4b0"):root.muted}
                    Action{text:deps.opencv===true?"Готово":"Установить OpenCV";enabled:root.ready&&deps.opencv!==true;onClicked:backend.installComponent("opencv","")}
                }
                Card{
                    heading:"Chromium для Live Scout";detail:"Управляемый браузер для наблюдения за Twitch.";Layout.alignment:Qt.AlignTop
                    Hint{text:browser.chromium_installed===true?"Браузер установлен":browser.chromium_installed===false?"Не установлен":"Статус не проверен";color:browser.chromium_installed===true?(backend.lightTheme ? "#23734c" : "#7ed4b0"):root.muted}
                    Action{text:browser.chromium_installed===true?"Готово":"Установить Playwright и Chromium";enabled:root.ready&&browser.chromium_installed!==true;onClicked:backend.installComponent("browser","")}
                }
            }
        }
    }
}
