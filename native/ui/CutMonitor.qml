import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioStyle.js" as Style
import "StudioTheme.js" as Theme

// The initial panorama illustrates aspect ratios. Only a cached local frame
// can replace it. Opening this view never starts a remote thumbnail download.
Button {
    id: view
    property url thumbnail
    property bool guideEnabled: true
    property bool portrait: false
    property bool contain: false
    property bool both: false
    property string description
    property string quality
    property bool flipped: false
    readonly property bool local: still.status === Image.Ready && String(thumbnail).length > 0
    readonly property real frameWidth: Math.min(width, height * 16 / 9)
    readonly property real cropWidth: Math.round(height * 9 / 16)
    Accessible.name: "Настроить формат. " + description
    padding: 0
    hoverEnabled: true
    ToolTip.visible: hovered
    ToolTip.delay: 500
    ToolTip.text: "Изменить формат и длительность"
    background: Rectangle { color: "#0f1922" }
    contentItem: Item {
        clip: true
        Image {
            anchors.fill: parent
            visible: !view.local
            source: "Horizon.svg"
            sourceSize: Qt.size(1440,600)
            fillMode: Image.PreserveAspectCrop
            mirror: view.flipped
        }
        Image {
            id: still
            anchors.centerIn: parent
            height: parent.height
            width: view.frameWidth
            source: view.thumbnail
            asynchronous: true
            fillMode: Image.PreserveAspectFit
            mirror: view.flipped
        }
        // Display the horizontal safe area and the actual central crop.
        Item {
            id: guide
            visible: view.local && view.guideEnabled
            height: parent.height
            anchors.horizontalCenter: parent.horizontalCenter
            width: view.portrait ? view.cropWidth : view.frameWidth
            Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            Repeater {
                model: 2
                delegate: Rectangle {
                    required property int index
                    width: view.width
                    height: guide.height
                    x: index ? guide.width : -width
                    color: "#06131f"
                    opacity: view.portrait ? .54 : .24
                }
            }
            Rectangle {
                anchors.fill: parent
                visible: view.portrait && view.contain
                color: "#f5112433"
                Image {
                    width: parent.width
                    height: width*9/16
                    anchors.centerIn: parent
                    source: view.thumbnail
                    fillMode: Image.PreserveAspectCrop
                    mirror: view.flipped
                }
            }
            Repeater {
                model: 4
                delegate: Item {
                    required property int index
                    x: index%2 ? guide.width-12 : 0
                    y: index>1 ? guide.height-12 : 0
                    width: 12; height: 12
                    rotation: [0,90,270,180][index]
                    Rectangle { width: 12; height: 2 }
                    Rectangle { width: 2; height: 12 }
                }
            }
        }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0; color: "#39061421" }
                GradientStop { position: .47; color: "transparent" }
                GradientStop { position: 1; color: "#ce04111f" }
            }
            border.color: view.visualFocus || view.hovered ? Theme.color("accent",backend.lightTheme) : "transparent"
            border.width: 2
        }
        Rectangle {
            visible: !view.local
            anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16
            height: view.portrait ? 36 : 20; width: view.portrait ? 20 : 36
            color: "#73081720"; border.width: 1; border.color: "white"; radius: 3
            Rectangle {
                anchors.centerIn: parent
                width: parent.width-5
                height: view.contain && view.portrait ? width*9/16 : parent.height-5
                color: "#c878fbd3"; radius: 1
            }
        }
        Row {
            x: 16; y: 13; spacing: 7
            Rectangle { width: 6; height: 6; radius: 3; color: "#83f5c5"; anchors.verticalCenter: parent.verticalCenter }
            StudioLabel {
                color: "#ffffff"; font.letterSpacing: 1.15; font.weight: Font.DemiBold
                font.pixelSize: 10; text: view.local ? "КАДР ИСХОДНИКА" : "ПРИМЕР ФОРМАТА"
            }
        }
        RowLayout {
            anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.margins: 16; spacing: 9
            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                StudioLabel {
                    color: "white"; font.pixelSize: view.height<140 ? 16 : 20; font.weight: Font.DemiBold
                    text: view.description; Layout.fillWidth: true; elide: Text.ElideRight
                }
                StudioLabel {
                    color: "#e5edf3"
                    text: (view.both ? "16:9  +  9:16" : view.portrait ? "9:16" : "16:9") + "   /   " + view.quality +
                        (view.portrait ? (view.contain ? "   /   Весь кадр" : "   /   Центр кадра") : "")
                }
            }
            Rectangle {
                implicitWidth: 32; implicitHeight: 32; radius: 16
                color: view.hovered ? "#63ffffff" : "#32ffffff"
                Image { anchors.centerIn: parent; width: 17; height: 17; sourceSize: Qt.size(34,34); source: Style.iconUrl("sliders","#ffffff") }
            }
        }
    }
}
