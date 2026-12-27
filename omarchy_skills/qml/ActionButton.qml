import QtQuick
import QtQuick.Controls.Basic as Controls

Controls.Button {
    id: root
    required property var theme
    property bool primary: false
    property bool danger: false
    property bool leftAlign: false
    property bool check: false
    property bool symbol: false
    property string hint: ""
    readonly property color tone: !enabled ? Qt.alpha(root.theme.muted, 0.5)
        : danger ? root.theme.urgent
        : primary || hovered || down ? root.theme.accent : root.theme.foreground
    activeFocusOnTab: true
    hoverEnabled: true
    padding: 0
    horizontalPadding: root.theme.space(root.symbol ? 8 : 12)
    implicitHeight: Math.max(root.theme.space(root.theme.control), contentItem.implicitHeight + root.theme.space(8))
    implicitWidth: Math.max(root.theme.space(34), contentItem.implicitWidth + leftPadding + rightPadding)
    Controls.ToolTip.visible: root.hint !== "" && (hovered || visualFocus)
    Controls.ToolTip.delay: 500
    Controls.ToolTip.text: root.hint
    contentItem: Item {
        implicitWidth: caption.implicitWidth + caption.anchors.leftMargin
        implicitHeight: Math.max(caption.implicitHeight, root.check ? mark.implicitHeight : 0)
        Mark {
            id: mark
            theme: root.theme
            anchors.verticalCenter: parent.verticalCenter
            visible: root.check
            checked: root.primary
            opacity: root.enabled ? 1 : 0.5
        }
        Text {
            id: caption
            anchors.fill: parent
            anchors.leftMargin: root.check ? mark.width + root.theme.space(root.theme.gap) : 0
            text: root.text
            textFormat: Text.PlainText
            color: root.tone
            font.family: root.theme.font.family
            font.pixelSize: root.symbol ? root.theme.heading : root.theme.button
            font.bold: !root.check
            horizontalAlignment: root.leftAlign || root.check ? Text.AlignLeft : Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }
    background: Rectangle {
        color: root.down ? root.theme.pressedFillFor(root.theme.foreground, root.theme.accent)
            : root.hovered ? root.theme.hoverFillFor(root.theme.foreground, root.theme.accent)
            : root.primary && !root.check && root.enabled ? root.theme.selectedFillFor(root.theme.foreground, root.theme.accent)
            : root.theme.normalFillFor(root.theme.foreground, root.theme.accent)
        border.color: root.activeFocus ? root.theme.accent : root.flat || root.symbol || root.check ? "transparent" : root.theme.border
        radius: root.theme.cornerRadius
        Rectangle {
            visible: root.flat && root.primary
            width: root.theme.space(root.theme.bar)
            height: parent.height - root.theme.space(12)
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            radius: width / 2
            color: root.theme.accent
        }
    }
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.description: hint
    Accessible.onPressAction: if (root.enabled) root.clicked()
}
