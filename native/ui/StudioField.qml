import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
import "StudioTheme.js" as Theme
TextField {
    id:control
    property string help:StudioStyle.explain(placeholderText)
    ToolTip.visible:hovered&&help.length>0
    ToolTip.delay:450
    ToolTip.text:help
    implicitHeight:36
    color:Theme.color("text",backend.lightTheme)
    placeholderTextColor:Theme.color("muted",backend.lightTheme)
    selectionColor:Theme.color("selected",backend.lightTheme)
    selectedTextColor:Theme.color("selectedText",backend.lightTheme)
    font.pixelSize:13
    leftPadding:10;rightPadding:10
    background:Rectangle{
        radius:7
        color:Theme.color("field",backend.lightTheme)
        border.width:1
        border.color:control.activeFocus?Theme.color("accent",backend.lightTheme):Theme.color("border",backend.lightTheme)
    }
}
