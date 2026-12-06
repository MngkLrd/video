import QtQuick
import QtQuick.Controls
import "StudioTheme.js" as Theme

Dialog {
    id: control
    parent: Overlay.overlay
    modal: true
    closePolicy: Popup.CloseOnEscape
    padding: 18
    x: parent ? Math.max(12, Math.round((parent.width - width) / 2)) : 0
    y: parent ? Math.max(12, Math.round((parent.height - height) / 2)) : 0
    background: Rectangle {
        radius: 12
        color: Theme.color("surface", backend.lightTheme)
        border.width: 1
        border.color: Theme.color("borderStrong", backend.lightTheme)
    }
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 170; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 100; easing.type: Easing.InCubic }
    }
}
