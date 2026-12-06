import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioStyle.js" as StudioStyle
Button {
    id:control
    property string help:StudioStyle.explain(text)
    property bool primary:false
    property string glyph:StudioStyle.actionGlyph(text)
    readonly property color ink:!enabled?(backend.lightTheme?"#627088":"#858e9d"):primary?(backend.lightTheme?"#ffffff":"#14263e"):checked?(backend.lightTheme?"#225da8":"#dceaff"):(backend.lightTheme?"#202a39":"#e5e8ed")
    ToolTip.visible: hovered && help!==""
    ToolTip.delay: 450
    ToolTip.text: help
    font.pixelSize:12
    font.weight:primary?Font.DemiBold:Font.Normal
    implicitWidth:Math.max(29,contentItem.implicitWidth+leftPadding+rightPadding)
    implicitHeight:32
    leftPadding:8;rightPadding:8;topPadding:3;bottomPadding:3
    background:Rectangle{
        radius:6
        color:!control.enabled?(backend.lightTheme?"#e8edf4":"#292d35"):control.primary?(control.down?(backend.lightTheme?"#1b4e92":"#6c9ce9"):control.hovered?(backend.lightTheme?"#2359a0":"#a3c6ff"):(backend.lightTheme?"#2864af":"#80adf7")):control.checked?(backend.lightTheme?"#dce8fa":"#30486a"):control.down?(backend.lightTheme?"#cbdcf1":"#38485e"):control.hovered?(backend.lightTheme?"#dee6f2":"#353c45"):(backend.lightTheme?"#edf1f7":"#292e35")
        border.color:control.enabled&&(control.primary||control.checked||control.activeFocus)?(backend.lightTheme?"#2864af":"#80adf7"):(backend.lightTheme?"#c6cfdd":"#3a414c")
        Behavior on color{ColorAnimation{duration:110}}
    }
    contentItem:RowLayout{
        spacing:5
        Image{visible:control.glyph!=="";source:StudioStyle.iconUrl(control.glyph,control.ink);Layout.preferredWidth:14;Layout.preferredHeight:14;sourceSize.width:28;sourceSize.height:28;fillMode:Image.PreserveAspectFit}
        Text{Layout.fillWidth:true;text:control.text;font:control.font;color:control.ink;horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter;elide:Text.ElideRight}
    }
}
