pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: view
    required property var theme
    required property var paths
    visible: !!paths
    spacing: theme.space(5)
    ActionButton {
        id: migration
        theme: view.theme
        objectName: "migrationPreview"
        property bool showing: false
        text: showing ? "Hide migration preview" : "Preview migration"
        onClicked: showing = !showing
    }
    Label {
        theme: view.theme
        objectName: "migrationPaths"
        Layout.fillWidth: true
        visible: migration.showing
        text: view.paths ? "Copy from  " + view.paths.from
            + "\nTo  " + view.paths.to
            + "\nKeep the original. Verify the destination is still empty before copying. Preview only. No files changed." : ""
        wrapMode: Text.Wrap
    }
}
