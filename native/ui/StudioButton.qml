import QtQuick
import QtQuick.Controls
Button {
    id:control
    property string help:""
    ToolTip.visible: hovered && help!==""
    ToolTip.delay: 450
    ToolTip.text: help
    font.pixelSize:12
    implicitWidth:Math.max(29,contentItem.implicitWidth+leftPadding+rightPadding)
    implicitHeight:30
    leftPadding:8;rightPadding:8;topPadding:3;bottomPadding:3
    background:Rectangle{radius:4;color:!control.enabled?(backend.lightTheme ? "#e8edf4" : "#22262d"):control.checked?(backend.lightTheme ? "#dce8fa" : "#304b70"):control.down?(backend.lightTheme ? "#dee6f2" : "#38485e"):control.hovered?(backend.lightTheme ? "#dee6f2" : "#343b47"):(backend.lightTheme ? "#edf1f7" : "#292e36");Behavior on color{ColorAnimation{duration:110}}border.color:control.checked?(backend.lightTheme ? "#2864af" : "#80adf7"):(backend.lightTheme ? "#c6cfdd" : "#3a414c")}
    contentItem:Text{text:control.text;font:control.font;color:control.enabled?(backend.lightTheme ? "#202a39" : "#e2e8f1"):(backend.lightTheme ? "#627088" : "#78818f");horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter;elide:Text.ElideRight}
}
