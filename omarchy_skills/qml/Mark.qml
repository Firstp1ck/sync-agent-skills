import QtQuick

// The box of a check option. The control that owns it carries the accessible state.
Rectangle {
    id: mark
    required property var theme
    property bool checked: false
    property bool focused: false
    property bool invalid: false
    implicitWidth: theme.space(20)
    implicitHeight: theme.space(20)
    radius: theme.cornerRadius
    color: checked ? theme.selectedFillFor(theme.foreground, theme.accent) : "transparent"
    border.color: invalid ? theme.urgent : focused || checked ? theme.accent : theme.border
    Text {
        anchors.centerIn: parent
        visible: mark.checked
        text: mark.theme.checkMark
        color: mark.theme.accent
        font.family: mark.theme.font.family
        font.pixelSize: mark.theme.font.bodySmall
    }
}
