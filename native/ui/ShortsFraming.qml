import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme

// Index 0 = crop, 1 = contain. Keep the saved format when switching between sources.
RowLayout {
    id: picker
    property int currentIndex: 1
    property url thumbnail: ""
    property bool compact: width < 436
    spacing: 7

    component Shot: Item {
        required property bool cropped
        property alias sample: scene
        clip: true
        // The entire horizontal example is clipped by the portrait window in crop mode.
        Rectangle {
            anchors.fill: parent
            gradient: Gradient{
                GradientStop{position:0; color:"#273658"}
                GradientStop{position:.44; color:"#ab8395"}
                GradientStop{position:1; color:"#162c46"}
            }
        }
        ShaderEffectSource {
            visible:!parent.cropped
            anchors.fill:parent
            sourceItem: scene
            sourceRect:Qt.rect(scene.width*.34,0,scene.width*.32,scene.height)
            textureSize:Qt.size(5,9)
            smooth:true
            opacity:.63
        }
        Item {
            id:scene
            anchors.centerIn:parent
            height:parent.cropped?parent.height:parent.width*9/16
            width:parent.cropped?parent.height*16/9:parent.width
            clip:true
            Image {
                anchors.fill: parent
                source: "Horizon.svg"
                sourceSize: Qt.size(480, 200)
                fillMode: Image.PreserveAspectCrop
            }
            Image {
                anchors.fill:parent;fillMode:Image.PreserveAspectFit;asynchronous:true
                source:picker.visible?picker.thumbnail:"";visible:status===Image.Ready
            }
        }
    }

    Repeater {
        model:[{k:1,title:"Весь кадр",note:"16:9 целиком. Сверху и снизу размытый фон."},
               {k:0,title:"Обрезать края",note:"9:16 крупно. Боковые части кадра обрезаны."}]
        delegate:Button{
            id:choice
            required property var modelData
            objectName:modelData.k===1?"shortsContain":"shortsCrop"
            Layout.fillWidth:true;Layout.preferredWidth:1;Layout.minimumWidth:0
            Layout.preferredHeight:picker.compact?122:148
            padding:picker.compact?6:9
            hoverEnabled:true
            text:modelData.title
            checked:picker.currentIndex===modelData.k
            focusPolicy:Qt.StrongFocus
            Accessible.name:modelData.title+". "+modelData.note
            onClicked:picker.currentIndex=modelData.k
            Keys.onLeftPressed:picker.currentIndex=1
            Keys.onRightPressed:picker.currentIndex=0
            scale:down?.98:1
            Behavior on scale{NumberAnimation{duration:75}}
            background:Rectangle{
                radius:8
                color:Theme.color(choice.checked?"selected":choice.hovered?"hover":"raised",backend.lightTheme)
                border.color:Theme.color(choice.checked||choice.visualFocus?"accent":choice.hovered?"borderStrong":"border",backend.lightTheme)
                border.width:choice.visualFocus?2:1
                Behavior on color{ColorAnimation{duration:90}}
            }
            contentItem:RowLayout{
                spacing:picker.compact?7:10
                Shot{cropped:choice.modelData.k===0;Layout.preferredHeight:picker.compact?96:124;Layout.preferredWidth:picker.compact?54:70}
                ColumnLayout{
                    Layout.fillWidth:true;spacing:4
                    StudioLabel{Layout.fillWidth:true;font.pixelSize:picker.compact?12:13;font.bold:true;wrapMode:Text.WordWrap;text:choice.text}
                    StudioLabel{Layout.fillWidth:true;font.pixelSize:11;wrapMode:Text.WordWrap;text:choice.modelData.note}
                    Rectangle{
                        Layout.preferredWidth:20;Layout.preferredHeight:3;radius:2
                        color:Theme.color(choice.checked?"accent":"borderStrong",backend.lightTheme)
                    }
                }
            }
        }
    }
}
