import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioStyle.js" as StudioStyle
import "StudioTheme.js" as Theme

Button {
    id: control
    property string help: StudioStyle.explain(text)
    property bool primary: false
    property string glyph: StudioStyle.actionGlyph(text)
    readonly property color ink: !enabled ? Theme.color("disabledText", backend.lightTheme)
        : primary ? Theme.color("accentText", backend.lightTheme)
        : checked ? Theme.color("selectedText", backend.lightTheme)
        : Theme.color("text", backend.lightTheme)

    ToolTip.visible: hovered && help !== ""
    ToolTip.delay: 450
    ToolTip.text: help
    font.family: "Segoe UI"
    font.pixelSize: 13
    font.weight: primary ? Font.DemiBold : Font.Medium
    implicitWidth: Math.max(34, contentItem.implicitWidth + leftPadding + rightPadding)
    implicitHeight: 36
    leftPadding: 12
    rightPadding: 12
    topPadding: 5
    bottomPadding: 5
    scale: down ? 0.985 : hovered ? 1.012 : 1.0

    Behavior on scale { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }

    background: Rectangle {
        radius: 8
        color: !control.enabled ? Theme.color("disabledSurface", backend.lightTheme)
            : control.primary ? (control.down ? Theme.color("accentPressed", backend.lightTheme)
                : control.hovered ? Theme.color("accentHover", backend.lightTheme)
                : Theme.color("accent", backend.lightTheme))
            : control.checked ? Theme.color("selected", backend.lightTheme)
            : control.down ? Theme.color("raised", backend.lightTheme)
            : control.hovered ? Theme.color("hover", backend.lightTheme)
            : Theme.color("button", backend.lightTheme)
        border.width: control.activeFocus || control.primary || control.checked ? 1 : 0
        border.color: control.primary || control.checked || control.activeFocus
            ? Theme.color("accent", backend.lightTheme)
            : Theme.color("border", backend.lightTheme)
        Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }
        Behavior on border.color { ColorAnimation { duration: 150 } }
    }

    contentItem: RowLayout {
        spacing: 7
        Image {
            visible: control.glyph !== ""
            source: StudioStyle.iconUrl(control.glyph, control.ink)
            Layout.preferredWidth: 15
            Layout.preferredHeight: 15
            sourceSize.width: 30
            sourceSize.height: 30
            fillMode: Image.PreserveAspectFit
        }
        Text {
            Layout.fillWidth: true
            text: control.text
            font: control.font
            color: control.ink
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }
}
