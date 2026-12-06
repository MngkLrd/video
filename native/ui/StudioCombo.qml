import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
ComboBox {
    id:control
    property string help:StudioStyle.explain(currentText)
    ToolTip.visible:hovered&&help.length>0
    ToolTip.delay:450
    ToolTip.text:help
    implicitHeight:34
    implicitWidth:Math.min(230,Math.max(85,contentItem.implicitWidth+35))
    font.pixelSize:13
    leftPadding:9;rightPadding:25
    background:Rectangle{radius:6;color:(backend.lightTheme ? "#e8edf4" : "#1b2028");border.color:control.activeFocus?(backend.lightTheme ? "#2864af" : "#80adf7"):(backend.lightTheme ? "#c6cfdd" : "#414956")}
    contentItem:Text{text:control.displayText;font:control.font;color:control.enabled?(backend.lightTheme ? "#202a39" : "#e4e9f2"):(backend.lightTheme ? "#627088" : "#818b99");verticalAlignment:Text.AlignVCenter;elide:Text.ElideRight}
    indicator:Canvas{id:arrow;Connections{target:backend;function onUiPreferencesChanged(){arrow.requestPaint()}}x:control.width-width-10;y:(control.height-height)/2;width:12;height:8;onPaint:{let ctx=getContext("2d");ctx.clearRect(0,0,width,height);ctx.strokeStyle=(backend.lightTheme ? "#4a566a" : "#a5b4c7");ctx.lineWidth=1.5;ctx.beginPath();ctx.moveTo(1,1);ctx.lineTo(6,6);ctx.lineTo(11,1);ctx.stroke()}}
}
