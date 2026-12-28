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
    readonly property var sources: preview ? preview.catalogSources.map(function(source) {
        const refs = []
        const states = []
        for (const group of source.details || []) {
            if (!group.referenceState) continue
            if (!states.includes(group.referenceState)) states.push(group.referenceState)
            for (const item of group.items) refs.push(item)
        }
        return Object.assign({}, source, {references: refs, referenceStates: states})
    }) : []
    readonly property bool single: sources.length === 1
    readonly property int added: sources.filter(function(source) { return source.added }).length
    readonly property int annotated: sources.filter(function(source) { return source.notes.length > 0 }).length
    property string noteFilter: "all"
    property string referenceFilter: "all"
    readonly property string query: search.text.trim().toLowerCase()
    readonly property bool filtered: noteFilter !== "all" || referenceFilter !== "all" || query.length > 0
    readonly property var noteOptions: [
        {value: "all", label: "All sources · " + sources.length},
        {value: "notes", label: "With notes · " + annotated},
        {value: "manual", label: "Manual use · " + sources.filter(source => source.manualUse).length},
        {value: "other", label: "Other notes · " + sources.filter(source => (source.otherNotes || source.notes).length).length},
        {value: "none", label: "No notes · " + (sources.length - annotated)}
    ]
    readonly property var referenceOptions: {
        const counts = Object.create(null)
        const states = Object.create(null)
        let found = 0
        for (const source of sources) {
            if (source.references.length) ++found
            for (const ref of source.references) counts[ref] = (counts[ref] || 0) + 1
            for (const state of source.referenceStates) states[state] = (states[state] || 0) + 1
        }
        const options = [{value: "all", label: "All references"},
                         {value: "any", label: "With references · " + found}]
        function appendOptions(map, prefix) {
            const keys = Object.keys(map)
            keys.sort((a, b) => map[b] - map[a] || (a < b ? -1 : a > b ? 1 : 0))
            for (const key of keys) options.push({value: prefix + key, label: key + " · " + map[key]})
        }
        appendOptions(states, "state:")
        appendOptions(counts, "ref:")
        return options
    }
    readonly property var results: sources.filter(function(source) {
        if (view.noteFilter === "notes" && !source.notes.length) return false
        if (view.noteFilter === "manual" && !source.manualUse) return false
        if (view.noteFilter === "other" && !(source.otherNotes || source.notes).length) return false
        if (view.noteFilter === "none" && source.notes.length) return false
        if (view.referenceFilter === "any" && !source.references.length) return false
        if (view.referenceFilter.startsWith("ref:") && !source.references.includes(view.referenceFilter.slice(4))) return false
        if (view.referenceFilter.startsWith("state:") && !source.referenceStates.includes(view.referenceFilter.slice(6))) return false
        return !view.query || [source.name, source.path, view.host.displayPath(source.path)]
            .concat(source.notes, source.references).some(function(value) { return value.toLowerCase().includes(view.query) })
    })
    function resetFilters() {
        noteFilter = "all"
        referenceFilter = "all"
        search.clear()
    }
    onPreviewChanged: {
        resetFilters()
        notes.close()
        references.close()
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
                visible: !view.single
                width: parent.width
                text: view.added + (view.added === 1 ? " new source" : " new sources")
                    + "   ·   " + (view.sources.length - view.added) + " already in Library"
                    + (view.filtered ? "   ·   Showing " + view.results.length + " of " + view.sources.length : "")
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
                    color: view.host.secondaryText
                    font.pixelSize: view.theme.font.bodySmall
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
        visible: !view.single
        Layout.fillWidth: true
        spacing: view.theme.space(view.theme.unit)
        Dropdown {
            id: notes
            theme: view.theme
            objectName: "catalogNotes"
            Layout.preferredWidth: view.theme.space(200)
            label: "Notes"
            options: view.noteOptions
            value: view.noteFilter
            displayText: currentText
            onChanged: function(value) { view.noteFilter = value }
        }
        Dropdown {
            id: references
            theme: view.theme
            objectName: "catalogReference"
            Layout.preferredWidth: view.theme.space(270)
            visible: options.length > 2
            label: "References"
            options: view.referenceOptions
            value: view.referenceFilter
            wrapOptions: true
            displayText: currentText
            onChanged: function(value) { view.referenceFilter = value }
        }
        Field {
            id: search
            objectName: "catalogSearch"
            theme: view.theme
            Layout.fillWidth: true
            Layout.minimumWidth: view.theme.space(110)
            placeholderText: "Search…"
        }
        ActionButton {
            theme: view.theme
            objectName: "catalogReset"
            visible: view.filtered
            text: "Reset"
            onClicked: view.resetFilters()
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
            text: "No matches. Change or reset the filters."
            color: view.host.secondaryText
        }
        delegate: Column {
            id: row
            required property var modelData
            readonly property var overview: modelData.overview || []
            property bool expanded: false
            onModelDataChanged: expanded = false
            width: list.width - view.theme.space(12)
            spacing: view.theme.space(4)
            topPadding: view.theme.space(8)
            RowLayout {
                width: row.width
                Label {
                    theme: view.theme
                    Layout.fillWidth: true
                    text: row.modelData.name
                    font.pixelSize: view.single ? view.theme.heading : view.theme.font.body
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
                ActionButton {
                    theme: view.theme
                    objectName: "catalogDetails"
                    visible: row.overview.length > 0
                    text: row.expanded ? "Hide details" : "Details"
                    Accessible.name: text + " · " + row.modelData.name
                    onClicked: row.expanded = !row.expanded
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
                model: row.expanded ? row.modelData.details : row.overview
                delegate: RowLayout {
                    id: group
                    required property var modelData
                    width: row.width
                    spacing: view.theme.space(12)
                    Label {
                        theme: view.theme
                        Layout.preferredWidth: view.theme.space(row.expanded ? 166 : 120)
                        Layout.alignment: Qt.AlignTop
                        topPadding: view.theme.space(6)
                        text: group.modelData.label
                        color: {
                            switch (group.modelData.label) {
                            case "Configured": return view.theme.success
                            case "Using default": return view.theme.accent
                            case "Missing": return view.theme.urgent
                            default: return group.modelData.attention ? view.theme.warning : view.host.secondaryText
                            }
                        }
                    }
                    Label {
                        theme: view.theme
                        objectName: "catalogCheck-" + group.modelData.label
                        Layout.fillWidth: true
                        topPadding: view.theme.space(6)
                        text: (group.modelData.displayItems || group.modelData.items).join(row.expanded ? "\n" : "  ·  ")
                        wrapMode: Text.Wrap
                    }
                }
            }
            Repeater {
                model: row.modelData.otherNotes || row.modelData.notes
                delegate: RowLayout {
                    id: note
                    required property string modelData
                    width: row.width
                    spacing: view.theme.space(8)
                    Label { theme: view.theme; Layout.alignment: Qt.AlignTop; text: "•"; color: view.theme.warning }
                    Label {
                        theme: view.theme
                        objectName: "catalogNote"
                        Layout.fillWidth: true
                        text: note.modelData
                        wrapMode: Text.Wrap
                    }
                }
            }
            Item { width: 1; height: view.theme.space(3) }
            Rule { theme: view.theme; width: row.width; visible: !view.single }
        }
    }
}
