import QtQuick
import QtQuick.Controls
ComboBox {
    id:control
    implicitHeight:34
    implicitWidth:Math.min(230,Math.max(85,contentItem.implicitWidth+35))
    font.pixelSize:13
    leftPadding:9;rightPadding:25
    background:Rectangle{radius:4;color:"#1b2028";border.color:control.activeFocus?"#80adf7":"#414956"}
    contentItem:Text{text:control.displayText;font:control.font;color:control.enabled?"#e4e9f2":"#818b99";verticalAlignment:Text.AlignVCenter;elide:Text.ElideRight}
    indicator:Canvas{x:control.width-width-10;y:(control.height-height)/2;width:12;height:8;onPaint:{let ctx=getContext("2d");ctx.clearRect(0,0,width,height);ctx.strokeStyle="#a5b4c7";ctx.lineWidth=1.5;ctx.beginPath();ctx.moveTo(1,1);ctx.lineTo(6,6);ctx.lineTo(11,1);ctx.stroke()}}
}
