import QtQuick
import QtQuick.Controls
Dialog {
    id:control
    parent:Overlay.overlay
    modal:true
    closePolicy:Popup.CloseOnEscape
    x:parent?Math.max(12,Math.round((parent.width-width)/2)):0
    y:parent?Math.max(12,Math.round((parent.height-height)/2)):0
}