import QtQuick
import QtQuick.Controls.Basic as Controls

Controls.ApplicationWindow {
    id: window
    objectName: "skillManagerWindow"
    width: 1120
    height: 760
    minimumWidth: 760
    minimumHeight: 640
    title: "SyncAgentSkills"
    visible: true
    color: hostTheme.background
    property bool readyToClose: false
    required property var backend
    property bool demo: false
    property var appearance: null
    property var menuEntry: null
    property alias workspace: content
    Theme { id: hostTheme; light: window.appearance ? window.appearance.light : Application.styleHints.colorScheme === Qt.ColorScheme.Light }
    Rectangle {
        anchors.fill: parent
        color: "transparent"
        border.color: hostTheme.accent
        radius: hostTheme.frameRadius
    }
    onClosing: function(event) {
        if (!readyToClose) {
            event.accepted = false
            content.close()
        }
    }
    SkillContent {
        id: content
        objectName: "skillContent"
        anchors.fill: parent
        theme: hostTheme
        backend: window.backend
        demo: window.demo
        menuEntry: window.menuEntry
        onCloseRequested: {
            if (window.backend.busy) return
            if (window.backend.shutdown()) { window.readyToClose = true; window.close() }
        }
        Component.onCompleted: open(JSON.stringify({ demo: window.demo }))
    }
    Connections {
        target: window.backend
        function onBusyChanged() {
            if (!content.opened && !window.backend.busy && window.backend.shutdown()) {
                window.readyToClose = true; window.close()
            }
        }
        function onStopped() { if (!content.opened) { window.readyToClose = true; window.close() } }
    }
}
