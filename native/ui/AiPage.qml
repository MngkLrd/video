import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme

Item {
    id:root
    property int tab:0
    property bool active:false
    signal useWhisper(string name)
    signal useQwen(string name)
    readonly property var comp:backend.components
    readonly property var deps:backend.dependencies
    readonly property var browser:backend.browserStatus
    readonly property bool installing:["running","checking"].includes(comp.phase)
    readonly property bool ready:backend.connected&&!backend.busy&&!installing&&comp.supported===true&&!comp.poll_error
    readonly property var whisperModels:comp.whisper_models||[]
    readonly property var installedQwen:(comp.qwen_models||[]).filter(n=>typeof n==="string"&&/^qwen[a-z0-9_.:-]*$/i.test(n))
    readonly property var offeredQwen:["qwen2.5:3b","qwen2.5:7b","qwen3.5:2b","qwen3.5:4b","qwen3.5:9b"]
    readonly property var qwenChoices:Array.from(new Set(offeredQwen.concat(installedQwen)))
    property string preferredQwen:"qwen2.5:7b"
    property bool showLog:false
    function whisperReady(name){return name==="all"?["tiny","base","small"].every(n=>whisperModels.includes(n)):whisperModels.includes(name)}
    function compatibility(whisper,models){return whisper&&models.length?"Whisper + Qwen: речь, субтитры и смысловой отбор.":whisper?"Whisper: речь и субтитры. Qwen не обязателен.":models.length?"Qwen доступен; для распознавания речи нужен Whisper.":"Поиск по звуку и кадрам доступен без моделей."}
    function phaseLabel(phase){return ({idle:"Ожидает",checking:"Проверка",running:"Установка",completed:"Готово",failed:"Ошибка"})[phase]||"Не проверено"}
    function progressKnown(v){return v!==null&&v!==undefined&&v!==""&&Number.isFinite(Number(v))}
    function whisperHelp(name){return ({tiny:"39 млн параметров · около 75 МБ. Самая быстрая, но чаще ошибается на шумной речи.",base:"74 млн · около 145 МБ. Лёгкая модель, но заметно уступает small и medium.",small:"244 млн · около 484 МБ. Хороший баланс точности и скорости.",medium:"769 млн · около 1,53 ГБ. Наиболее точная из доступных здесь, но требует больше памяти и времени.",all:"Комплект Tiny + Base + Small. Medium скачивается отдельно."})[name]||""}
    function diagnostic(){return ["Clipper AI",phaseLabel(comp.phase),comp.current||"",comp.model||"",comp.message||"",comp.poll_error||"","Whisper: "+whisperModels.join(", "),"Qwen: "+installedQwen.join(", "),"Ollama: "+(comp.ollama_installed?"установлена":"не подтверждена"),"FFmpeg: "+String(deps.ffmpeg),"FFprobe: "+String(deps.ffprobe),"OpenCV: "+String(deps.opencv),"Chromium: "+String(browser.chromium_installed),"",...(comp.log||[])].join("\n")}
    function retry(){if(!ready||comp.phase!=="failed")return;let kind=comp.current,name=comp.model||"";if(kind==="check"||["whisper","qwen","opencv","browser"].includes(kind))backend.installComponent(kind,name)}

    readonly property color accent:(Theme.color("accent",backend.lightTheme))
    readonly property color muted:(Theme.color("muted",backend.lightTheme))
    onActiveChanged:if(active)backend.refreshAi()
    onQwenChoicesChanged:{let i=qwenChoices.indexOf(preferredQwen);if(i>=0)qw.currentIndex=i}
    Timer{interval:4000;repeat:true;running:root.active;onTriggered:backend.refreshAi()}
    component Hint:StudioLabel{color:root.muted;wrapMode:Text.WordWrap;font.pixelSize:13;Layout.fillWidth:true}
    component Card:Rectangle{
        id:card
        default property alias body:content.data
        property string heading:""
        property string detail:""
        Layout.fillWidth:true;implicitHeight:content.implicitHeight+28;radius:7;color:(Theme.color("panel",backend.lightTheme));border.color:(Theme.color("border",backend.lightTheme))
        ColumnLayout{id:content;anchors.fill:parent;anchors.margins:14;spacing:9
            StudioLabel{text:card.heading;font.pixelSize:17;font.bold:true;Layout.fillWidth:true}
            Hint{text:card.detail;visible:text!==""}}
    }
    component Action:StudioButton{implicitHeight:31;font.pixelSize:12}
    ScrollView {
        id:aiScroll
        anchors.fill:parent;clip:true;rightPadding:14;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
        ColumnLayout{
            width:aiScroll.availableWidth;spacing:12
            RowLayout{Layout.fillWidth:true;ColumnLayout{Layout.fillWidth:true;StudioLabel{text:"AI-компоненты";font.pixelSize:26;font.bold:true}Hint{text:"Установка движков и моделей на этот компьютер."}}Action{text:"Проверить установку";enabled:backend.connected&&!root.installing&&!backend.busy;onClicked:backend.installComponent("check","")}}
            RowLayout{Layout.fillWidth:true;Repeater{model:[{title:"Whisper",ready:deps.faster_whisper},{title:"Ollama",ready:comp.ollama_installed},{title:"OpenCV",ready:deps.opencv},{title:"Chromium",ready:browser.chromium_installed}];delegate:Rectangle{required property var modelData;Layout.fillWidth:true;Layout.preferredHeight:58;radius:6;color:Theme.color("panel",backend.lightTheme);border.color:Theme.color("border",backend.lightTheme);ColumnLayout{anchors.fill:parent;anchors.margins:7;StudioLabel{text:modelData.title;font.bold:true}StudioLabel{text:modelData.ready===true?"Готов":modelData.ready===false?"Не установлен":"Не проверен";color:modelData.ready===true?(Theme.color("success",backend.lightTheme)):root.muted;font.pixelSize:12}}}}}
            Hint{visible:!!comp.poll_error;color:Theme.color("error",backend.lightTheme);text:"Нет ответа от сервера установки: "+(comp.poll_error||"")+". Последние известные статусы могут быть устаревшими."}
            Hint{visible:comp.supported===false;text:"Установка доступна в полной Windows-сборке."}
            Hint{text:root.compatibility(deps.faster_whisper===true,root.installedQwen)}
            Hint{visible:!backend.connected;color:(Theme.color("warning",backend.lightTheme));text:"Нет связи с движком. "+backend.notice}
            RowLayout{
                Layout.fillWidth:true
                Repeater{model:["Обзор","Речь и отбор","Видео и эфир"];delegate:StudioButton{
                    required property int index;required property string modelData
                    text:modelData;checked:root.tab===index;onClicked:root.tab=index
                }}
                Item{Layout.fillWidth:true}
            }
            GridLayout{
                Layout.fillWidth:true;columns:width>=1180?3:width>=750?2:1;columnSpacing:12;rowSpacing:12
                Card{
                    visible:root.tab===0||root.tab===0
                    heading:"Совместимость AI";detail:"Модели используются в зависимости от выбранного способа анализа.";Layout.alignment:Qt.AlignTop
                    GridLayout{Layout.fillWidth:true;columns:2
                        Repeater{model:[["Без моделей","Звук и кадры"],["Только Whisper","Речь и субтитры"],["Только Qwen","Оценка готового SRT"],["Whisper + Qwen","Речь и смысл эпизодов"]];delegate:Rectangle{required property var modelData;Layout.fillWidth:true;implicitHeight:65;radius:4;color:(backend.lightTheme ? "#e8edf4" : "#1b2027");border.color:(Theme.color("border",backend.lightTheme));ColumnLayout{anchors.fill:parent;anchors.margins:7;StudioLabel{text:modelData[0];font.bold:true;Layout.fillWidth:true;wrapMode:Text.WordWrap}Hint{text:modelData[1]}}}}
                    }
                }
                Card{
                    visible:root.tab===0||root.tab===1
                    heading:"Faster Whisper";detail:"Распознавание речи, субтитры и границы эпизодов.";Layout.alignment:Qt.AlignTop
                    Hint{text:deps.faster_whisper===true?"Движок установлен":deps.faster_whisper===false?"Движок не установлен":"Статус не получен";color:deps.faster_whisper===true?(Theme.color("success",backend.lightTheme)):root.muted}
                    StudioCombo {id:wh;Layout.fillWidth:true;model:["tiny","base","small","medium","all"];currentIndex:root.whisperModels.includes("medium")?3:root.whisperModels.includes("small")?2:root.whisperModels.includes("base")?1:0;help:root.whisperHelp(currentText)}
                    RowLayout{Layout.fillWidth:true;Action{Layout.fillWidth:true;text:root.whisperReady(wh.currentText)?"Готово":root.installing&&comp.current==="whisper"?"Установка…":wh.currentText==="all"?"Скачать комплект":deps.faster_whisper?"Скачать модель":"Установить";enabled:root.ready&&!root.whisperReady(wh.currentText);onClicked:backend.installComponent("whisper",wh.currentText)}
                        Action{Layout.fillWidth:true;text:"Использовать в анализе";enabled:wh.currentText!=="all"&&root.whisperReady(wh.currentText)&&deps.faster_whisper===true;onClicked:root.useWhisper(wh.currentText)}}
                    Hint{text:"Скачаны: "+(root.whisperModels.join(", ")||"нет подтверждённых моделей")}
                    Hint{text:root.whisperHelp(wh.currentText)}
                    Hint{text:"Автовыбор в анализе: Medium, если скачана; иначе Small, затем Base и Tiny."}
                }
                Card{
                    heading:"Состояние установки";detail:comp.message||"Нет активной установки";Layout.alignment:Qt.AlignTop
                    RowLayout{Layout.fillWidth:true;StudioLabel{text:root.phaseLabel(comp.phase);font.bold:true;Layout.fillWidth:true;color:comp.phase==="failed"?(Theme.color("error",backend.lightTheme)):root.accent}StudioLabel{text:root.progressKnown(comp.progress)?Math.round(Math.max(0,Math.min(100,Number(comp.progress))))+"%":""}}
                    ProgressBar{Layout.fillWidth:true;visible:root.installing||comp.phase==="completed";from:0;to:100;value:root.progressKnown(comp.progress)?Math.max(0,Math.min(100,Number(comp.progress))):0;indeterminate:root.installing&&!root.progressKnown(comp.progress)}
                    Hint{text:root.installing?("Компонент: "+(comp.current||"")+" "+(comp.model||"")+". Можно перейти в другой раздел."):comp.phase==="failed"?"Устраните причину ошибки и повторите операцию.":"Компоненты доступны в анализе и монтаже."}
                    Action{text:"Повторить";visible:comp.phase==="failed";enabled:root.ready||comp.current==="check"&&backend.connected&&!root.installing&&!backend.busy&&!comp.poll_error;onClicked:{if(comp.current==="check")backend.installComponent("check","");else root.retry()}}
                    StudioLabel{text:"Системные инструменты";font.bold:true}
                    Repeater{model:[["FFmpeg","ffmpeg"],["FFprobe","ffprobe"],["yt-dlp","yt_dlp"]];delegate:RowLayout{required property var modelData;Layout.fillWidth:true;StudioLabel{text:modelData[0];Layout.fillWidth:true}StudioLabel{text:deps[modelData[1]]===true?"Готов":deps[modelData[1]]===false?"Не найден":"Не проверен";color:deps[modelData[1]]===true?(Theme.color("success",backend.lightTheme)):root.muted}}}
                    RowLayout{Layout.fillWidth:true;Action{text:root.showLog?"Скрыть журнал":"Журнал установки";checkable:true;checked:root.showLog;onClicked:root.showLog=!root.showLog}Action{text:"Копировать";enabled:backend.connected;onClicked:backend.copyDiagnosticText(root.diagnostic())}}
                    TextArea{Layout.fillWidth:true;Layout.preferredHeight:Math.min(240,implicitHeight);visible:root.showLog;readOnly:true;selectByMouse:true;wrapMode:TextEdit.WrapAnywhere;text:(comp.log||[]).join("\n")||comp.message||"Нет записей";font.pixelSize:11}
                }
                Card{
                    visible:root.tab===0||root.tab===1
                    heading:"Qwen / Ollama";detail:"Локальная смысловая оценка реплик и моментов.";Layout.alignment:Qt.AlignTop
                    StudioCombo {id:qw;Layout.fillWidth:true;model:root.qwenChoices;currentIndex:Math.max(0,root.qwenChoices.indexOf(root.preferredQwen));onActivated:root.preferredQwen=currentText}
                    RowLayout{Layout.fillWidth:true;Action{Layout.fillWidth:true;text:root.installedQwen.includes(qw.currentText)?"Готово":root.installing&&comp.current==="qwen"?"Установка…":comp.ollama_installed?"Скачать Qwen":"Установить Ollama и Qwen";enabled:root.ready&&root.offeredQwen.includes(qw.currentText)&&!root.installedQwen.includes(qw.currentText);onClicked:backend.installComponent("qwen",qw.currentText)}
                        Action{Layout.fillWidth:true;text:"Использовать в анализе";enabled:root.installedQwen.includes(qw.currentText);onClicked:root.useQwen(qw.currentText)}}
                    Hint{text:"Локальные модели Qwen: "+(root.installedQwen.join(", ")||"нет подтверждённых моделей")}
                    Hint{text:"Уже скачанные модели доступны для выбора, даже если их нет в каталоге установщика."}
                    Hint{text:comp.ollama_running?"При последней проверке Ollama отвечала":comp.ollama_installed?"Ollama установлена · запуск по требованию":comp.ollama_installed===false?"Ollama не обнаружена":"Статус Ollama не получен"}
                    Action{text:"Проверить компоненты";glyph:"refresh";enabled:backend.connected&&!backend.busy&&!root.installing;onClicked:backend.installComponent("check","")}
                    Hint{text:"Уже работающий внешний сервер Ollama не останавливается."}
                }
                Card{
                    visible:root.tab===0||root.tab===2
                    heading:"OpenCV";detail:"Поиск лиц, вебкамера и автоматическое кадрирование.";Layout.alignment:Qt.AlignTop
                    Hint{text:deps.opencv===true?"В комплекте · готов к работе":deps.opencv===false?"Не установлен":"Статус не проверен";color:deps.opencv===true?(Theme.color("success",backend.lightTheme)):root.muted}
                    Action{text:deps.opencv===true?"Готово":"Установить OpenCV";enabled:root.ready&&deps.opencv!==true;onClicked:backend.installComponent("opencv","")}
                }
                Card{
                    visible:root.tab===0||root.tab===2
                    heading:"Chromium для Live Scout";detail:"Управляемый браузер для наблюдения за Twitch.";Layout.alignment:Qt.AlignTop
                    Hint{text:browser.chromium_installed===true?"Браузер установлен":browser.chromium_installed===false?"Не установлен":"Статус не проверен";color:browser.chromium_installed===true?(Theme.color("success",backend.lightTheme)):root.muted}
                    Action{text:browser.chromium_installed===true?"Готово":"Установить Playwright и Chromium";enabled:root.ready&&browser.chromium_installed!==true;onClicked:backend.installComponent("browser","")}
                }
            }
        }
    }
}
