import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme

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
    property string eventSearch:""
    property int eventFilter:0
    property int previewSerial:0
    readonly property var events:detail.events||[]
    readonly property var candidates:events.filter(e=>e.status==="candidate")
    readonly property var filteredEvents:events.filter(e=>matchesEvent(e,eventSearch,eventFilter)).slice().reverse()
    function matchesEvent(e,q,mode){let manual=e.kind==="manual_marker"||!!(e.evidence||{}).manual;return (mode===0||mode===1&&manual||mode===2&&!manual)&&[e.kind,eventTitle(e),proof(e.evidence||{}),e.priority].join(" ").toLowerCase().includes(q.trim().toLowerCase())}
    function eventTitle(e){return ({manual_marker:"Ручная отметка",chat_audio:"Чат + аудио",chat_burst:"Всплеск чата",long_monologue:"Продолжительная речь",audio_visual:"Аудио / видео"})[e.kind]||e.kind||"Событие"}
    function breakdown(e){let ev=e.evidence||{},parts=ev.score_breakdown||{};if(ev.manual||e.kind==="manual_marker")return "Ручной выбор";return Object.keys({chat:0,speech:0,loudness:0,visual:0,correlation:0}).filter(k=>Number.isFinite(parts[k])).map(k=>({chat:"Чат",speech:"Речь",loudness:"Звук",visual:"Кадр",correlation:"Связь"})[k]+" "+Math.round(parts[k])).join(" · ")}
    function recoveryKey(id,align,d,off,min,max,n,h,g,only,ids){return JSON.stringify([id,align,d,String(off).trim(),min,max,n,h,g,only,ids])}
    function alignmentInfo(a){if(!a||!a.vod_duration_seconds)return "Сопоставление ещё не выполнено";let fp=a.fingerprint_sync||{},s=a.mode==="audio_fingerprint"?"Аудиосинхронизация · "+(fp.anchor_count||0)+" опорных точек"+(Number.isFinite(fp.drift_ppm)?" · дрейф "+Math.round(fp.drift_ppm)+" ppm":""):a.mode==="manual"?"Ручное смещение":"Смещение по времени Twitch VOD";return s+" · погрешность ±"+Number(a.uncertainty_seconds||0).toFixed(1)+" с. Не гарантия покадровой точности."}
    function captureHint(){if(!capturing)return "Наблюдение не активно.";if(!session.capture_started_at)return "Откройте панель захвата, выберите Twitch-вкладку и подтвердите доступ к аудио.";return summary.telemetry_health==="healthy"?"Захват работает в фоне. Область чата можно выделить в панели расширения.":summary.telemetry_health==="lost"?"Нет свежих сигналов. Проверьте Twitch-вкладку и панель расширения.":summary.telemetry_health==="delayed"?"Пакеты задерживаются. Дождитесь стабильного сигнала.":"Ожидание первого пакета телеметрии."}
    readonly property string currentKey:recoveryKey(session.id,alignment,delay.value,offset.text,threshold.value,budget.value,segmentLimit.value,handle.value,mergeGap.value,onlySelected.checked,selectedEvents)
    readonly property bool previewValid:previewKey===currentKey&&previewRanges.length>0
    readonly property var syncJob:backend.jobs.find(j=>j.kind==="live_fingerprint_align"&&j.source_id===session.vod_source_id&&["running","queued"].includes(j.status))||null
    function mark(){if(capturing&&!busy&&summary.telemetry_health==="healthy")backend.liveAction("marker",{note:marker.text,pre_roll_seconds:pre.value,post_roll_seconds:post.value})}
    function selectEvent(id,on){selectedEvents=on?Array.from(new Set(selectedEvents.concat([id]))):selectedEvents.filter(x=>x!==id)}
    function healthText(v){return ({healthy:"Стабильно",delayed:"Задержка",lost:"Нет сигнала",waiting:"Ожидание",armed:"Не подключено",stopped:"Остановлено",interrupted:"Прервано"})[v]||"Не активен"}
    function proof(e){let p=[];if(e.manual_note)p.push(e.manual_note);if(e.chat_messages_15s)p.push("Чат "+e.chat_messages_15s+"/15с");if(e.chat_unique_users_15s)p.push("Участников "+e.chat_unique_users_15s);if(e.speech_density_30)p.push("Речь "+Math.round(e.speech_density_30*100)+"%");if(e.speech_run_seconds)p.push("Речь "+Math.round(e.speech_run_seconds)+" с");if(e.loudness_spike)p.push("Громкость ×"+Number(e.loudness_ratio||0).toFixed(1));if(e.visual_event)p.push("Изменение кадра");return p.join(" · ")||"Признаки активности"}
    property string requestedKey:""
    function preview(){let p=recovery();if(!p)return;requestedKey=currentKey;pendingKey=String(++previewSerial)+":"+String(session.id);previewBusy=true;previewNotice="Расчёт диапазонов…";backend.previewLiveRecovery(p,pendingKey)}
    onSessionChanged:if(selectionSession!==String(session.id||"")){selectionSession=String(session.id||"");selectedEvents=[];previewRanges=[];previewKey="";previewBusy=false;pendingKey="";requestedKey="";eventSearch="";eventFilter=0;offset.text="";vod.text=session.vod_url||""}
    Connections{target:backend;function onLiveRecoveryPreview(token,result,error){if(token!==root.pendingKey)return;root.previewBusy=false;root.previewKey=error?"":root.requestedKey;root.previewRanges=error?[]:(result.ranges||[]);root.previewNotice=error||("Диапазонов: "+root.previewRanges.length+" · "+root.secs((result.summary||{}).duration_seconds))}}
    Shortcut{sequence:"Ctrl+M";enabled:root.active&&root.capturing&&!root.busy&&root.summary.telemetry_health==="healthy";onActivated:root.mark()}
    color:(Theme.color("panel",backend.lightTheme));radius:12;border.color:(Theme.color("border",backend.lightTheme))
    function secs(n){n=Math.max(0,Math.floor(Number(n)||0));return Math.floor(n/3600)+":"+String(Math.floor(n/60)%60).padStart(2,"0")+":"+String(n%60).padStart(2,"0")}
    function recovery(){
        let p={playback_delay_seconds:delay.value,min_score:threshold.value,max_total_seconds:budget.value*60,max_segments:segmentLimit.value,extra_handle_seconds:handle.value,merge_gap_seconds:mergeGap.value}
        if(onlySelected.checked){let ids=selectedEvents.filter(id=>candidates.some(e=>e.id===id));if(!ids.length){previewNotice="Выберите доступные события.";return null}p.event_ids=ids}
        if(offset.text.trim()){let n=Number(offset.text);if(!Number.isFinite(n)||n<0){notice.text="Некорректное смещение.";return null}p.manual_offset_seconds=n}
        return p
    }
    onActiveChanged:if(active){backend.refreshLive();backend.refreshLiveCapabilities()}
    // Session discovery / polling is owned by Backend, even off this page.
    ColumnLayout {
        anchors.fill:parent;anchors.margins:8;spacing:7
        property bool tipsOpen:false
        id:liveDesk
        RowLayout {
            Layout.fillWidth:true
            StudioLabel{text:"Live Scout";font.pixelSize:23;font.bold:true}
        Item{Layout.fillWidth:true}
        StudioButton{text:liveDesk.tipsOpen?"Скрыть инструкцию":"Как подключить эфир";glyph:"radio";onClicked:liveDesk.tipsOpen=!liveDesk.tipsOpen}
            StudioLabel{text:backend.liveBrowser.running?"Chromium открыт":"Chromium не запущен";color:backend.liveBrowser.running?(backend.lightTheme ? "#23734c" : "#62d6c6"):(Theme.color("muted",backend.lightTheme))}
            StudioButton{text:"Обновить";onClicked:{backend.refreshLive();backend.refreshLiveCapabilities()}}
        }
        StudioLabel{visible:liveDesk.tipsOpen;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Захват и анализ выбранной Twitch-вкладки выполняются существующим расширением в отдельном Chromium. Откройте эфир, затем выберите вкладку в панели захвата.";color:(Theme.color("muted",backend.lightTheme))}
        RowLayout{Layout.fillWidth:true;StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Захват: "+root.healthText(root.summary.telemetry_health)+" · "+(root.session.capture_tab_title||"Вкладка не выбрана")+" · "+(root.summary.telemetry_age_seconds!=null?root.summary.telemetry_age_seconds+" с с последнего пакета":"нет данных");color:root.summary.telemetry_health==="lost"?(Theme.color("warning",backend.lightTheme)):(Theme.color("muted",backend.lightTheme))}StudioButton{text:"Установить Chromium";visible:root.caps.playwright_chromium_installed===false;enabled:backend.connected&&!backend.busy;onClicked:backend.installComponent("browser","")}}
        StudioLabel{visible:!!text;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.captureHint();color:root.summary.telemetry_health==="lost"?(Theme.color("error",backend.lightTheme)):(Theme.color("muted",backend.lightTheme))}
        RowLayout{
            Layout.fillWidth:true
            StudioField{id:channel;Layout.fillWidth:true;placeholderText:"Логин Twitch (без URL)";help:"Введи имя Twitch-канала без ссылки. Live Scout будет искать эфир этого канала.";maximumLength:25}
            StudioCombo{id:profile;help:"Выбери профиль сигналов для Live Scout: универсальный, игровой, разговорный или подкастный.";model:["Универсальный","Игры","Разговорный","Подкаст"]}
            StudioButton{text:"Начать";enabled:backend.connected&&!root.busy&&!root.anyCapturing&&/^[a-zA-Z0-9_]{1,25}$/.test(channel.text.trim());onClicked:backend.startLive(channel.text.trim(),["universal","gaming","talk","podcast"][profile.currentIndex])}
            StudioButton{text:"Панель захвата";enabled:backend.connected&&!root.busy&&backend.liveBrowser.running===true;onClicked:backend.liveAction("browser/control-panel",{})}
            StudioButton{text:"Остановить";enabled:root.capturing&&!root.busy;onClicked:backend.liveAction("stop",{})}
        }
        StudioCombo{
            id:sessions;help:"Выбери активную или сохранённую сессию Live Scout, чтобы просмотреть её события и сигналы.";Layout.fillWidth:true;enabled:!root.busy;model:backend.liveSessions;textRole:"channel";valueRole:"id"
            displayText:root.session.id?(root.session.channel||"Сессия")+" · "+(root.session.status||"")+" · "+(root.session.started_at||""):"Выберите сессию"
            onActivated:backend.selectLive(currentValue)
            onModelChanged:{let n=indexOfValue(backend.liveSelected);if(n>=0)currentIndex=n}
        }
        RowLayout{
            Layout.fillWidth:true
            Repeater {
                model:[{k:"Время",v:root.secs(root.session.last_elapsed)},{k:"Сигнал",v:root.healthText(root.summary.telemetry_health)},{k:"Чат / мин",v:root.summary.telemetry_health==="healthy"?String(Math.round(root.signalsData.chat_rate_per_min||0)):"—"},{k:"Речь",v:root.summary.telemetry_health==="healthy"?Math.round((root.signalsData.speech_density_30||0)*100)+"%":"—"},{k:"Громкость",v:root.summary.telemetry_health==="healthy"?"×"+Number(root.signalsData.loudness_ratio||0).toFixed(1):"—"},{k:"Совпадение",v:root.summary.telemetry_health==="healthy"?Number(root.signalsData.active_signals||0)+"/4":"—"}]
                delegate:Rectangle {
                    required property var modelData
                    Layout.fillWidth:true;Layout.preferredHeight:65;color:(backend.lightTheme ? "#e8edf4" : "#171b21");radius:7
                    Column{anchors.centerIn:parent;spacing:4
                        StudioLabel{text:modelData.k;color:(Theme.color("muted",backend.lightTheme));font.pixelSize:12}
                        StudioLabel{text:modelData.v;font.pixelSize:18;font.bold:true}
                    }
                }
            }
        }
        RowLayout{Layout.fillWidth:true;StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Аудио: "+(root.summary.telemetry_health==="healthy"?(Number(root.signalsData.audio_rms||0)>.0001?"сигнал":"тишина / нет аудио"):"нет свежих данных")+"  |  Чат OCR: "+(root.caps.chat_ocr===true?(root.session.chat_messages||0)+" сообщений":root.caps.chat_ocr===false?"недоступен":"не проверен")+"  |  Аудиоотпечатки: "+(root.fingerprints.usable_count||0);color:(Theme.color("muted",backend.lightTheme))}StudioLabel{text:"Без live ASR / LLM";color:(Theme.color("muted",backend.lightTheme))}}
        SplitView{
            Layout.fillWidth:true;Layout.fillHeight:true
            Rectangle{
                SplitView.fillWidth:true;color:(Theme.color("surface",backend.lightTheme));radius:8
                ColumnLayout{
                    anchors.fill:parent;anchors.margins:12;spacing:8
                    StudioLabel{text:"Интересные моменты ("+(root.detail.events||[]).length+")";font.bold:true;font.pixelSize:17}
                    RowLayout{
                        StudioField{id:marker;Layout.fillWidth:true;placeholderText:"Ручная отметка";help:"Короткая заметка к текущему моменту эфира, чтобы потом понять, почему ты отметил этот участок.";maximumLength:180}
                        StudioButton{text:"Отметить · Ctrl+M";enabled:root.capturing&&!root.busy&&root.summary.telemetry_health==="healthy";onClicked:root.mark()}
                    }
                    RowLayout{
                        StudioLabel{text:"До / после, с"}
                        StudioSpinBox{id:pre;from:0;to:120;value:25;editable:true}
                        StudioSpinBox{id:post;from:0;to:120;value:30;editable:true}
                    }
                    RowLayout{Layout.fillWidth:true;StudioField{Layout.fillWidth:true;placeholderText:"Найти событие";text:root.eventSearch;onTextEdited:root.eventSearch=text}StudioCombo{model:["Все","Ручные","Автоматические"];currentIndex:root.eventFilter;onActivated:root.eventFilter=currentIndex}}
                    StudioCheckBox{id:onlySelected;text:"Восстанавливать только отмеченные события";enabled:!root.capturing;onClicked:if(!checked)root.selectedEvents=[]}
                    RowLayout{Layout.fillWidth:true;visible:onlySelected.checked;StudioLabel{Layout.fillWidth:true;text:"Выбрано: "+root.selectedEvents.length}StudioButton{text:"Все видимые";enabled:!root.capturing;onClicked:root.selectedEvents=Array.from(new Set(root.selectedEvents.concat(root.filteredEvents.filter(e=>e.status==="candidate").map(e=>e.id))))}StudioButton{text:"Снять";onClicked:root.selectedEvents=[]}}
                    StudioLabel{Layout.fillWidth:true;visible:!root.filteredEvents.length;wrapMode:Text.WordWrap;text:root.events.length?"Нет совпадений":"Пока нет событий. Кандидаты появятся при совпадении сигналов."}
                    ListView{
                        Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:5;model:root.filteredEvents
                        delegate:Rectangle{
                            required property var modelData
                            id:eventTile
                            width:ListView.view.width;height:Math.max(82,eventBody.implicitHeight+14);color:modelData.kind==="manual_marker"?(Theme.color("selected",backend.lightTheme)):(Theme.color("raised",backend.lightTheme));radius:6
                            RowLayout{anchors.fill:parent;anchors.margins:7
                                StudioCheckBox{visible:onlySelected.checked;enabled:!root.capturing&&eventTile.modelData.status==="candidate";checked:root.selectedEvents.includes(eventTile.modelData.id);onClicked:root.selectEvent(eventTile.modelData.id,checked)}
                                ColumnLayout{id:eventBody;Layout.fillWidth:true
                                    StudioLabel{text:root.eventTitle(eventTile.modelData)+" · "+(eventTile.modelData.kind==="manual_marker"?"Ручное":Math.round(eventTile.modelData.score||0)+"/100");Layout.fillWidth:true;elide:Text.ElideRight;font.bold:true}
                                    StudioLabel{text:root.secs(eventTile.modelData.start_sec||0)+" – "+root.secs(eventTile.modelData.end_sec||0);color:(Theme.color("muted",backend.lightTheme))}
                                    StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.proof(eventTile.modelData.evidence||{});color:(Theme.color("muted",backend.lightTheme));font.pixelSize:11}
                                    StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.breakdown(eventTile.modelData);visible:text!=="";color:Theme.color("muted",backend.lightTheme);font.pixelSize:11}
                                }
                            }
                        }
                    }
                }
            }
            Rectangle {
                SplitView.preferredWidth:390;SplitView.minimumWidth:300;color:(Theme.color("surface",backend.lightTheme));radius:8
                ScrollView {
                    id:recoveryScroll;anchors.fill:parent;anchors.margins:12;clip:true;rightPadding:14;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
                    ColumnLayout{
                        width:recoveryScroll.availableWidth;spacing:9
                        StudioLabel{text:"Восстановление из VOD";font.bold:true;font.pixelSize:17}
                        StudioLabel{text:root.session.vod_url||"Архив не привязан";Layout.fillWidth:true;wrapMode:Text.WrapAnywhere;color:(Theme.color("muted",backend.lightTheme))}
                        StudioField{id:vod;Layout.fillWidth:true;placeholderText:"https://www.twitch.tv/videos/…";help:"Вставь ссылку на архив Twitch, к которому нужно привязать текущую сессию."}
                        StudioButton{text:"Привязать VOD";Layout.fillWidth:true;enabled:!!root.session.id&&!root.capturing&&!root.busy&&vod.text.trim().length>0;onClicked:backend.liveAction("vod",{url:vod.text.trim()})}
                        GridLayout{
                            columns:2;Layout.fillWidth:true
                            StudioLabel{text:"Задержка, с"} StudioSpinBox{id:delay;from:0;to:180;value:15;editable:true}
                            StudioLabel{text:"Ручной offset"} StudioField{id:offset;Layout.fillWidth:true;placeholderText:"Авто";help:"Ручное смещение таймкодов, если автоматическая синхронизация Live Scout с VOD дала неточный результат."}
                            StudioLabel{text:"Минимальный балл"} StudioSpinBox{id:threshold;from:0;to:100;value:25;editable:true}
                            StudioLabel{text:"Лимит, мин."} StudioSpinBox{id:budget;from:1;to:360;value:60;editable:true}
                            StudioLabel{text:"Макс. диапазонов"} StudioSpinBox{id:segmentLimit;from:1;to:250;value:100;editable:true}
                            StudioLabel{text:"Контекст, с"} StudioSpinBox{id:handle;from:0;to:30;value:5;editable:true}
                            StudioLabel{text:"Склейка пауз, с"} StudioSpinBox{id:mergeGap;from:0;to:60;value:8;editable:true}
                        }
                        StudioButton{text:"Сопоставить таймкоды";Layout.fillWidth:true;enabled:!!root.session.vod_url&&!root.capturing&&!root.busy;onClicked:{let p=root.recovery();if(p)backend.liveAction("align",p)}}
                        RowLayout{
                            StudioCombo{id:radius;help:"Радиус поиска аудиоотпечатка вокруг предполагаемого таймкода.";model:[60,120,180,300];currentIndex:1}
                            StudioButton{text:"По аудиоотпечаткам";Layout.fillWidth:true;enabled:!!root.session.alignment&&!root.capturing&&!root.busy&&!!(root.detail.fingerprints||{}).available&&!root.syncJob;onClicked:backend.liveAction("fingerprint-align",{radius_seconds:Number(radius.currentText)})}
                        }
                        RowLayout{visible:!!root.syncJob;Layout.fillWidth:true;ProgressBar{Layout.fillWidth:true;from:0;to:100;value:Number((root.syncJob||{}).progress||0)}StudioButton{text:"Отменить";enabled:!!root.syncJob;onClicked:backend.cancel(root.syncJob.id)}}
                        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.alignment.vod_duration_seconds?"VOD "+root.secs(root.alignment.vod_duration_seconds)+" · Смещение "+Number(root.alignment.offset_seconds||0).toFixed(1)+" с"+(root.alignment.fingerprint_sync?" · Аудиосинхронизация":""):"Сопоставление ещё не выполнено";color:(Theme.color("muted",backend.lightTheme))}
                        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.alignmentInfo(root.alignment);font.pixelSize:11;color:Theme.color("muted",backend.lightTheme)}
                        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Аудиоотпечатки: "+(root.fingerprints.usable_count||0)+" / "+(root.fingerprints.count||0)+(Number.isFinite(root.fingerprints.coverage)?" · покрытие "+Math.round(root.fingerprints.coverage*100)+"%":"");font.pixelSize:11}
                        StudioButton{text:"Рассчитать диапазоны";Layout.fillWidth:true;enabled:!!root.session.alignment&&!root.capturing&&!root.busy&&!root.previewBusy&&!root.syncJob;onClicked:root.preview()}
                        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.previewNotice+(root.previewKey&&root.previewKey!==root.currentKey?" · параметры изменились, пересчитайте":"");color:(Theme.color("muted",backend.lightTheme))}
                        Repeater{model:root.previewValid?root.previewRanges:[];delegate:StudioLabel{required property var modelData;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.secs(modelData.start)+" – "+root.secs(modelData.end)+" · "+Math.round(modelData.score||0)+"/100"}}
                        StudioButton{text:"Загрузить рассчитанные моменты";Layout.fillWidth:true;enabled:root.previewValid&&!root.capturing&&!root.busy&&!root.syncJob;onClicked:{let p=root.recovery();if(p){backend.liveAction("recover",p);root.previewKey=""}}}
                    }
                }
            }
        }
        StudioLabel{id:notice;text:backend.liveNotice;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:(Theme.color("muted",backend.lightTheme))}
    }
}
