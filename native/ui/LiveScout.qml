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
    color:"#202329";radius:12;border.color:"#343941"
    function secs(n){n=Math.max(0,Math.floor(Number(n)||0));return Math.floor(n/3600)+":"+String(Math.floor(n/60)%60).padStart(2,"0")+":"+String(n%60).padStart(2,"0")}
    function recovery(){
        let p={playback_delay_seconds:delay.value,min_score:threshold.value,max_total_seconds:budget.value*60,max_segments:100}
        if(offset.text.trim()){let n=Number(offset.text);if(!Number.isFinite(n)||n<0){notice.text="Некорректное смещение.";return null}p.manual_offset_seconds=n}
        return p
    }
    onActiveChanged:if(active)backend.refreshLive()
    Timer{interval:2500;repeat:true;running:root.active&&backend.connected;onTriggered:backend.refreshLive()}
    ColumnLayout {
        anchors.fill:parent;anchors.margins:18;spacing:12
        RowLayout {
            Layout.fillWidth:true
            Label{text:"Live Scout";font.pixelSize:23;font.bold:true}
            Item{Layout.fillWidth:true}
            Label{text:backend.liveBrowser.running?"Chromium открыт":"Chromium не запущен";color:backend.liveBrowser.running?"#62d6c6":"#a1a9b5"}
            Button{text:"Обновить";onClicked:backend.refreshLive()}
        }
        Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Захват и анализ выбранной Twitch-вкладки выполняются существующим расширением в отдельном Chromium. Откройте эфир, затем выберите вкладку в панели захвата.";color:"#a1a9b5"}
        RowLayout{
            Layout.fillWidth:true
            TextField{id:channel;Layout.fillWidth:true;placeholderText:"Логин Twitch (без URL)";maximumLength:25}
            ComboBox{id:profile;model:["Универсальный","Игры","Разговорный","Подкаст"]}
            Button{text:"Начать";enabled:backend.connected&&!root.busy&&!root.anyCapturing;onClicked:backend.startLive(channel.text.trim(),["universal","gaming","talk","podcast"][profile.currentIndex])}
            Button{text:"Панель захвата";enabled:backend.connected&&!root.busy&&backend.liveBrowser.running===true;onClicked:backend.liveAction("browser/control-panel",{})}
            Button{text:"Остановить";enabled:root.capturing&&!root.busy;onClicked:backend.liveAction("stop",{})}
        }
        ComboBox {
            id:sessions;Layout.fillWidth:true;enabled:!root.busy;model:backend.liveSessions;textRole:"channel";valueRole:"id"
            displayText:root.session.id?(root.session.channel||"Сессия")+" · "+(root.session.status||"")+" · "+(root.session.started_at||""):"Выберите сессию"
            onActivated:backend.selectLive(currentValue)
            onModelChanged:{let n=indexOfValue(backend.liveSelected);if(n>=0)currentIndex=n}
        }
        RowLayout{
            Layout.fillWidth:true
            Repeater {
                model:[{k:"Время",v:root.secs(root.session.last_elapsed)},{k:"Сигнал",v:root.summary.telemetry_health||"—"},{k:"Чат / мин",v:String(Math.round(root.signalsData.chat_rate_per_min||0))},{k:"Речь",v:Math.round((root.signalsData.speech_density_30||0)*100)+"%"},{k:"Громкость",v:"×"+Number(root.signalsData.loudness_ratio||0).toFixed(1)}]
                delegate:Rectangle {
                    required property var modelData
                    Layout.fillWidth:true;Layout.preferredHeight:65;color:"#171b21";radius:7
                    Column{anchors.centerIn:parent;spacing:4
                        Label{text:modelData.k;color:"#a1a9b5";font.pixelSize:12}
                        Label{text:modelData.v;font.pixelSize:18;font.bold:true}
                    }
                }
            }
        }
        SplitView{
            Layout.fillWidth:true;Layout.fillHeight:true
            Rectangle{
                SplitView.fillWidth:true;color:"#191c21";radius:8
                ColumnLayout{
                    anchors.fill:parent;anchors.margins:12;spacing:8
                    Label{text:"Интересные моменты ("+(root.detail.events||[]).length+")";font.bold:true;font.pixelSize:17}
                    RowLayout{
                        TextField{id:marker;Layout.fillWidth:true;placeholderText:"Ручная отметка";maximumLength:180}
                        Button{text:"Отметить";enabled:root.capturing&&!root.busy&&root.summary.telemetry_health==="healthy";onClicked:backend.liveAction("marker",{note:marker.text,pre_roll_seconds:pre.value,post_roll_seconds:post.value})}
                    }
                    RowLayout{
                        Label{text:"До / после, с"}
                        SpinBox{id:pre;from:0;to:120;value:25;editable:true}
                        SpinBox{id:post;from:0;to:120;value:30;editable:true}
                    }
                    ListView{
                        Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:5;model:(root.detail.events||[]).slice().reverse()
                        delegate:Rectangle{
                            required property var modelData
                            width:ListView.view.width;height:56;color:"#292e35";radius:6
                            ColumnLayout{
                                anchors.fill:parent;anchors.margins:7
                                Label{text:(modelData.title||modelData.kind||"Момент")+" · "+Math.round(modelData.score||0);Layout.fillWidth:true;elide:Text.ElideRight;font.bold:true}
                                Label{text:root.secs(modelData.start_sec||modelData.start||0)+" – "+root.secs(modelData.end_sec||modelData.end||0);color:"#a1a9b5"}
                            }
                        }
                    }
                }
            }
            Rectangle {
                SplitView.preferredWidth:390;SplitView.minimumWidth:300;color:"#191c21";radius:8
                ScrollView {
                    anchors.fill:parent;anchors.margins:12;clip:true;contentWidth:availableWidth
                    ColumnLayout{
                        width:parent.width;spacing:9
                        Label{text:"Восстановление из VOD";font.bold:true;font.pixelSize:17}
                        Label{text:root.session.vod_url||"Архив не привязан";Layout.fillWidth:true;wrapMode:Text.WrapAnywhere;color:"#a1a9b5"}
                        TextField{id:vod;Layout.fillWidth:true;placeholderText:"https://www.twitch.tv/videos/…"}
                        Button{text:"Привязать VOD";Layout.fillWidth:true;enabled:!!root.session.id&&!root.capturing&&!root.busy&&vod.text.trim().length>0;onClicked:backend.liveAction("vod",{url:vod.text.trim()})}
                        GridLayout{
                            columns:2;Layout.fillWidth:true
                            Label{text:"Задержка, с"} SpinBox{id:delay;from:0;to:180;value:15;editable:true}
                            Label{text:"Ручной offset"} TextField{id:offset;Layout.fillWidth:true;placeholderText:"Авто"}
                            Label{text:"Минимальный балл"} SpinBox{id:threshold;from:0;to:100;value:25;editable:true}
                            Label{text:"Лимит, мин."} SpinBox{id:budget;from:1;to:360;value:60;editable:true}
                        }
                        Button{text:"Сопоставить таймкоды";Layout.fillWidth:true;enabled:!!root.session.vod_url&&!root.capturing&&!root.busy;onClicked:{let p=root.recovery();if(p)backend.liveAction("align",p)}}
                        RowLayout{
                            ComboBox{id:radius;model:[60,120,180,300];currentIndex:1}
                            Button{text:"По аудиоотпечаткам";Layout.fillWidth:true;enabled:!!root.session.alignment&&!root.capturing&&!root.busy&&!!(root.detail.fingerprints||{}).available;onClicked:backend.liveAction("fingerprint-align",{radius_seconds:Number(radius.currentText)})}
                        }
                        Label{text:"Диапазонов: "+(root.detail.ranges||[]).length;Layout.fillWidth:true;color:"#a1a9b5"}
                        Button{text:"Загрузить выбранные моменты";Layout.fillWidth:true;enabled:!!root.session.alignment&&!root.capturing&&!root.busy;onClicked:{let p=root.recovery();if(p)backend.liveAction("recover",p)}}
                    }
                }
            }
        }
        Label{id:notice;text:backend.liveNotice;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:"#a1a9b5"}
    }
}
