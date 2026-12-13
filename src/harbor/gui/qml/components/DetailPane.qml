import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."
import "../pages"

Item {
    id: root
    objectName: "detail"

    property string activeTab: "conversation"
    property var sel: bridge.selected
    signal promptRequested(string mode)
    signal deleteRequested()
    signal newAgentRequested()

    function showTab(name) {
        activeTab = name
        if (name === "artifacts") bridge.loadArtifacts(false)
        if (name === "console") consolePage.focusTerminal()
    }

    function openConsole() {
        activeTab = "console"
        consolePage.ensureConsole()
    }

    function shutdownConsole() {
        consolePage.stopConsole()
    }

    function copyCurrent() {
        if (activeTab === "conversation") {
            var text = conversationPage.copyText()
            if (text === "") bridge.toast("No replies to copy.", "warning")
            else bridge.copyText(text)
        } else if (activeTab === "artifacts") {
            bridge.copyText(bridge.artifact.text || bridge.artifact.ref || "")
        }
    }

    // Empty: nothing is highlighted yet

    EmptyState {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: footer.top
        visible: !bridge.hasSelection
        glyph: "⚓"
        title: bridge.agentCount === 0 ? "No agents yet" : "Select an agent"
        body: bridge.agentCount === 0
              ? "Start an agent and it gets its own sandbox: the repo is cloned, the setup runs, and the agent starts."
              : "Pick an agent on the left to read its results, watch its transcript, or open a console."
        actionText: bridge.agentCount === 0 ? "Start an agent" : ""
        onAction: root.newAgentRequested()
    }

    // Header

    Rectangle {
        id: header
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 92
        color: theme.bg
        visible: bridge.hasSelection
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0d1020" }
            GradientStop { position: 1.0; color: theme.bg }
        }

        Text {
            id: titleText
            anchors.left: parent.left
            anchors.leftMargin: 24
            anchors.right: actions.left
            anchors.rightMargin: 20
            anchors.top: parent.top
            anchors.topMargin: 17
            text: root.sel.task || ""
            color: theme.white
            font.pixelSize: 19
            font.weight: Font.DemiBold
            elide: Text.ElideRight
            maximumLineCount: 1
        }

        Row {
            anchors.left: parent.left
            anchors.leftMargin: 24
            anchors.right: actions.left
            anchors.rightMargin: 20
            anchors.top: titleText.bottom
            anchors.topMargin: 9
            spacing: 9
            clip: true

            StatusPill {
                compact: true
                status: root.sel.status || "empty"
                label: root.sel.statusLabel || ""
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: root.sel.harness || ""
                color: theme.dim
                font.pixelSize: 11
                font.family: theme.mono
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                visible: (root.sel.model || "") !== ""
                text: root.sel.model || ""
                color: theme.muted
                font.pixelSize: 11
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                visible: (root.sel.repo || "") !== ""
                text: root.sel.repo || ""
                color: theme.muted
                font.pixelSize: 11
                anchors.verticalCenter: parent.verticalCenter
                elide: Text.ElideRight
            }
            Text {
                text: (root.sel.sandbox || "") + " · " + (root.sel.stateText || "")
                color: theme.muted
                font.pixelSize: 10
                font.family: theme.mono
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        Row {
            id: actions
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.top: parent.top
            anchors.topMargin: 17
            spacing: 8

            HarborButton {
                text: "Prompt"
                icon: "message-square"
                tooltip: "Prompt this agent (⌘↩)"
                primary: true
                enabled: (root.sel.agentId || "") !== ""
                onClicked: root.promptRequested("prompt")
            }
            HarborButton {
                text: "Steer"
                tooltip: "Steer the running turn (⌥⌘↩)"
                visible: root.sel.running === true
                onClicked: root.promptRequested("steer")
            }
            HarborButton {
                text: "Interrupt"
                tooltip: "Stop the running turn (⌘.)"
                visible: root.sel.running === true
                danger: true
                onClicked: bridge.interruptSelected()
            }
            HarborButton {
                text: "Console"
                icon: "terminal"
                tooltip: "Open a console (⌘T)"
                enabled: (root.sel.agentId || "") !== ""
                onClicked: root.openConsole()
            }
            HarborButton {
                text: ""
                icon: "refresh-cw"
                small: true
                tooltip: "Refresh now (⌘R)"
                onClicked: bridge.refresh()
            }
            HarborButton {
                id: moreButton
                text: ""
                icon: "more-horizontal"
                small: true
                tooltip: "More actions"
                onClicked: {
                    var at = moreButton.mapToItem(root, 0, moreButton.height)
                    more.x = at.x + moreButton.width - more.width
                    more.y = at.y + 4
                    more.open()
                }
            }
        }

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: theme.border
        }
    }

    Menu {
        id: more
        palette.window: theme.surface2
        palette.windowText: theme.text
        palette.text: theme.text
        palette.buttonText: theme.text
        palette.highlight: theme.selection
        palette.highlightedText: theme.white
        background: Rectangle {
            color: theme.surface2
            radius: 8
            border.width: 1
            border.color: theme.borderBright
        }
        MenuItem { text: "Open sandbox desktop"; onTriggered: bridge.openDesktop() }
        MenuItem { text: "Serve for UAT"; onTriggered: bridge.openUat() }
        MenuItem { text: "Copy sandbox id"; onTriggered: bridge.copyAgentId() }
        MenuSeparator {}
        MenuItem {
            text: "Delete agent…"
            enabled: bridge.hasSelection
            onTriggered: root.deleteRequested()
        }
    }

    // Tabs

    Item {
        id: tabs
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: header.bottom
        height: 42
        visible: bridge.hasSelection

        Row {
            anchors.left: parent.left
            anchors.leftMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2

            TabButton {
                text: "Conversation"
                icon: "messages-square"
                active: root.activeTab === "conversation"
                count: bridge.results.length
                live: root.sel.running === true
                onClicked: root.showTab("conversation")
            }
            TabButton {
                text: "Artifacts"
                icon: "folder-open"
                active: root.activeTab === "artifacts"
                count: bridge.artifacts.length > 0 ? bridge.artifacts.length : -1
                onClicked: root.showTab("artifacts")
            }
            TabButton {
                text: "Console"
                icon: "terminal"
                active: root.activeTab === "console"
                live: consolePage.connectedTo !== ""
                onClicked: root.showTab("console")
            }
        }

        Row {
            anchors.right: parent.right
            anchors.rightMargin: 18
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6

            HarborButton {
                visible: root.activeTab === "artifacts"
                text: "Refresh"
                icon: "refresh-cw"
                small: true
                onClicked: bridge.loadArtifacts(true)
            }
            HarborButton {
                visible: root.activeTab !== "console"
                text: "Copy"
                icon: "copy"
                small: true
                onClicked: root.copyCurrent()
            }
        }

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: theme.border
        }
    }

    // Content

    StackLayout {
        id: stack
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: tabs.bottom
        anchors.bottom: footer.top
        visible: bridge.hasSelection
        currentIndex: root.activeTab === "conversation" ? 0
                    : root.activeTab === "artifacts" ? 1 : 2

        ConversationPage { id: conversationPage }
        ArtifactsPage {}
        ConsolePage {
            id: consolePage
            onLeaveRequested: root.showTab("conversation")
        }
    }

    Rectangle {
        id: footer
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 28
        color: theme.surface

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
            text: bridge.hasSelection
                  ? "⌘K find  ·  ⌘P commands  ·  ⌘R refresh"
                  : "⌘N new agent  ·  ⌘K find  ·  ⌘P commands"
            color: theme.muted
            font.pixelSize: 9
            font.family: theme.mono
        }

        Text {
            anchors.right: parent.right
            anchors.rightMargin: 18
            anchors.verticalCenter: parent.verticalCenter
            text: bridge.hasSelection
                  ? "⌘↩ prompt  ·  ⌘T console  ·  ⌘1–3 tabs"
                  : "Harbor"
            color: theme.muted
            font.pixelSize: 9
            font.family: theme.mono
        }
    }

    Connections {
        target: bridge
        function onSelectedChanged() {
            if (root.activeTab === "artifacts") bridge.loadArtifacts(false)
        }
    }
}
