import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "StudioTheme.js" as Theme

Rectangle {
    id:root
    property bool active:false
    signal resetLayoutRequested()
    color:"transparent"
    property int section:0
    property bool initialized:false
    function apply(){
        let p=backend.settings;if(!p.output_dir)return
        folder.text=p.output_dir
        minShort.value=p.short_min_s||30;maxShort.value=p.short_max_s||90;minutes.value=p.long_target_min||30
        genre.currentIndex=Math.max(0,["auto","gaming","talk","mixed"].indexOf(p.default_genre))
        aspect.currentIndex=Math.max(0,["16:9","9:16","1:1"].indexOf(p.default_aspect))
        framing.currentIndex=p.default_framing==="crop"?1:0
        quality.currentIndex=Math.max(0,["fast","balanced","high"].indexOf(p.quality))
        initialized=true
    }
    onActiveChanged:if(active&&!initialized){apply();backend.refreshSettings()}
    Connections{target:backend;function onSettingsChanged(){root.apply()}}
    FolderDialog{id:folderDialog;title:"Папка экспорта";onAccepted:folder.text=backend.localFolder(selectedFolder)}
    RowLayout{
        anchors.fill:parent;spacing:16
        ColumnLayout{
            Layout.preferredWidth:196;Layout.maximumWidth:196;Layout.fillHeight:true;spacing:6
            StudioLabel{text:"Настройки";font.pixelSize:23;font.weight:Font.DemiBold;Layout.bottomMargin:12}
            Repeater{model:[["Видео","film"],["Интерфейс","layout"],["Хранилище","folder"]]
                delegate:StudioButton{
                    required property var modelData;required property int index
                    objectName:"settings"+index;text:modelData[0];glyph:modelData[1];Layout.fillWidth:true;implicitHeight:38
                    checked:root.section===index;quiet:true;onClicked:root.section=index
                }}
            Item{Layout.fillHeight:true}
            StudioLabel{text:"Clipper 1.0.11 · Studio R3";font.pixelSize:11;color:Theme.color("muted",backend.lightTheme)}
        }
        Rectangle{
            Layout.fillWidth:true;Layout.preferredWidth:710;Layout.minimumWidth:440;Layout.fillHeight:true;radius:10;color:Theme.color("panel",backend.lightTheme)
            ScrollView{
                anchors.fill:parent;anchors.margins:22;clip:true;rightPadding:14;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
                ColumnLayout{
                    width:Math.min(parent.width,760);spacing:12
                    ColumnLayout{
                        visible:root.section===1;Layout.fillWidth:true;spacing:15
                        StudioLabel{text:"Интерфейс";font.weight:Font.DemiBold;font.pixelSize:18}
            RowLayout{Layout.fillWidth:true;StudioLabel{text:"Тема оформления";Layout.fillWidth:true}StudioCombo{model:["Тёмная","Светлая"];currentIndex:backend.lightTheme?1:0;onActivated:backend.saveUiPreferences({theme:currentIndex?"light":"dark"})}}
            StudioButton{text:"Сбросить размеры панелей";onClicked:root.resetLayoutRequested()}
                    }
                    ColumnLayout{
                        visible:root.section===0;Layout.fillWidth:true;spacing:10
                        StudioLabel{text:"Экспорт";font.pixelSize:18;font.weight:Font.DemiBold}
            StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Кодирование: Auto / NVIDIA NVENC / AMD AMF / Intel Quick Sync / CPU. Выбор доступен в настройках создания видео. Движок проверяет доступность кодировщика и при необходимости использует CPU.";font.pixelSize:12;color:Theme.color("muted",backend.lightTheme)}
            RowLayout{
                Layout.fillWidth:true
                StudioField{id:folder;Layout.fillWidth:true;placeholderText:"Папка готовых видео";selectByMouse:true}
                StudioButton{text:"Выбрать";onClicked:folderDialog.open()}
            }
            RowLayout{
                StudioButton{text:"Папка Export по умолчанию";enabled:backend.connected;onClicked:backend.saveSettings({},true)}
                StudioButton{text:"Открыть экспорт";enabled:backend.connected;onClicked:backend.openFolder("exports","")}
            }
                        Rectangle{Layout.topMargin:8;Layout.fillWidth:true;Layout.preferredHeight:1;color:Theme.color("border",backend.lightTheme)}
                        StudioLabel{text:"Новые проекты";font.pixelSize:16;font.weight:Font.DemiBold}
            GridLayout{
                columns:2;Layout.fillWidth:true
                StudioLabel{text:"Shorts, минимум (с)"} StudioSpinBox{id:minShort;from:10;to:600;value:30;editable:true}
                StudioLabel{text:"Shorts, максимум (с)"} StudioSpinBox{id:maxShort;from:10;to:600;value:90;editable:true}
                StudioLabel{text:"Длинное видео (мин)"} StudioSpinBox{id:minutes;from:5;to:240;value:30;editable:true}
                StudioLabel{text:"Тип контента"} StudioCombo{id:genre;help:"Тип контента, который будет автоматически выбран в новых проектах.";Layout.fillWidth:true;model:["Авто","Игры","Разговорный","Смешанный"]}
                StudioLabel{text:"Формат"} StudioCombo{id:aspect;help:"Формат кадра по умолчанию: горизонтальный, вертикальный или квадратный.";Layout.fillWidth:true;model:["16:9","9:16","1:1"]}
                StudioLabel{text:"Кадрирование"} StudioCombo{id:framing;help:"Способ вписывания изображения в кадр по умолчанию.";Layout.fillWidth:true;model:["Вписать","Заполнить"]}
                StudioLabel{text:"Качество"} StudioCombo{id:quality;help:"Качество обработки по умолчанию. Высокое качество может увеличить время экспорта.";Layout.fillWidth:true;model:["Быстро","Баланс","Высокое"];currentIndex:1}
            }
            StudioLabel{visible:minShort.value>maxShort.value;text:"Минимальная длина Shorts больше максимальной.";color:Theme.color("warning",backend.lightTheme)}
            StudioButton{
                objectName:"saveSettings";primary:true;Layout.topMargin:6
                text:"Сохранить настройки";enabled:backend.connected&&folder.text.trim().length>0&&minShort.value<=maxShort.value
                onClicked:backend.saveSettings({output_dir:folder.text.trim(),short_min_s:minShort.value,short_max_s:maxShort.value,long_target_min:minutes.value,default_genre:["auto","gaming","talk","mixed"][genre.currentIndex],default_aspect:aspect.currentText,default_framing:framing.currentIndex?"crop":"contain",quality:["fast","balanced","high"][quality.currentIndex]},false)
            }
                    }
                    ColumnLayout{
                        visible:root.section===2;Layout.fillWidth:true;spacing:14
                        StudioLabel{text:"Хранилище";font.weight:Font.DemiBold;font.pixelSize:18}
            RowLayout{
                StudioButton{text:"Загрузки";enabled:backend.connected;onClicked:backend.openFolder("downloads","")}
                StudioButton{text:"Импорт";enabled:backend.connected;onClicked:backend.openFolder("imports","")}
                StudioButton{text:"Данные и логи";enabled:backend.connected;onClicked:backend.openFolder("data","")}
            }
                        StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Здесь можно открыть папки с импортированными и скачанными файлами. Для удаления прошлых результатов используйте «Очистить всё…» в медиатеке.";color:Theme.color("muted",backend.lightTheme)}
                    }
                }
            }
        }
    }
}
