import QtQuick

QtObject {
    id: theme
    property bool light: false
    property color background: light ? "#f2f4f7" : "#11111b"
    property color surface: light ? "#ffffff" : "#11111b"
    property color foreground: light ? "#182333" : "#cdd6f4"
    property color muted: light ? "#4a5768" : "#a6adc8"
    property color accent: light ? "#2859a8" : "#96d8ff"
    property color success: light ? "#187046" : "#a6e3a1"
    property color warning: light ? "#805200" : "#f9e2af"
    property color urgent: light ? "#a52a37" : "#ff7b92"
    property color hover: light ? "#dce6f5" : "#122646"
    property color border: light ? "#a9b4c3" : Qt.alpha(accent, 0.22)
    property int cornerRadius: 6
    property int frameRadius: 10
    property int heading: 17
    property int button: 13
    property int inset: 16
    property int gap: 10
    property int unit: 6
    property int control: 32
    property int field: 34
    property int bar: 3
    property QtObject font: QtObject {
        // Qt would replace a missing Nerd Font with a proportional one.
        property string family: Qt.fontFamilies().indexOf("JetBrainsMono Nerd Font") >= 0 ? "JetBrainsMono Nerd Font" : "monospace"
        property int body: 14
        property int bodySmall: 12
        property int caption: 11
    }
    // Any installed Nerd Font supplies the symbols through font fallback.
    readonly property bool symbols: Qt.fontFamilies().some(function(name) { return name.indexOf("Nerd Font") >= 0 })
    readonly property string checkMark: symbols ? "\uf00c" : "✓"
    readonly property string closeMark: symbols ? "\uf00d" : "✕"
    readonly property string openMark: symbols ? "\uf078" : "▾"
    function space(value) { return value }
    function normalFillFor(foreground, accent) { return "transparent" }
    function hoverFillFor(foreground, accent) { return hover }
    function pressedFillFor(foreground, accent) { return Qt.alpha(accent, 0.22) }
    function selectedFillFor(foreground, accent) { return Qt.alpha(accent, 0.12) }
}
