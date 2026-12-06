import QtQuick
import QtQuick.Controls
import "StudioTheme.js" as Theme

SpinBox {
    id: control
    property string help: ""
    ToolTip.visible: hovered && help.length > 0
    ToolTip.delay: 450
    ToolTip.text: help
    implicitWidth: 116
    implicitHeight: 38
    font.family: "Segoe UI"
    font.pixelSize: 13
    leftPadding: 8
    rightPadding: 32
    contentItem: TextInput {
        z: 2
        text: control.displayText
        font: control.font
        color: Theme.color("text", backend.lightTheme)
        selectionColor: Theme.color("selected", backend.lightTheme)
        selectedTextColor: Theme.color("selectedText", backend.lightTheme)
        horizontalAlignment: TextInput.AlignHCenter
        verticalAlignment: TextInput.AlignVCenter
        readOnly: !control.editable
        validator: control.validator
        inputMethodHints: control.inputMethodHints
    }
    up.indicator: Rectangle {
        x: control.mirrored ? 0 : control.width - width
        y: 1
        width: 27
        height: (control.height - 2) / 2
        radius: 5
        color: control.up.pressed ? Theme.color("selected", backend.lightTheme)
            : control.up.hovered ? Theme.color("hover", backend.lightTheme)
            : Theme.color("raised", backend.lightTheme)
        Text { anchors.centerIn: parent; text: "+"; color: Theme.color("text", backend.lightTheme); font.pixelSize: 13; font.bold: true }
        Behavior on color { ColorAnimation { duration: 110 } }
    }
    down.indicator: Rectangle {
        x: control.mirrored ? 0 : control.width - width
        y: control.height - height - 1
        width: 27
        height: (control.height - 2) / 2
        radius: 5
        color: control.down.pressed ? Theme.color("selected", backend.lightTheme)
            : control.down.hovered ? Theme.color("hover", backend.lightTheme)
            : Theme.color("raised", backend.lightTheme)
        Text { anchors.centerIn: parent; text: "−"; color: Theme.color("text", backend.lightTheme); font.pixelSize: 13; font.bold: true }
        Behavior on color { ColorAnimation { duration: 110 } }
    }
    background: Rectangle {
        radius: 8
        color: Theme.color("field", backend.lightTheme)
        border.width: control.activeFocus ? 1.5 : 1
        border.color: control.activeFocus ? Theme.color("accent", backend.lightTheme)
            : Theme.color("border", backend.lightTheme)
        Behavior on border.color { ColorAnimation { duration: 140 } }
    }
}
