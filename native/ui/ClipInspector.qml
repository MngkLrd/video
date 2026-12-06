import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id:root
    required property var timeline
    property int section:0
    readonly property var selection:timeline.selection
    readonly property var clipData:selection?selection.clip:({})
    readonly property bool video:!!selection&&selection.track.type==="video"
    readonly property bool maskable:!!selection&&["video","effects"].includes(selection.track.type)
    readonly property bool editable:maskable&&!selection.track.locked
    color:(backend.lightTheme ? "#ffffff" : "#202329");radius:8;border.color:(backend.lightTheme ? "#c6cfdd" : "#343941")
    function patch(p){if(editable)timeline.patchClip(clipData.id,p)}
    function val(key,fallback){return clipData[key]===undefined?fallback:clipData[key]}
    function setWebcam(p){patch({webcam:Object.assign({enabled:true,crop:{x:0,y:0,w:.25,h:.25},position:"top-right",size:.28,mask_original:true},clipData.webcam||{},p)})}
    function addMask(){let ms=timeline.clone(clipData.masks||[]);if(ms.length>=16)return;ms.push({id:timeline.uid("mask"),effect:"blur",shape:"rect",x:.25,y:.25,w:.25,h:.25,feather:.02,strength:18,color:"#111111",opacity:1,enabled:true,keyframes:[]});patch({masks:ms})}
    function setMask(index,p){let ms=timeline.clone(clipData.masks||[]);if(!ms[index])return;ms[index]=Object.assign({},ms[index],p);patch({masks:ms})}
    function addKey(i){let ms=timeline.clone(clipData.masks||[]),m=ms[i];if(!m)return;let at=Math.max(0,Math.min(timeline.endOf(clipData)-clipData.timeline_start,timeline.cursor-clipData.timeline_start)),keys=m.keyframes||[];if(keys.length>=200)return;keys=keys.filter(k=>Math.abs(k.t-at)>.017);keys.push({t:timeline.frame(at),x:m.x,y:m.y,w:m.w,h:m.h});keys.sort((a,b)=>a.t-b.t);m.keyframes=keys;patch({masks:ms})}
    function removeMask(i){let ms=timeline.clone(clipData.masks||[]);if(selection&&selection.track.type==="effects"&&ms.length===1){timeline.message="Удалите клип эффекта целиком.";return}ms.splice(i,1);patch({masks:ms})}
    component NumberField: SpinBox { editable:true; Layout.fillWidth:true }
    component Caption: Label {font.pixelSize:12;color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
    ScrollView {
        anchors.fill:parent;anchors.margins:10;clip:true;contentWidth:availableWidth
        ColumnLayout {
            width:parent.width;spacing:7
            Label{text:root.maskable?(root.section===1?"Вебкамера":root.section===2?"Маски":"Видео · настройки"):"Выберите клип";font.bold:true;font.pixelSize:16}
            Label{text:root.clipData.title||"";Layout.fillWidth:true;elide:Text.ElideRight}
            Label{visible:!root.maskable;text:"Выберите видеоклип на монтажной шкале. Для аудиомикшера откройте инструмент «Звук».";wrapMode:Text.WordWrap;Layout.fillWidth:true;color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
            GridLayout {
                visible:root.video&&root.section===0;enabled:root.editable;columns:2;Layout.fillWidth:true
                Caption{text:"Название клипа"}
                StudioField{Layout.fillWidth:true;text:root.clipData.title||"";onEditingFinished:root.patch({title:text})}
                StudioButton{Layout.columnSpan:2;text:"Сбросить положение";onClicked:root.patch({scale:1,position_x:0,position_y:0,opacity:1,mirror:false})}
                Caption{text:"Масштаб, %"}
                NumberField{from:10;to:400;value:Math.round(root.val("scale",1)*100);onValueModified:root.patch({scale:value/100})}
                Caption{text:"Позиция X, %"}
                NumberField{from:-75;to:75;value:Math.round(root.val("position_x",0)*100);onValueModified:root.patch({position_x:value/100})}
                Caption{text:"Позиция Y, %"}
                NumberField{from:-75;to:75;value:Math.round(root.val("position_y",0)*100);onValueModified:root.patch({position_y:value/100})}
                Caption{text:"Непрозрачность, %"}
                NumberField{from:0;to:100;value:Math.round(root.val("opacity",1)*100);onValueModified:root.patch({opacity:value/100})}
                Caption{text:"Кадрирование"}
                StudioCombo {Layout.fillWidth:true;model:["Вписать","Заполнить","Размыть фон"];currentIndex:Math.max(0,["contain","crop","blur_background"].indexOf(root.val("framing","contain")));onActivated:root.patch({framing:["contain","crop","blur_background"][currentIndex]})}
                CheckBox{text:"Отразить";Layout.columnSpan:2;checked:!!root.clipData.mirror;onClicked:root.patch({mirror:checked})}
                Caption{text:"Переход"}
                StudioCombo {Layout.fillWidth:true;model:["Склейка","Появление","Растворение","Через чёрный","Через белый","Слайд влево","Слайд вправо","Шторка влево","Шторка вправо"];currentIndex:Math.max(0,["cut","fade","dissolve","dip_black","dip_white","slideleft","slideright","wipeleft","wiperight"].indexOf(root.val("transition","cut")));onActivated:root.patch({transition:["cut","fade","dissolve","dip_black","dip_white","slideleft","slideright","wipeleft","wiperight"][currentIndex],transition_auto:false})}
                Caption{text:"Переход, мс"}
                NumberField{from:100;to:1500;stepSize:50;value:Math.round(root.val("transition_seconds",.35)*1000);onValueModified:root.patch({transition_seconds:value/1000})}
            }
            Label{visible:root.video&&root.section===1;text:"Вебкамера";font.bold:true}
            CheckBox{visible:root.video&&root.section===1;enabled:root.editable;text:"Включить вебку";checked:!!(root.clipData.webcam||{}).enabled;onClicked:root.setWebcam({enabled:checked})}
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
                StudioCombo {Layout.fillWidth:true;model:["Верх справа","Верх слева","Низ справа","Низ слева","Верх центр"];currentIndex:Math.max(0,["top-right","top-left","bottom-right","bottom-left","top-center"].indexOf(web.cam.position));onActivated:root.setWebcam({position:["top-right","top-left","bottom-right","bottom-left","top-center"][currentIndex]})}
                Caption{text:"Размер, %"}
                NumberField{from:12;to:90;value:Math.round((web.cam.size||.28)*100);onValueModified:root.setWebcam({size:value/100})}
                CheckBox{text:"Скрыть исходную вебку";Layout.columnSpan:2;checked:web.cam.mask_original!==false;onClicked:root.setWebcam({mask_original:checked})}
            }
            RowLayout {
                visible:root.maskable&&root.section===2;Layout.fillWidth:true
                Label{text:"Маски";font.bold:true;Layout.fillWidth:true}
                StudioButton {text:"+ Маска";enabled:root.editable&&(root.clipData.masks||[]).length<16;onClicked:root.addMask()}
            }
            Repeater {
                model:root.maskable&&root.section===2?(root.clipData.masks||[]):[]
                delegate:ColumnLayout {
                    id:mask
                    required property var modelData
                    required property int index
                    Layout.fillWidth:true;enabled:root.editable
                    RowLayout {
                        StudioCombo {Layout.fillWidth:true;model:["Размытие","Пиксели","Заливка","Тон"];currentIndex:Math.max(0,["blur","pixelate","solid","tint"].indexOf(mask.modelData.effect));onActivated:root.setMask(mask.index,{effect:["blur","pixelate","solid","tint"][currentIndex],opacity:currentIndex===3?.15:1})}
                        StudioButton {text:"×";onClicked:root.removeMask(mask.index)}
                    }
                    RowLayout{Layout.fillWidth:true;StudioButton{text:"+ Ключ на курсоре";onClicked:root.addKey(mask.index)}StudioButton{text:"Сбросить ключи";enabled:(mask.modelData.keyframes||[]).length>0;onClicked:root.setMask(mask.index,{keyframes:[]})}}
                    Repeater{model:mask.modelData.keyframes||[];delegate:RowLayout{required property var modelData;required property int index;Label{Layout.fillWidth:true;text:modelData.t.toFixed(2)+" с"}StudioButton{text:"К ключу";onClicked:root.timeline.cursor=root.clipData.timeline_start+modelData.t}StudioButton{text:"Удалить";onClicked:{let keys=root.timeline.clone(mask.modelData.keyframes||[]);keys.splice(index,1);root.setMask(mask.index,{keyframes:keys})}}}}
                    Rectangle{id:maskMap;Layout.fillWidth:true;Layout.preferredHeight:92;radius:4;color:"#151920";border.color:"#424b59";clip:true
                        Rectangle{id:maskShape;x:Math.max(0,mask.modelData.x)*maskMap.width;y:Math.max(0,mask.modelData.y)*maskMap.height;width:Math.max(2,mask.modelData.w*maskMap.width);height:Math.max(2,mask.modelData.h*maskMap.height);radius:mask.modelData.shape==="ellipse"?Math.min(width,height)/2:0;color:"#557eaecc";border.color:"#80adf7";border.width:1}
                        Label{anchors.left:parent.left;anchors.bottom:parent.bottom;anchors.margins:4;text:"Схема области";font.pixelSize:10;color:"#e5e8ed"}
                    }
                    GridLayout {
                        columns:2;Layout.fillWidth:true
                        CheckBox{Layout.columnSpan:2;text:"Маска включена";checked:mask.modelData.enabled!==false;onClicked:root.setMask(mask.index,{enabled:checked})}
                        Caption{text:"Непрозрачность, %"}
                        NumberField{from:0;to:100;value:Math.round((mask.modelData.opacity===undefined?1:mask.modelData.opacity)*100);onValueModified:root.setMask(mask.index,{opacity:value/100})}
                        Caption{text:"Форма"}
                        StudioCombo {Layout.fillWidth:true;model:["Прямоугольник","Эллипс"];currentIndex:mask.modelData.shape==="ellipse"?1:0;onActivated:root.setMask(mask.index,{shape:currentIndex?"ellipse":"rect"})}
                        Caption{text:"X, %"}
                        NumberField{from:0;to:Math.max(0,100-Math.round(mask.modelData.w*100));value:Math.round(mask.modelData.x*100);onValueModified:root.setMask(mask.index,{x:value/100})}
                        Caption{text:"Y, %"}
                        NumberField{from:0;to:Math.max(0,100-Math.round(mask.modelData.h*100));value:Math.round(mask.modelData.y*100);onValueModified:root.setMask(mask.index,{y:value/100})}
                        Caption{text:"Ширина, %"}
                        NumberField{from:1;to:Math.max(1,100-Math.round(mask.modelData.x*100));value:Math.round(mask.modelData.w*100);onValueModified:root.setMask(mask.index,{w:value/100})}
                        Caption{text:"Высота, %"}
                        NumberField{from:1;to:Math.max(1,100-Math.round(mask.modelData.y*100));value:Math.round(mask.modelData.h*100);onValueModified:root.setMask(mask.index,{h:value/100})}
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
