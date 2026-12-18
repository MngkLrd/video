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
            // A local illustration while no frame from the source is available.
            Rectangle{
                anchors.fill:parent
                gradient: Gradient{
                    GradientStop{position:0;color:"#4964b0"}
                    GradientStop{position:.59;color:"#ffc196"}
                    GradientStop{position:1;color:"#5178a6"}
                }
                Rectangle{x:parent.width*.14;y:parent.height*.14;width:parent.height*.23;height:width;radius:width;color:"#fff0ac"}
                Rectangle{width:parent.width*.75;height:width;x:-width*.38;y:parent.height*.5;rotation:38;color:"#274663"}
                Rectangle{width:parent.width*.78;height:width;x:parent.width*.62;y:parent.height*.37;rotation:44;color:"#344974"}
                Rectangle{width:parent.width;height:parent.height*.32;anchors.bottom:parent.bottom;color:"#41859c"}
                Rectangle{width:parent.width*.19;height:parent.height*.44;anchors.horizontalCenter:parent.horizontalCenter;y:parent.height*.67;radius:height*.25;color:"#ef6350"}
                Rectangle{width:parent.height*.19;height:width;radius:width;anchors.horizontalCenter:parent.horizontalCenter;y:parent.height*.49;color:"#152643"}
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
            Layout.preferredHeight:picker.compact?108:112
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
                Shot{cropped:choice.modelData.k===0;Layout.preferredHeight:picker.compact?77:88;Layout.preferredWidth:picker.compact?43:49}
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
