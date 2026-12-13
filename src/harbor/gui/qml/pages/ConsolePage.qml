import QtQuick
import QtQuick.Controls
import Harbor 1.0
import "../components"

Item {
    id: root
    objectName: "consolePage"
    property string connectedTo: ""
    signal leaveRequested()

    function ensureConsole() {
        if (terminal.connected) {
            terminal.forceActiveFocus()
            return
        }
        bridge.connectConsole()
    }

    function focusTerminal() {
        if (terminal.connected) terminal.forceActiveFocus()
    }

    function stopConsole() {
        if (terminal) terminal.stop()
    }

    Rectangle {
        anchors.fill: parent
        color: "#05060a"
    }

    Rectangle {
        id: bar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 40
        color: theme.surface
        visible: terminal.connected

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: theme.border
        }

        Row {
            anchors.left: parent.left
            anchors.leftMargin: 18
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            Rectangle {
                width: 6; height: 6; radius: 3
                color: theme.yellow
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: root.connectedTo || bridge.selected.sandbox || "sandbox"
                color: theme.text
                font.pixelSize: 12
                font.weight: Font.DemiBold
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: "· ssh"
                color: theme.muted
                font.family: theme.mono
                font.pixelSize: 10
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        Row {
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            Text {
                text: "⌘V pastes  ·  Ctrl+] leaves"
                color: theme.muted
                font.pixelSize: 10
                anchors.verticalCenter: parent.verticalCenter
            }
            HarborButton {
                text: "Disconnect"
                icon: "x"
                small: true
                onClicked: terminal.stop()
            }
        }
    }

    TerminalItem {
        id: terminal
        objectName: "terminal"
        Component.onDestruction: stop()
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: bar.visible ? bar.bottom : parent.top
        anchors.bottom: parent.bottom
        onExited: root.connectedTo = ""
        onLeaveRequested: root.leaveRequested()
    }

    EmptyState {
        anchors.fill: parent
        visible: !terminal.connected
        glyph: "▸_"
        title: "No console yet"
        body: "Open a real terminal on " + (bridge.selected.sandbox || "this agent's sandbox") +
              ". Harbor wakes the sandbox, authorizes your key, and pins its host key first."
        actionText: "Open console"
        onAction: bridge.connectConsole()
    }

    Connections {
        target: bridge
        function onConsoleReady(argv) {
            root.connectedTo = bridge.selected.sandbox || ""
            terminal.start(argv)
            terminal.forceActiveFocus()
        }
    }
}
