pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

ColumnLayout {
    id: view
    required property var host
    required property var preview
    required property var notices
    readonly property var theme: host.theme
    readonly property var sources: preview ? preview.catalogSources : []
    readonly property int added: sources.filter(function(source) { return source.added }).length
    readonly property int annotated: sources.filter(function(source) { return source.notes.length > 0 }).length
    property bool notesOnly: false
    readonly property string query: search.text.trim().toLowerCase()
    readonly property var results: sources.filter(function(source) {
        if (view.notesOnly && !source.notes.length) return false
        return !view.query || [source.name, source.path, view.host.displayPath(source.path)]
            .concat(source.notes).some(function(value) { return value.toLowerCase().includes(view.query) })
    })
    onPreviewChanged: {
        notesOnly = false
        search.clear()
        if (summary.contentItem instanceof Flickable) (summary.contentItem as Flickable).contentY = 0
    }
    spacing: theme.space(theme.gap)

    RowLayout {
        Layout.fillWidth: true
        Label {
            theme: view.theme
            text: "Review catalog update"
            font.pixelSize: view.theme.heading
            font.bold: true
            color: view.theme.accent
        }
        Label {
            theme: view.theme
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignRight
            text: view.preview && view.preview.project ? "Project" : "User-wide"
            color: view.host.secondaryText
        }
        StatusBadge { theme: view.theme; text: "Not applied" }
    }

    Controls.ScrollView {
        id: summary
        Layout.fillWidth: true
        Layout.preferredHeight: summaryBody.implicitHeight
        Layout.maximumHeight: view.theme.space(172)
        Layout.minimumWidth: 0
        contentWidth: availableWidth
        clip: true
        Column {
            id: summaryBody
            width: summary.availableWidth - view.theme.space(12)
            spacing: view.theme.space(5)
            Label {
                theme: view.theme
                objectName: "catalogCounts"
                width: parent.width
                text: view.added + (view.added === 1 ? " new source" : " new sources")
                    + "   ·   " + (view.sources.length - view.added) + " already in Library"
                font.bold: true
            }
            Label {
                theme: view.theme
                width: parent.width
                visible: !!view.preview && !!view.preview.project
                text: visible ? "Project   " + view.host.displayPath(view.preview.project) : ""
                wrapMode: Text.Wrap
            }
            Repeater {
                model: view.preview ? view.preview.changes : []
                delegate: Label {
                    required property var modelData
                    objectName: "catalogFile"
                    theme: view.theme
                    width: parent.width
                    text: (modelData.action === "update" ? "Will update" : modelData.action) + "   " + view.host.displayPath(modelData.path)
                    color: view.theme.accent
                    wrapMode: Text.Wrap
                }
            }
            Repeater {
                model: view.notices
                delegate: Label {
                    required property string modelData
                    theme: view.theme
                    width: parent.width
                    text: modelData
                    wrapMode: Text.Wrap
                    font.pixelSize: view.theme.font.bodySmall
                    color: view.host.secondaryText
                }
            }
        }
    }
    Rule { theme: view.theme; Layout.fillWidth: true }

    RowLayout {
        Layout.fillWidth: true
        spacing: view.theme.space(view.theme.unit)
        ActionButton {
            theme: view.theme
            objectName: "catalogAll"
            text: "All sources · " + view.sources.length
            primary: !view.notesOnly
            onClicked: view.notesOnly = false
        }
        ActionButton {
            theme: view.theme
            objectName: "catalogNotes"
            text: "With notes · " + view.annotated
            primary: view.notesOnly
            enabled: view.annotated > 0
            onClicked: view.notesOnly = true
        }
        Field {
            id: search
            objectName: "catalogSearch"
            theme: view.theme
            Layout.fillWidth: true
            Layout.leftMargin: view.theme.space(view.theme.unit)
            placeholderText: "Search names, paths or notes"
        }
        Label {
            theme: view.theme
            visible: view.query.length > 0
            text: view.results.length + (view.results.length === 1 ? " match" : " matches")
            color: view.host.secondaryText
            font.pixelSize: view.theme.font.bodySmall
        }
    }
    ListView {
        id: list
        objectName: "catalogList"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        activeFocusOnTab: count > 0
        model: view.results
        onModelChanged: positionViewAtBeginning()
        onCurrentIndexChanged: if (activeFocus && currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
        Controls.ScrollBar.vertical: Controls.ScrollBar {}
        Label {
            objectName: "catalogEmpty"
            theme: view.theme
            visible: list.count === 0
            anchors.centerIn: parent
            text: "No matches. Try another search or show all sources."
            color: view.host.secondaryText
        }
        delegate: Column {
            id: row
            required property var modelData
            width: list.width - view.theme.space(12)
            spacing: view.theme.space(4)
            topPadding: view.theme.space(8)
            RowLayout {
                width: row.width
                Label {
                    theme: view.theme
                    Layout.fillWidth: true
                    text: row.modelData.name
                    font.bold: true
                    wrapMode: Text.Wrap
                    color: row.ListView.isCurrentItem && list.activeFocus ? view.theme.accent : view.theme.foreground
                }
                Label {
                    theme: view.theme
                    text: row.modelData.added ? "New" : "In Library"
                    color: row.modelData.added ? view.theme.accent : view.host.secondaryText
                    font.pixelSize: view.theme.font.bodySmall
                }
            }
            Label {
                theme: view.theme
                objectName: "catalogSourcePath"
                width: row.width
                text: view.host.displayPath(row.modelData.path)
                color: view.host.secondaryText
                font.pixelSize: view.theme.font.bodySmall
                wrapMode: Text.Wrap
            }
            Repeater {
                model: row.modelData.notes
                delegate: RowLayout {
                    id: note
                    required property string modelData
                    width: row.width
                    spacing: view.theme.space(8)
                    Label { theme: view.theme; Layout.alignment: Qt.AlignTop; text: "•"; color: view.theme.warning }
                    Label {
                        theme: view.theme
                        Layout.fillWidth: true
                        text: note.modelData
                        wrapMode: Text.Wrap
                    }
                }
            }
            Item { width: 1; height: view.theme.space(3) }
            Rule { theme: view.theme; width: row.width }
        }
    }
}
