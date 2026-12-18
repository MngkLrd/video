import QtQuick
import QtQuick.Controls
import "StudioTheme.js" as Theme
Slider {
    id:bar
    focusPolicy:Qt.TabFocus
    implicitHeight:26
    leftPadding:7;rightPadding:7
    Accessible.name:"Позиция в проекте"
    background:Rectangle{
        x:bar.leftPadding;width:bar.availableWidth;y:(bar.height-height)/2
        height:bar.hovered||bar.pressed?5:3;radius:3;color:Theme.color("borderStrong",backend.lightTheme)
        Rectangle{radius:3;height:parent.height;width:bar.visualPosition*parent.width;color:Theme.color("accent",backend.lightTheme)}
        Behavior on height{NumberAnimation{duration:80}}
    }
    handle:Rectangle{
        x:bar.leftPadding+bar.visualPosition*bar.availableWidth-width/2;y:(bar.height-height)/2
        width:bar.pressed||bar.hovered?14:10;height:width;radius:7
        color:Theme.color("accent",backend.lightTheme);border.width:bar.visualFocus?2:0;border.color:Theme.color("text",backend.lightTheme)
    }
}
