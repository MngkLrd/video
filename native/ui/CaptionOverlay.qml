import QtQuick
import QtQuick.Controls
import "PreviewMath.js" as PreviewMath
import "StudioTheme.js" as Theme

Item {
    id:root
    required property var timeline
    readonly property var design:timeline.subtitles.design||({})
    readonly property var cue:timeline.captionAnchor===timeline.timingSignature()?(timeline.subtitles.cues||[]).find(c=>timeline.cursor>=c.start&&timeline.cursor<c.end)||null:null
    readonly property real textSize:Math.max(8,Math.min(width,height)*.052*(design.size||100)/100)
    FontLoader {id:captionFont;source:backend.captionFontUrl(root.design.font_id||"legacy")}
    function escapeText(s){return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/\n/g,"<br>")}
    function colorValue(c,fallback){return /^#[0-9a-f]{6}$/i.test(String(c))?c:fallback}
    function styledText(shadow){
        if(!cue)return ""
        let parts=PreviewMath.captionParts(cue.text,cue.words,timeline.cursor,design.highlight)
        return parts.map(p=>'<span style="color:'+(shadow?"#000000":p.active?colorValue(design.accent,"#ffdb35"):colorValue(design.color,"#ffffff"))+'">'+escapeText(p.text)+'</span>').join("")
    }
    Rectangle{
        width:Math.min(root.width*.92,caption.implicitWidth+16);height:caption.implicitHeight+12
        anchors.horizontalCenter:parent.horizontalCenter
        y:root.design.position==="top"?root.height*.07:root.design.position==="center"?(root.height-height)/2:root.height*.88-height
        visible:!!root.cue;color:root.design.style==="boxed"?"#92000000":"transparent";radius:4
        opacity:root.design.animation==="fade"&&root.cue?Math.max(0,Math.min(1,(root.timeline.cursor-root.cue.start)/.18)):1
        scale:root.design.animation==="pop"&&!!root.cue ? .85+.15*Math.max(0,Math.min(1,(root.timeline.cursor-root.cue.start)/.18)):1
        StudioLabel{
            anchors.centerIn:parent;anchors.verticalCenterOffset:Math.max(1,root.textSize*(root.design.shadow||0)/100);width:caption.width
            visible:Number(root.design.shadow||0)>0
            horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;textFormat:Text.RichText;text:root.styledText(true);font:caption.font
            style:Text.Outline;styleColor:"#000000";opacity:.8
        }
        StudioLabel{
            id:caption;anchors.centerIn:parent;width:Math.min(root.width*.9,implicitWidth)
            horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;textFormat:Text.RichText;text:root.styledText(false)
            color:root.design.color||"#ffffff";font.pixelSize:root.textSize;font.family:captionFont.status===FontLoader.Ready?captionFont.name:"Arial";font.bold:root.design.style==="bold"
            style:root.design.outline===0?Text.Normal:Text.Outline;styleColor:root.design.outline_color||"#000000"
        }
    }
}
