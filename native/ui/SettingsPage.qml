import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

Rectangle {
    id:root
    property bool active:false
    signal resetLayoutRequested()
    color:(backend.lightTheme ? "#ffffff" : "#202329");radius:12;border.color:(backend.lightTheme ? "#c6cfdd" : "#343941")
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
        anchors.fill:parent;anchors.margins:24;clip:true;contentWidth:availableWidth
        ColumnLayout{
            width:Math.min(parent.width,800);spacing:12
            Label{text:"Настройки";font.pixelSize:23;font.bold:true}
            Label{text:"Интерфейс";font.bold:true;font.pixelSize:17}
            RowLayout{Layout.fillWidth:true;Label{text:"Тема оформления";Layout.fillWidth:true}StudioCombo{model:["Тёмная","Светлая"];currentIndex:backend.lightTheme?1:0;onActivated:backend.saveUiPreferences({theme:currentIndex?"light":"dark"})}}
            StudioButton{text:"Сбросить размеры панелей";onClicked:root.resetLayoutRequested()}
            Label{text:"Экспорт";font.bold:true;font.pixelSize:17}
            RowLayout{
                Layout.fillWidth:true
                TextField{id:folder;Layout.fillWidth:true;placeholderText:"Папка готовых видео";selectByMouse:true}
                Button{text:"Выбрать";onClicked:folderDialog.open()}
            }
            RowLayout{
                Button{text:"Папка Export по умолчанию";enabled:backend.connected;onClicked:backend.saveSettings({},true)}
                Button{text:"Открыть экспорт";enabled:backend.connected;onClicked:backend.openFolder("exports","")}
            }
            Label{text:"Параметры по умолчанию";font.bold:true;font.pixelSize:17}
            GridLayout{
                columns:2;Layout.fillWidth:true
                Label{text:"Shorts, минимум (с)"} SpinBox{id:minShort;from:10;to:600;value:30;editable:true}
                Label{text:"Shorts, максимум (с)"} SpinBox{id:maxShort;from:10;to:600;value:90;editable:true}
                Label{text:"Длинное видео (мин)"} SpinBox{id:minutes;from:5;to:240;value:30;editable:true}
                Label{text:"Тип контента"} ComboBox{id:genre;Layout.fillWidth:true;model:["Авто","Игры","Разговорный","Смешанный"]}
                Label{text:"Формат"} ComboBox{id:aspect;Layout.fillWidth:true;model:["16:9","9:16","1:1"]}
                Label{text:"Кадрирование"} ComboBox{id:framing;Layout.fillWidth:true;model:["Вписать","Заполнить"]}
                Label{text:"Качество"} ComboBox{id:quality;Layout.fillWidth:true;model:["Быстро","Баланс","Высокое"];currentIndex:1}
            }
            Button{
                text:"Сохранить настройки";enabled:backend.connected&&folder.text.trim().length>0&&minShort.value<=maxShort.value
                onClicked:backend.saveSettings({output_dir:folder.text.trim(),short_min_s:minShort.value,short_max_s:maxShort.value,long_target_min:minutes.value,default_genre:["auto","gaming","talk","mixed"][genre.currentIndex],default_aspect:aspect.currentText,default_framing:framing.currentIndex?"crop":"contain",quality:["fast","balanced","high"][quality.currentIndex]},false)
            }
            Label{text:"Хранилище";font.bold:true;font.pixelSize:17}
            RowLayout{
                Button{text:"Загрузки";enabled:backend.connected;onClicked:backend.openFolder("downloads","")}
                Button{text:"Импорт";enabled:backend.connected;onClicked:backend.openFolder("imports","")}
                Button{text:"Данные и логи";enabled:backend.connected;onClicked:backend.openFolder("data","")}
            }
            Label{Layout.fillWidth:true;wrapMode:Text.WordWrap;text:"Нативный редактор использует отдельный локальный черновик. Старый WebView-редактор не изменён. Последние параметры AI-нарезки сохраняются отдельно от глобальных настроек.";color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
            Label{text:"Clipper Native · 0.50.0 Alpha 7.7";color:(backend.lightTheme ? "#4a566a" : "#a1a9b5")}
        }
    }
}
