import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
import "StudioTheme.js" as Theme

Label {
    id: control
    property string help: StudioStyle.explain(text)
    color: Theme.color("text", backend.lightTheme)
    font.family: "Segoe UI"
    font.pixelSize: 13
    HoverHandler { id: helpHover; acceptedDevices: PointerDevice.Mouse }
    ToolTip.visible: helpHover.hovered && help.length > 0
    ToolTip.delay: 450
    ToolTip.text: help
}
