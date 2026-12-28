import QtQuick
import QtQuick.Controls.Basic as Controls

Controls.TextField {
    id: root
    required property var theme
    selectByMouse: true
    activeFocusOnTab: true
    hoverEnabled: true
    implicitHeight: root.theme.space(root.theme.field)
    verticalAlignment: TextInput.AlignVCenter
    color: enabled ? root.theme.foreground : Qt.alpha(root.theme.muted, 0.5)
    placeholderTextColor: Qt.alpha(root.theme.muted, enabled ? 0.85 : 0.5)
    selectionColor: root.theme.accent
    selectedTextColor: root.theme.background
    font.family: root.theme.font.family
    font.pixelSize: root.theme.font.body
    padding: 0
    leftPadding: root.theme.space(root.theme.gap)
    rightPadding: root.theme.space(root.theme.gap)
    background: Rectangle {
        color: root.hovered && !root.activeFocus && root.enabled ? root.theme.hoverFillFor(root.theme.foreground, root.theme.accent) : "transparent"
        border.color: root.activeFocus ? root.theme.accent : root.theme.border
        radius: root.theme.cornerRadius
    }
    Accessible.name: placeholderText
}
