import "PreviewMath.js" as PreviewMath
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme

Rectangle {
    id:root
    required property var timeline
    property int section:0
    readonly property var selection:timeline.selection
    readonly property var clipData:selection?selection.clip:({})
    readonly property bool video:!!selection&&selection.track.type==="video"
    readonly property bool maskable:!!selection&&["video","effects"].includes(selection.track.type)
    readonly property bool editable:maskable&&!selection.track.locked
    color:(Theme.color("panel",backend.lightTheme));radius:8;border.color:(Theme.color("border",backend.lightTheme))
    function patch(p){if(editable)timeline.patchClip(clipData.id,p)}
    function val(key,fallback){return clipData[key]===undefined?fallback:clipData[key]}
    function setWebcam(p){patch({webcam:Object.assign({enabled:true,crop:{x:0,y:0,w:.25,h:.25},position:"top-right",size:.28,mask_original:true},clipData.webcam||{},p)})}
    function addMask(){let ms=timeline.clone(clipData.masks||[]);if(ms.length>=16)return;ms.push({id:timeline.uid("mask"),effect:"blur",shape:"rect",x:.25,y:.25,w:.25,h:.25,feather:.02,strength:18,color:"#111111",opacity:1,enabled:true,keyframes:[]});patch({masks:ms})}
    function setMask(index,p){let ms=timeline.clone(clipData.masks||[]);if(!ms[index])return;ms[index]=Object.assign({},ms[index],p);patch({masks:ms})}
    function maskTime(){return Math.max(0,Math.min(timeline.endOf(clipData)-clipData.timeline_start,timeline.frame(timeline.cursor-clipData.timeline_start)))}
    function maskGeometry(i){let m=(clipData.masks||[])[i];return m?PreviewMath.maskAt(m,maskTime()):{x:0,y:0,w:.25,h:.25}}
    function editGeometry(i,geometry){let m=(clipData.masks||[])[i];if(!m||!editable)return;let g=PreviewMath.boundedGeometry(geometry);if(!(m.keyframes||[]).length){setMask(i,g);return}let t=maskTime(),keys=(m.keyframes||[]).filter(k=>Math.abs(k.t-t)>.001);if(keys.length>=200){timeline.message="Лимит ключевых кадров.";return}keys.push(Object.assign({t:t},g));keys.sort((a,b)=>a.t-b.t);setMask(i,{keyframes:keys})}
    function addKey(i){let m=(clipData.masks||[])[i];if(!m||!editable)return;let at=maskTime(),keys=(m.keyframes||[]).filter(k=>Math.abs(k.t-at)>.001);if(keys.length>=200)return;keys.push(Object.assign({t:at},PreviewMath.boundedGeometry(maskGeometry(i))));keys.sort((a,b)=>a.t-b.t);setMask(i,{keyframes:keys})}
    function removeMask(i){let ms=timeline.clone(clipData.masks||[]);if(selection&&selection.track.type==="effects"&&ms.length===1){timeline.message="Удалите клип эффекта целиком.";return}ms.splice(i,1);patch({masks:ms})}
    component NumberField: StudioSpinBox { editable:true; Layout.fillWidth:true }
    component Caption: StudioLabel {font.pixelSize:12;color:(Theme.color("muted",backend.lightTheme))}
    ScrollView {
        anchors.fill:parent;anchors.margins:10;clip:true;rightPadding:14;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
        ColumnLayout {
            width:parent.width;spacing:7
            StudioLabel{visible:!root.maskable;text:"Выберите клип";font.weight:Font.DemiBold;font.pixelSize:15}
            StudioLabel{text:root.clipData.title||"";Layout.fillWidth:true;elide:Text.ElideRight}
            StudioLabel{visible:!root.maskable;text:"Выберите видеоклип на монтажной шкале. Для аудиомикшера откройте инструмент «Звук».";wrapMode:Text.WordWrap;Layout.fillWidth:true;color:(Theme.color("muted",backend.lightTheme))}
            GridLayout {
                visible:root.video&&root.section===0;enabled:root.editable;columns:2;Layout.fillWidth:true
                Caption{text:"Название клипа"}
                StudioField{Layout.fillWidth:true;text:root.clipData.title||"";onEditingFinished:root.patch({title:text})}
                Caption{text:"Непрозрачность, %"}
                NumberField{from:0;to:100;value:Math.round(root.val("opacity",1)*100);onValueModified:root.patch({opacity:value/100})}
                Caption{text:"Переход"}
                StudioCombo {Layout.fillWidth:true;model:["Склейка","Появление","Растворение","Через чёрный","Через белый","Слайд влево","Слайд вправо","Шторка влево","Шторка вправо"];currentIndex:Math.max(0,["cut","fade","dissolve","dip_black","dip_white","slideleft","slideright","wipeleft","wiperight"].indexOf(root.val("transition","cut")));onActivated:root.patch({transition:["cut","fade","dissolve","dip_black","dip_white","slideleft","slideright","wipeleft","wiperight"][currentIndex],transition_auto:false})}
                Caption{text:"Переход, мс"}
                NumberField{from:100;to:1500;stepSize:50;value:Math.round(root.val("transition_seconds",.35)*1000);onValueModified:root.patch({transition_seconds:value/1000})}
                Caption{text:"На шкале"}
                StudioLabel{text:root.video?Number(root.clipData.timeline_start).toFixed(2)+" с":""}
                Caption{text:"Длительность"}
                StudioLabel{text:root.video?Number(root.clipData.source_out-root.clipData.source_in).toFixed(2)+" с":""}
                StudioButton{Layout.fillWidth:true;Layout.columnSpan:2;text:"Настроить кадр";glyph:"crop";onClicked:root.timeline.inspectClip(1)}
            }
            Caption{Layout.fillWidth:true;visible:root.video&&root.section===3;wrapMode:Text.WordWrap;text:"Двигайте изображение прямо в мониторе. Для точной настройки используйте значения ниже."}
            GridLayout{
                visible:root.video&&root.section===3;enabled:root.editable;columns:2;Layout.fillWidth:true
                Caption{text:"Масштаб, %"}
                NumberField{from:10;to:400;value:Math.round(root.val("scale",1)*100);onValueModified:root.patch({scale:value/100})}
                Caption{text:"Позиция X, %"}
                NumberField{from:-75;to:75;value:Math.round(root.val("position_x",0)*100);onValueModified:root.patch({position_x:value/100})}
                Caption{text:"Позиция Y, %"}
                NumberField{from:-75;to:75;value:Math.round(root.val("position_y",0)*100);onValueModified:root.patch({position_y:value/100})}
                Caption{text:"Кадрирование"}
                StudioCombo {Layout.fillWidth:true;model:["Вписать","Заполнить","Размыть фон"];currentIndex:Math.max(0,["contain","crop","blur_background"].indexOf(root.val("framing","contain")));onActivated:root.patch({framing:["contain","crop","blur_background"][currentIndex]})}
                StudioCheckBox{text:"Отразить";Layout.columnSpan:2;checked:!!root.clipData.mirror;onClicked:root.patch({mirror:checked})}
                StudioButton{Layout.columnSpan:2;text:"Сбросить положение";onClicked:root.patch({scale:1,position_x:0,position_y:0,mirror:false})}
            }
            Caption{Layout.fillWidth:true;wrapMode:Text.WordWrap;visible:root.video&&root.section===1;text:"Перетащите камеру в кадре. Потяните за угол, чтобы изменить размер."}
            StudioCheckBox{visible:root.video&&root.section===1;enabled:root.editable;text:"Включить вебку";checked:!!(root.clipData.webcam||{}).enabled;onClicked:root.setWebcam({enabled:checked})}
            GridLayout {
                visible:root.video&&root.section===1&&!!(root.clipData.webcam||{}).enabled;enabled:root.editable;columns:2;Layout.fillWidth:true
                property var cam:root.clipData.webcam||{}
                property var rect:cam.crop||{x:0,y:0,w:.25,h:.25}
                id:web
                Caption{text:"Область X, %"}
                NumberField{from:0;to:Math.max(0,100-Math.round(web.rect.w*100));value:Math.round(web.rect.x*100);onValueModified:root.setWebcam({crop:Object.assign({},web.rect,{x:value/100})})}
                Caption{text:"Область Y, %"}
                NumberField{from:0;to:Math.max(0,100-Math.round(web.rect.h*100));value:Math.round(web.rect.y*100);onValueModified:root.setWebcam({crop:Object.assign({},web.rect,{y:value/100})})}
                Caption{text:"Ширина, %"}
                NumberField{from:1;to:Math.max(1,100-Math.round(web.rect.x*100));value:Math.round(web.rect.w*100);onValueModified:root.setWebcam({crop:Object.assign({},web.rect,{w:value/100})})}
                Caption{text:"Высота, %"}
                NumberField{from:1;to:Math.max(1,100-Math.round(web.rect.y*100));value:Math.round(web.rect.h*100);onValueModified:root.setWebcam({crop:Object.assign({},web.rect,{h:value/100})})}
                Caption{text:"Положение"}
                StudioCombo {Layout.fillWidth:true;model:web.cam.free_pos?["Верх справа","Верх слева","Низ справа","Низ слева","Верх центр","Вручную"]:["Верх справа","Верх слева","Низ справа","Низ слева","Верх центр"];currentIndex:web.cam.free_pos?5:Math.max(0,["top-right","top-left","bottom-right","bottom-left","top-center"].indexOf(web.cam.position));onActivated:if(currentIndex<5)root.setWebcam({free_pos:null,position:["top-right","top-left","bottom-right","bottom-left","top-center"][currentIndex]})}
                Caption{text:"Размер, %"}
                NumberField{from:12;to:90;value:Math.round((web.cam.size||.28)*100);onValueModified:root.setWebcam({size:value/100})}
                StudioCheckBox{text:"Скрыть исходную вебку";Layout.columnSpan:2;checked:web.cam.mask_original!==false;onClicked:root.setWebcam({mask_original:checked})}
            }
            RowLayout {
                visible:root.maskable&&root.section===2;Layout.fillWidth:true
                StudioLabel{text:"Маски";font.bold:true;Layout.fillWidth:true}
                StudioButton {text:"+ Маска";enabled:root.editable&&(root.clipData.masks||[]).length<16;onClicked:root.addMask()}
            }
            Repeater {
                model:root.maskable&&root.section===2?(root.clipData.masks||[]):[]
                delegate:ColumnLayout {
                    id:mask
                    required property var modelData
                    required property int index
                    Layout.fillWidth:true;enabled:root.editable
                    readonly property var geometry:root.maskGeometry(index)
                    RowLayout {
                        StudioCombo {Layout.fillWidth:true;model:["Размытие","Пиксели","Заливка","Тон"];currentIndex:Math.max(0,["blur","pixelate","solid","tint"].indexOf(mask.modelData.effect));onActivated:root.setMask(mask.index,{effect:["blur","pixelate","solid","tint"][currentIndex],opacity:currentIndex===3?.15:1})}
                        StudioButton {text:"×";onClicked:root.removeMask(mask.index)}
                    }
                    RowLayout{Layout.fillWidth:true;StudioButton{text:"+ Ключ на курсоре";onClicked:root.addKey(mask.index)}StudioButton{text:"Сбросить ключи";enabled:(mask.modelData.keyframes||[]).length>0;onClicked:root.setMask(mask.index,{keyframes:[]})}}
                    Repeater{model:mask.modelData.keyframes||[];delegate:RowLayout{required property var modelData;required property int index;StudioLabel{Layout.fillWidth:true;text:modelData.t.toFixed(2)+" с"}StudioButton{text:"К ключу";onClicked:root.timeline.cursor=root.clipData.timeline_start+modelData.t}StudioButton{text:"Удалить";onClicked:{let keys=root.timeline.clone(mask.modelData.keyframes||[]);keys.splice(index,1);root.setMask(mask.index,{keyframes:keys})}}}}
                    Rectangle{id:maskMap;Layout.fillWidth:true;Layout.preferredHeight:120;radius:4;color:"#151920";border.color:"#424b59";clip:true
                        property var gesture:null
                        readonly property var shown:gesture||mask.geometry
                        Rectangle{id:maskShape;x:maskMap.shown.x*maskMap.width;y:maskMap.shown.y*maskMap.height;width:Math.max(2,maskMap.shown.w*maskMap.width);height:Math.max(2,maskMap.shown.h*maskMap.height);radius:mask.modelData.shape==="ellipse"?Math.min(width,height)/2:0;color:"#557eaecc";border.color:"#80adf7";border.width:1
                            MouseArea{id:moveMask;anchors.fill:parent;cursorShape:Qt.SizeAllCursor;property point origin;property var initial
                                onPressed:mouse=>{root.timeline.pauseRequested();initial=Object.assign({},mask.geometry);origin=mapToItem(maskMap,mouse.x,mouse.y)}
                                onPositionChanged:mouse=>{if(pressed){let pos=mapToItem(maskMap,mouse.x,mouse.y);maskMap.gesture=PreviewMath.boundedGeometry(Object.assign({},initial,{x:initial.x+(pos.x-origin.x)/maskMap.width,y:initial.y+(pos.y-origin.y)/maskMap.height}))}}
                                onReleased:{let g=maskMap.gesture;maskMap.gesture=null;if(g)root.editGeometry(mask.index,g)}
                                onCanceled:maskMap.gesture=null
                            }
                            Rectangle{anchors.right:parent.right;anchors.bottom:parent.bottom;width:10;height:10;radius:2;color:"#e5e8ed";z:2
                                MouseArea{anchors.fill:parent;cursorShape:Qt.SizeFDiagCursor;property point origin;property var initial
                                    onPressed:mouse=>{root.timeline.pauseRequested();initial=Object.assign({},mask.geometry);origin=mapToItem(maskMap,mouse.x,mouse.y)}
                                    onPositionChanged:mouse=>{if(pressed){let pos=mapToItem(maskMap,mouse.x,mouse.y);maskMap.gesture=PreviewMath.boundedGeometry(Object.assign({},initial,{w:Math.max(.01,Math.min(1-initial.x,initial.w+(pos.x-origin.x)/maskMap.width)),h:Math.max(.01,Math.min(1-initial.y,initial.h+(pos.y-origin.y)/maskMap.height))}))}}
                                    onReleased:{let g=maskMap.gesture;maskMap.gesture=null;if(g)root.editGeometry(mask.index,g)}
                                    onCanceled:maskMap.gesture=null
                                }
                            }
                        }
                        StudioLabel{anchors.left:parent.left;anchors.bottom:parent.bottom;anchors.margins:4;text:"Схема · перетащите область или угол";font.pixelSize:10;color:"#e5e8ed"}
                    }
                    Caption{Layout.fillWidth:true;wrapMode:Text.WordWrap;visible:(mask.modelData.keyframes||[]).length>0;text:"Геометрия на курсоре · "+root.maskTime().toFixed(2)+" с. Изменение создаёт или обновляет ключ."}
                    GridLayout {
                        columns:2;Layout.fillWidth:true
                        StudioCheckBox{Layout.columnSpan:2;text:"Маска включена";checked:mask.modelData.enabled!==false;onClicked:root.setMask(mask.index,{enabled:checked})}
                        Caption{text:"Непрозрачность, %"}
                        NumberField{from:0;to:100;value:Math.round((mask.modelData.opacity===undefined?1:mask.modelData.opacity)*100);onValueModified:root.setMask(mask.index,{opacity:value/100})}
                        Caption{text:"Форма"}
                        StudioCombo {Layout.fillWidth:true;model:["Прямоугольник","Эллипс"];currentIndex:mask.modelData.shape==="ellipse"?1:0;onActivated:root.setMask(mask.index,{shape:currentIndex?"ellipse":"rect"})}
                        Caption{text:"X, %"}
                        NumberField{from:0;to:Math.max(0,100-Math.round(mask.geometry.w*100));value:Math.round(mask.geometry.x*100);onValueModified:root.editGeometry(mask.index,Object.assign({},mask.geometry,{x:value/100}))}
                        Caption{text:"Y, %"}
                        NumberField{from:0;to:Math.max(0,100-Math.round(mask.geometry.h*100));value:Math.round(mask.geometry.y*100);onValueModified:root.editGeometry(mask.index,Object.assign({},mask.geometry,{y:value/100}))}
                        Caption{text:"Ширина, %"}
                        NumberField{from:1;to:Math.max(1,100-Math.round(mask.geometry.x*100));value:Math.round(mask.geometry.w*100);onValueModified:root.editGeometry(mask.index,Object.assign({},mask.geometry,{w:value/100}))}
                        Caption{text:"Высота, %"}
                        NumberField{from:1;to:Math.max(1,100-Math.round(mask.geometry.y*100));value:Math.round(mask.geometry.h*100);onValueModified:root.editGeometry(mask.index,Object.assign({},mask.geometry,{h:value/100}))}
                        Caption{text:"Сила"}
                        NumberField{from:1;to:64;value:mask.modelData.strength||18;onValueModified:root.setMask(mask.index,{strength:value})}
                        Caption{text:"Растушёвка, %"}
                        NumberField{from:0;to:25;value:Math.round((mask.modelData.feather||0)*100);onValueModified:root.setMask(mask.index,{feather:value/100})}
                        Caption{text:"Цвет #RRGGBB"}
                        StudioField {Layout.fillWidth:true;text:mask.modelData.color||"#111111";maximumLength:7;validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}
                            onEditingFinished:if(acceptableInput)root.setMask(mask.index,{color:text})}
                    }
                }
            }
            Item{Layout.fillHeight:true}
        }
    }
}
