import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id:root
    property bool active:false
    readonly property var detail:backend.liveDetail||({})
    readonly property var session:detail.session||({})
    readonly property var summary:detail.summary||({})
    readonly property var signalsData:summary.latest_signals||({})
    readonly property bool capturing:session.status==="capturing"
    readonly property bool busy:backend.liveBusy
    readonly property bool anyCapturing:backend.liveSessions.some(s=>s.status==="capturing")
    readonly property var caps:backend.liveCapabilities||({})
    readonly property var fingerprints:detail.fingerprints||({})
    readonly property var alignment:session.alignment||({})
    property var selectedEvents:[]
    property string selectionSession:""
    property var previewRanges:[]
    property string previewKey:""
    property string pendingKey:""
    property string previewNotice:""
    property bool previewBusy:false
    readonly property string currentKey:JSON.stringify([session.id,alignment,threshold.value,budget.value,segmentLimit.value,handle.value,mergeGap.value,onlySelected.checked,selectedEvents])
    readonly property bool previewValid:previewKey===currentKey&&previewRanges.length>0
    readonly property var syncJob:backend.jobs.find(j=>j.kind==="live_fingerprint_align"&&j.source_id===session.vod_source_id&&["running","queued"].includes(j.status))||null
    function mark(){if(capturing&&!busy&&summary.telemetry_health==="healthy")backend.liveAction("marker",{note:marker.text,pre_roll_seconds:pre.value,post_roll_seconds:post.value})}
    function selectEvent(id,on){selectedEvents=on?Array.from(new Set(selectedEvents.concat([id]))):selectedEvents.filter(x=>x!==id)}
    function healthText(v){return ({healthy:"Стабильно",delayed:"Задержка",lost:"Нет сигнала",waiting:"Ожидание",armed:"Не подключено",stopped:"Остановлено",interrupted:"Прервано"})[v]||"Не активен"}
    function proof(e){let p=[];if(e.manual_note)p.push(e.manual_note);if(e.chat_messages_15s)p.push("Чат "+e.chat_messages_15s+"/15с");if(e.speech_run_seconds)p.push("Речь "+Math.round(e.speech_run_seconds)+" с");if(e.loudness_spike)p.push("Громкость ×"+Number(e.loudness_ratio||0).toFixed(1));if(e.visual_event)p.push("Изменение кадра");return p.join(" · ")||"Признаки активности"}
    function preview(){let p=recovery();if(!p)return;pendingKey=currentKey;previewBusy=true;previewNotice="Расчёт диапазонов…";backend.previewLiveRecovery(p,pendingKey)}
    onSessionChanged:if(selectionSession!==String(session.id||"")){selectionSession=String(session.id||"");selectedEvents=[];previewRanges=[];previewKey="";previewBusy=false;pendingKey=""}
    Connections{target:backend;function onLiveRecoveryPreview(token,result,error){if(token!==root.pendingKey)return;root.previewBusy=false;root.previewKey=error?"":token;root.previewRanges=error?[]:(result.ranges||[]);root.previewNotice=error||("Диапазонов: "+root.previewRanges.length+" · "+root.secs((result.summary||{}).duration_seconds))}}
    Shortcut{sequence:"Ctrl+M";enabled:root.active&&root.capturing&&!root.busy&&root.summary.telemetry_health==="healthy";onActivated:root.mark()}
    color:(backend.lightTheme ? "#ffffff" : "#202329");radius:12;border.color:(backend.lightTheme ? "#c6cfdd" : "#343941")
    function secs(n){n=Math.max(0,Math.floor(Number(n)||0));return Math.floor(n/3600)+":"+String(Math.floor(n/60)%60).padStart(2,"0")+":"+String(n%60).padStart(2,"0")}
    function recovery(){
        let p={playback_delay_seconds:delay.value,min_score:threshold.value,max_total_seconds:budget.value*60,max_segments:segmentLimit.value,extra_handle_seconds:handle.value,merge_gap_seconds:mergeGap.value}
        if(onlySelected.checked){if(!selectedEvents.length){previewNotice="Выберите события.";return null}p.event_ids=selectedEvents}
        if(offset.text.trim()){let n=Number(offset.text);if(!Number.isFinite(n)||n<0){notice.text="Некорректное смещение.";return null}p.manual_offset_seconds=n}
        return p
    }
    onActiveChanged:if(active){backend.refreshLive();backend.refreshLiveCapabilities()}
    Timer{interval:2500;repeat:true;running:root.active&&backend.connected;onTriggered:backend.refreshLive()}
    ColumnLayout {
        anchors.fill:parent;anchors.margins:18;spacing:12
        RowLayout {
            Layout.fillWidth:true
            Label{text:"Live Scout";font.pixelSize:23;font.bold:true}
            Item{Layout.fillWidth:true}
            Label{text:backend.liveBrowser.running?"Chromium открыт":"Chromium не запущен";color:backend.liveBrowser.running?(backend.lightTheme ? "#23734c" : "#62d6c6"):(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
            StudioButton{text:"Обновить";onClicked:{backend.refreshLive();backend.refreshLiveCapabilities()}}
        }
        Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Захват и анализ выбранной Twitch-вкладки выполняются существующим расширением в отдельном Chromium. Откройте эфир, затем выберите вкладку в панели захвата.";color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
        RowLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Захват: "+root.healthText(root.summary.telemetry_health)+" · "+(root.session.capture_tab_title||"Вкладка не выбрана")+" · "+(root.summary.telemetry_age_seconds!=null?root.summary.telemetry_age_seconds+" с с последнего пакета":"нет данных");color:root.summary.telemetry_health==="lost"?(backend.lightTheme ? "#87500c" : "#e8b17b"):(backend.lightTheme ? "#4a566a" : "#a1a9b5")}StudioButton{text:"Установить Chromium";visible:root.caps.playwright_chromium_installed===false;enabled:backend.connected&&!backend.busy;onClicked:backend.installComponent("browser","")}}
        RowLayout{
            Layout.fillWidth:true
            StudioField{id:channel;Layout.fillWidth:true;placeholderText:"Логин Twitch (без URL)";maximumLength:25}
            StudioCombo{id:profile;model:["Универсальный","Игры","Разговорный","Подкаст"]}
            StudioButton{text:"Начать";enabled:backend.connected&&!root.busy&&!root.anyCapturing;onClicked:backend.startLive(channel.text.trim(),["universal","gaming","talk","podcast"][profile.currentIndex])}
            StudioButton{text:"Панель захвата";enabled:backend.connected&&!root.busy&&backend.liveBrowser.running===true;onClicked:backend.liveAction("browser/control-panel",{})}
            StudioButton{text:"Остановить";enabled:root.capturing&&!root.busy;onClicked:backend.liveAction("stop",{})}
        }
        StudioCombo{
            id:sessions;Layout.fillWidth:true;enabled:!root.busy;model:backend.liveSessions;textRole:"channel";valueRole:"id"
            displayText:root.session.id?(root.session.channel||"Сессия")+" · "+(root.session.status||"")+" · "+(root.session.started_at||""):"Выберите сессию"
            onActivated:backend.selectLive(currentValue)
            onModelChanged:{let n=indexOfValue(backend.liveSelected);if(n>=0)currentIndex=n}
        }
        RowLayout{
            Layout.fillWidth:true
            Repeater {
                model:[{k:"Время",v:root.secs(root.session.last_elapsed)},{k:"Сигнал",v:root.summary.telemetry_health||"—"},{k:"Чат / мин",v:root.summary.telemetry_health==="healthy"?String(Math.round(root.signalsData.chat_rate_per_min||0)):"—"},{k:"Речь",v:root.summary.telemetry_health==="healthy"?Math.round((root.signalsData.speech_density_30||0)*100)+"%":"—"},{k:"Громкость",v:root.summary.telemetry_health==="healthy"?"×"+Number(root.signalsData.loudness_ratio||0).toFixed(1):"—"},{k:"Совпадение",v:root.summary.telemetry_health==="healthy"?Number(root.signalsData.active_signals||0)+"/4":"—"}]
                delegate:Rectangle {
                    required property var modelData
                    Layout.fillWidth:true;Layout.preferredHeight:65;color:(backend.lightTheme ? "#e8edf4" : "#171b21");radius:7
                    Column{anchors.centerIn:parent;spacing:4
                        Label{text:modelData.k;color:(backend.lightTheme ? "#4a566a" : "#a1a9b5");font.pixelSize:12}
                        Label{text:modelData.v;font.pixelSize:18;font.bold:true}
                    }
                }
            }
        }
        RowLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Аудио: "+(root.summary.telemetry_health==="healthy"?(Number(root.signalsData.audio_rms||0)>.0001?"сигнал":"тишина / нет аудио"):"нет свежих данных")+"  |  Чат OCR: "+(root.caps.chat_ocr===true?(root.session.chat_messages||0)+" сообщений":root.caps.chat_ocr===false?"недоступен":"не проверен")+"  |  Аудиоотпечатки: "+(root.fingerprints.usable_count||0);color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}Label{text:"Без live ASR / LLM";color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}}
        SplitView{
            Layout.fillWidth:true;Layout.fillHeight:true
            Rectangle{
                SplitView.fillWidth:true;color:(backend.lightTheme ? "#e8edf4" : "#191c21");radius:8
                ColumnLayout{
                    anchors.fill:parent;anchors.margins:12;spacing:8
                    Label{text:"Интересные моменты ("+(root.detail.events||[]).length+")";font.bold:true;font.pixelSize:17}
                    RowLayout{
                        StudioField{id:marker;Layout.fillWidth:true;placeholderText:"Ручная отметка";maximumLength:180}
                        StudioButton{text:"Отметить · Ctrl+M";enabled:root.capturing&&!root.busy&&root.summary.telemetry_health==="healthy";onClicked:root.mark()}
                    }
                    RowLayout{
                        Label{text:"До / после, с"}
                        SpinBox{id:pre;from:0;to:120;value:25;editable:true}
                        SpinBox{id:post;from:0;to:120;value:30;editable:true}
                    }
                    CheckBox{id:onlySelected;text:"Восстанавливать только отмеченные события";enabled:!root.capturing;onClicked:if(!checked)root.selectedEvents=[]}
                    Label{visible:onlySelected.checked;text:"Выбрано: "+root.selectedEvents.length;color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
                    ListView{
                        Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:5;model:(root.detail.events||[]).slice().reverse()
                        delegate:Rectangle{
                            required property var modelData
                            id:eventTile
                            width:ListView.view.width;height:Math.max(82,eventBody.implicitHeight+14);color:modelData.kind==="manual_marker"?(backend.lightTheme ? "#dce8fa" : "#314862"):(backend.lightTheme ? "#edf1f7" : "#292e35");radius:6
                            RowLayout{anchors.fill:parent;anchors.margins:7
                                CheckBox{visible:onlySelected.checked;enabled:!root.capturing&&eventTile.modelData.status==="candidate";checked:root.selectedEvents.includes(eventTile.modelData.id);onClicked:root.selectEvent(eventTile.modelData.id,checked)}
                                ColumnLayout{id:eventBody;Layout.fillWidth:true
                                    Label{text:(({manual_marker:"Ручная отметка",chat_audio:"Чат + аудио",chat_burst:"Всплеск чата",long_monologue:"Продолжительная речь",audio_visual:"Аудио / видео"})[eventTile.modelData.kind]||eventTile.modelData.kind)+" · "+Math.round(eventTile.modelData.score||0);Layout.fillWidth:true;elide:Text.ElideRight;font.bold:true}
                                    Label{text:root.secs(eventTile.modelData.start_sec||0)+" – "+root.secs(eventTile.modelData.end_sec||0);color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
                                    Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.proof(eventTile.modelData.evidence||{});color:(backend.lightTheme ? "#4a566a" : "#b9c5d5");font.pixelSize:11}
                                }
                            }
                        }
                    }
                }
            }
            Rectangle {
                SplitView.preferredWidth:390;SplitView.minimumWidth:300;color:(backend.lightTheme ? "#e8edf4" : "#191c21");radius:8
                ScrollView {
                    anchors.fill:parent;anchors.margins:12;clip:true;contentWidth:availableWidth
                    ColumnLayout{
                        width:parent.width;spacing:9
                        Label{text:"Восстановление из VOD";font.bold:true;font.pixelSize:17}
                        Label{text:root.session.vod_url||"Архив не привязан";Layout.fillWidth:true;wrapMode:Text.WrapAnywhere;color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
                        StudioField{id:vod;Layout.fillWidth:true;placeholderText:"https://www.twitch.tv/videos/…"}
                        StudioButton{text:"Привязать VOD";Layout.fillWidth:true;enabled:!!root.session.id&&!root.capturing&&!root.busy&&vod.text.trim().length>0;onClicked:backend.liveAction("vod",{url:vod.text.trim()})}
                        GridLayout{
                            columns:2;Layout.fillWidth:true
                            Label{text:"Задержка, с"} SpinBox{id:delay;from:0;to:180;value:15;editable:true}
                            Label{text:"Ручной offset"} StudioField{id:offset;Layout.fillWidth:true;placeholderText:"Авто"}
                            Label{text:"Минимальный балл"} SpinBox{id:threshold;from:0;to:100;value:25;editable:true}
                            Label{text:"Лимит, мин."} SpinBox{id:budget;from:1;to:360;value:60;editable:true}
                            Label{text:"Макс. диапазонов"} SpinBox{id:segmentLimit;from:1;to:250;value:100;editable:true}
                            Label{text:"Контекст, с"} SpinBox{id:handle;from:0;to:30;value:5;editable:true}
                            Label{text:"Склейка пауз, с"} SpinBox{id:mergeGap;from:0;to:60;value:8;editable:true}
                        }
                        StudioButton{text:"Сопоставить таймкоды";Layout.fillWidth:true;enabled:!!root.session.vod_url&&!root.capturing&&!root.busy;onClicked:{let p=root.recovery();if(p)backend.liveAction("align",p)}}
                        RowLayout{
                            StudioCombo{id:radius;model:[60,120,180,300];currentIndex:1}
                            StudioButton{text:"По аудиоотпечаткам";Layout.fillWidth:true;enabled:!!root.session.alignment&&!root.capturing&&!root.busy&&!!(root.detail.fingerprints||{}).available&&!root.syncJob;onClicked:backend.liveAction("fingerprint-align",{radius_seconds:Number(radius.currentText)})}
                        }
                        RowLayout{visible:!!root.syncJob;Layout.fillWidth:true;ProgressBar{Layout.fillWidth:true;from:0;to:100;value:Number((root.syncJob||{}).progress||0)}StudioButton{text:"Отменить";enabled:!!root.syncJob;onClicked:backend.cancel(root.syncJob.id)}}
                        Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.alignment.vod_duration_seconds?"VOD "+root.secs(root.alignment.vod_duration_seconds)+" · Смещение "+Number(root.alignment.offset_seconds||0).toFixed(1)+" с"+(root.alignment.fingerprint_sync?" · Аудиосинхронизация":""):"Сопоставление ещё не выполнено";color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
                        StudioButton{text:"Рассчитать диапазоны";Layout.fillWidth:true;enabled:!!root.session.alignment&&!root.capturing&&!root.busy&&!root.previewBusy&&!root.syncJob;onClicked:root.preview()}
                        Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.previewNotice+(root.previewKey&&root.previewKey!==root.currentKey?" · параметры изменились, пересчитайте":"");color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
                        Repeater{model:root.previewValid?root.previewRanges:[];delegate:Label{required property var modelData;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.secs(modelData.start)+" – "+root.secs(modelData.end)+" · "+Math.round(modelData.score||0)+"/100"}}
                        StudioButton{text:"Загрузить рассчитанные моменты";Layout.fillWidth:true;enabled:root.previewValid&&!root.capturing&&!root.busy&&!root.syncJob;onClicked:{let p=root.recovery();if(p){backend.liveAction("recover",p);root.previewKey=""}}}
                    }
                }
            }
        }
        Label{id:notice;text:backend.liveNotice;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
    }
}
