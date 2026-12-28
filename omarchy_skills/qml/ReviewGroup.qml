pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

RowLayout {
    id: group
    required property var theme
    required property var modelData
    property bool expanded: true
    property string namePrefix: "skillCheck-"
    spacing: theme.space(12)

    Label {
        theme: group.theme
        Layout.preferredWidth: group.theme.space(group.expanded ? 184 : 154)
        Layout.alignment: Qt.AlignTop
        topPadding: group.theme.space(5)
        text: group.modelData.label
        wrapMode: Text.Wrap
        color: {
            switch (group.modelData.label) {
            case "Configured": case "Available": case "Available here": case "Available on PATH":
            case "Base found": case "Base folder found": return group.theme.success
            case "Using default": return group.theme.accent
            case "Missing": case "Missing here": case "Missing on PATH":
            case "Base missing": case "Base folder missing": return group.theme.urgent
            default: return group.modelData.attention ? group.theme.warning : group.theme.muted
            }
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignTop
        spacing: group.theme.space(3)
        Label {
            theme: group.theme
            objectName: group.namePrefix + group.modelData.label
            Layout.fillWidth: true
            topPadding: group.theme.space(5)
            text: {
                const lines = group.modelData.displayItems || group.modelData.items
                const value = lines.join(group.expanded ? "\n" : "  ·  ")
                return group.expanded && group.modelData.label === "Compatibility"
                    ? value.replace(/^Declared compatibility: /, "") : value
            }
            wrapMode: Text.Wrap
        }
        Label {
            theme: group.theme
            Layout.fillWidth: true
            visible: text !== ""
            text: group.expanded && group.modelData.lines && group.modelData.lines.length
                ? (group.modelData.lines.length === 1 ? "Line " : "Lines ") + group.modelData.lines.join(", ") : ""
            color: group.theme.muted
            font.pixelSize: group.theme.font.bodySmall
            wrapMode: Text.Wrap
        }
        MigrationPreview {
            theme: group.theme
            Layout.fillWidth: true
            paths: group.expanded && group.modelData.migration || null
        }
    }
}
