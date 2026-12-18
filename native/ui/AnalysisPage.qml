import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme
import QtMultimedia

Item {
    id:root
    property bool active:false
    property int tool:0
    property var picked:[]
    readonly property var source:backend.sources.find(s=>s.id===src.currentValue)||({})
    readonly property bool ready:backend.connected&&!backend.busy&&!!source.id
    readonly property var rows:backend.reviewItems.filter(v=>(tool===2||v.kind==="highlight")&&(tool!==2||decisionFilter.currentIndex===0||v.decision===["","pending","approved","rejected"][decisionFilter.currentIndex]))
    signal openMoment(string id,string name,real a,real b,bool add)
    function selectSource(id){let i=src.indexOfValue(id);if(i>=0){src.currentIndex=i;refresh()}}
    function refresh(){if(source.id)backend.refreshReview(source.id)}
    function options(){return {source_id:source.id,whisper_model:whisper.currentText,language:language.currentText,ollama_model:modelName.text.trim(),min_seconds:minLen.value,max_seconds:maxLen.value,limit:limit.value}}
    function submit(){
        if(!ready)return
        let o=options()
        if(tool===0){
            if(source.kind!=="vod"){status.text="Выберите Twitch VOD.";return}
            if(!source.duration){backend.analysisJob("vod-info",o);return}
            let a=Number(rangeA.text),b=rangeB.text.trim()?Number(rangeB.text):Number(source.duration)
            if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||b-a<3||b>source.duration+.5){status.text="Проверьте границы VOD.";return}
            Object.assign(o,{backend:method.currentIndex===0?"audio":"speech",scan_mode:"fast_audio",fast_chunk_seconds:120,range_start_seconds:a,range_end_seconds:b,discovery_only:true,genre:"auto",target_minutes:5,min_score:threshold.value,factory_mode:"reverse",assembly_mode:"auto",short_count:0,review_ollama:false,quality:"fast"})
            backend.analysisJob("remote-auto",o)
        }else if(tool===1){
            if(!source.local_path){status.text="Для этого анализа нужен локальный файл.";return}
            if(minLen.value>maxLen.value){status.text="Минимум превышает максимум.";return}
            Object.assign(o,{episode_revision:4,analysis_profile:qualityAsr.checked?"quality":"balanced",fast_asr:!qualityAsr.checked,llm_candidate_budget:12})
            o.backend=["audio","speech","ollama","visual","multimodal"][localMethod.currentIndex];backend.analysisJob("analyze",o)
        }else if(tool===2){
            Object.assign(o,{method:monoMethod.currentIndex?"silero":"transcript",min_seconds:monoLen.value,density:density.value/100,max_pause:pause.value})
            backend.analysisJob("monologues",o)
        }else{
            Object.assign(o,{target_minutes:target.value,min_score:threshold.value,order:order.currentIndex?"ranked":"chronological",factory_mode:"reverse",assembly_mode:"auto",max_scenes:200,approved_only:approved.checked,ollama_review:semantic.checked,aspect:"16:9",framing:"contain",quality:"balanced",smart_audio:true})
            backend.analysisJob("director",o)
        }
    }
    function toggle(id,on){if(on&&picked.length<20)picked=picked.concat([id]);else if(!on)picked=picked.filter(v=>v!==id)}
    onActiveChanged:if(active)refresh()
    onToolChanged:picked=[]
    Timer{interval:3500;repeat:true;running:root.active&&backend.connected;onTriggered:root.refresh()}
    ColumnLayout{
        anchors.fill:parent;spacing:8
        StudioLabel{text:["Ручной поиск Twitch","Анализ моментов","Монологи и редакторский отбор","AI Director"][root.tool];font.bold:true;font.pixelSize:25}
        RowLayout{
            Layout.fillWidth:true
            Repeater{model:["Twitch","Моменты","Монологи","AI Director"];delegate:StudioButton{required property int index;required property string modelData;text:modelData;checked:root.tool===index;onClicked:root.tool=index}}
            Item{Layout.fillWidth:true}
            StudioButton{text:"Обновить";enabled:root.ready;onClicked:root.refresh()}
        }
        RowLayout{
            visible:root.tool===0
            Layout.fillWidth:true
            StudioField{id:vod;Layout.fillWidth:true;placeholderText:"https://www.twitch.tv/videos/…";help:"Вставь ссылку на Twitch VOD, который нужно добавить в анализ."}
            StudioButton{text:"Добавить Twitch VOD";enabled:backend.connected&&!backend.busy&&/^https:\/\/(www\.)?twitch\.tv\/videos\/\d+\/?(\?.*)?$/.test(vod.text.trim());onClicked:backend.addVod(vod.text.trim())}
        }
        RowLayout{
            Layout.fillWidth:true
            StudioCombo{id:src;Layout.fillWidth:true;model:backend.sources.filter(s=>!["editor_audio","editor_image"].includes(s.kind));textRole:"name";valueRole:"id";onCurrentValueChanged:{root.picked=[];root.refresh()}}
            StudioButton{text:"Метаданные";enabled:root.ready&&root.source.kind==="vod";onClicked:backend.analysisJob("vod-info",{source_id:root.source.id})}
            StudioButton{text:"Загрузить VOD";enabled:root.ready&&root.source.kind==="vod"&&!root.source.local_path;onClicked:backend.analysisJob("download",{source_id:root.source.id})}
        }
        RowLayout{
            Layout.fillWidth:true;Layout.fillHeight:true;spacing:12
            Rectangle{
                Layout.preferredWidth:390;Layout.minimumWidth:300;Layout.fillHeight:true;color:(Theme.color("panel",backend.lightTheme));radius:6;border.color:(Theme.color("border",backend.lightTheme))
                ScrollView{
                    anchors.fill:parent;anchors.margins:12;clip:true;contentWidth:availableWidth
                    ColumnLayout{
                        width:parent.width;spacing:9
                        StudioLabel{text:"Настройки анализа";font.bold:true;font.pixelSize:17}
                        StudioLabel{visible:root.tool===0;text:"Режим поиска"}
                        StudioCombo{id:method;visible:root.tool===0;Layout.fillWidth:true;model:["Radar · звук","Deep Scan · речь"]}
                        RowLayout{visible:root.tool===0;Layout.fillWidth:true;StudioField{id:rangeA;text:"0";Layout.fillWidth:true;placeholderText:"Начало, сек."}StudioField{id:rangeB;Layout.fillWidth:true;placeholderText:"Конец, сек."}}
                        StudioCombo{id:localMethod;visible:root.tool===1;Layout.fillWidth:true;model:["Звук","Речь","Whisper + Qwen · 12 кандидатов","Кадры","Смешанный: звук + речь + видео"];currentIndex:4} 
                        StudioLabel{visible:root.tool===1&&localMethod.currentIndex===4;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Комбинирует речь, звуковую активность и движение в кадре. Работает без Qwen."}
                        StudioLabel{visible:root.tool===1&&localMethod.currentIndex===2;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Qwen проверяет только до 12 лучших кандидатов, а не весь VOD и не каждый шортс."}
                        StudioCheckBox{id:qualityAsr;visible:root.tool===1&&(localMethod.currentIndex===1||localMethod.currentIndex===2||localMethod.currentIndex===4);text:"Максимальная точность Whisper (медленнее)";checked:false}
                        StudioCombo{id:monoMethod;visible:root.tool===2;Layout.fillWidth:true;model:["Расшифровка Whisper","Silero VAD"]}
                        RowLayout{Layout.fillWidth:true;StudioLabel{text:"Whisper"}StudioCombo{id:whisper;Layout.fillWidth:true;model:["tiny","base","small","medium"];currentIndex:1}}
                        RowLayout{Layout.fillWidth:true;StudioLabel{text:"Язык"}StudioCombo{id:language;Layout.fillWidth:true;model:["auto","ru","en","uk","de","es","fr"]}}
                        StudioField{id:modelName;help:"Название локальной модели Ollama для дополнительной смысловой оценки.";visible:(root.tool===1&&localMethod.currentIndex===2)||root.tool===3;Layout.fillWidth:true;text:"qwen2.5:7b";placeholderText:"Модель Ollama"}
                        RowLayout{visible:root.tool===1;StudioLabel{text:"Длина, с"}StudioSpinBox{id:minLen;from:3;to:600;value:15;editable:true}StudioSpinBox{id:maxLen;from:3;to:600;value:90;editable:true}}
                        RowLayout{visible:root.tool===1;StudioLabel{text:"Лимит кандидатов"}StudioSpinBox{id:limit;from:1;to:200;value:40;editable:true}}
                        RowLayout{visible:root.tool===2;StudioLabel{text:"Монолог, сек."}StudioSpinBox{id:monoLen;from:10;to:3600;value:120;editable:true}}
                        RowLayout{visible:root.tool===2;StudioLabel{text:"Плотность, %"}StudioSpinBox{id:density;from:10;to:100;value:55;editable:true}}
                        RowLayout{visible:root.tool===2;StudioLabel{text:"Пауза, сек."}StudioSpinBox{id:pause;from:0;to:60;value:18;editable:true}}
                        RowLayout{visible:root.tool===0||root.tool===3;StudioLabel{text:"Мин. рейтинг"}StudioSpinBox{id:threshold;from:0;to:100;value:15;editable:true}}
                        RowLayout{visible:root.tool===3;StudioLabel{text:"Длина, мин"}StudioSpinBox{id:target;from:1;to:240;value:20;editable:true}}
                        StudioCombo{id:order;visible:root.tool===3;Layout.fillWidth:true;model:["Хронология","По рейтингу"]}
                        StudioCheckBox{id:approved;visible:root.tool===3;text:"Только одобренные"}
                        StudioCheckBox{id:semantic;visible:root.tool===3;text:"Проверка Qwen"}
                        StudioButton{Layout.fillWidth:true;text:root.tool===3?"Сформировать план":root.tool===2?"Найти монологи":"Найти моменты";enabled:root.ready;onClicked:root.submit()}
                        StudioLabel{id:status;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:(Theme.color("muted",backend.lightTheme));text:backend.notice}
                        StudioButton{visible:root.tool===0;Layout.fillWidth:true;text:"Проверить выбранные ("+root.picked.length+")";enabled:root.ready&&root.picked.length>0;onClicked:backend.analysisJob("refine-candidates",{source_id:root.source.id,candidate_ids:root.picked,whisper_model:whisper.currentText,language:language.currentText})}
                        StudioButton{visible:root.tool===0;Layout.fillWidth:true;text:"Экспорт выбранных Shorts";enabled:root.ready&&root.picked.length>0;onClicked:{
                            let clips=root.rows.filter(v=>root.picked.includes(v.id)).map(v=>({id:v.id,start:v.start,end:v.end,title:v.title}))
                            if(!clips.length||clips.some(v=>v.end-v.start<3||v.end-v.start>180)){status.text="Выберите фрагменты длиной 3–180 секунд.";return}
                            backend.analysisJob("quick-export",{source_id:root.source.id,clips:clips,aspect:"9:16",layout:"blur",quality:"balanced",whisper_model:whisper.currentText,subtitle_mode:"none"})
                        }}
                    }
                }
            }
            Rectangle{
                Layout.fillWidth:true;Layout.fillHeight:true;color:(Theme.color("panel",backend.lightTheme));radius:6;border.color:(Theme.color("border",backend.lightTheme))
                ColumnLayout{
                    anchors.fill:parent;anchors.margins:12;spacing:8
                    RowLayout{Layout.fillWidth:true;StudioLabel{Layout.fillWidth:true;font.bold:true;text:root.tool===3?"Монтажный план":"Найденные эпизоды · "+root.rows.length}StudioCombo{id:decisionFilter;visible:root.tool===2;model:["Все","Непроверенные","Одобренные","Отклонённые"]}}
                    StudioLabel{visible:root.tool===3;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:backend.directorPlan.metrics?backend.directorPlan.metrics.selected_count+" сцен · "+Math.round(backend.directorPlan.metrics.duration_seconds/60)+" мин":"Монтажный план ещё не сформирован."}
                    ColumnLayout{
                        Layout.fillWidth:true;Layout.fillHeight:true;visible:!root.rows.length&&root.tool!==3
                        Item{Layout.fillHeight:true}
                        StudioLabel{Layout.fillWidth:true;text:root.tool===2?"Нет монологов":"Как найти моменты";font.pixelSize:18;font.weight:Font.DemiBold;horizontalAlignment:Text.AlignHCenter}
                        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;horizontalAlignment:Text.AlignHCenter;color:Theme.color("muted",backend.lightTheme);text:root.tool===0?"Вставьте ссылку Twitch или выберите запись из медиатеки.\nНастройте отрезок слева и запустите поиск.":"Выберите исходное видео и запустите анализ на панели слева."}
                        Item{Layout.fillHeight:true}
                    }
                    ListView{
                        Layout.fillWidth:true;Layout.fillHeight:true;visible:count>0||root.tool===3;clip:true;spacing:6;model:root.tool===3?(backend.directorPlan.scenes||[]):root.rows
                        delegate:Rectangle{
                            id:tile
                            required property var modelData
                            width:ListView.view.width;implicitHeight:body.implicitHeight+16;height:implicitHeight;radius:5;color:(backend.lightTheme ? "#edf1f7" : "#282e37")
                            ColumnLayout{
                                id:body
                                anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:8;spacing:4
                                RowLayout{Layout.fillWidth:true;StudioCheckBox{visible:root.tool===0;checked:root.picked.includes(tile.modelData.id);onClicked:root.toggle(tile.modelData.id,checked)}
                                    Image{visible:root.tool!==3&&tile.modelData.kind==="highlight";Layout.preferredWidth:100;Layout.preferredHeight:56;source:visible?backend.highlightFrame(tile.modelData.id):"";fillMode:Image.PreserveAspectFit;asynchronous:true}
                                    ColumnLayout{Layout.fillWidth:true;StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;font.bold:true;text:tile.modelData.title||(tile.modelData.kind==="monologue"?"Речевой эпизод":"Момент")}StudioLabel{text:Number(tile.modelData.start||0).toFixed(1)+" – "+Number(tile.modelData.end||0).toFixed(1)+" с"+(tile.modelData.score!==undefined?" · "+Math.round(tile.modelData.score)+"/100":"");color:(Theme.color("muted",backend.lightTheme))}}
                                }
                                StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;maximumLineCount:4;elide:Text.ElideRight;text:tile.modelData.transcript||tile.modelData.reason||"";visible:text!==""}
                                RowLayout{
                                    Layout.fillWidth:true
                                    StudioButton{text:"Смотреть";enabled:!!root.source.local_path;onClicked:root.openMoment(root.source.id,root.source.name,tile.modelData.start,tile.modelData.end,false)}
                                    StudioButton{text:"На шкалу";enabled:!!root.source.local_path;onClicked:root.openMoment(root.source.id,root.source.name,tile.modelData.start,tile.modelData.end,true)}
                                    StudioButton{text:"Скачать фрагмент";visible:root.source.kind==="vod"&&!root.source.local_path;enabled:root.ready;onClicked:backend.analysisJob("section",{source_id:root.source.id,start:tile.modelData.start,end:tile.modelData.end})}
                                }
                                RowLayout{visible:root.tool===2;Layout.fillWidth:true;StudioLabel{Layout.fillWidth:true;text:tile.modelData.decision||"pending"}StudioButton{text:"Одобрить";enabled:root.ready;onClicked:backend.decideMoment(root.source.id,tile.modelData.kind,tile.modelData.id,"approved")}StudioButton{text:"Отклонить";enabled:root.ready;onClicked:backend.decideMoment(root.source.id,tile.modelData.kind,tile.modelData.id,"rejected")}StudioButton{text:"Сброс";enabled:root.ready;onClicked:backend.decideMoment(root.source.id,tile.modelData.kind,tile.modelData.id,"pending")}}
                            }
                        }
                    }
                }
            }
        }
    }
}
