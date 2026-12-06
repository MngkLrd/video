import QtQuick
import QtQuick.Controls
TextField {
    id:control
    implicitHeight:34
    color:"#e4e9f2"
    placeholderTextColor:"#8d9aab"
    font.pixelSize:13
    leftPadding:9;rightPadding:9
    background:Rectangle{radius:4;color:"#1b2028";border.color:control.activeFocus?"#80adf7":"#414956"}
}
