import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "StudioTheme.js" as Theme

Rectangle {
    id:root
    property bool active:false
    signal resetLayoutRequested()
    color:(Theme.color("panel",backend.lightTheme));radius:12;border.color:(Theme.color("border",backend.lightTheme))
    function apply(){
        let p=backend.settings;if(!p.output_dir)return
        folder.text=p.output_dir
        minShort.value=p.short_min_s||30;maxShort.value=p.short_max_s||90;minutes.value=p.long_target_min||30
        genre.currentIndex=Math.max(0,["auto","gaming","talk","mixed"].indexOf(p.default_genre))
        aspect.currentIndex=Math.max(0,["16:9","9:16","1:1"].indexOf(p.default_aspect))
        framing.currentIndex=p.default_framing==="crop"?1:0
        quality.currentIndex=Math.max(0,["fast","balanced","high"].indexOf(p.quality))
    }
    onActiveChanged:if(active){apply();backend.refreshSettings()}
    Connections{target:backend;function onSettingsChanged(){root.apply()}}
    FolderDialog{id:folderDialog;title:"Папка экспорта";onAccepted:folder.text=backend.localFolder(selectedFolder)}
    ScrollView{
        anchors.fill:parent;anchors.margins:24;clip:true;rightPadding:14;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;contentWidth:availableWidth
        ColumnLayout{
            width:Math.min(parent.width,800);spacing:12
            StudioLabel{text:"Настройки";font.pixelSize:23;font.bold:true}
            StudioLabel{text:"Интерфейс";font.bold:true;font.pixelSize:17}
            RowLayout{Layout.fillWidth:true;StudioLabel{text:"Тема оформления";Layout.fillWidth:true}StudioCombo{model:["Тёмная","Светлая"];currentIndex:backend.lightTheme?1:0;onActivated:backend.saveUiPreferences({theme:currentIndex?"light":"dark"})}}
            StudioButton{text:"Сбросить размеры панелей";onClicked:root.resetLayoutRequested()}
            StudioLabel{text:"Экспорт";font.bold:true;font.pixelSize:17}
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
            StudioLabel{text:"Параметры по умолчанию";font.bold:true;font.pixelSize:17}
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
            StudioButton{
                text:"Сохранить настройки";enabled:backend.connected&&folder.text.trim().length>0&&minShort.value<=maxShort.value
                onClicked:backend.saveSettings({output_dir:folder.text.trim(),short_min_s:minShort.value,short_max_s:maxShort.value,long_target_min:minutes.value,default_genre:["auto","gaming","talk","mixed"][genre.currentIndex],default_aspect:aspect.currentText,default_framing:framing.currentIndex?"crop":"contain",quality:["fast","balanced","high"][quality.currentIndex]},false)
            }
            StudioLabel{text:"Хранилище";font.bold:true;font.pixelSize:17}
            RowLayout{
                StudioButton{text:"Загрузки";enabled:backend.connected;onClicked:backend.openFolder("downloads","")}
                StudioButton{text:"Импорт";enabled:backend.connected;onClicked:backend.openFolder("imports","")}
                StudioButton{text:"Данные и логи";enabled:backend.connected;onClicked:backend.openFolder("data","")}
            }
            StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Нативный редактор использует отдельный локальный черновик. Старый WebView-редактор не изменён. Последние параметры AI-нарезки сохраняются отдельно от глобальных настроек.";color:(Theme.color("muted",backend.lightTheme))}
            StudioLabel{text:"Clipper Native · 0.50.0 Alpha 8.5";color:(Theme.color("muted",backend.lightTheme))}
        }
    }
}
