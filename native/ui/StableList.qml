import QtQuick
import QtQuick.Controls
import "StudioTheme.js" as Theme

// Uniform rows. Preserve the top item and the partially scrolled pixels
// across replacement of the array, including insertions above the viewport.
ListView {
    id: view
    required property var rows
    required property real rowHeight
    property string query: ""
    property string lastQuery: ""
    property real savedY: 0
    property bool restoring: false
    readonly property real cardWidth: Math.max(0, width - 18)
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    currentIndex: -1
    keyNavigationEnabled: false
    model: []
    function replaceRows() {
        let next=rows||[], old=model||[], stride=rowHeight+spacing
        let y=lastQuery===query?savedY:0
        lastQuery=query
        let first=Math.floor(y/stride), anchor=old[first]
        if (y>0 && anchor && anchor.id!==undefined) {
            let at=next.findIndex(row=>row.id===anchor.id)
            if (at>=0) y+=(at-first)*stride
        }
        restoring=true
        cancelFlick()
        model=next
        currentIndex=-1
        forceLayout()
        savedY=Math.max(0,Math.min(y,Math.max(0,next.length*stride-spacing-height)))
        restore()
    }
    function restore(){
        restoring=true
        forceLayout()
        contentY=originY+savedY
        restoring=false
    }
    onRowsChanged: Qt.callLater(replaceRows)
    onQueryChanged: Qt.callLater(replaceRows)
    onContentYChanged: if(visible&&!restoring&&height>0) savedY=Math.max(0,contentY-originY)
    onVisibleChanged: if(visible)Qt.callLater(restore)
    ScrollBar.vertical: ScrollBar {
        id: bar
        objectName: view.objectName+"Scroll"
        policy: ScrollBar.AlwaysOn
        interactive: true
        width: 15
        padding: 2
        minimumSize: Math.min(1,26/Math.max(26,height))
        background: Rectangle { radius: 7; color:Theme.color("field", backend.lightTheme) }
        contentItem: Rectangle {
            implicitWidth: 11; implicitHeight: 34; radius: 6
            color: Theme.color(bar.pressed?"accent":bar.hovered?"text":"muted",backend.lightTheme)
            opacity: bar.size>=1 ? .24 : (bar.hovered||bar.pressed ? 1 : .75)
        }
    }
}
