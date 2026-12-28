pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: notes
    required property var theme
    required property var source
    spacing: theme.space(4)
    readonly property var messages: source && source.warnings ? source.warnings : []
    visible: messages.length > 0
    readonly property var sections: {
        const covered = new Set()
        const groups = []
        const topics = source ? (source.warningTopics || []).concat(source.checkTopics || []) : []
        for (const topic of topics) {
            const text = topic.value || messages[topic.index]
            if (!text) continue
            covered.add(topic.index)
            let group = groups.find(item => item.label === topic.label)
            if (!group) {
                group = {label: topic.label, attention: topic.attention, items: [], lines: []}
                groups.push(group)
            }
            if (!group.items.includes(text)) group.items.push(text)
            if (topic.line && !group.lines.includes(topic.line)) group.lines.push(topic.line)
            if (topic.migration) group.migration = topic.migration
        }
        return {groups: groups.sort((a, b) => Number(b.attention) - Number(a.attention)),
                remaining: messages.filter((value, index) => !covered.has(index))}
    }
    Repeater {
        model: notes.sections.groups
        delegate: ReviewGroup { theme: notes.theme; Layout.fillWidth: true }
    }
    Label {
        theme: notes.theme
        objectName: "detailNotes"
        Layout.fillWidth: true
        visible: text !== ""
        text: notes.sections.remaining.join("\n\n")
        color: notes.theme.muted
        wrapMode: Text.Wrap
    }
}
