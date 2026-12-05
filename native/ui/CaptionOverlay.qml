import QtQuick
import QtQuick.Controls

Item {
    id:root
    required property var timeline
    readonly property var design:timeline.subtitles.design||({})
    readonly property var cue:timeline.captionAnchor===timeline.timingSignature()?(timeline.subtitles.cues||[]).find(c=>timeline.cursor>=c.start&&timeline.cursor<c.end)||null:null
    FontLoader {id:captionFont;source:backend.captionFontUrl(root.design.font_id||"legacy")}
    function escapeText(s){return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/\n/g,"<br>")}
    function styledText(){
        if(!cue)return ""
        if(!design.highlight||!cue.words||!cue.words.length)return escapeText(cue.text)
        let active=cue.words.findIndex(w=>timeline.cursor>=w.start&&timeline.cursor<w.end)
        return cue.words.map((w,i)=>i===active?'<span style="color:'+(design.accent||"#ffdb35")+'">'+escapeText(w.text)+'</span>':escapeText(w.text)).join(" ")
    }
    Rectangle{
        width:Math.min(root.width*.92,caption.implicitWidth+16);height:caption.implicitHeight+12
        anchors.horizontalCenter:parent.horizontalCenter
        y:root.design.position==="top"?root.height*.1:root.design.position==="center"?(root.height-height)/2:root.height*.82-height/2
        visible:!!root.cue;color:root.design.style==="boxed"?"#c0000000":"transparent";radius:4
        opacity:root.design.animation==="fade"&&root.cue?Math.min(1,(root.timeline.cursor-root.cue.start)/.18):1
        scale:root.design.animation==="pop"&&!!root.cue ? .85+.15*Math.min(1,(root.timeline.cursor-root.cue.start)/.18):1
        Label{
            id:caption;anchors.centerIn:parent;width:Math.min(root.width*.9,implicitWidth)
            horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;textFormat:Text.RichText;text:root.styledText()
            color:root.design.color||"#ffffff";font.pixelSize:Math.max(12,root.height*.045*(root.design.size||100)/100);font.family:captionFont.status===FontLoader.Ready?captionFont.name:"Arial";font.bold:root.design.font_id!=="legacy"
            style:root.design.outline===0?Text.Normal:Text.Outline;styleColor:root.design.outline_color||"#000000"
        }
    }
}
