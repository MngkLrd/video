import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia
import "StudioTheme.js" as Theme
import "EditRange.js" as EditRange

// One player serves the visible gallery tile or the trim dialog. The published
// MP4 is the preview, but a trim is applied to the editable master on import.
StudioDialog {
    id: review
    objectName: "resultTrimDialog"
    width: Math.min(780, parent.width-40)
    height: Math.min(760, parent.height-32)
    required property var studio
    property var record: null
    property Item hoverTarget: null
    property string hoverId: ""
    property bool priming: false
    property bool listening: false
    property real total: 0
    property string warning: ""
    readonly property color accent: Theme.color("accent", backend.lightTheme)
    readonly property color muted: Theme.color("muted", backend.lightTheme)
    readonly property bool ready: total>0 && movie.seekable && movie.error===MediaPlayer.NoError
    readonly property bool playing: listening && movie.playbackState===MediaPlayer.PlayingState
    readonly property real minSpan: Math.min(.1,total)
    signal applyRange(string id,real start,real end)

    function scheduleHover(host,id) {
        if (visible || !host || !id) return
        stopHover()
        hoverId=id
        hoverTarget=host
        hoverDelay.restart()
    }
    function showing(host) {
        return hoverTarget===host && movie.playbackState===MediaPlayer.PlayingState && movie.position>0
    }
    function stopHover(host) {
        if (!hoverId || (host && host!==hoverTarget)) return
        releaseMovie()
        hoverTarget=null
        hoverId=""
    }
    function releaseMovie() {
        hoverDelay.stop()
        listening=false
        priming=false
        movie.stop()
        movie.source=""
    }
    function inspect(item) {
        if (!item || !item.id || visible) return
        stopHover()
        record=item
        total=0
        warning=""
        open()
        priming=true
        movie.source=backend.mediaUrl(record.id,true)
        movie.play()
    }
    function syncFields() {
        startText.text=EditRange.stamp(bounds.first.value)
        endText.text=EditRange.stamp(bounds.second.value)
    }
    function resetRange() {
        if (total<=0) return
        bounds.setValues(0,total)
        syncFields()
        warning=""
        seek(0)
    }
    function seek(seconds) {
        listening=false
        priming=false
        movie.pause()
        movie.position=Math.max(0,Math.min(movie.duration-1,Math.round(seconds*1000)))
    }
    function showEdge(left) {
        warning=""
        syncFields()
        seek(left ? bounds.first.value : Math.max(bounds.first.value,bounds.second.value-.033))
    }
    function entered(left) {
        const a=EditRange.seconds(startText.text), b=EditRange.seconds(endText.text)
        if (!Number.isFinite(a+b) || a<0 || b>total+.0005 || b-a<minSpan-.0005 || b-a>14400) {
            warning="Проверьте границы. Укажите начало и конец в секундах или в формате мм:сс.мс."
            return false
        }
        bounds.setValues(a,Math.min(b,total))
        showEdge(left)
        return true
    }
    function moveEdge(left,delta) {
        if (left) bounds.first.value=Math.max(0,Math.min(bounds.second.value-minSpan,bounds.first.value+delta))
        else bounds.second.value=Math.min(total,Math.max(bounds.first.value+minSpan,bounds.second.value+delta))
        showEdge(left)
    }
    function togglePlayback() {
        if (!ready) return
        if (playing) {
            listening=false
            movie.pause()
        } else {
            priming=false
            if (movie.position<bounds.first.value*1000 || movie.position>=bounds.second.value*1000-40)
                movie.position=Math.round(bounds.first.value*1000)
            listening=true
            movie.play()
        }
    }
    onAboutToHide: releaseMovie()
    onClosed: record=null
    Timer {
        id:hoverDelay; interval:320
        onTriggered: {
            if (review.visible || !review.hoverTarget || !review.hoverTarget.visible || !review.hoverId) return
            movie.source=backend.mediaUrl(review.hoverId,true)
            movie.play()
        }
    }
    MediaPlayer {
        id: movie
        objectName:"galleryPlayer"
        audioOutput: AudioOutput { muted: !review.listening }
        videoOutput: screen
        loops:review.hoverId ? MediaPlayer.Infinite : 1
        onDurationChanged: {
            if (review.record && !review.hoverId && movie.duration>0 && !review.total) {
                review.total=movie.duration/1000
                bounds.setValues(0,review.total)
                review.syncFields()
            }
        }
        onPositionChanged: {
            if (!review.visible) return
            if (review.priming && movie.position>0 && movie.seekable) review.seek(0)
            else if (review.listening && movie.position>=bounds.second.value*1000)
                review.seek(bounds.first.value)
        }
        onMediaStatusChanged: {
            if (movie.mediaStatus===MediaPlayer.EndOfMedia && review.visible) review.listening=false
        }
    }
    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Layout.fillWidth:true
            StudioLabel {
                Layout.fillWidth:true; elide: Text.ElideRight
                text:review.record ? review.record.title || review.record.name || "Границы видео" : ""
                font.pixelSize:20; font.weight:Font.DemiBold
            }
            StudioButton { text:"Закрыть"; glyph:"close"; iconOnly:true; quiet:true; onClicked:review.close() }
        }
        RowLayout {
            Layout.fillWidth:true; Layout.fillHeight:true; spacing:20
            Rectangle {
                id: stage
                Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumHeight:120
                color:"#07090d"; radius:6; clip:true
                VideoOutput {
                    id:screen
                    parent:review.hoverTarget || stage
                    anchors.fill:parent
                    visible:review.hoverTarget ? review.showing(review.hoverTarget) : review.visible
                    fillMode:VideoOutput.PreserveAspectFit
                }
                StudioLabel {
                    visible:!review.ready
                    anchors.centerIn:parent; width:parent.width-24; color:"#d0d5df"
                    wrapMode:Text.WordWrap; horizontalAlignment:Text.AlignHCenter
                    text:movie.error===MediaPlayer.NoError?"Подготовка видео…":"Не удалось открыть файл. "+movie.errorString
                }
            }
            ColumnLayout {
                Layout.preferredWidth:247; Layout.maximumWidth:247
                spacing:8
                StudioLabel {text:"Границы отрезка"; font.pixelSize:16; font.weight:Font.DemiBold}
                StudioLabel {text:"Начало"; color:review.muted; Layout.topMargin:5}
                RowLayout {
                    Layout.fillWidth:true
                    StudioField {
                        id:startText; objectName:"resultIn"; Layout.fillWidth:true; Layout.minimumWidth:90
                        enabled:review.ready; Accessible.name:"Начало отрезка"
                        onEditingFinished: if (review.ready) review.entered(true)
                    }
                    StudioButton { text:"−"; help:"Начать на 0,1 с раньше"; enabled:review.ready; onClicked:review.moveEdge(true,-.1) }
                    StudioButton { text:"+"; help:"Начать на 0,1 с позже"; enabled:review.ready; onClicked:review.moveEdge(true,.1) }
                }
                StudioLabel {text:"Конец"; color:review.muted}
                RowLayout {
                    Layout.fillWidth:true
                    StudioField {
                        id:endText; objectName:"resultOut"; Layout.fillWidth:true; Layout.minimumWidth:90
                        enabled:review.ready; Accessible.name:"Конец отрезка"
                        onEditingFinished: if (review.ready) review.entered(false)
                    }
                    StudioButton { text:"−"; help:"Закончить на 0,1 с раньше"; enabled:review.ready; onClicked:review.moveEdge(false,-.1) }
                    StudioButton { text:"+"; help:"Закончить на 0,1 с позже"; enabled:review.ready; onClicked:review.moveEdge(false,.1) }
                }
                RowLayout {
                    Layout.fillWidth:true
                    StudioLabel {text:"Длина"; color:review.muted}
                    StudioLabel {
                        Layout.fillWidth:true; color:review.accent
                        text:EditRange.stamp(bounds.second.value-bounds.first.value); font.weight:Font.DemiBold
                    }
                    StudioButton {text:"Сбросить"; quiet:true; enabled:review.ready; onClicked:review.resetRange()}
                }
                StudioLabel {
                    Layout.fillWidth:true; wrapMode:Text.WordWrap
                    color:review.warning ? Theme.color("warning",backend.lightTheme) : review.muted
                    text:review.warning || "Диапазон откроется в монтаже. Для отдельной копии выберите «Экспорт». Исходный ролик сохранится."
                }
                StudioLabel {
                    visible:!!review.record?.selection_reason && review.height>=650
                    Layout.fillWidth:true; Layout.topMargin:7; wrapMode:Text.WordWrap; maximumLineCount:4; elide:Text.ElideRight
                    text:review.record?.selection_reason || ""; help:text
                }
            }
        }
        RangeSlider {
            id: bounds
            objectName:"resultRange"
            Layout.fillWidth:true; implicitHeight:36; padding:3
            enabled:review.ready; from:0; to:Math.max(.001,review.total); stepSize:.01
            first.onMoved:review.moveEdge(true,0)
            second.onMoved:review.moveEdge(false,0)
            first.handle: TrimHandle { node:bounds.first; Accessible.name:"Начало" }
            second.handle: TrimHandle { node:bounds.second; Accessible.name:"Конец" }
            background: Rectangle {
                x:bounds.leftPadding+8; width:Math.max(0,bounds.availableWidth-16); height:12
                y:(bounds.height-height)/2; radius:3
                color:Theme.color("borderStrong",backend.lightTheme)
                Rectangle {
                    x:bounds.first.visualPosition*parent.width; height:parent.height
                    width:(bounds.second.visualPosition-bounds.first.visualPosition)*parent.width
                    color:review.accent; opacity:.58
                }
                Rectangle {
                    x:parent.width*movie.position/Math.max(1,movie.duration)-1
                    width:2; height:22; anchors.verticalCenter:parent.verticalCenter; color:Theme.color("text",backend.lightTheme)
                }
            }
        }
        RowLayout {
            Layout.fillWidth:true
            StudioButton {
                text:review.playing?"Пауза":"Воспроизвести"; glyph:review.playing?"pause":"play"
                onClicked:review.togglePlayback(); enabled:review.ready
            }
            StudioLabel {text:EditRange.stamp(movie.position/1000); color:review.muted}
            Item { Layout.fillWidth:true }
            StudioButton {text:"Отмена"; quiet:true; onClicked:review.close()}
            StudioButton {
                objectName:"applyResultTrim"
                text:"Отрезок в монтаж"; glyph:"film"; primary:true
                enabled:backend.connected && !backend.busy && review.ready
                onClicked: {
                    if (review.entered(true))
                        review.applyRange(review.record.id,bounds.first.value,bounds.second.value)
                }
            }
        }
    }
    component TrimHandle: Rectangle {
        required property var node
        implicitWidth:16; implicitHeight:30; radius:4
        x:bounds.leftPadding + node.visualPosition*(bounds.availableWidth-width); y:(bounds.height-height)/2
        color:node.pressed?Theme.color("accentPressed",backend.lightTheme):review.accent
        border.width:activeFocus?2:0; border.color:Theme.color("text",backend.lightTheme)
        Rectangle { width:2; height:12; anchors.centerIn:parent; color:Theme.color("accentText",backend.lightTheme) }
    }
}
