import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioStyle.js" as StudioStyle
import "StudioTheme.js" as Theme

Button {
    id: control
    property bool iconOnly: false
    property bool quiet: false
    Accessible.name: text || help
    focusPolicy: Qt.TabFocus
    property string help: StudioStyle.explain(text)
    property bool primary: false
    property string glyph: StudioStyle.actionGlyph(text)
    readonly property color ink: !enabled ? Theme.color("disabledText", backend.lightTheme)
        : primary ? Theme.color("accentText", backend.lightTheme)
        : checked ? Theme.color("selectedText", backend.lightTheme)
        : Theme.color("text", backend.lightTheme)

    ToolTip.visible: hovered && (iconOnly || help !== "")
    ToolTip.delay: 450
    ToolTip.text: help || text
    font.family: "Segoe UI"
    font.pixelSize: 12
    font.weight: primary ? Font.DemiBold : Font.Medium
    implicitWidth: iconOnly?30:Math.max(28,contentItem.implicitWidth+leftPadding+rightPadding)
    implicitHeight: 30
    leftPadding: iconOnly?0:10
    rightPadding: leftPadding
    topPadding: 3
    bottomPadding: 3
    scale: down?0.965:1

    Behavior on scale { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }

    background: Rectangle {
        radius: 6
        color: !control.enabled ? Theme.color("disabledSurface", backend.lightTheme)
            : control.primary ? (control.down ? Theme.color("accentPressed", backend.lightTheme)
                : control.hovered ? Theme.color("accentHover", backend.lightTheme)
                : Theme.color("accent", backend.lightTheme))
            : control.checked ? Theme.color("selected", backend.lightTheme)
            : control.down ? Theme.color("raised", backend.lightTheme)
            : control.hovered ? Theme.color("hover", backend.lightTheme)
            : control.quiet ? "transparent" : Theme.color("button", backend.lightTheme)
        border.width: control.visualFocus || control.primary || control.checked ? 1 : 0
        border.color: control.primary || control.checked || control.visualFocus
            ? Theme.color("accent", backend.lightTheme)
            : Theme.color("border", backend.lightTheme)
        Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }
        Behavior on border.color { ColorAnimation { duration: 150 } }
    }

    contentItem: RowLayout {
        spacing: 5
        Image {
            visible: control.glyph !== ""
            Layout.alignment:Qt.AlignCenter
            source: StudioStyle.iconUrl(control.glyph, control.ink)
            Layout.preferredWidth: 15
            Layout.preferredHeight: 15
            sourceSize.width: 30
            sourceSize.height: 30
            fillMode: Image.PreserveAspectFit
        }
        Text {
            Layout.fillWidth: true
            visible:!control.iconOnly
            text: control.text
            font: control.font
            color: control.ink
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }
}
