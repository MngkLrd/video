import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import "StudioTheme.js" as Theme

StudioDialog {
    id: dialog
    objectName:"clearDialog"
    title: done ? "Очистка завершена" : "Очистить всё?"
    width:Math.min(594,parent?parent.width-32:594)
    property bool pending:false
    property bool done:false
    property bool media:true
    property var preview:({})
    property string problem:""
    readonly property bool empty: !preview.jobs&&!preview.exports&&!preview.files
    readonly property var paths: done ? (preview.remaining||[]) : (preview.paths||[])
    readonly property var kept:preview.skipped||[]
    signal cleaned()
    closePolicy:pending?Popup.NoAutoClose:Popup.CloseOnEscape
    function request(commit){
        if(pending)return
        let key=commit?preview.fingerprint:""
        if(commit&&!key)return
        problem=""
        pending=true
        if(!commit)preview={}
        backend.cleanupHistory(media,key)
    }
    function start(){
        done=false;media=true
        open()
        request(false)
    }
    Connections{
        target:backend
        function onCleanupReply(applying,result,error){
            if(!dialog.pending)return
            dialog.pending=false
            dialog.problem=error
            dialog.preview=error?{}:result
            if(applying&&!error){dialog.done=true;dialog.cleaned()}
        }
    }
    ColumnLayout{
        width:dialog.availableWidth
        spacing:10
        StudioLabel{
            Layout.fillWidth:true;wrapMode:Text.WordWrap
            text:dialog.done?"История обновлена. Работ удалено "+dialog.preview.jobs+", записей экспорта "+dialog.preview.exports+", файлов "+dialog.preview.removed+"."
                :"Будет очищена история завершённых, отменённых, прерванных и неудачных задач во всех разделах. Устаревшие записи и старые журналы тоже будут удалены."
        }
        StudioCheckBox{
            objectName:"removeMedia"
            visible:!dialog.done;enabled:!dialog.pending
            checked:dialog.media
            text:"Удалить также готовые видео и их служебные файлы"
            onClicked:{dialog.media=checked;dialog.request(false)}
        }
        StudioLabel{
            Layout.fillWidth:true;wrapMode:Text.WordWrap
            text:dialog.pending?(dialog.preview.fingerprint?"Удаляю выбранные данные…":"Проверяю историю и файлы…"):
                 dialog.problem?dialog.problem:dialog.done?(dialog.paths.length?"Не удалось удалить файлов "+dialog.paths.length:""):
                 dialog.empty?"Очищать нечего.":("Работы  "+dialog.preview.jobs+"    ·    Экспорты  "+dialog.preview.exports+"    ·    Уже нет на диске  "+dialog.preview.missing+
                  "\nВидео  "+dialog.preview.videos+"    ·    Служебные файлы  "+(dialog.preview.files-dialog.preview.videos)+"    ·    "+(Number(dialog.preview.bytes||0)/1048576).toFixed(1)+" МБ")
            visible:!!text
            color:dialog.problem||dialog.done&&dialog.paths.length?Theme.color("warning",backend.lightTheme):Theme.color("text",backend.lightTheme)
        }
        Rectangle{
            visible:!dialog.pending&&(dialog.paths.length>0||dialog.kept.length>0)
            Layout.fillWidth:true;Layout.preferredHeight:Math.max(74,Math.min(164,dialog.parent.height-430))
            radius:6;color:Theme.color("field",backend.lightTheme);border.color:Theme.color("border",backend.lightTheme)
            ListView{
                anchors.fill:parent;anchors.margins:6;clip:true;spacing:4
                model:dialog.paths.concat(dialog.kept)
                ScrollBar.vertical:ScrollBar{policy:ScrollBar.AlwaysOn}
                delegate:StudioLabel{
                    required property int index
                    required property string modelData
                    width:ListView.view.width-18;wrapMode:Text.WrapAnywhere;font.pixelSize:12
                    textFormat:Text.PlainText
                    text:(index>=dialog.paths.length?"Останется    ":dialog.done?"Не удалено    ":"Удалить    ")+modelData
                }
            }
        }
        StudioLabel{
            Layout.fillWidth:true;wrapMode:Text.WordWrap;color:Theme.color("muted",backend.lightTheme)
            text:"Исходники, проекты, закреплённые Shorts и настройки сохраняются. Уже добавленные в монтаж видео могут оставаться в исходниках."+(dialog.kept.length?" Пропущено "+dialog.kept.length+".":"")
        }
        StudioLabel{
            Layout.fillWidth:true;wrapMode:Text.WordWrap
            visible:!dialog.done&&!dialog.problem&&!dialog.pending&&!dialog.empty
            text:dialog.media?"Удаление без корзины. Восстановить через Ctrl+Z нельзя.":"Готовые видео останутся на диске. Удаление истории нельзя отменить."
            color:Theme.color("warning",backend.lightTheme)
        }
        RowLayout{
            Layout.fillWidth:true
            StudioButton{
                objectName:"cancelCleanup";text:dialog.done||dialog.empty&&!dialog.problem?"Закрыть":"Отмена"
                enabled:!dialog.pending;onClicked:dialog.close()
            }
            Item{Layout.fillWidth:true}
            StudioButton{
                visible:!!dialog.problem;enabled:!dialog.pending
                text:"Проверить снова";onClicked:dialog.request(false)
            }
            StudioButton{
                objectName:"applyCleanup";visible:!dialog.done&&!dialog.problem&&!dialog.empty
                text:dialog.media?"Удалить всё":"Очистить историю";glyph:"";primary:true
                enabled:!dialog.pending&&!!dialog.preview.fingerprint
                onClicked:dialog.request(true)
            }
        }
    }
}
