import QtQuick
import QtQuick.Controls

Item {
    id:root
    required property var overlay
    required property real clock
    readonly property var design:overlay.design||({})
    readonly property bool active:!!overlay&&clock>=Number(overlay.start||0)&&clock<Number(overlay.end||0)
    visible:active
    anchors.fill:parent
    z:31

    FontLoader {
        id:customFont
        source:root.design.font_id&&root.design.font_id!=="legacy"?backend.captionFontUrl(root.design.font_id):""
    }

    Text {
        id:label
        anchors.horizontalCenter:parent.horizontalCenter
        anchors.top:root.design.position==="top"?parent.top:undefined
        anchors.bottom:root.design.position==="bottom"?parent.bottom:undefined
        anchors.verticalCenter:root.design.position==="center"?parent.verticalCenter:undefined
        anchors.topMargin:root.height*.08
        anchors.bottomMargin:root.height*.08
        width:parent.width*.9
        text:String(root.overlay.text||"")
        wrapMode:Text.WordWrap
        horizontalAlignment:Text.AlignHCenter
        verticalAlignment:Text.AlignVCenter
        font.family:customFont.status===FontLoader.Ready?customFont.name:"Arial"
        font.pixelSize:Math.max(12,Math.min(root.width,root.height)*.052*(Number(root.design.size||100)/100))
        font.bold:root.design.style==="bold"||root.design.style==="boxed"
        color:root.design.color||"#ffffff"
        style:Number(root.design.outline||0)>0?Text.Outline:Text.Normal
        styleColor:root.design.outline_color||"#000000"
    }

    Rectangle {
        anchors.centerIn:label
        width:label.implicitWidth+24
        height:label.implicitHeight+12
        radius:6
        color:"#b0000000"
        visible:root.design.style==="boxed"
        z:-1
    }
}
