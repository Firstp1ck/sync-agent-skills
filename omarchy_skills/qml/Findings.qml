pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: view
    required property var theme
    required property var report
    visible: !!report && !!report.findings
    spacing: theme.space(12)
    Label {
        theme: view.theme
        Layout.fillWidth: true
        color: view.theme.accent
        font.bold: true
        text: view.report && view.report.findings ? view.report.clientLabel + "  ·  " + view.report.status : ""
    }
    Label {
        theme: view.theme
        Layout.fillWidth: true
        visible: !!view.report && !!view.report.findings && !view.report.findings.length
        text: "No known local requirements detected. Loading in the client was not tested."
    }
    Repeater {
        model: view.report && view.report.findings ? view.report.findings : []
        delegate: ColumnLayout {
            id: finding
            required property var modelData
            Layout.fillWidth: true
            spacing: view.theme.space(5)
            Rule { theme: view.theme; Layout.fillWidth: true }
            Label {
                theme: view.theme
                objectName: "findingOrigin"
                Layout.fillWidth: true
                text: finding.modelData.status + "  ·  " + (finding.modelData.line
                    ? view.report.path.split("/").pop() + ":" + finding.modelData.line + "  ·  " : "")
                    + finding.modelData.instruction
                color: finding.modelData.attention ? view.theme.warning : view.theme.accent
                wrapMode: Text.Wrap
                font.bold: true
            }
            Label {
                theme: view.theme
                Layout.fillWidth: true
                text: finding.modelData.evidence
                wrapMode: Text.Wrap
            }
            Label {
                theme: view.theme
                Layout.fillWidth: true
                color: view.theme.muted
                text: finding.modelData.resolution
                wrapMode: Text.Wrap
            }
            MigrationPreview {
                theme: view.theme
                Layout.fillWidth: true
                paths: finding.modelData.migration || null
            }
        }
    }
}
