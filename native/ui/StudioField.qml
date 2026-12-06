import QtQuick
import QtQuick.Controls
TextField {
    id:control
    implicitHeight:34
    color:(backend.lightTheme ? "#202a39" : "#e4e9f2")
    placeholderTextColor:(backend.lightTheme ? "#627088" : "#8d9aab")
    font.pixelSize:13
    leftPadding:9;rightPadding:9
    background:Rectangle{radius:4;color:(backend.lightTheme ? "#e8edf4" : "#1b2028");border.color:control.activeFocus?(backend.lightTheme ? "#2864af" : "#80adf7"):(backend.lightTheme ? "#c6cfdd" : "#414956")}
}
