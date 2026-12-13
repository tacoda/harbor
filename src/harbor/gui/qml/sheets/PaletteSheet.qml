import QtQuick
import QtQuick.Controls
import "../components"

Popup {
    id: root
    objectName: "palette"
    property var all: []
    property var shown: []
    property bool commandsMode: false

    signal promptRequested(string mode)
    signal deleteRequested()
    signal snapshotsRequested()
    signal rebuildRequested()
    signal ordersRequested()
    signal settingsRequested()
    signal harborRequested()
    signal agentsRequested()
    signal tabRequested(string tab)
    signal agentRequested(string boxId)

    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    width: 660
    height: 460
    x: (parent ? (parent.width - width) / 2 : 0)
    y: 92
    padding: 0

    background: Rectangle {
        color: theme.surface
        radius: 12
        border.width: 1
        border.color: theme.borderBright
    }

    Overlay.modal: Rectangle {
        color: "#04050a"
        opacity: 0.45
    }

    function add(title, hint, run, agent) {
        root.all.push({ "title": title, "hint": hint, "run": run, "agent": agent === true })
    }

    function openCommands() {
        root.commandsMode = true
        root.open()
    }

    function build() {
        root.all = []
        root.add("New agent", "⌘N", function() { bridge.beginNewAgent("") })
        root.add("Refresh", "⌘R", function() { bridge.refresh() })
        root.add("Harbor control plane", "⇧⌘H", function() { root.harborRequested() })
        if (bridge.harborBoats.length > 0)
            root.add("Agents view", "⇧⌘A", function() { root.agentsRequested() })
        root.add("Orders…", "⌘L", function() { root.ordersRequested() })
        root.add("Settings…", "⌘,", function() { root.settingsRequested() })
        root.add("Saved snapshots", "⇧⌘S", function() { root.snapshotsRequested() })
        root.add("Rebuild base image", "", function() { root.rebuildRequested() })
        root.add("Open config file", "", function() { bridge.openConfig() })
        root.add("Open logs folder", "", function() { bridge.openLogs() })
        if (bridge.hasSelection) {
            root.add("Prompt the agent…", "⌘↩", function() { root.promptRequested("prompt") })
            if (bridge.selected.running) {
                root.add("Steer the running turn…", "⌥⌘↩", function() { root.promptRequested("steer") })
                root.add("Interrupt the agent", "⌘.", function() { bridge.interruptSelected() })
            }
            root.add("Open console", "⌘T", function() { root.tabRequested("console") })
            root.add("Open sandbox desktop", "", function() { bridge.openDesktop() })
            root.add("Serve for UAT", "", function() { bridge.openUat() })
            root.add("Copy sandbox id", "", function() { bridge.copyAgentId() })
            root.add("Delete agent…", "⌘⌫", function() { root.deleteRequested() })
        }
        for (var i = 0; i < bridge.agentChoices.length; i++) {
            var agent = bridge.agentChoices[i]
            root.add(agent.title, agent.hint, (function(id) {
                return function() { root.agentRequested(id) }
            })(agent.boxId), true)
        }
        filter()
    }

    function filter() {
        var text = field.text
        var onlyCommands = text.replace(/^\s+/, "").startsWith(">")
        var query = (onlyCommands ? text.replace(/^>\s*/, "") : text).toLowerCase().trim()
        var words = query.split(/\s+/).filter(function(w) { return w.length > 0 })
        var kept = []
        for (var i = 0; i < root.all.length; i++) {
            var entry = root.all[i]
            if (onlyCommands && entry.agent) continue
            var hay = (entry.title + " " + entry.hint).toLowerCase()
            var ok = true
            for (var j = 0; j < words.length; j++)
                if (hay.indexOf(words[j]) < 0) { ok = false; break }
            if (ok) kept.push(entry)
        }
        root.shown = kept
        list.currentIndex = kept.length > 0 ? 0 : -1
    }

    function runCurrent() {
        var entry = (list.currentIndex >= 0 && list.currentIndex < root.shown.length)
                    ? root.shown[list.currentIndex] : null
        if (entry) {
            root.close()
            entry.run()
        }
    }

    onOpened: {
        field.text = root.commandsMode ? "> " : ""
        field.cursorPosition = field.text.length
        build()
        field.forceActiveFocus()
    }

    contentItem: Column {
        width: root.width
        spacing: 0

        Rectangle {
            width: parent.width
            height: 52
            color: "transparent"

            Icon {
                anchors.left: parent.left
                anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                name: "search"
                size: 17
                color: theme.muted
            }

            TextField {
                id: field
                anchors.fill: parent
                leftPadding: 44
                rightPadding: 16
                background: null
                placeholderText: "Type > for commands, or search agents"
                color: theme.text
                font.pixelSize: 15
                selectByMouse: true
                palette.placeholderText: theme.muted
                palette.highlight: theme.accent
                palette.highlightedText: theme.white
                onTextChanged: root.filter()
                Keys.onPressed: function(event) {
                    if (event.key === Qt.Key_Down) { list.incrementCurrentIndex(); event.accepted = true }
                    else if (event.key === Qt.Key_Up) { list.decrementCurrentIndex(); event.accepted = true }
                    else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) { root.runCurrent(); event.accepted = true }
                }
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: theme.border
            }
        }

        ListView {
            id: list
            width: parent.width
            height: root.height - 52 - 30
            clip: true
            model: root.shown
            currentIndex: root.shown.length > 0 ? 0 : -1
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            delegate: Item {
                id: row
                required property var modelData
                required property int index

                width: list.width
                height: 44

                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 6
                    anchors.topMargin: 1
                    anchors.bottomMargin: 1
                    radius: 7
                    color: list.currentIndex === row.index ? theme.selection
                         : rowMouse.containsMouse ? theme.hover : "transparent"
                }

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 20
                    anchors.right: hint.left
                    anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.modelData.title
                    color: list.currentIndex === row.index ? theme.white : theme.text
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }

                Text {
                    id: hint
                    anchors.right: parent.right
                    anchors.rightMargin: 20
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.modelData.hint
                    color: theme.muted
                    font.family: theme.mono
                    font.pixelSize: 9
                }

                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onEntered: list.currentIndex = row.index
                    onClicked: {
                        list.currentIndex = row.index
                        root.runCurrent()
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                text: "Nothing matches."
                color: theme.muted
                font.pixelSize: 12
            }
        }

        Rectangle {
            width: parent.width
            height: 30
            color: theme.surface2

            Rectangle {
                anchors.top: parent.top
                width: parent.width
                height: 1
                color: theme.border
            }

            Text {
                anchors.left: parent.left
                anchors.leftMargin: 18
                anchors.verticalCenter: parent.verticalCenter
                text: root.commandsMode || field.text.replace(/^\s+/, "").startsWith(">")
                      ? "↑↓ move  ·  ↩ run  ·  esc close  ·  delete > for everything"
                      : "↑↓ move  ·  ↩ run  ·  esc close  ·  type > for commands only"
                color: theme.muted
                font.pixelSize: 9
            }
        }
    }
}
