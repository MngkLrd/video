import QtQuick
import QtQuick.Controls
SpinBox {
    id:control
    property string help:""
    ToolTip.visible:hovered&&help.length>0
    ToolTip.delay:450
    ToolTip.text:help
}