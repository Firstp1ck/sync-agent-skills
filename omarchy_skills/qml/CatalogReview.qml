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
    function prepare(source, index) {
        const refs = []
        const states = []
        const categories = []
        const overview = (source.overview || []).slice()
        const details = (source.details || []).slice()
        const classified = new Set()
        for (const topic of source.warningTopics || []) {
            const message = source.notes[topic.index]
            if (!message) continue
            classified.add(message)
            if (!categories.includes(topic.label)) categories.push(topic.label)
            overview.push({label: topic.label, items: [topic.summary], attention: topic.attention})
            details.push({label: topic.label, items: [message], attention: topic.attention, lines: topic.line ? [topic.line] : []})
        }
        const extra = (source.otherNotes || source.notes).filter(note => !classified.has(note))
        if (source.manualUse && overview.some(item => item.label === "Codex" && item.attention))
            categories.push("Codex policy")
        for (const group of source.details || []) {
            if (!group.referenceState) continue
            if (!states.includes(group.referenceState)) states.push(group.referenceState)
            for (const item of group.items) if (!refs.includes(item)) refs.push(item)
        }
        const review = overview.some(item => item.attention)
        const annotated = review || source.manualUse || categories.length > 0 || extra.length > 0
        const first = (a, b) => Number(!!b.attention) - Number(!!a.attention)
        return Object.assign({}, source, {sourceIndex: index, references: refs, referenceStates: states,
            overview: overview.sort(first), details: details.sort(first), categories, extra, review, annotated})
    }
    readonly property var sources: preview ? preview.catalogSources.map((source, index) => view.prepare(source, index)) : []
    property var overrides: ({})
    property var approved: null
    readonly property var checkedIndices: sources.filter(source => view.included(source)).map(source => source.sourceIndex)
    readonly property bool current: approved ? checkedIndices.join(",") === approved.indices.join(",")
                                             : checkedIndices.length === sources.length
    readonly property var changes: !preview || !current || !checkedIndices.length ? []
                                   : approved ? approved.changes : preview.changes
    readonly property bool editable: !!preview && preview.changes.length > 0 && !host.busy && host.token !== ""
    readonly property bool allShown: results.every(source => view.included(source))
    readonly property int hiddenChecked: checkedIndices.length - results.filter(source => view.included(source)).length
    function included(source) {
        const choice = overrides[source.sourceIndex]
        return choice === undefined ? !source.review : choice
    }
    function setIncluded(rows, include) {
        if (!editable) return
        const choices = Object.assign({}, overrides)
        for (const source of rows) choices[source.sourceIndex] = include
        overrides = choices
        refreshSelection()
    }
    function refreshSelection() {
        if (!editable || !checkedIndices.length || current) return
        const previous = host.token
        host.token = ""
        host.request({action: "catalog-selection", token: previous, indices: checkedIndices})
    }
    readonly property bool single: sources.length === 1
    readonly property int added: sources.filter(function(source) { return source.added }).length
    readonly property int annotated: sources.filter(source => source.annotated).length
    readonly property int attentionCount: sources.filter(source => source.review).length
    property bool attentionOnly: false
    property var expandedPaths: ({})
    function toggleDetails(path) {
        const next = Object.assign({}, expandedPaths)
        if (next[path]) delete next[path]
        else next[path] = true
        expandedPaths = next
    }
    property string noteFilter: "all"
    property string referenceFilter: "all"
    readonly property string query: search.text.trim().toLowerCase()
    readonly property bool filtered: attentionOnly || noteFilter !== "all" || referenceFilter !== "all" || query.length > 0
    readonly property var noteOptions: {
        const options = [{value: "all", label: "All sources · " + sources.length}]
        function add(value, label, count) {
            if (count) options.push({value, label: label + " · " + count})
        }
        add("notes", "With notes", annotated)
        add("manual", "Manual use", sources.filter(source => source.manualUse).length)
        const counts = Object.create(null)
        for (const source of sources)
            for (const key of source.categories) counts[key] = (counts[key] || 0) + 1
        for (const key of Object.keys(counts).sort()) add("topic:" + key, key, counts[key])
        add("other", "Other notes", sources.filter(source => source.extra.length).length)
        add("none", "No notes", sources.length - annotated)
        if (added > 0 && added < sources.length) {
            add("new", "New sources", added)
            add("existing", "In Library", sources.length - added)
        }
        return options
    }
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
        if (view.attentionOnly && !source.review) return false
        if (view.noteFilter === "new" && !source.added) return false
        if (view.noteFilter === "existing" && source.added) return false
        if (view.noteFilter === "notes" && !source.annotated) return false
        if (view.noteFilter === "manual" && !source.manualUse) return false
        if (view.noteFilter === "other" && !source.extra.length) return false
        if (view.noteFilter.startsWith("topic:") && !source.categories.includes(view.noteFilter.slice(6))) return false
        if (view.noteFilter === "none" && source.annotated) return false
        if (view.referenceFilter === "any" && !source.references.length) return false
        if (view.referenceFilter.startsWith("ref:") && !source.references.includes(view.referenceFilter.slice(4))) return false
        if (view.referenceFilter.startsWith("state:") && !source.referenceStates.includes(view.referenceFilter.slice(6))) return false
        return !view.query || [source.name, source.path, view.host.displayPath(source.path)]
            .concat(source.notes, source.references, source.categories, source.referenceStates,
                source.overview.map(group => group.label + " " + group.items.join(" ")))
            .some(value => value.toLowerCase().includes(view.query))
    })
    function resetFilters() {
        attentionOnly = false
        noteFilter = "all"
        referenceFilter = "all"
        search.clear()
    }
    onPreviewChanged: {
        overrides = ({})
        approved = null
        expandedPaths = ({})
        resetFilters()
        notes.close()
        references.close()
        if (summary.contentItem instanceof Flickable) (summary.contentItem as Flickable).contentY = 0
    }
    spacing: theme.space(theme.gap)

    RowLayout {
        Layout.fillWidth: true
        spacing: view.theme.space(18)
        Label {
            theme: view.theme
            text: "Review catalog update"
            font.pixelSize: view.theme.heading
            font.bold: true
            color: view.theme.accent
        }
        ActionButton {
            theme: view.theme
            objectName: "catalogAttention"
            visible: !view.single && view.attentionCount > 0
            text: "Needs review · " + view.attentionCount
            primary: view.attentionOnly
            Accessible.checkable: true
            Accessible.checked: view.attentionOnly
            hint: "Show missing requirements, unresolved checks and notes that need a decision"
            onClicked: view.attentionOnly = !view.attentionOnly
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
            RowLayout {
                visible: !view.single
                width: parent.width
                Label {
                    theme: view.theme
                    objectName: "catalogCounts"
                    Layout.fillWidth: true
                    text: view.added + (view.added === 1 ? " new source" : " new sources")
                        + (view.sources.length > view.added ? "   ·   " + (view.sources.length - view.added) + " already in Library" : "")
                        + (view.filtered ? "   ·   Showing " + view.results.length + " of " + view.sources.length : "")
                    font.bold: true
                    wrapMode: Text.Wrap
                }
                ActionButton {
                    theme: view.theme
                    objectName: "catalogToggleShown"
                    enabled: view.editable && view.results.length > 0
                    text: view.allShown ? "Uncheck shown" : "Check shown"
                    onClicked: view.setIncluded(view.results, !view.allShown)
                }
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
                    text: "Catalog   " + view.host.displayPath(modelData.path)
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
            Layout.preferredWidth: view.theme.space(214)
            label: "Sources and notes"
            wrapOptions: true
            options: view.noteOptions
            value: view.noteFilter
            displayText: view.noteFilter === "all" ? "Sources & notes" : currentText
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
            placeholderText: width > 250 ? "Search skills, notes or paths" : "Search…"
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
        function toggleCurrent() {
            if (currentItem && currentItem.canExpand) currentItem.toggle()
        }
        Keys.onReturnPressed: toggleCurrent()
        Keys.onEnterPressed: toggleCurrent()
        Keys.onSpacePressed: if (currentItem) currentItem.toggleIncluded()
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
            readonly property bool canExpand: overview.length > 0
            readonly property bool expanded: !!view.expandedPaths[modelData.path]
            readonly property bool included: view.included(modelData)
            function toggleIncluded() { view.setIncluded([modelData], !included) }
            function toggle() { view.toggleDetails(modelData.path) }
            width: list.width - view.theme.space(12)
            spacing: view.theme.space(4)
            topPadding: view.theme.space(8)
            RowLayout {
                width: row.width
                ActionButton {
                    theme: view.theme
                    objectName: "catalogInclude-" + row.modelData.sourceIndex
                    enabled: view.editable
                    check: true
                    primary: row.included
                    horizontalPadding: 0
                    Accessible.name: "Include " + row.modelData.name + " · " + view.host.displayPath(row.modelData.path)
                    Accessible.checkable: true
                    Accessible.checked: row.included
                    onClicked: row.toggleIncluded()
                }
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
                    text: row.modelData.review ? (row.modelData.added ? "Needs review" : "In Library · Needs review")
                                               : row.modelData.added ? "New" : "In Library"
                    color: row.modelData.review ? view.theme.warning : row.modelData.added ? view.theme.accent : view.host.secondaryText
                    font.pixelSize: view.theme.font.bodySmall
                }
                ActionButton {
                    theme: view.theme
                    objectName: "catalogDetails"
                    visible: row.canExpand
                    text: row.expanded ? "Hide details" : "Details"
                    Accessible.name: text + " · " + row.modelData.name
                    onClicked: row.toggle()
                    Keys.onReturnPressed: row.toggle()
                    Keys.onEnterPressed: row.toggle()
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
                delegate: ReviewGroup {
                    theme: view.theme
                    width: row.width
                    expanded: row.expanded
                    namePrefix: "catalogCheck-"
                }
            }
            Repeater {
                model: row.modelData.extra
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
