pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls

ColumnLayout {
    id: view
    required property var host
    readonly property var theme: host.theme
    readonly property var skills: host.inventoryData.skills || []
    readonly property var clients: {
        const options = []
        for (const item of host.setupGuide.clients || []) {
            if (item.group === "detected" && !options.some(option => option.value === item.client))
                options.push({label: item.label, value: item.client})
        }
        return options
    }
    property string client: ""
    property string filter: "all"
    property var checkedRows: []
    property bool checking: false
    property bool failed: false
    readonly property int attention: checkedRows.filter(row => row.attention).length
    readonly property var options: {
        const rows = [{label: "All skills · " + checkedRows.length, value: "all"},
                      {label: "Needs review · " + attention, value: "review"}]
        const counts = {}
        for (const row of checkedRows) counts[row.status] = (counts[row.status] || 0) + 1
        for (const name of Object.keys(counts).sort()) rows.push({label: name + " · " + counts[name], value: name})
        return rows
    }
    readonly property var results: {
        const query = search.text.toLowerCase().trim()
        return checkedRows.filter(row => {
            if (filter === "review" ? !row.attention : filter !== "all" && row.status !== filter) return false
            return !query || [row.name, row.path, row.status].concat(
                row.findings.map(f => f.instruction + " " + f.evidence + " " + f.status)
            ).join(" ").toLowerCase().includes(query)
        }).sort((a, b) => Number(b.attention) - Number(a.attention) || a.name.localeCompare(b.name) || a.path.localeCompare(b.path))
    }
    function focusClient() { choice.forceActiveFocus() }
    function start() {
        checkedRows = []
        failed = false
        filter = "all"
        if (!clients.some(option => option.value === client)) client = clients.length ? clients[0].value : ""
        checking = !!client && skills.length > 0
        if (checking) nextBatch()
    }
    function nextBatch() {
        const offset = checkedRows.length
        host.request({action: "compatibility", client: client,
                      paths: skills.slice(offset, offset + 32).map(row => row.path)})
    }
    function receive(batch) {
        if (!checking) return
        const offset = checkedRows.length
        if (!batch.length || batch.some((row, i) => !skills[offset + i] || skills[offset + i].path !== row.path)) {
            fail()
            return
        }
        checkedRows = checkedRows.concat(batch.map((row, i) =>
            Object.assign({}, skills[offset + i], row, {referencesPending: false, clientLabel: choice.currentText})))
        checking = checkedRows.length < skills.length
        if (checking) nextBatch()
    }
    function fail() {
        checking = false
        failed = true
        checkedRows = []
    }
    function details(row) {
        if (!host.busy && row) host.showDetails(row)
    }
    spacing: theme.space(9)
    Label {
        theme: view.theme
        text: "Compatibility"
        font.pixelSize: view.theme.heading
        color: view.theme.accent
        font.bold: true
    }
    RowLayout {
        Layout.fillWidth: true
        visible: view.clients.length > 0
        Dropdown {
            id: choice
            objectName: "compatibilityClient"
            theme: view.theme
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: view.theme.space(220)
            label: "Client"
            options: view.clients
            value: view.client
            displayText: currentText
            enabled: !view.host.busy
            onChanged: function(value) { view.client = value; view.start() }
        }
        Dropdown {
            theme: view.theme
            objectName: "compatibilityStatus"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: view.theme.space(250)
            options: view.options
            label: "Status"
            value: view.filter
            displayText: currentText
            enabled: !view.host.busy
            wrapOptions: true
            onChanged: function(value) { view.filter = value }
        }
    }
    Field {
        id: search
        objectName: "compatibilitySearch"
        theme: view.theme
        Layout.fillWidth: true
        visible: view.clients.length > 0
        placeholderText: "Search skills, paths or requirements…"
    }
    Label {
        theme: view.theme
        Layout.fillWidth: true
        objectName: "compatibilitySummary"
        color: view.failed ? view.theme.urgent : view.theme.muted
        text: !view.clients.length ? "No local client detected. Open Setup to check your clients."
            : view.failed ? "Check incomplete. Rescan to try again."
            : view.checking ? "Checked " + view.checkedRows.length + " of " + view.skills.length + "…"
            : !view.skills.length ? "No skills found in this scope."
            : !view.results.length ? "No matches. Change the status or search."
            : view.results.length + " of " + view.skills.length + " shown  ·  "
                + (view.filter !== "review" ? view.attention + " need review  ·  " : "") + "Local checks only"
        wrapMode: Text.Wrap
    }
    ListView {
        id: list
        objectName: "compatibilityList"
        Layout.fillHeight: true
        Layout.fillWidth: true
        clip: true
        activeFocusOnTab: count > 0
        model: view.results
        Controls.ScrollBar.vertical: Controls.ScrollBar {}
        onModelChanged: {
            currentIndex = count ? 0 : -1
            positionViewAtBeginning()
        }
        Keys.onReturnPressed: view.details(model[currentIndex])
        Keys.onEnterPressed: view.details(model[currentIndex])
        delegate: Column {
            id: row
            required property var modelData
            width: list.width - view.theme.space(12)
            topPadding: view.theme.space(8)
            spacing: view.theme.space(4)
            RowLayout {
                width: row.width
                Label {
                    theme: view.theme
                    Layout.fillWidth: true
                    text: row.modelData.name
                    color: row.ListView.isCurrentItem && list.activeFocus ? view.theme.accent : view.theme.foreground
                    font.bold: true
                    wrapMode: Text.Wrap
                }
                ActionButton {
                    theme: view.theme
                    objectName: "compatibilityDetails"
                    enabled: !view.host.busy
                    text: "Details"
                    Accessible.name: "Details for " + row.modelData.name
                    onClicked: view.details(row.modelData)
                    Keys.onReturnPressed: view.details(row.modelData)
                    Keys.onEnterPressed: view.details(row.modelData)
                }
            }
            Label {
                theme: view.theme
                width: row.width
                readonly property var entry: row.modelData.findings.find(f => f.status === row.modelData.status)
                text: row.modelData.status + (entry && entry.instruction ? "  ·  " + (entry.summary || entry.instruction) : "")
                color: row.modelData.attention ? (["Missing", "Incompatible"].includes(row.modelData.status)
                       ? view.theme.urgent : view.theme.warning) : view.theme.success
                elide: Text.ElideMiddle
                maximumLineCount: 1
                wrapMode: Text.NoWrap
            }
            Label {
                theme: view.theme
                width: row.width
                text: view.host.displayPath(row.modelData.path)
                color: view.theme.muted
                font.pixelSize: view.theme.font.bodySmall
                elide: Text.ElideMiddle
                maximumLineCount: 1
                wrapMode: Text.NoWrap
            }
            Item { width: 1; height: view.theme.space(3) }
            Rule { theme: view.theme; width: row.width }
        }
    }
}
