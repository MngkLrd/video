import QtQuick
import QtQuick.Controls
import "StudioStyle.js" as StudioStyle
import "StudioTheme.js" as Theme
ComboBox {
    id:control
    property string help:StudioStyle.explain(currentText)
    ToolTip.visible:hovered&&help.length>0
    ToolTip.delay:450
    ToolTip.text:help
    implicitHeight:36
    implicitWidth:Math.min(250,Math.max(96,contentItem.implicitWidth+38))
    font.pixelSize:13
    leftPadding:10;rightPadding:28
    background:Rectangle{
        radius:7
        color:Theme.color("field",backend.lightTheme)
        border.width:1
        border.color:control.activeFocus?Theme.color("accent",backend.lightTheme):Theme.color("border",backend.lightTheme)
    }
    contentItem:Text{
        text:control.displayText
        font:control.font
        color:control.enabled?Theme.color("text",backend.lightTheme):Theme.color("disabledText",backend.lightTheme)
        verticalAlignment:Text.AlignVCenter
        elide:Text.ElideRight
    }
    indicator:Canvas{
        id:arrow
        Connections{target:backend;function onUiPreferencesChanged(){arrow.requestPaint()}}
        x:control.width-width-10;y:(control.height-height)/2;width:12;height:8
        onPaint:{
            let ctx=getContext("2d");ctx.clearRect(0,0,width,height)
            ctx.strokeStyle=Theme.color("muted",backend.lightTheme);ctx.lineWidth=1.6
            ctx.beginPath();ctx.moveTo(1,1);ctx.lineTo(6,6);ctx.lineTo(11,1);ctx.stroke()
        }
    }
    delegate:ItemDelegate{
        width:control.width
        highlighted:control.highlightedIndex===index
        contentItem:Text{
            text:control.textAt(index)
            font:control.font
            color:Theme.color("text",backend.lightTheme)
            verticalAlignment:Text.AlignVCenter
            elide:Text.ElideRight
        }
        background:Rectangle{
            radius:5
            color:control.highlightedIndex===index?Theme.color("selected",backend.lightTheme):"transparent"
        }
    }
    popup:Popup{
        y:control.height-1
        width:control.width
        implicitHeight:Math.min(contentItem.implicitHeight,280)+8
        padding:4
        contentItem:ListView{
            clip:true
            implicitHeight:contentHeight
            model:control.popup.visible?control.delegateModel:null
            currentIndex:control.highlightedIndex
            ScrollIndicator.vertical:ScrollIndicator{}
        }
        background:Rectangle{
            radius:8
            color:Theme.color("raised",backend.lightTheme)
            border.color:Theme.color("borderStrong",backend.lightTheme)
        }
    }
}
