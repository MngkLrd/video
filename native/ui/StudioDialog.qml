import QtQuick
import QtQuick.Controls
import "StudioTheme.js" as Theme
Dialog {
    id:control
    parent:Overlay.overlay
    modal:true
    closePolicy:Popup.CloseOnEscape
    padding:16
    x:parent?Math.max(12,Math.round((parent.width-width)/2)):0
    y:parent?Math.max(12,Math.round((parent.height-height)/2)):0
    background:Rectangle{
        radius:10
        color:Theme.color("surface",backend.lightTheme)
        border.width:1
        border.color:Theme.color("borderStrong",backend.lightTheme)
    }
}
