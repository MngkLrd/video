import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
TextField {
    id:control
    property string help:StudioStyle.explain(placeholderText)
    ToolTip.visible:hovered&&help.length>0
    ToolTip.delay:450
    ToolTip.text:help
    implicitHeight:34
    color:(backend.lightTheme ? "#202a39" : "#e4e9f2")
    placeholderTextColor:(backend.lightTheme ? "#627088" : "#8d9aab")
    font.pixelSize:13
    leftPadding:9;rightPadding:9
    background:Rectangle{radius:6;color:(backend.lightTheme ? "#e8edf4" : "#1b2028");border.color:control.activeFocus?(backend.lightTheme ? "#2864af" : "#80adf7"):(backend.lightTheme ? "#c6cfdd" : "#414956")}
}
