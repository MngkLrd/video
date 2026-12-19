import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme
import "StudioStyle.js" as Style

// One Tab stop for a group of tools. Arrow keys move focus without changing the document.
ColumnLayout {
    id: rail
    required property var entries
    property int current: -1
    property int tabIndex: 0
    property string prefix: "rail"
    property int standardHeight: 54
    property int divideAt: -1
    readonly property bool wide: width >= 136
    signal invoked(int key)
    spacing: 3
    Accessible.role: Accessible.ToolBar
    function focusAt(n) {
        let next=(n+items.count)%items.count
        items.itemAt(next).forceActiveFocus(Qt.TabFocusReason)
        tabIndex=next
    }
    Repeater {
        id: items
        model:rail.entries
        delegate:Button {
            id:tile
            required property int index
            required property var modelData
            readonly property bool chosen:rail.current===modelData.k
            objectName:rail.prefix+modelData.k
            text:modelData.t
            focusPolicy:index===rail.tabIndex?Qt.TabFocus:Qt.NoFocus
            Layout.fillWidth:true
            Layout.preferredHeight:Math.max(28,Math.min(rail.standardHeight,Math.floor((rail.height-items.count*3-12)/items.count)))
            Layout.topMargin:index===rail.divideAt?(rail.wide?26:10):0
            Accessible.name:modelData.h||text
            ToolTip.visible:hovered
            ToolTip.delay:410
            ToolTip.text:modelData.h||text
            onClicked:{if(!rail.activeFocus)rail.tabIndex=index;rail.invoked(modelData.k)}
            Keys.onUpPressed:rail.focusAt(index-1)
            Keys.onDownPressed:rail.focusAt(index+1)
            Keys.onPressed:event=>{
                if(event.key===Qt.Key_Home||event.key===Qt.Key_End){
                    rail.focusAt(event.key===Qt.Key_Home?0:items.count-1);event.accepted=true
                }
            }
            Keys.onSpacePressed:event=>{if(!event.isAutoRepeat)click()}
            Keys.onReturnPressed:click()
            background:Rectangle{
                color:Theme.color(tile.down?"hover":tile.chosen?"selected":tile.hovered?"raised":"surface",backend.lightTheme)
                radius:8;border.width:tile.visualFocus?1:0;border.color:Theme.color("accent",backend.lightTheme)
                Behavior on color{ColorAnimation{duration:100}}
                Rectangle{visible:tile.chosen&&!rail.wide;x:-5;anchors.verticalCenter:parent.verticalCenter;width:3;height:19;radius:2;color:parent.border.color}
                Rectangle{visible:tile.index===rail.divideAt;anchors.horizontalCenter:parent.horizontalCenter;width:rail.wide?tile.width-20:26;y:rail.wide?-15:-7;height:1;color:Theme.color("border",backend.lightTheme)}
            }
            contentItem:Item{
                readonly property color ink:Theme.color(tile.chosen?"accent":tile.hovered?"text":"muted",backend.lightTheme)
                Column{
                    visible:!rail.wide
                    anchors.centerIn:parent;spacing:3
                    Image{
                        anchors.horizontalCenter:parent.horizontalCenter
                        width:tile.height>47?20:17;height:width;sourceSize.width:40;sourceSize.height:40
                        source:Style.iconUrl(tile.modelData.i,parent.parent.ink)
                        scale:tile.down?0.86:tile.hovered?1.06:1
                        Behavior on scale{NumberAnimation{duration:90}}
                    }
                    Text{visible:tile.height>=38;anchors.horizontalCenter:parent.horizontalCenter;color:parent.parent.ink;text:tile.text;font.pixelSize:10;font.weight:tile.chosen?Font.DemiBold:Font.Medium}
                }
                Row {
                    visible: rail.wide
                    x: 8; anchors.verticalCenter: parent.verticalCenter; spacing: 11
                    Image {
                        width: 18; height: 18; anchors.verticalCenter: parent.verticalCenter
                        sourceSize: Qt.size(36,36); source: Style.iconUrl(tile.modelData.i,parent.parent.ink)
                    }
                    Text {
                        text: tile.text; anchors.verticalCenter: parent.verticalCenter
                        color: parent.parent.ink; font.pixelSize: 13; font.family: "Segoe UI"
                        font.weight: tile.chosen ? Font.DemiBold : Font.Medium
                    }
                }
            }
        }
    }
    Item{Layout.fillHeight:true}
}
