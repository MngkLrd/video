import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
Label {
    id:control
    property string help:StudioStyle.explain(text)
    HoverHandler{id:helpHover;acceptedDevices:PointerDevice.Mouse}
    ToolTip.visible:helpHover.hovered&&help.length>0
    ToolTip.delay:450
    ToolTip.text:help
}