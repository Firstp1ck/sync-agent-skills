pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

ColumnLayout {
    id: view
    required property var host
    readonly property var theme: host.theme
    readonly property var guide: host.setupGuide
    readonly property var clients: guide.clients || []
    readonly property var detected: clients.filter(function(client) { return client.group === "detected" })
    readonly property var missing: clients.filter(function(client) { return client.group === "missing" })
    readonly property var separate: clients.filter(function(client) { return client.group === "separate" })
    readonly property int currentStep: host.setupSteps.findIndex(function(step) { return !step.done })
    readonly property bool complete: currentStep < 0
    property var expanded: ({})
    property var returnItem: null
    readonly property var stateNames: ({missing: "Missing", available: "Not linked", configured: "Configured", unsupported: "Not supported", inspect: "Inspect first", attention: "Needs attention", unknown: "Unknown"})
    spacing: theme.space(theme.gap)

    function stateTone(state) {
        return state === "configured" ? theme.accent : state === "attention" ? theme.urgent : state === "missing" || state === "inspect" ? theme.warning : theme.muted
    }
    function stepTitle(id) {
        return ({scope: "Scope and sources", catalog: "Skill catalog", clients: "Coding clients", skill: "First skill", link: "Links"})[id]
    }
    function stepText(id) {
        let data = host.inventoryData
        if (id === "scope") return host.loaded ? host.scopeLabel + " · " + (data.skills || []).length + " skills found" + (host.sourceRoot ? " · also scans " + host.displayPath(host.sourceRoot) : "") : "The skill folders have not been scanned yet."
        if (id === "catalog") {
            if (host.canWrite) return "The catalog for this scope is ready."
            if (host.loaded && data.initializationRequired && !host.recovery.writes_blocked) return "The catalog records your skills and their links. Review the exact files before anything is created."
            return host.writeBlockReason
        }
        if (id === "clients") {
            let found = host.environments.filter(function(item) { return item.availability === "local" }).map(function(item) { return item.spec.instance_id })
            return found.length ? "Found " + found.join(", ") + ". Finding a client does not show what it loaded." : "No supported client was found in PATH. Install one yourself, then recheck. Browsing, creating and validating skills work without a client."
        }
        if (id === "skill") {
            let count = (data.library || []).length
            return !host.canWrite ? "Create the catalog first. You can already browse skills." : count ? count + (count === 1 ? " skill" : " skills") + " in the catalog." : "Add a skill you already have, or create one. Original files stay in place."
        }
        return !host.canWrite ? "Create the catalog first." : host.setupSteps[4].done ? "At least one catalog skill is assigned to a client." : (data.library || []).length ? "Select a catalog skill in Library, then link it to your clients." : "Add a skill to the catalog first."
    }
    function stepActions(id) {
        let data = host.inventoryData
        if (id === "scope") return [{id: "scope", text: "Change…"}]
        if (id === "catalog") {
            if (host.recovery.writes_blocked) return [{id: "recovery", text: "Inspect recovery"}]
            if (data.initializationRequired) return [{id: "catalog", text: "Preview catalog…"}]
            if (data.migrationRequired) return [{id: "catalog", text: "Preview migration…"}]
            return host.canWrite ? [] : [{id: "recheck", text: "Recheck"}]
        }
        if (id === "clients") return host.setupSteps[2].done ? [] : [{id: "recheck", text: "Recheck"}]
        if (id === "skill") {
            let choices = (data.skills || []).length ? [{id: "browse", text: "Choose a skill"}] : []
            if (!host.canWrite) return choices
            return (data.library || []).length ? [] : choices.concat([{id: "create", text: "New skill"}, {id: "import", text: "Link from path…"}])
        }
        return host.canWrite && (data.library || []).length && !host.setupSteps[4].done ? [{id: "library", text: "Open Library"}] : []
    }
    function run(action, item) {
        returnItem = item
        host.messageError = false
        if (action === "scope") host.navigate(5)
        else if (action === "recovery") host.navigate(4)
        else if (action === "catalog") host.previewCatalog(item)
        else if (action === "recheck") host.refresh()
        else if (action === "browse") host.navigate(0)
        else if (action === "create") host.navigate(2)
        else if (action === "import") host.beginShare(true)
        else if (action === "profile") host.beginRuntime(false, item)
        else if (action === "library" || action === "link") {
            let empty = (host.inventoryData.library || []).length === 0
            host.navigate(empty ? 0 : 1)
            host.message = empty ? "Select a skill, then add it to the catalog or link it." : "Select a skill, then choose Link to environments."
        } else if (action === "native") {
            let empty = (host.inventoryData.library || []).length === 0
            host.navigate(empty ? 0 : 1)
            host.message = empty ? "Native on/off works on catalog skills. Select a skill and add it to the catalog first." : "Select a skill, then choose Native activation. Inspect the client version there before you preview."
        }
    }
    function clientName(client) {
        return client.label.toLowerCase() === client.id ? client.label : client.label + "  ·  " + client.id
    }
    function actionLabel(action) {
        return ({library: "Open Library", link: "Link a skill", native: "Review in Library", profile: "Inspect profile…"})[action] || ""
    }
    function leave() {
        host.navigate(0)
        host.message = complete ? "Setup is finished. Start new client sessions to check your skills." : "Setup is not finished. Open it from the sidebar when you want to continue."
    }
    function focusNext() {
        if (!visible) return
        let step = currentStep >= 0 ? steps.itemAt(currentStep) as Item : null
        let button = step ? firstAction(step) : null
        if (button) button.forceActiveFocus()
        else leaveButton.forceActiveFocus()
    }
    function firstAction(item) {
        for (let child of item.children) {
            if (child.objectName.indexOf("setupAction-") === 0 && child.visible && child.enabled) return child
            let found = firstAction(child)
            if (found) return found
        }
        return null
    }
    // Buttons are disabled during a scan and lose focus, so it is returned afterwards.
    function scanned() {
        if (!visible) return
        if (returnItem && returnItem.visible && returnItem.enabled) returnItem.forceActiveFocus()
        else focusNext()
        returnItem = null
    }
    function toggle(id) {
        let next = Object.assign({}, expanded)
        next[id] = !next[id]
        expanded = next
    }
    function reveal(item) {
        if (!visible || !item.activeFocus) return
        let flick = scroll.contentItem as Flickable
        if (!flick) return
        let y = item.mapToItem(flick.contentItem, 0, 0).y
        let room = view.theme.space(view.theme.inset)
        if (y - room < flick.contentY) flick.contentY = Math.max(0, y - room)
        else if (y + item.height + room > flick.contentY + flick.height) flick.contentY = Math.max(0, Math.min(flick.contentHeight - flick.height, y + item.height + room - flick.height))
    }

    component Caption: Label {
        theme: view.theme
        color: view.theme.muted
        font.pixelSize: view.theme.font.bodySmall
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: view.theme.space(view.theme.gap)
        Label { theme: view.theme; text: "Setup"; color: view.theme.accent; font.bold: true }
        Caption { objectName: "setupProgress"; Layout.fillWidth: true; text: view.host.setupDone + " of " + view.host.setupSteps.length + " steps done" }
        ActionButton { id: recheckButton; theme: view.theme; objectName: "setupRecheck"; text: "Recheck"; hint: "Scan folders and look for clients again"; enabled: !view.host.busy; onClicked: view.run("recheck", recheckButton) }
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: view.theme.space(view.theme.bar)
        radius: height / 2
        color: view.theme.border
        Rectangle { height: parent.height; radius: parent.radius; width: parent.width * view.host.setupDone / view.host.setupSteps.length; color: view.theme.accent }
    }
    Controls.ScrollView {
        id: scroll
        objectName: "setupScroll"
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            width: scroll.availableWidth - view.theme.space(12)
            spacing: view.theme.space(view.theme.unit)
            Repeater {
                id: steps
                model: view.host.setupSteps.map(function(step) { return step.id })
                delegate: Item {
                    id: step
                    required property string modelData
                    required property int index
                    readonly property bool done: view.host.setupSteps[index].done
                    readonly property bool current: index === view.currentStep
                    objectName: "setupStep-" + modelData
                    Layout.fillWidth: true
                    implicitHeight: stepRow.implicitHeight + view.theme.space(12)
                    Rectangle {
                        visible: step.current
                        width: view.theme.space(view.theme.bar)
                        height: parent.height - view.theme.space(8)
                        anchors.verticalCenter: parent.verticalCenter
                        radius: width / 2
                        color: view.theme.accent
                    }
                    RowLayout {
                        id: stepRow
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.leftMargin: view.theme.space(12)
                        spacing: view.theme.space(view.theme.gap)
                        Label {
                            theme: view.theme
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: view.theme.space(20)
                            horizontalAlignment: Text.AlignHCenter
                            text: step.done ? view.theme.checkMark : String(step.index + 1)
                            color: step.done || step.current ? view.theme.accent : view.theme.muted
                            font.bold: true
                            Accessible.name: step.done ? "Done" : "Not done"
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: view.theme.space(2)
                            Label { theme: view.theme; Layout.fillWidth: true; text: view.stepTitle(step.modelData); font.bold: true; color: step.current ? view.theme.accent : view.theme.foreground }
                            Caption { objectName: "setupText-" + step.modelData; Layout.fillWidth: true; text: view.stepText(step.modelData); color: step.modelData === "catalog" && view.host.recovery.writes_blocked ? view.theme.urgent : view.theme.muted }
                        }
                        Flow {
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                            Layout.maximumWidth: view.theme.space(view.width > 640 ? 400 : 160)
                            Layout.preferredWidth: Math.min(implicitWidth, Layout.maximumWidth)
                            spacing: view.theme.space(view.theme.unit)
                            layoutDirection: Qt.RightToLeft
                            visible: stepActions.count > 0
                            Repeater {
                                id: stepActions
                                model: view.stepActions(step.modelData)
                                delegate: ActionButton {
                                    id: stepAction
                                    required property var modelData
                                    required property int index
                                    theme: view.theme
                                    objectName: "setupAction-" + modelData.id
                                    text: modelData.text
                                    primary: step.current && index === 0
                                    enabled: !view.host.busy
                                    onActiveFocusChanged: view.reveal(this)
                                    onClicked: view.run(modelData.id, stepAction)
                                }
                            }
                        }
                    }
                }
            }
            Caption {
                Layout.fillWidth: true
                Layout.leftMargin: view.theme.space(42)
                text: "Last, start a new session in each client and check its skill list. SyncAgentSkills cannot see what a session loaded, so this check is not counted."
            }

            Rule { theme: view.theme; Layout.fillWidth: true; Layout.topMargin: view.theme.space(view.theme.unit) }
            Label { theme: view.theme; text: "Clients on this computer"; color: view.theme.accent; font.bold: true }
            Caption { Layout.fillWidth: true; visible: view.clients.length === 0; text: view.host.loaded ? "Client details need a newer backend. The steps above still work." : "Client details appear after a successful scan." }
            Caption { Layout.fillWidth: true; objectName: "setupNoClients"; visible: view.clients.length > 0 && view.detected.length === 0; text: "None found. Install a client from the list below, then recheck." }
            Repeater {
                model: view.detected
                delegate: ColumnLayout {
                    id: client
                    required property var modelData
                    readonly property bool open: view.expanded[modelData.id] === true
                    Layout.fillWidth: true
                    spacing: view.theme.space(view.theme.unit)
                    ActionButton {
                        id: clientButton
                        theme: view.theme
                        objectName: "setupClient-" + client.modelData.id
                        Layout.fillWidth: true
                        flat: true
                        leftAlign: true
                        primary: client.open
                        text: view.clientName(client.modelData)
                        Accessible.description: client.open ? "Details shown" : "Show details"
                        onActiveFocusChanged: view.reveal(this)
                        onClicked: view.toggle(client.modelData.id)
                    }
                    Caption {
                        Layout.fillWidth: true
                        Layout.leftMargin: view.theme.space(12)
                        visible: !client.open
                        text: client.modelData.features.filter(function(feature) { return feature.state !== "unsupported" }).map(function(feature) { return feature.name + ": " + view.stateNames[feature.state].toLowerCase() }).join("  ·  ")
                    }
                    Repeater {
                        model: client.open ? client.modelData.features : []
                        delegate: RowLayout {
                            id: feature
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.leftMargin: view.theme.space(12)
                            spacing: view.theme.space(view.theme.gap)
                            Caption { Layout.alignment: Qt.AlignTop; Layout.preferredWidth: view.theme.space(130); text: feature.modelData.name; color: view.theme.foreground }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: view.theme.space(2)
                                Caption { objectName: "setupState-" + client.modelData.id + "-" + feature.modelData.name; Layout.fillWidth: true; text: view.stateNames[feature.modelData.state]; color: view.stateTone(feature.modelData.state); font.bold: true }
                                Caption { Layout.fillWidth: true; text: feature.modelData.detail }
                            }
                            ActionButton {
                                id: featureAction
                                theme: view.theme
                                objectName: "setupFeature-" + client.modelData.id + "-" + feature.modelData.action
                                visible: feature.modelData.action !== ""
                                text: view.actionLabel(feature.modelData.action)
                                hint: enabled || view.host.busy ? "" : "Create the catalog first"
                                enabled: !view.host.busy && (view.host.canWrite || feature.modelData.action === "profile")
                                onActiveFocusChanged: view.reveal(this)
                                onClicked: view.run(feature.modelData.action, featureAction)
                            }
                        }
                    }
                    Caption {
                        Layout.fillWidth: true
                        Layout.leftMargin: view.theme.space(12)
                        visible: client.open && client.modelData.shared.length > 0
                        text: "Shares a skill folder with " + client.modelData.shared.join(", ") + ". A link in that folder is visible to all of them."
                    }
                }
            }
            ActionButton { theme: view.theme; objectName: "setupMissing"; Layout.fillWidth: true; Layout.topMargin: view.theme.space(view.theme.unit); flat: true; leftAlign: true; visible: view.missing.length > 0; primary: view.expanded["missing"] === true; text: "Not found  ·  " + view.missing.length; onActiveFocusChanged: view.reveal(this); onClicked: view.toggle("missing") }
            Repeater {
                model: view.expanded["missing"] === true || view.detected.length === 0 ? view.missing : []
                delegate: Caption {
                    required property var modelData
                    objectName: "setupInstall-" + modelData.id
                    Layout.fillWidth: true
                    Layout.leftMargin: view.theme.space(12)
                    text: view.clientName(modelData) + (modelData.retained ? " · saved in the catalog but not found" : "") + "\n" + modelData.install
                }
            }
            ActionButton { theme: view.theme; objectName: "setupSeparate"; Layout.fillWidth: true; flat: true; leftAlign: true; visible: view.separate.length > 0; primary: view.expanded["separate"] === true; text: "Managed in their own app  ·  " + view.separate.length; onActiveFocusChanged: view.reveal(this); onClicked: view.toggle("separate") }
            Caption { Layout.fillWidth: true; Layout.leftMargin: view.theme.space(12); visible: view.expanded["separate"] === true; text: view.separate.map(function(client) { return client.label }).join(", ") + ".\nThese apps have no supported local skill folder. Local links do not reach them, so add skills in the app or account itself." }

            Rule { theme: view.theme; Layout.fillWidth: true; Layout.topMargin: view.theme.space(view.theme.unit); visible: menuRow.visible }
            RowLayout {
                id: menuRow
                Layout.fillWidth: true
                visible: !!view.host.menuEntry && view.host.menuEntry.status !== "pending"
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: view.theme.space(2)
                    Label { theme: view.theme; text: "Application menu"; color: view.theme.accent; font.bold: true }
                    Caption { objectName: "setupMenuEntry"; Layout.fillWidth: true; text: view.host.menuEntry ? view.host.menuEntry.message + (view.host.menuEntry.status === "failed" ? "" : "\n" + view.host.displayPath(view.host.menuEntry.path)) : ""; color: view.host.menuEntry && view.host.menuEntry.status === "failed" ? view.theme.warning : view.theme.muted }
                }
                ActionButton { theme: view.theme; objectName: "addMenuEntry"; text: "Add entry"; visible: !!view.host.menuEntry && ["failed", "removed"].indexOf(view.host.menuEntry.status) >= 0; onActiveFocusChanged: view.reveal(this); onClicked: view.host.menuEntry.add() }
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            theme: view.theme
            objectName: "setupAutoOpen"
            check: true
            visible: !view.host.demo && view.guide.autoOpen !== undefined && view.host.inventoryData.initializationRequired === true
            primary: view.guide.autoOpen === true
            text: "Open Setup on start"
            hint: "Applies until this account has a catalog"
            Accessible.role: Accessible.CheckBox
            Accessible.checkable: true
            Accessible.checked: primary
            Accessible.onToggleAction: if (enabled) clicked()
            enabled: !view.host.busy
            onClicked: { view.returnItem = this; view.host.setSetupAutoOpen(!primary) }
        }
        Item { Layout.fillWidth: true }
        ActionButton { id: leaveButton; theme: view.theme; objectName: "setupLeave"; primary: view.complete; text: view.complete ? "Finish" : "Continue later"; enabled: !view.host.busy; onClicked: view.leave() }
    }
}
