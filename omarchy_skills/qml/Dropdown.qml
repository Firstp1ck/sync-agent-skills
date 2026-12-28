pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Controls

Controls.ComboBox {
    id: root
    required property var theme
    property string label: ""
    property string value: ""
    property var options: []
    property bool wrapOptions: false
    signal changed(string value)
    function close() { popup.close() }
    model: options
    textRole: "label"
    valueRole: "value"
    currentIndex: options.findIndex(function(option) { return option.value === root.value })
    displayText: label + ": " + (currentIndex >= 0 ? options[currentIndex].label : "Choose…")
    onActivated: function(index) { changed(options[index].value) }
    activeFocusOnTab: true
    hoverEnabled: true
    implicitHeight: root.theme.space(root.theme.field)
    font.family: root.theme.font.family
    font.pixelSize: root.theme.button
    padding: 0
    leftPadding: root.theme.space(root.theme.gap)
    rightPadding: root.theme.space(32)
    Accessible.name: label
    contentItem: Text {
        text: root.displayText
        textFormat: Text.PlainText
        color: root.enabled ? root.theme.accent : Qt.alpha(root.theme.muted, 0.5)
        font: root.font
        elide: root.wrapOptions ? Text.ElideMiddle : Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    indicator: Text {
        x: root.width - width - root.theme.space(12)
        y: (root.height - height) / 2
        text: root.theme.openMark
        color: root.enabled ? root.theme.accent : Qt.alpha(root.theme.muted, 0.5)
        font.family: root.theme.font.family
        font.pixelSize: root.theme.font.bodySmall
    }
    background: Rectangle {
        color: root.down ? root.theme.pressedFillFor(root.theme.foreground, root.theme.accent)
            : root.hovered && root.enabled ? root.theme.hoverFillFor(root.theme.foreground, root.theme.accent) : "transparent"
        border.color: root.visualFocus || root.popup.visible ? root.theme.accent : root.theme.border
        radius: root.theme.cornerRadius
    }
    delegate: Controls.ItemDelegate {
        id: optionDelegate
        required property int index
        required property var modelData
        width: ListView.view ? ListView.view.width : root.width
        implicitHeight: root.wrapOptions ? Math.max(root.theme.space(28), contentItem.implicitHeight + root.theme.space(10)) : root.theme.space(28)
        padding: 0
        leftPadding: root.theme.space(root.theme.gap)
        text: modelData.label
        highlighted: root.highlightedIndex === index
        contentItem: Text {
            text: optionDelegate.text
            textFormat: Text.PlainText
            font: root.font
            color: optionDelegate.highlighted ? root.theme.accent : root.theme.foreground
            wrapMode: root.wrapOptions ? Text.WrapAnywhere : Text.NoWrap
            elide: root.wrapOptions ? Text.ElideNone : Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle { radius: root.theme.cornerRadius; color: optionDelegate.highlighted ? root.theme.hoverFillFor(root.theme.foreground, root.theme.accent) : "transparent" }
    }
    popup: Controls.Popup {
        y: root.height + root.theme.space(4)
        width: root.width
        padding: root.theme.space(4)
        implicitHeight: Math.min(contentItem.implicitHeight + topPadding + bottomPadding, root.theme.space(300))
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            Controls.ScrollIndicator.vertical: Controls.ScrollIndicator {}
        }
        background: Rectangle { color: root.theme.surface; border.color: Qt.alpha(root.theme.accent, 0.5); radius: root.theme.cornerRadius }
    }
}
