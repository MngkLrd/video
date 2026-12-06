import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
CheckBox {
    id:control
    property string help:StudioStyle.explain(text)
    ToolTip.visible:hovered&&help.length>0
    ToolTip.delay:450
    ToolTip.text:help
}