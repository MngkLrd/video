import QtQuick
import QtQuick.Controls
Button {
    id:control
    font.pixelSize:12
    implicitWidth:Math.max(29,contentItem.implicitWidth+leftPadding+rightPadding)
    implicitHeight:30
    leftPadding:8;rightPadding:8;topPadding:3;bottomPadding:3
    background:Rectangle{radius:4;color:!control.enabled?"#22262d":control.checked?"#304b70":control.down?"#38485e":control.hovered?"#343b47":"#292e36";border.color:control.checked?"#80adf7":"#3a414c"}
    contentItem:Text{text:control.text;font:control.font;color:control.enabled?"#e2e8f1":"#78818f";horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter;elide:Text.ElideRight}
}
