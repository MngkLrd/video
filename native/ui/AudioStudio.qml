import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme

ScrollView {
    id:root
    required property var timeline
    property bool monitorPlaying:false
    signal toggleMonitor()
    readonly property var masterLevels: {let l=0,r=0;for(let v of Object.values(timeline.audioLevels)){l+=v[0];r+=v[1]}return [l,r]}
    readonly property var selection:{
        let s=timeline.selection
        if(s&&s.track.type==="video"&&s.clip.link_id){
            for(let tr of timeline.tracks)if(tr.type==="audio"){
                let audio=tr.clips.find(c=>c.link_id===s.clip.link_id)
                if(audio)return {track:tr,clip:audio}
            }
        }
        return s
    }
    readonly property var clipData:selection?selection.clip:({})
    readonly property bool editable:!!selection&&selection.track.type!=="effects"&&!selection.track.locked
    readonly property var fx:clipData.audio_fx||({})
    readonly property var envelope:clipData.audio_envelope||{fade_in:0,fade_out:0,keyframes:[]}
    clip:true;rightPadding:14;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
    function patch(p){if(editable)timeline.patchClip(clipData.id,p)}
    function setFx(p){patch({audio_fx:Object.assign({gain_db:0,denoise:"off",highpass:false,compress:false,normalize:false},fx,p)})}
    function setEnvelope(p){patch({audio_envelope:Object.assign({fade_in:0,fade_out:0,keyframes:[]},envelope,p)})}
    function addKey(){
        if(!editable)return
        let pos=clipData.source_in+Math.max(0,Math.min(clipData.source_out-clipData.source_in,timeline.cursor-clipData.timeline_start))
        pos=Math.round(pos*1000)/1000
        let keys=(envelope.keyframes||[]).filter(k=>Math.abs(k.source_time-pos)>.001)
        if(keys.length>=32)return
        keys.push({source_time:pos,db:keyDb.value});keys.sort((a,b)=>a.source_time-b.source_time);setEnvelope({keyframes:keys})
    }
    function removeKey(i){let keys=timeline.clone(envelope.keyframes||[]);keys.splice(i,1);setEnvelope({keyframes:keys})}
    function audition(){
        if(!editable)return
        let c=clipData,span=c.source_out-c.source_in,offset=Math.max(0,Math.min(span-.04,timeline.cursor-c.timeline_start))
        timeline.pauseRequested()
        backend.previewDsp({source_id:c.source_id,start:c.source_in+offset,length:Math.min(15,span-offset),source_start:c.source_in,clip_duration:span,audio_fx:fx,audio_envelope:envelope,volume:c.volume===undefined?1:c.volume,track_db:selection.track.gain_db||0})
    }
    function levelText(n){return n>0?Math.max(-60,20*Math.log10(n)).toFixed(0)+" dBFS":"−∞"}
    function meterLevel(n){return n>0?Math.max(0,Math.min(1,(20*Math.log10(n)+60)/60)):0}
    component PeakMeter: Rectangle {
        id:meter
        property real peak:0
        implicitHeight:9;implicitWidth:75;radius:2;color:Theme.color("raised",backend.lightTheme);clip:true
        Rectangle{height:parent.height;width:parent.width*root.meterLevel(meter.peak);radius:2;color:Theme.meterColor(root.meterLevel(meter.peak),backend.lightTheme);Behavior on width{NumberAnimation{duration:110;easing.type:Easing.OutCubic}}}
    }
    component SmallLabel:StudioLabel{font.pixelSize:12;color:(Theme.color("muted",backend.lightTheme))}
    ColumnLayout {
        width:parent.width;spacing:7
        RowLayout{Layout.fillWidth:true;StudioLabel{text:"Аудиомикшер";font.bold:true;font.pixelSize:17;Layout.fillWidth:true}StudioButton{text:root.monitorPlaying?"Пауза":"Play";help:"Воспроизвести проект";enabled:root.timeline.duration>0;onClicked:root.toggleMonitor()}}
        Rectangle{Layout.fillWidth:true;implicitHeight:masterBody.implicitHeight+16;radius:10;color:Theme.color("surface",backend.lightTheme);border.color:Theme.color("border",backend.lightTheme)
            ColumnLayout{id:masterBody;anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:8;spacing:5
                RowLayout{Layout.fillWidth:true;StudioLabel{text:"MASTER · оценка";font.bold:true;Layout.fillWidth:true}SmallLabel{text:root.levelText(Math.max(root.masterLevels[0],root.masterLevels[1]))}}
                RowLayout{Layout.fillWidth:true;SmallLabel{text:"L"}PeakMeter{Layout.fillWidth:true;peak:root.masterLevels[0]}SmallLabel{text:"R"}PeakMeter{Layout.fillWidth:true;peak:root.masterLevels[1]}}
                SmallLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;visible:Math.max(root.masterLevels[0],root.masterLevels[1])>=1;color:Theme.color("error",backend.lightTheme);text:"Возможная перегрузка · сумма пиков, не измеренный мастер"}
            }
        }
        RowLayout{
            Layout.fillWidth:true
            StudioButton {text:backend.recording?"Стоп · "+backend.recordingSeconds+" с":"Запись микрофона";enabled:backend.recording||(backend.connected&&!backend.busy&&!timeline.recordAnchor);onClicked:backend.recording?backend.stopRecording(false):timeline.beginRecording()}
            StudioButton {text:"Отмена";visible:backend.recording;onClicked:backend.stopRecording(true)}
        }
        SmallLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Запись с курсора. Если место занято, WAV остаётся в медиатеке."}
        Repeater {
            model:root.timeline.tracks.filter(t=>["audio","video"].includes(t.type))
            delegate:ColumnLayout{
                id:track
                required property var modelData
                property var levels:root.timeline.audioLevels[modelData.id]||[0,0]
                Layout.fillWidth:true
                RowLayout{
                    StudioLabel{text:track.modelData.name;Layout.fillWidth:true;elide:Text.ElideRight}
                    StudioButton {text:"M";help:"Приглушить дорожку";enabled:!track.modelData.locked;checkable:true;checked:!!track.modelData.muted;onClicked:root.timeline.patchTrack(track.modelData.id,{muted:checked})}
                    StudioButton {text:"S";help:"Solo";enabled:!track.modelData.locked;checkable:true;checked:!!track.modelData.solo;onClicked:root.timeline.patchTrack(track.modelData.id,{solo:checked})}
                    StudioSpinBox{enabled:!track.modelData.locked;from:-60;to:12;editable:true;value:Math.round(track.modelData.gain_db||0);onValueModified:root.timeline.patchTrack(track.modelData.id,{gain_db:value})}
                }
                Slider{Layout.fillWidth:true;enabled:!track.modelData.locked;from:-60;to:12;stepSize:1;value:Number(track.modelData.gain_db||0);onPressedChanged:if(!pressed&&Math.round(value)!==Math.round(track.modelData.gain_db||0))root.timeline.patchTrack(track.modelData.id,{gain_db:Math.round(value)});onMoved:if(!pressed)root.timeline.patchTrack(track.modelData.id,{gain_db:Math.round(value)})}
                RowLayout{
                    StudioLabel{text:"L";font.pixelSize:10}
                    PeakMeter{Layout.fillWidth:true;peak:track.levels[0]}
                    StudioLabel{text:"R";font.pixelSize:10}
                    PeakMeter{Layout.fillWidth:true;peak:track.levels[1]}
                    SmallLabel{text:root.levelText(Math.max(track.levels[0],track.levels[1]))}
                }
            }
        }
        SmallLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Суммарная верхняя оценка пиков PCM по дорожкам. Черновое воспроизведение ограничивает усиление до 0 dB; итоговый микс и лимитер рассчитывает FFmpeg."}
        StudioLabel{text:"Выбранный клип";font.bold:true}
        StudioLabel{text:root.clipData.title||"Выберите клип";Layout.fillWidth:true;elide:Text.ElideRight}
        GridLayout{
            enabled:root.editable;columns:2;Layout.fillWidth:true
            StudioCheckBox{text:"Звук клипа";Layout.columnSpan:2;checked:root.clipData.audio_enabled!==false;onClicked:root.patch({audio_enabled:checked})}
            SmallLabel{text:"Усиление, дБ"}
            StudioSpinBox{from:-60;to:12;editable:true;value:Math.round(root.fx.gain_db||0);onValueModified:root.setFx({gain_db:value})}
            SmallLabel{text:"Шумоподавление"}
            StudioCombo {Layout.fillWidth:true;model:["Нет","Лёгкое","Среднее","Сильное"];currentIndex:Math.max(0,["off","light","medium","strong"].indexOf(root.fx.denoise||"off"));onActivated:root.setFx({denoise:["off","light","medium","strong"][currentIndex]})}
            StudioCheckBox{text:"Срез низких 80 Гц";checked:!!root.fx.highpass;Layout.columnSpan:2;onClicked:root.setFx({highpass:checked})}
            StudioCheckBox{text:"Компрессор";checked:!!root.fx.compress;Layout.columnSpan:2;onClicked:root.setFx({compress:checked})}
            StudioCheckBox{text:"Адаптивная громкость";checked:!!root.fx.normalize;Layout.columnSpan:2;onClicked:root.setFx({normalize:checked})}
            SmallLabel{text:"Fade-in, мс"}
            StudioSpinBox{from:0;to:Math.min(30000,Math.max(0,Math.round(((root.clipData.source_out||0)-(root.clipData.source_in||0))*1000)));stepSize:100;editable:true;value:Math.round((root.envelope.fade_in||0)*1000);onValueModified:root.setEnvelope({fade_in:value/1000})}
            SmallLabel{text:"Fade-out, мс"}
            StudioSpinBox{from:0;to:Math.min(30000,Math.max(0,Math.round(((root.clipData.source_out||0)-(root.clipData.source_in||0))*1000)));stepSize:100;editable:true;value:Math.round((root.envelope.fade_out||0)*1000);onValueModified:root.setEnvelope({fade_out:value/1000})}
        }
        RowLayout{
            StudioButton {text:"Авто-голос";enabled:root.editable;onClicked:root.setFx({gain_db:0,denoise:"medium",highpass:true,compress:true,normalize:true})}
            StudioButton {text:backend.dspBusy?"Подготовка…":backend.dspPlaying?"Стоп DSP":"Слушать DSP";enabled:backend.dspPlaying||backend.dspBusy||(root.editable&&backend.connected&&!backend.recording);onClicked:backend.dspPlaying||backend.dspBusy?backend.stopDsp():root.audition()}
        }
        StudioButton{text:"Сбросить обработку";enabled:root.editable;onClicked:root.patch({audio_fx:{gain_db:0,denoise:"off",highpass:false,compress:false,normalize:false},audio_envelope:{fade_in:0,fade_out:0,keyframes:[]}})}
        StudioLabel{text:"Автоматизация громкости";font.bold:true}
        RowLayout{
            StudioSpinBox{id:keyDb;from:-60;to:12;editable:true;value:0}
            StudioButton {text:"Ключ на курсоре";enabled:root.editable;onClicked:root.addKey()}
        }
        Repeater{
            model:root.envelope.keyframes||[]
            delegate:RowLayout{
                required property var modelData
                required property int index
                StudioLabel{text:modelData.source_time.toFixed(3)+" с · "+modelData.db+" dB";Layout.fillWidth:true}
                StudioButton{text:"К ключу";enabled:root.editable&&modelData.source_time>=root.clipData.source_in&&modelData.source_time<=root.clipData.source_out;onClicked:{root.timeline.pauseRequested();root.timeline.cursor=root.timeline.frame(root.clipData.timeline_start+modelData.source_time-root.clipData.source_in)}}
                StudioButton {text:"×";enabled:root.editable;onClicked:root.removeKey(index)}
            }
        }
        StudioButton {text:"Добавить приглушение 0,2 с";enabled:root.timeline.duration>.025;onClicked:root.timeline.addCensor()}
    }
}
