import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import "StudioTheme.js" as Theme
import "StudioStyle.js" as Style

// One virtualized grid for every visible production, including ready files
// from a batch which is still running. No player is instantiated per card.
Item {
    id: gallery
    required property var studio
    required property var review
    required property var jobs
    required property int filterIndex
    readonly property int count: grid.count
    readonly property var picked: grid.model.filter(e => studio.selectedShorts.includes(e.id))
    readonly property var inFlight: jobs.filter(j => ["running","queued"].includes(j.status))
    readonly property color muted: Theme.color("muted",backend.lightTheme)
    readonly property color accent: Theme.color("accent",backend.lightTheme)
    property int oldFilter: -1
    property int lastColumns: 1
    property real lastStride: 1
    property real savedY: 0
    property bool refreshing: false
    property string signature: ""
    readonly property bool requested: studio.page===0 && studio.galleryMode
    onRequestedChanged: if (requested) Qt.callLater(refresh)
    signal moreRequested(var clip)

    // Backend progress arrives much more often than new results. Preserve
    // existing delegates in that case, and the first visible clip otherwise.
    function refresh() {
        if (!requested) return
        let byJob = new Map(), rows = []
        for (let e of backend.exports) {
            if (!byJob.has(e.job_id)) byJob.set(e.job_id, [])
            byJob.get(e.job_id).push(e)
        }
        for (let j of jobs) {
            if (!byJob.has(j.id)) continue
            for (let row of studio.jobFiles(j, byJob.get(j.id))) {
                if (row.id && row.path) rows.push(row)
            }
        }
        const key = JSON.stringify(rows)
        if (key !== signature || oldFilter !== filterIndex) {
            signature = key
            restoreAnchor(rows)
        }
    }
    function restoreAnchor(rows) {
        if (grid.width <= 0) { grid.model=rows; return }
        const columns = grid.columns, stride = grid.cellHeight
        const prev = oldFilter === filterIndex ? savedY : 0
        let y = prev
        if (prev > 0) {
            const old = grid.model[Math.floor(prev/lastStride)*lastColumns]
            const at = old ? rows.findIndex(e => e.id===old.id) : -1
            if (at >= 0) y = Math.floor(at/columns)*stride + prev%lastStride
        }
        refreshing = true
        grid.cancelFlick()
        if (rows !== grid.model) grid.model = rows
        grid.forceLayout()
        oldFilter = filterIndex
        lastColumns = columns
        lastStride = stride
        savedY = Math.max(0, Math.min(y, grid.contentHeight-grid.height))
        grid.contentY = grid.originY + savedY
        refreshing = false
    }
    onJobsChanged: Qt.callLater(refresh)
    onFilterIndexChanged: Qt.callLater(refresh)
    onVisibleChanged: {
        if (visible) Qt.callLater(refresh)
        else if (review) review.stopHover()
    }
    Connections {
        target: backend
        function onExportsChanged() { Qt.callLater(gallery.refresh) }
    }
    Component.onCompleted: Qt.callLater(refresh)

    ColumnLayout {
        anchors.fill: parent
        spacing: 9
        RowLayout {
            visible: gallery.inFlight.length > 0
            Layout.fillWidth: true
            StudioLabel {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: gallery.inFlight.length ? (gallery.inFlight[0].message || "Подготовка видео") : ""
                color: gallery.muted
            }
            StudioButton { text: "В работе  " + gallery.inFlight.length; glyph:"activity"; onClicked: gallery.studio.navigate(3) }
        }
        GridView {
            id: grid
            objectName: "galleryGrid"
            readonly property int columns: Math.max(1, Math.floor((width-16)/157))
            Layout.fillHeight: true
            Layout.fillWidth: true
            cellWidth: Math.floor(Math.max(1,width-16)/columns)
            cellHeight: Math.min(290,Math.round((cellWidth-10)*16/9)) + 121
            clip: true
            model: []
            currentIndex: -1
            keyNavigationEnabled: false
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AlwaysOn; interactive: true }
            onMovementStarted: gallery.review.stopHover()
            onContentYChanged: if (visible && !gallery.refreshing && height>0) gallery.savedY=Math.max(0,contentY-originY)
            onWidthChanged: Qt.callLater(restoreSize)
            function restoreSize() {
                if (columns!==gallery.lastColumns || cellHeight!==gallery.lastStride)
                    gallery.restoreAnchor(model)
            }

            delegate: Rectangle {
                id: tile
                required property var modelData
                readonly property string title: modelData.title || modelData.name || modelData.id
                readonly property string typeLabel: modelData.selection_kind==="reaction" ? "Реакция" :
                    modelData.selection_kind==="story" ? "История" : modelData.kind==="short" ? "Shorts" : "Видео"
                readonly property bool saved: backend.savedIds.includes(modelData.id)
                readonly property bool picked: gallery.studio.selectedShorts.includes(modelData.id)
                readonly property real seconds: Number(modelData.duration || backend.exportDurations[modelData.id] || 0)
                width: grid.cellWidth-10
                height: grid.cellHeight-10
                radius: 8
                color: Theme.color(poster.hovered?"hover":"raised",backend.lightTheme)
                border.color: picked||poster.visualFocus ? gallery.accent : Theme.color("border",backend.lightTheme)
                Behavior on color { ColorAnimation { duration:100 } }
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 5
                    spacing: 4
                    Button {
                        id: poster
                        objectName: "resultPoster"+tile.modelData.id
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        padding: 0
                        hoverEnabled: true
                        clip: true
                        text: tile.title
                        Accessible.name: "Просмотреть и обрезать видео " + text
                        enabled: backend.connected
                        onClicked: gallery.review.inspect(tile.modelData)
                        readonly property bool preview: hovered && visible && !grid.moving && gallery.studio.active &&
                            gallery.studio.page===0 && !gallery.review.visible && backend.connected
                        onPreviewChanged: {
                            if (preview) gallery.review.scheduleHover(surface,tile.modelData.id)
                            else gallery.review.stopHover(surface)
                        }
                        background: Rectangle { color: "#0d1014" }
                        contentItem: Item {
                            Image {
                                id: still
                                anchors.fill: parent
                                source: backend.exportThumbnailUrl(tile.modelData.id)
                                asynchronous: true
                                fillMode: Image.PreserveAspectFit
                            }
                            Item { id:surface; anchors.fill: parent }
                            Image {
                                visible: (poster.hovered || poster.visualFocus || still.status!==Image.Ready) && !gallery.review.showing(surface)
                                anchors.centerIn: parent
                                width: 23; height:23
                                source: Style.iconUrl("play","#ffffff")
                            }
                            Rectangle {
                                anchors.bottom:parent.bottom; anchors.left:parent.left; anchors.right:parent.right
                                height:40
                                gradient: Gradient {
                                    GradientStop { position:0; color:"transparent" }
                                    GradientStop { position:1; color:"#d20a1015" }
                                }
                                StudioLabel {
                                    anchors.left:parent.left; anchors.bottom:parent.bottom; anchors.margins:7
                                    text:tile.typeLabel; color:"#ffffff"; font.weight:Font.DemiBold
                                }
                                StudioLabel {
                                    anchors.right:parent.right; anchors.bottom:parent.bottom; anchors.margins:7
                                    text: tile.seconds>0 ? gallery.studio.timecode(tile.seconds*1000) : ""
                                    color:"#ffffff"; font.pixelSize:11
                                }
                            }
                        }
                    }
                    StudioLabel {
                        Layout.fillWidth:true; Layout.leftMargin:3; Layout.rightMargin:3
                        font.pixelSize:13; font.weight:Font.DemiBold; text:tile.title; elide: Text.ElideRight
                        help: text
                    }
                    StudioLabel {
                        Layout.fillWidth:true; Layout.leftMargin:3; Layout.rightMargin:3
                        Layout.preferredHeight:34
                        text:tile.modelData.selection_reason||gallery.studio.resultMeta(tile.modelData)
                        help:text; color:gallery.muted; wrapMode:Text.WordWrap; maximumLineCount:2; elide:Text.ElideRight
                    }
                    RowLayout {
                        Layout.fillWidth:true; spacing:0
                        Mini { objectName:"resultTrim"; glyph:"split"; text:"Обрезать"; onClicked:gallery.review.inspect(tile.modelData) }
                        Mini { glyph:"film"; text:"В монтаж"; enabled:backend.connected&&!backend.busy; onClicked:gallery.studio.openResultForEdit(tile.modelData.id) }
                        Mini { glyph:"text"; text:"Субтитры SRT"; onClicked:gallery.studio.openSubtitleEditor(tile.modelData.id) }
                        Mini { glyph:"download"; text:"Экспортировать"; onClicked:gallery.studio.exportResult(tile.modelData) }
                        Mini { glyph:"more"; text:"Ещё"; onClicked:gallery.moreRequested(tile.modelData) }
                    }
                }
                StudioCheckBox {
                    visible: tile.modelData.kind==="short"
                    anchors.top:parent.top; anchors.right:parent.right; anchors.margins:10
                    width:26; height:26; leftPadding:4
                    checked:tile.saved || tile.picked
                    enabled:!tile.saved
                    Accessible.name: "Выбрать " + tile.title
                    help: tile.saved?"Уже сохранено":"Выбрать для сохранения"
                    background: Rectangle {radius:6;color:"#a00b1014"}
                    onClicked: gallery.studio.selectedShorts = checked ?
                        gallery.studio.selectedShorts.concat([tile.modelData.id]) :
                        gallery.studio.selectedShorts.filter(x => x!==tile.modelData.id)
                }
                Component.onDestruction: if(gallery.review) gallery.review.stopHover(surface)
            }
        }
        RowLayout {
            Layout.fillWidth:true
            StudioLabel { text: "Клипы  "+gallery.count; color:gallery.muted; Layout.fillWidth:true }
            StudioButton {
                text:"Выбрать Shorts"; quiet:true
                enabled:gallery.studio.eligibleShorts(grid.model).length>0
                onClicked:gallery.studio.selectJobShorts(grid.model)
            }
            StudioButton {
                text:"Сохранить ("+gallery.picked.length+")"; glyph:"save"
                enabled:backend.connected&&!backend.busy&&gallery.picked.length>0
                onClicked:gallery.studio.saveJobShorts(grid.model)
            }
        }
    }
    component Mini: StudioButton {
        Layout.fillWidth:true; Layout.minimumWidth:22; Layout.preferredWidth:26
        implicitHeight:28
        iconOnly:true; quiet:true; enabled:backend.connected
        help:text
    }
}
