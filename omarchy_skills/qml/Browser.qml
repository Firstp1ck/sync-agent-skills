pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

ColumnLayout {
    id: view
    required property var host
    readonly property var theme: host.theme
    spacing: view.theme.space(10)
    function harnessName(tool) {
        return ({ pi: "Pi", opencode: "OpenCode", claude: "Claude Code", cursor: "Cursor", codex: "Codex CLI" })[tool] || view.host.environmentName(tool)
    }
    RowLayout {
        Layout.fillWidth: true
        Label { theme: view.theme;
            Layout.fillWidth: true
            text: (view.host.tab === 1 ? "Library" : "All skills") + "  ·  " + view.host.filtered.length
            color: view.theme.accent
            font.bold: true
        }
        ActionButton { theme: view.theme; text: "Select results"; hint: "Selects valid results only. Searching clears selection."; enabled: !view.host.busy && view.host.filtered.some(function(row) { return !row.errors || row.errors.length === 0 }); onClicked: view.host.selectAll() }
        ActionButton { theme: view.theme; text: "Clear selection"; visible: view.host.selectedRows.length > 0; enabled: !view.host.busy; onClicked: view.host.selected = ({}) }
    }
    Label { theme: view.theme;
        Layout.fillWidth: true
        text: view.host.tab === 1
            ? "Tracked sources and managed links in this scope. This is not a list of enabled skills."
            : "Results show where a skill was found, not verified loading or compatibility."
        color: view.host.secondaryText
        font.pixelSize: view.theme.font.bodySmall
    }
    ListView {
        id: skillList
        objectName: "skillList"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: view.theme.space(2)
        model: view.host.filtered
        Controls.ScrollBar.vertical: Controls.ScrollBar {}
        delegate: Rectangle {
            id: row
            objectName: "skillRow-" + (view.host.tab === 1 ? view.host.key(modelData) : modelData.name)
            required property var modelData
            readonly property bool chosen: view.host.selected[view.host.key(modelData)] === true
            readonly property bool invalid: !!modelData.errors && modelData.errors.length > 0
            readonly property var linkedTools: modelData.linked_targets || []
            readonly property var problemTools: Object.keys(modelData.link_issues || {})
            readonly property bool linked: linkedTools.length > 0
            readonly property bool linkWarning: problemTools.length > 0 || ["source changed", "source renamed", "needs attention"].indexOf(modelData.link_integrity || "") >= 0
            readonly property color nameColor: activeFocus || linked ? view.theme.accent : view.theme.foreground
            readonly property var discoveredTools: (modelData.tools || []).filter(function(tool) { return row.linkedTools.indexOf(tool) < 0 && row.problemTools.indexOf(tool) < 0 })
            width: skillList.width - view.theme.space(12)
            height: rowContent.implicitHeight + view.theme.space(16)
            color: rowMouse.pressed ? view.theme.pressedFillFor(view.theme.foreground, view.theme.accent)
                : chosen ? view.theme.selectedFillFor(view.theme.foreground, view.theme.accent)
                : rowMouse.containsMouse ? view.theme.hoverFillFor(view.theme.foreground, view.theme.accent)
                : view.theme.normalFillFor(view.theme.foreground, view.theme.accent)
            border.color: activeFocus ? view.theme.accent : "transparent"
            radius: view.theme.cornerRadius
            activeFocusOnTab: !view.host.busy
            Accessible.role: invalid ? Accessible.Button : Accessible.CheckBox
            Accessible.name: modelData.name
            Accessible.description: (invalid ? "Cannot select. Open details to review: " + modelData.errors.join("; ") : "Space selects this skill. Enter opens details.")
                + (linked ? " Managed links to " + linkedTools.map(view.harnessName).join(", ") + "." : "")
                + (linkWarning ? " Link or source needs attention. Open details for warnings." : "")
            Accessible.checkable: !invalid
            Accessible.checked: chosen
            Accessible.onPressAction: view.host.pick(modelData, !chosen)
            Accessible.onToggleAction: if (!invalid) view.host.pick(modelData, !chosen)
            Keys.onSpacePressed: view.host.pick(modelData, !chosen)
            Keys.onReturnPressed: view.host.showDetails(modelData)
            Rectangle {
                visible: row.chosen || row.invalid || row.linkWarning
                width: view.theme.space(view.theme.bar)
                height: parent.height - view.theme.space(12)
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                radius: width / 2
                color: row.invalid || row.linkWarning ? view.theme.urgent : view.theme.accent
            }
            Mark {
                id: rowMark
                theme: view.theme
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.leftMargin: view.theme.space(12)
                anchors.topMargin: view.theme.space(8)
                checked: row.chosen
                invalid: row.invalid
            }
            ColumnLayout {
                id: rowContent
                anchors.left: rowMark.right
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: view.theme.space(8)
                anchors.leftMargin: view.theme.space(view.theme.gap)
                spacing: view.theme.space(2)
                RowLayout {
                    Layout.fillWidth: true
                    Label { theme: view.theme; Layout.fillWidth: true; text: row.modelData.name; color: row.nameColor; font.bold: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                    StatusBadge { theme: view.theme; text: "LINKED"; visible: row.linked }
                    Label { theme: view.theme;
                        text: row.invalid ? "CHECK FAILED"
                            : row.linkWarning ? String(row.modelData.link_integrity || "needs attention").toUpperCase()
                            : view.host.tab === 1 && !row.linked ? (row.modelData.mode === "copy" ? "LEGACY COPY" : "NO MANAGED LINKS") : ""
                        visible: text !== ""
                        color: row.invalid || row.linkWarning ? view.theme.urgent : view.host.secondaryText
                        font.pixelSize: view.theme.font.caption
                    }
                }
                Flow {
                    Layout.fillWidth: true
                    visible: row.linked
                    spacing: view.theme.space(6)
                    Label { theme: view.theme; text: "Linked to:"; color: view.host.secondaryText; font.pixelSize: view.theme.font.bodySmall; height: implicitHeight + view.theme.space(4); verticalAlignment: Text.AlignVCenter }
                    Repeater {
                        model: row.linkedTools
                        delegate: StatusBadge { theme: view.theme;
                            required property string modelData
                            text: view.harnessName(modelData)
                            Accessible.name: "Managed link to " + text
                        }
                    }
                }
                Flow {
                    Layout.fillWidth: true
                    visible: row.problemTools.length > 0
                    spacing: view.theme.space(6)
                    Repeater {
                        model: row.problemTools
                        delegate: StatusBadge { theme: view.theme;
                            required property string modelData
                            text: view.harnessName(modelData) + " · link needs attention"
                            warning: true
                        }
                    }
                }
                Label { theme: view.theme;
                    Layout.fillWidth: true
                    visible: view.host.tab === 0 && row.discoveredTools.length > 0
                    text: "Found for: " + row.discoveredTools.map(view.harnessName).join(", ") + " · no managed link"
                    color: view.host.secondaryText
                    font.pixelSize: view.theme.font.caption
                }
                Label { theme: view.theme;
                    Layout.fillWidth: true
                    text: row.invalid ? row.modelData.errors.join("; ") : row.modelData.mode === "copy" ? "Legacy copies: " + ((row.modelData.owned_targets || []).map(view.harnessName).join(", ") || "none") : (row.modelData.description || "Recorded original source")
                    color: row.invalid ? view.theme.urgent : view.host.secondaryText
                    font.pixelSize: view.theme.font.bodySmall
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
                Label { theme: view.theme; Layout.fillWidth: true; visible: view.host.tab === 1 && view.host.nativeReady; text: view.host.nativeSummary(row.modelData); color: view.host.secondaryText; font.pixelSize: view.theme.font.caption; maximumLineCount: 2; elide: Text.ElideRight }
                Label { theme: view.theme;
                    Layout.fillWidth: true
                    text: view.host.displayPath(row.modelData.path || row.modelData.source)
                    color: row.linked ? view.theme.accent : view.host.secondaryText
                    font.bold: row.linked
                    font.pixelSize: view.theme.font.caption
                    elide: Text.ElideMiddle
                    wrapMode: Text.NoWrap
                }
            }
            MouseArea {
                id: rowMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                enabled: !view.host.busy
                onClicked: { row.forceActiveFocus(); view.host.pick(row.modelData, !row.chosen) }
                onDoubleClicked: view.host.showDetails(row.modelData)
            }
        }
        Label { theme: view.theme;
            anchors.centerIn: parent
            width: parent.width - view.theme.space(40)
            horizontalAlignment: Text.AlignHCenter
            visible: skillList.count === 0
            color: view.host.secondaryText
            text: view.host.busy ? "Loading skills…"
                : view.host.rows.length > 0 ? "No search results. Clear or change the search to see your skills."
                : view.host.tab === 1 ? "No catalog entries in this scope. Select a skill in All skills, then add it to the catalog or link it."
                : view.host.loadFailed ? "Skills appear here after a successful scan."
                : "No skills found in the scanned locations. Scan a collection in Scope & sources, or use Link from path… for one skill."
        }
    }
}
