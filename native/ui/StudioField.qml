import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
import "StudioTheme.js" as Theme

TextField {
    id: control
    property string help: StudioStyle.explain(placeholderText)
    ToolTip.visible: hovered && help.length > 0
    ToolTip.delay: 450
    ToolTip.text: help
    implicitHeight: 38
    color: Theme.color("text", backend.lightTheme)
    placeholderTextColor: Theme.color("muted", backend.lightTheme)
    selectionColor: Theme.color("selected", backend.lightTheme)
    selectedTextColor: Theme.color("selectedText", backend.lightTheme)
    font.family: "Segoe UI"
    font.pixelSize: 13
    leftPadding: 12
    rightPadding: 12
    background: Rectangle {
        radius: 8
        color: Theme.color("field", backend.lightTheme)
        border.width: control.activeFocus ? 1.5 : 1
        border.color: control.activeFocus ? Theme.color("accent", backend.lightTheme)
            : control.hovered ? Theme.color("borderStrong", backend.lightTheme)
            : Theme.color("border", backend.lightTheme)
        Behavior on border.color { ColorAnimation { duration: 140 } }
    }
}
