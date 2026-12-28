pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

Item {
    id: banner
    required property var host
    readonly property var theme: host.theme
    readonly property bool blocked: host.recovery.writes_blocked === true
    readonly property color tone: blocked || host.loadFailed ? theme.urgent : theme.accent
    // Setup shows the same state as its catalog step.
    visible: !host.canWrite && host.tab !== 6 && (host.loaded || host.loadFailed)
    implicitHeight: content.implicitHeight
    Rectangle { width: banner.theme.space(banner.theme.bar); height: parent.height; radius: width / 2; color: banner.tone }
    RowLayout {
        id: content
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: banner.theme.space(banner.theme.inset)
        spacing: banner.theme.space(banner.theme.gap)
        ColumnLayout {
            Layout.fillWidth: true
            spacing: banner.theme.space(2)
            Label { theme: banner.theme; Layout.fillWidth: true; font.bold: true; color: banner.tone; text: banner.host.loadFailed ? "Your skills could not be loaded" : banner.blocked ? "Read-only · recovery needs attention" : banner.host.inventoryData.initializationRequired ? "Set up your skill catalog" : banner.host.inventoryData.migrationRequired ? "Review catalog migration" : "Read-only inventory" }
            Label { theme: banner.theme; Layout.fillWidth: true; text: banner.host.loadFailed ? banner.host.message : banner.host.writeBlockReason; color: banner.theme.muted; font.pixelSize: banner.theme.font.bodySmall }
        }
        ActionButton { theme: banner.theme; objectName: "setupCatalog"; text: banner.host.inventoryData.initializationRequired ? "Preview initialization…" : "Preview migration…"; primary: true; visible: !banner.host.loadFailed && !banner.blocked && (banner.host.inventoryData.initializationRequired || banner.host.inventoryData.migrationRequired) === true; enabled: !banner.host.busy; onClicked: banner.host.setupCatalog() }
        ActionButton { theme: banner.theme; objectName: "inspectRecovery"; text: "Inspect recovery"; visible: !banner.host.loadFailed && banner.blocked; enabled: !banner.host.busy; onClicked: banner.host.navigate(4) }
        ActionButton { theme: banner.theme; objectName: "retryLoad"; text: "Recheck"; primary: true; visible: banner.host.loadFailed; enabled: !banner.host.busy; onClicked: banner.host.refresh() }
    }
}
