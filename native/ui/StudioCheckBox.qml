import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
import "StudioTheme.js" as Theme

CheckBox {
    id: control
    property string help: StudioStyle.explain(text)
    ToolTip.visible: hovered && help.length > 0
    ToolTip.delay: 450
    ToolTip.text: help
    spacing: 9
    font.family: "Segoe UI"
    font.pixelSize: 13
    implicitHeight: Math.max(24, contentItem.implicitHeight)
    indicator: Rectangle {
        implicitWidth: 18
        implicitHeight: 18
        x: control.leftPadding
        y: control.height / 2 - height / 2
        radius: 5
        color: control.checked ? Theme.color("accent", backend.lightTheme)
            : Theme.color("field", backend.lightTheme)
        border.width: 1
        border.color: control.checked ? Theme.color("accent", backend.lightTheme)
            : Theme.color("borderStrong", backend.lightTheme)
        scale: control.checked ? 1 : 0.96
        Behavior on color { ColorAnimation { duration: 120 } }
        Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutBack } }
        Text {
            anchors.centerIn: parent
            visible: control.checked
            text: "✓"
            color: Theme.color("accentText", backend.lightTheme)
            font.pixelSize: 12
            font.bold: true
        }
    }
    contentItem: Text {
        text: control.text
        font: control.font
        color: control.enabled ? Theme.color("text", backend.lightTheme)
            : Theme.color("disabledText", backend.lightTheme)
        verticalAlignment: Text.AlignVCenter
        wrapMode: Text.WordWrap
        leftPadding: control.indicator.width + control.spacing
    }
}
