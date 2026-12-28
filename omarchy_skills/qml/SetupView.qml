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
    readonly property bool linkable: host.linkableLibrary.length > 0
    readonly property int legacyCount: (host.inventoryData.library || []).length - host.linkableLibrary.length
    readonly property var legacyPaths: guide.legacyCopies || []
    readonly property var originals: (host.inventoryData.skills || []).filter(function(row) { return view.legacyPaths.indexOf(row.path) < 0 })
    readonly property int currentStep: host.setupSteps.findIndex(function(step) { return !step.done })
    readonly property bool complete: currentStep < 0
    property var expanded: ({})
    // Without any client, the install list is the next step, so it starts open.
    readonly property bool missingOpen: expanded["missing"] === undefined ? detected.length === 0 : expanded["missing"]
    readonly property string blockedText: host.canWrite ? "" : host.recovery.writes_blocked ? "These actions wait for recovery. Choose Inspect recovery in step 2 first."
        : host.inventoryData.initializationRequired ? "These actions need a catalog. Preview and approve it in step 2 first."
        : host.inventoryData.migrationRequired ? "These actions need the current catalog format. Review the migration in step 2 first." : host.writeBlockReason
    // The backend lists no clients while an unreadable catalog waits for recovery.
    readonly property bool unscanned: host.recovery.writes_blocked === true && !host.inventoryData.environments
    property var returnItem: null
    readonly property var stateNames: ({missing: "Missing", available: "Not linked", configured: "Configured", unsupported: "Not supported", inspect: "Check first", attention: "Needs attention", unknown: "Unknown"})
    spacing: theme.space(theme.gap)

    function stateTone(state) {
        return state === "configured" ? theme.accent : state === "attention" ? theme.urgent : state === "missing" || state === "inspect" ? theme.warning : theme.muted
    }
    function stepTitle(id) {
        return ({scope: "Scope and sources", catalog: "Skill catalog", clients: "Coding clients", skill: "First skill", link: "Links"})[id]
    }
    function stepText(id) {
        let data = host.inventoryData
        if (id === "scope" && host.rescanFailed) return "The last scan failed. Everything below is from the scan before it, so recheck before you rely on it."
        if (id === "scope") return host.loaded ? host.scopeLabel + " · " + (data.skills || []).length + " skills found" + (host.sourceRoot ? " · also scans " + host.displayPath(host.sourceRoot) : "") : "The skill folders have not been scanned yet."
        if (id === "catalog") {
            if (host.canWrite) return "The catalog for this scope is ready."
            if (host.loaded && data.initializationRequired && !host.recovery.writes_blocked) return "The catalog records your skills and their links. Review the exact files before anything is created."
            return host.writeBlockReason
        }
        if (id === "clients") {
            if (unscanned) return "Clients were not checked, because an interrupted operation needs recovery first. Finish step 2, then recheck."
            let found = host.environments.filter(function(item) { return item.availability === "local" }).map(function(item) { return item.spec.instance_id })
            return found.length ? "Found " + found.join(", ") + ". Finding a client does not show what it loaded." : "No supported client was found in PATH. Install one yourself, then recheck. Browsing, creating and validating skills work without a client."
        }
        if (id === "skill") {
            let count = host.linkableLibrary.length
            let copies = legacyCount ? " Legacy copies are not counted, because they cannot be linked." : ""
            return !host.canWrite ? "Finish step 2 first." + ((data.skills || []).length ? " You can already browse skills." : "") : count ? count + (count === 1 ? " skill" : " skills") + " in the catalog." + copies : "Add a skill you already have, or create one. Original files stay in place." + copies
        }
        return !host.canWrite ? "Finish step 2 first." : host.rescanFailed ? "Recheck to confirm the links." : host.brokenLinks > 0 ? (host.setupSteps[4].done ? "A catalog skill is assigned to a client, but " : "No assignment works yet: ") + host.brokenLinks + (host.brokenLinks === 1 ? " link needs" : " links need") + " attention. Open the client below to review." : host.setupSteps[4].done ? "At least one catalog skill is assigned to a client." : linkable ? "Select a catalog skill in Library, then link it to your clients." : "Add a skill to the catalog first."
    }
    function stepActions(id) {
        let data = host.inventoryData
        if (id === "scope") return (host.rescanFailed ? [{id: "recheck", text: "Recheck"}] : []).concat([{id: "scope", text: "Change…"}])
        if (id === "catalog") {
            if (host.recovery.writes_blocked) return [{id: "recovery", text: "Inspect recovery"}]
            if (data.initializationRequired) return [{id: "catalog", text: "Preview catalog…"}]
            if (data.migrationRequired) return [{id: "catalog", text: "Preview migration…"}]
            return host.canWrite ? [] : [{id: "recheck", text: "Recheck"}]
        }
        if (id === "clients") return host.setupSteps[2].done ? [] : [{id: "recheck", text: "Recheck"}]
        if (id === "skill") {
            let choices = originals.length ? [{id: "browse", text: "Choose a skill"}] : []
            if (!host.canWrite) return choices
            return linkable ? [] : choices.concat([{id: "create", text: "New skill"}, {id: "import", text: "Link from path…"}])
        }
        return host.canWrite && (data.library || []).length && !host.setupSteps[4].done ? [{id: "library", text: linkable ? "Open Library" : "Review legacy copies"}] : []
    }
    function addOriginal(item, next) {
        if (originals.length === 0) { host.openShare(true, "attach", item); return }
        host.visit(0)
        host.message = next + legacyWarning()
    }
    function legacyWarning() {
        let paths = legacyPaths.slice(0, 2).map(host.displayPath)
        return paths.length ? " Do not use these legacy copies as originals: " + paths.join(", ") + (legacyPaths.length > 2 ? " and " + (legacyPaths.length - 2) + " more" : "") + "." : ""
    }
    function run(action, item) {
        returnItem = item
        host.messageError = false
        if (action === "scope") host.visit(5)
        else if (action === "recovery") host.visit(4)
        else if (action === "catalog") host.previewCatalog(item)
        else if (action === "recheck") host.refresh()
        else if (action === "browse" && !host.canWrite) host.visit(0)
        else if (action === "browse") addOriginal(item, "Select an original skill, then add it to the catalog or link it.")
        else if (action === "create") host.visit(2)
        else if (action === "import") host.openShare(true, "attach", item)
        else if (action === "profile") host.beginRuntime(false, item)
        else if (action === "library" || action === "link") {
            if (action === "link" && !linkable) { addOriginal(item, "Select an original skill, then add it to the catalog or link it."); return }
            host.visit(1)
            host.message = !linkable ? "Select a legacy copy, then open Details, or choose Legacy cleanup to preview its removal." : "Select a skill, then choose Link to environments." + (legacyCount ? " Legacy copies cannot be linked." : "")
        } else if (action === "repair") {
            host.visit(1)
            host.message = "Select the affected skill. For links, use Recheck links. For legacy copies, open Details."
        } else if (action === "native") {
            if (!linkable) { addOriginal(item, "Native on/off works on catalog skills. Select an original skill and add it to the catalog first."); return }
            host.visit(1)
            host.message = "Select a skill, then choose Native activation and preview. Inspect the client version there only if the preview asks for it." + (legacyCount ? " Legacy copies are not supported." : "")
        }
    }
    function clientName(client) {
        return client.label.toLowerCase() === client.id ? client.label : client.label + "  ·  " + client.id
    }
    function actionLabel(action) {
        if (!linkable && (action === "link" || action === "native")) return "Add an original…"
        return ({library: "Open Library", link: "Link a skill", repair: "Review links", native: "Review in Library", profile: "Inspect profile…"})[action] || ""
    }
    function leave() {
        host.visit(0)
        host.message = complete && host.brokenLinks > 0 ? "The setup steps are done, but some links need attention. Review them in Library." : complete ? "Setup is finished. Start new client sessions to check your skills." : "Setup is not finished. Open it from the sidebar when you want to continue."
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
        // Someone who moved on during the scan keeps their place.
        let current = view.Window.activeFocusItem
        if (current && current.visible && current.enabled && current.activeFocusOnTab) { returnItem = null; return }
        if (returnItem && returnItem.visible && returnItem.enabled) returnItem.forceActiveFocus()
        else focusNext()
        returnItem = null
    }
    function toggle(id, open) {
        let next = Object.assign({}, expanded)
        next[id] = !open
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
            Caption { Layout.fillWidth: true; visible: view.clients.length === 0; objectName: "setupNoDetails"; text: view.unscanned ? "Client details appear after recovery. Choose Inspect recovery in step 2, then recheck." : view.host.loaded ? "Client details need a newer backend. The steps above still work." : "Client details appear after a successful scan." }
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
                        onClicked: view.toggle(client.modelData.id, client.open)
                    }
                    Caption {
                        Layout.fillWidth: true
                        Layout.leftMargin: view.theme.space(12)
                        visible: !client.open
                        text: client.modelData.features.filter(function(feature) { return feature.state !== "unsupported" }).map(function(feature) { return feature.name + ": " + view.stateNames[feature.state].toLowerCase() }).join("  ·  ")
                    }
                    Caption {
                        objectName: "setupBlocked-" + client.modelData.id
                        Layout.fillWidth: true
                        Layout.leftMargin: view.theme.space(12)
                        visible: client.open && text !== ""
                        text: view.blockedText
                        color: view.theme.foreground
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
                                hint: view.blockedText
                                enabled: !view.host.busy && view.host.canWrite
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
            ActionButton { theme: view.theme; objectName: "setupMissing"; Layout.fillWidth: true; Layout.topMargin: view.theme.space(view.theme.unit); flat: true; leftAlign: true; visible: view.missing.length > 0; primary: view.missingOpen; Accessible.description: view.missingOpen ? "Details shown" : "Show details"; text: "Not found  ·  " + view.missing.length; onActiveFocusChanged: view.reveal(this); onClicked: view.toggle("missing", view.missingOpen) }
            Repeater {
                model: view.missingOpen ? view.missing : []
                delegate: Caption {
                    required property var modelData
                    objectName: "setupInstall-" + modelData.id
                    Layout.fillWidth: true
                    Layout.leftMargin: view.theme.space(12)
                    text: view.clientName(modelData) + (modelData.retained ? " · set up before" : "") + "\n" + modelData.install
                }
            }
            ActionButton { theme: view.theme; objectName: "setupSeparate"; Layout.fillWidth: true; flat: true; leftAlign: true; visible: view.separate.length > 0; primary: view.expanded["separate"] === true; text: "Managed in their own app  ·  " + view.separate.length; onActiveFocusChanged: view.reveal(this); onClicked: view.toggle("separate", view.expanded["separate"] === true) }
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
                ActionButton { theme: view.theme; objectName: "addMenuEntry"; text: "Add entry"; visible: !!view.host.menuEntry && ["failed", "removed"].indexOf(view.host.menuEntry.status) >= 0; onActiveFocusChanged: view.reveal(this); onClicked: { view.host.menuEntry.add(); if (!visible) leaveButton.forceActiveFocus() } }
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
