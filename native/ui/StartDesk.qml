import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme
import "StudioStyle.js" as Style

Item {
    id: desk
    required property var workspace
    required property var timeline
    readonly property var recent: backend.sources.filter(s => s.local_path && s.duration > 0 && s.kind !== "editor_audio").slice(0, 3)
    readonly property bool light: backend.lightTheme
    readonly property bool ready: backend.connected && !backend.busy
    readonly property color muted: Theme.color("muted", light)
    readonly property color accent: Theme.color("accent", light)
    readonly property bool compact: height < 670

    ColumnLayout {
        id: content
        anchors.centerIn: parent
        width: Math.min(1080, desk.width - (desk.compact ? 64 : 96))
        spacing: desk.compact ? 12 : 20

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(width * 0.39, Math.round(desk.height * 0.405))
            color: "#0c1a21"
            clip: true
            Image {
                anchors.fill: parent
                source: desk.visible ? "Horizon.svg" : ""
                sourceSize.width: 1920
                fillMode: Image.PreserveAspectCrop
                scale: hover.hovered && desk.ready ? 1.035 : 1
                Behavior on scale { NumberAnimation { duration: 360; easing.type: Easing.OutCubic } }
            }
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: "#f20a141b" }
                    GradientStop { position: 0.3; color: "#c20a141b" }
                    GradientStop { position: 0.7; color: "#000a141b" }
                }
            }
            HoverHandler { id: hover; cursorShape: desk.ready ? Qt.PointingHandCursor : Qt.ArrowCursor }
            MouseArea { anchors.fill: parent; enabled: desk.ready; onClicked: desk.timeline.openImport() }
            ColumnLayout {
                anchors.left: parent.left
                anchors.leftMargin: desk.compact ? 30 : 44
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                StudioLabel {
                    text: "Новый монтаж"
                    color: "white"
                    font.pixelSize: desk.compact ? 30 : 38
                    font.weight: Font.DemiBold
                    font.letterSpacing: -0.7
                }
                StudioLabel {
                    text: backend.connected ? "Перетащите видео сюда или выберите файл" : "Подключаемся к движку…"
                    color: "#e1e9ed"
                    font.pixelSize: 14
                }
                RowLayout {
                    Layout.topMargin: desk.compact ? 10 : 18
                    spacing: 10
                    StudioButton {
                        objectName: "openFirst"
                        implicitHeight: 40
                        leftPadding: 16
                        text: backend.busy ? "Открываю…" : "Открыть видео"
                        font.pixelSize: 13
                        primary: true
                        glyph: "plus"
                        help: "Начать монтаж · Ctrl+O"
                        enabled: desk.ready
                        onClicked: desk.timeline.openImport()
                    }
                    StudioButton {
                        objectName: "openExisting"
                        implicitHeight: 40
                        leftPadding: 14
                        text: "Открыть проект"
                        font.pixelSize: 13
                        glyph: "folder"
                        enabled: desk.ready
                        onClicked: desk.timeline.openSaved()
                    }
                }
            }
        }
        StudioLabel {
            visible: !!desk.timeline.message
            text: desk.timeline.message
            color: Theme.color("warning", desk.light)
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 16
            Repeater {
                model: [
                    ["wand", "Автонарезка", "Найти моменты для Shorts и видео"],
                    ["layers", "Пакетная нарезка", "Вырезать отрезки по времени"],
                    ["media", "Медиатека", "Открыть исходники и готовые видео"]
                ]
                delegate: Button {
                    id: mode
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: desk.compact ? 68 : 82
                    focusPolicy: Qt.TabFocus
                    padding: 10
                    Accessible.name: modelData[1]
                    Accessible.description: modelData[2]
                    onClicked: {
                        if (index === 1) desk.workspace.batchMode = true
                        else desk.workspace.navigate(index === 0 ? 0 : 1)
                    }
                    background: Rectangle {
                        color: mode.down ? Theme.color("selected", desk.light) : mode.hovered ? Theme.color("raised", desk.light) : "transparent"
                        radius: 8
                        border.color: mode.visualFocus ? desk.accent : "transparent"
                        Behavior on color { ColorAnimation { duration: 100 } }
                    }
                    contentItem: RowLayout {
                        spacing: 12
                        Image {
                            source: Style.iconUrl(mode.modelData[0], desk.accent)
                            sourceSize.width: 44
                            sourceSize.height: 44
                            Layout.preferredWidth: 22
                            Layout.preferredHeight: 22
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            StudioLabel { text: mode.modelData[1]; font.pixelSize: 15; font.weight: Font.DemiBold }
                            StudioLabel { text: mode.modelData[2]; color: desk.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                        }
                        Image {
                            source: Style.iconUrl("right", mode.hovered ? desk.accent : desk.muted)
                            sourceSize.width: 30
                            sourceSize.height: 30
                            Layout.preferredWidth: 15
                            Layout.preferredHeight: 15
                        }
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.color("border", desk.light) }
        StudioLabel {
            text: desk.recent.length ? "Недавние материалы" : "Клавиши для монтажа"
            font.pixelSize: 18
            font.weight: Font.DemiBold
        }
        RowLayout {
            visible: !desk.recent.length
            spacing: 16
            Layout.fillWidth: true
            Repeater {
                model: [["Пробел", "Пуск и пауза"], ["I / O", "Начало и конец"], ["Shift + Delete", "Убрать фрагмент"], ["Ctrl + E", "Экспорт видео"]]
                delegate: ColumnLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    spacing: 8
                    Rectangle {
                        color: Theme.color("raised", desk.light)
                        border.color: Theme.color("border", desk.light)
                        radius: 5
                        implicitHeight: 26
                        implicitWidth: key.implicitWidth + 18
                        StudioLabel { id: key; anchors.centerIn: parent; text: modelData[0]; font.weight: Font.DemiBold }
                    }
                    StudioLabel { text: modelData[1]; color: desk.muted; font.pixelSize: 13 }
                }
            }
        }
        RowLayout {
            visible: desk.recent.length > 0
            Layout.fillWidth: true
            spacing: 16
            Repeater {
                model: desk.recent
                delegate: Button {
                    id: recentCard
                    required property var modelData
                    Layout.preferredWidth: (content.width - 32) / 3
                    Layout.preferredHeight: Math.min(192, Math.round(desk.height * 0.215))
                    enabled: desk.ready
                    focusPolicy: Qt.TabFocus
                    Accessible.name: modelData.name
                    ToolTip.visible: hovered && title.truncated
                    ToolTip.text: modelData.name
                    onClicked: desk.workspace.openLibrarySource(modelData)
                    padding: 2
                    background: Rectangle {
                        color: "transparent"
                        border.color: recentCard.visualFocus ? desk.accent : "transparent"
                    }
                    contentItem: ColumnLayout {
                        spacing: 7
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            color: Theme.color("raised", desk.light)
                            Image {
                                anchors.fill: parent
                                source: desk.visible ? backend.thumbnailUrlAt(recentCard.modelData.id, 1) : ""
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true
                                scale: recentCard.hovered ? 1.045 : 1
                                Behavior on scale { NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }
                            }
                            Rectangle {
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                anchors.margins: 8
                                color: "#ce0c1012"
                                radius: 4
                                width: clockLabel.implicitWidth + 12
                                height: 20
                                StudioLabel { id: clockLabel; anchors.centerIn: parent; text: desk.workspace.sourceDuration(recentCard.modelData); font.pixelSize: 11; color: "white" }
                            }
                        }
                        StudioLabel {
                            id: title
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            text: recentCard.modelData.name
                            textFormat: Text.PlainText
                            font.pixelSize: 13
                            color: recentCard.hovered ? desk.accent : Theme.color("text", desk.light)
                        }
                    }
                }
            }
            Item { Layout.fillWidth: true; visible: desk.recent.length < 3 }
        }
    }
}
