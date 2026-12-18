import QtQuick
import "PreviewMath.js" as PreviewMath
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtMultimedia
import "StudioTheme.js" as Theme

Item {
    id:root
    property bool styling:false
    property bool active:false
    property string exportId:""
    property var cues:[]
    property var design:({font_id:"legacy",style:"clean",position:"bottom",size:100,color:"#ffffff",accent:"#ffdb35",outline_color:"#000000",outline:6.5,shadow:0,highlight:false,animation:"none"})
    property bool captionCensor:false
    property bool dirty:false
    property bool loading:false
    property bool saving:false
    property bool loaded:false
    property bool cleanAvailable:false
    property bool sidecarExists:false
    property bool showOverlay:true
    property real duration:0
    property string token:""
    property string notice:"Выберите готовое видео."
    property int cueIndex:-1
    property int serial:0
    signal selectExport(string id)
    function clone(v){return JSON.parse(JSON.stringify(v))}
    function load(){
        player.stop();loaded=false;loading=false;dirty=false;cues=[];duration=0;sidecarExists=false;cleanAvailable=false
        if(!exportId||!backend.connected)return
        token=exportId+":"+(++serial);loading=true;notice="Загрузка субтитров…";backend.loadExportSubtitles(exportId,token)
    }
    function askSwitch(id){if(saving||loading)return;if(dirty){switchDialog.nextId=id;switchDialog.open()}else selectExport(id)}
    function patchDesign(p){if(!loaded||saving)return;design=Object.assign({},design,p);dirty=true}
    function edit(i){if(!loaded||saving)return;cueIndex=i;let a=Math.min(player.position/1000,Math.max(0,duration-.1)),row=i>=0?cues[i]:{start:a,end:Math.min(duration,a+2),text:""};cueStart.text=Number(row.start).toFixed(3);cueEnd.text=Number(row.end).toFixed(3);cueText.text=row.text;editDialog.open()}
    function commitCue(){
        let a=Number(cueStart.text),b=Number(cueEnd.text),tx=cueText.text.trim()
        if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||b<=a||b>duration+.001||b-a>120||!tx){notice="Проверьте границы и текст реплики.";return}
        let rows=clone(cues),original=cueIndex>=0?rows[cueIndex]:null,row={start:a,end:b,text:tx}
        row=PreviewMath.editedCue(original,row)
        if(cueIndex<0)rows.push(row);else rows[cueIndex]=row
        rows.sort((a,b)=>a.start-b.start||a.end-b.end);cues=rows;dirty=true
    }
    function save(){
        if(!loaded||saving||!dirty)return
        saving=true;token=exportId+":"+(++serial);notice="Сохранение SRT…"
        backend.saveExportSubtitles(exportId,{cues:cues,caption_design:design,caption_censor:captionCensor},token)
    }
    function render(){if(!loaded||dirty||saving||!sidecarExists||!cues.length)return;backend.renderExportSubtitles(exportId,{caption_design:design,style:design.style||"clean",position:design.position||"bottom",size:design.size||100,quality:["fast","balanced","high"][quality.currentIndex]});notice="Запрос на пересборку отправлен. Проверьте очередь."}
    onExportIdChanged:load()
    onActiveChanged:{if(!active)player.pause();else {backend.refreshCaptionCatalog();if(exportId&&!loaded&&!loading)load()}}
    Connections{
        target:backend
        function onExportSubtitlesLoaded(t,res,error){
            if(t!==root.token)return;root.loading=false
            if(error){root.notice=error;return}
            root.cues=res.cues||[];root.duration=Number(res.duration||0);root.design=Object.assign({font_id:"legacy",style:"clean",position:"bottom",size:100,color:"#ffffff",accent:"#ffdb35",outline_color:"#000000",outline:6.5,shadow:0,highlight:false,animation:"none"},res.caption_design||{})
            root.captionCensor=!!res.caption_censor;root.cleanAvailable=!!res.clean_available;root.sidecarExists=!!res.exists;root.loaded=true;root.dirty=false;root.notice=res.exists?"Субтитры загружены.":"Нет SRT. Добавьте реплики или импортируйте файл."
        }
        function onExportSubtitlesSaved(t,error){if(t!==root.token)return;root.saving=false;if(error){root.notice=error;return}root.dirty=false;root.sidecarExists=true;root.notice="SRT сохранён. Видео не изменено."}
    }
    StudioDialog{id:switchDialog;title:"Отменить несохранённые изменения?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;property string nextId:"";onAccepted:{root.dirty=false;root.selectExport(nextId)}}
    StudioDialog{id:editDialog;title:"Реплика";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onAccepted:root.commitCue()
        ColumnLayout{width:360;RowLayout{StudioLabel{text:"Начало, с"}StudioField{id:cueStart;Layout.fillWidth:true}StudioLabel{text:"Конец, с"}StudioField{id:cueEnd;Layout.fillWidth:true}}TextArea{id:cueText;Layout.fillWidth:true;Layout.preferredHeight:110;wrapMode:TextEdit.WordWrap}}
    }
    StudioDialog{id:renderWarning;title:"Чистого мастера нет";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onAccepted:root.render();StudioLabel{width:360;wrapMode:Text.WordWrap;text:"Если в исходном MP4 уже вшиты субтитры, они останутся. Новый файл может содержать два слоя текста. Продолжить?"}}
    StudioDialog{id:replaceDialog;title:"Заменить реплики из SRT?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onAccepted:importFile.open()}
    FileDialog{id:importFile;title:"Импорт SRT";nameFilters:["Субтитры (*.srt)"];onAccepted:{let rows=backend.importSrt(selectedFile,root.duration);if(rows.length){root.cues=rows;root.dirty=true}}}
    FileDialog{id:saveFile;title:"Экспорт SRT";fileMode:FileDialog.SaveFile;defaultSuffix:"srt";nameFilters:["Субтитры (*.srt)"];onAccepted:backend.exportSrt(selectedFile,root.cues)}
    MediaPlayer{id:player;source:root.loaded?(root.cleanAvailable?backend.exportCleanUrl(root.exportId):backend.mediaUrl(root.exportId,true)):"";audioOutput:AudioOutput{}
        videoOutput:video}
    // Adapter reuses the same caption preview as the timeline, without changing its project.
    QtObject{id:previewTimeline;property var subtitles:({design:root.design,cues:root.cues});property real cursor:player.position/1000;property string captionAnchor:"export";function timingSignature(){return "export"}}
    ColumnLayout{
        anchors.fill:parent;spacing:10
        RowLayout{Layout.fillWidth:true;StudioLabel{text:"Субтитры готовых видео";font.pixelSize:24;font.bold:true;Layout.fillWidth:true}StudioLabel{text:root.dirty?"Несохранённые изменения":"";color:(Theme.color("warning",backend.lightTheme))}}
        RowLayout{Layout.fillWidth:true
            StudioCombo{id:results;Layout.fillWidth:true;model:backend.exports.map(e=>({id:e.id,name:e.name||e.title||e.id}));textRole:"name";valueRole:"id";currentIndex:model.findIndex(e=>e.id===root.exportId);displayText:currentIndex<0?"Выберите экспорт":currentText;onActivated:root.askSwitch(String(currentValue))}
            StudioButton{text:"Загрузить";enabled:!root.saving&&!root.loading&&!root.dirty&&!!root.exportId;onClicked:root.load()}
            StudioButton{text:"Сохранить SRT";enabled:root.dirty&&root.loaded&&!root.saving;onClicked:root.save()}
            StudioButton{text:"Пересобрать MP4";enabled:root.loaded&&!root.dirty&&!root.saving&&root.sidecarExists&&root.cues.length>0&&backend.connected&&!backend.busy;onClicked:root.cleanAvailable?root.render():renderWarning.open()}
        }
        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:root.notice;color:(Theme.color("muted",backend.lightTheme))}
        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;visible:root.loaded&&!root.cleanAvailable;text:"Чистый мастер отсутствует. Предпросмотр показывает опубликованное видео; старый вшитый текст нельзя удалить.";color:(Theme.color("warning",backend.lightTheme))}
        RowLayout{
            Layout.fillWidth:true;Layout.fillHeight:true;spacing:12
            ColumnLayout{
                Layout.fillWidth:true;Layout.fillHeight:true
                Rectangle{
                    Layout.fillWidth:true;Layout.fillHeight:true;color:"#11151b";radius:6
                    VideoOutput{id:video;anchors.fill:parent;fillMode:VideoOutput.PreserveAspectFit}
                    CaptionOverlay{timeline:previewTimeline;visible:root.loaded&&root.showOverlay&&root.cleanAvailable;x:video.contentRect.x;y:video.contentRect.y;width:video.contentRect.width;height:video.contentRect.height}
                    StudioLabel{anchors.centerIn:parent;visible:!root.loaded;text:"Выберите готовое видео";color:"#e5e8ed"}
                }
                RowLayout{Layout.fillWidth:true;StudioButton{text:player.playbackState===MediaPlayer.PlayingState?"Пауза":"Play";enabled:root.loaded;onClicked:player.playbackState===MediaPlayer.PlayingState?player.pause():player.play()}
                    StudioScrub{Layout.fillWidth:true;from:0;to:Math.max(1,player.duration);value:player.position;onMoved:player.position=value}
                    StudioLabel{text:(player.position/1000).toFixed(1)+" / "+root.duration.toFixed(1)+" с"}
                }
                RowLayout{Layout.fillWidth:true;StudioCheckBox{text:"Предпросмотр нового текста";checked:root.showOverlay;enabled:root.cleanAvailable;onClicked:root.showOverlay=checked}Item{Layout.fillWidth:true}StudioLabel{text:"Качество"}StudioCombo{id:quality;model:["Быстро","Баланс","Высокое"];currentIndex:1}}
            }
            Rectangle{
                Layout.preferredWidth:Math.min(root.width*.46,570);Layout.minimumWidth:360;Layout.fillHeight:true;color:(Theme.color("panel",backend.lightTheme));radius:6;border.color:(Theme.color("border",backend.lightTheme))
                ColumnLayout{
                    anchors.fill:parent;anchors.margins:10;spacing:8
                    RowLayout{Layout.fillWidth:true
                        StudioButton{text:"Реплики  "+root.cues.length;checked:!root.styling;Layout.fillWidth:true;onClicked:root.styling=false}
                        StudioButton{text:"Оформление";checked:root.styling;Layout.fillWidth:true;onClicked:root.styling=true}
                    }
                    RowLayout{Layout.fillWidth:true;StudioButton{text:"+ Реплика";enabled:root.loaded&&!root.saving;onClicked:root.edit(-1)}StudioButton{text:"Импорт SRT";enabled:root.loaded&&!root.saving;onClicked:root.cues.length?replaceDialog.open():importFile.open()}StudioButton{text:"Экспорт SRT";enabled:root.cues.length>0;onClicked:saveFile.open()}}
                    ScrollView{
                        id:styleScroll;visible:root.styling;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;rightPadding:14
                        ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
                        ColumnLayout{
                            width:styleScroll.availableWidth;spacing:8
                    GridLayout{Layout.fillWidth:true;columns:2;enabled:root.loaded&&!root.saving
                        StudioLabel{text:"Пресет"}StudioCombo{Layout.fillWidth:true;model:backend.captionPresets;textRole:"name";currentIndex:-1;displayText:currentIndex<0?"Выберите стиль":currentText;onActivated:root.patchDesign(model[currentIndex].design)}
                        StudioLabel{text:"Шрифт"}StudioCombo{Layout.fillWidth:true;model:backend.captionFonts;textRole:"name";currentIndex:model.findIndex(f=>f.id===root.design.font_id);onActivated:root.patchDesign({font_id:model[currentIndex].id})}
                        StudioLabel{text:"Оформление"}StudioCombo{Layout.fillWidth:true;model:["clean","bold","boxed"];currentIndex:Math.max(0,model.indexOf(root.design.style));onActivated:root.patchDesign({style:currentText})}
                        StudioLabel{text:"Положение"}StudioCombo{Layout.fillWidth:true;model:["bottom","center","top"];currentIndex:Math.max(0,model.indexOf(root.design.position));onActivated:root.patchDesign({position:currentText})}
                        StudioLabel{text:"Размер, %"}StudioSpinBox{from:50;to:150;value:Math.round(root.design.size||100);editable:true;onValueModified:root.patchDesign({size:value})}
                        StudioLabel{text:"Анимация"}StudioCombo{Layout.fillWidth:true;model:["none","fade","pop"];currentIndex:Math.max(0,model.indexOf(root.design.animation));onActivated:root.patchDesign({animation:currentText})}
                        StudioLabel{text:"Обводка, %"}StudioSpinBox{from:0;to:15;value:Math.round(root.design.outline===undefined?6.5:root.design.outline);editable:true;onValueModified:root.patchDesign({outline:value})}
                        StudioLabel{text:"Тень, %"}StudioSpinBox{from:0;to:10;value:Math.round(root.design.shadow||0);editable:true;onValueModified:root.patchDesign({shadow:value})}
                        StudioLabel{text:"Цвет обводки"}StudioField{Layout.fillWidth:true;text:root.design.outline_color||"#000000";maximumLength:7;validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}
 onEditingFinished:if(acceptableInput)root.patchDesign({outline_color:text})}
                        StudioLabel{text:"Акцент"}StudioField{Layout.fillWidth:true;text:root.design.accent||"#ffdb35";maximumLength:7;validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}
 onEditingFinished:if(acceptableInput)root.patchDesign({accent:text})}
                        StudioLabel{text:"Цвет текста"}StudioField{Layout.fillWidth:true;text:root.design.color||"#ffffff";validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}
                            onEditingFinished:if(acceptableInput)root.patchDesign({color:text})}
                    }
                    StudioCheckBox{text:"Цензура текста при экспорте";enabled:root.loaded&&!root.saving;checked:root.captionCensor;onClicked:{root.captionCensor=checked;root.dirty=true}}
                    StudioCheckBox{text:"Акцент по таймкодам слов";enabled:root.loaded&&!root.saving;checked:!!root.design.highlight;onClicked:root.patchDesign({highlight:checked})}
                        }
                    }
                    StudioLabel{visible:!root.styling&&!root.cues.length;text:root.loaded?"Нет реплик. Импортируйте SRT или добавьте текст.":"Выберите экспортированное видео и нажмите «Загрузить».";Layout.fillWidth:true;wrapMode:Text.WordWrap;color:Theme.color("muted",backend.lightTheme)}
                    StableList{
                        objectName:"srtCards";visible:!root.styling
                        Layout.fillWidth:true;Layout.fillHeight:true;spacing:5;rows:root.cues;rowHeight:100;query:root.exportId
                        delegate:Rectangle{
                            id:cueTile
                            required property int index
                            required property var modelData
                            width:ListView.view.cardWidth;height:ListView.view.rowHeight;radius:4;color:player.position/1000>=modelData.start&&player.position/1000<modelData.end?(Theme.color("selected",backend.lightTheme)):(backend.lightTheme ? "#edf1f7" : "#292e36")
                            ColumnLayout{id:cueBody;anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:6
                                RowLayout{Layout.fillWidth:true;StudioLabel{Layout.fillWidth:true;text:Number(cueTile.modelData.start).toFixed(2)+" – "+Number(cueTile.modelData.end).toFixed(2)+" с"}StudioButton{text:"К кадру";onClicked:player.position=cueTile.modelData.start*1000}StudioButton{text:"Правка";enabled:!root.saving;onClicked:root.edit(cueTile.index)}StudioButton{text:"Удалить";enabled:!root.saving;onClicked:{let a=root.clone(root.cues);a.splice(cueTile.index,1);root.cues=a;root.dirty=true}}}
                                StudioLabel{Layout.fillWidth:true;wrapMode:Text.Wrap;maximumLineCount:3;elide:Text.ElideRight;text:cueTile.modelData.text}
                            }
                        }
                    }
                }
            }
        }
    }
}
