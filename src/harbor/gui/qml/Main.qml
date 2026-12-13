import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"
import "pages"
import "sheets"

ApplicationWindow {
    id: window
    width: 1240
    height: 820
    minimumWidth: 1040
    minimumHeight: 640
    visible: true
    title: viewMode === "harbor"
           ? "Harbor — Control Plane"
           : bridge.hasSelection
             ? "Harbor — " + String(bridge.selected.task || "").slice(0, 64)
             : "Harbor"
    color: theme.bg
    property bool focusedOnce: false
    property real sidebarWidth: theme.sidebarWidth
    property string viewMode: "agents"

    Component.onCompleted: Qt.callLater(function() {
        if (!bridge.fleetLoaded) return
        if (bridge.harborBoats.length === 0) {
            window.viewMode = "harbor"
            Qt.callLater(function() { harborView.forceActiveFocus() })
        } else {
            window.focusedOnce = true
            Qt.callLater(sidebar.focusList)
        }
    })

    function anySheetOpen() {
        return newSheet.opened || promptSheet.opened || confirmSheet.opened
            || snapshotsSheet.opened || urlSheet.opened || aboutSheet.opened
            || settingsSheet.opened || ordersSheet.opened || orderEditor.opened
            || palette.opened
    }

    function restoreFocus() {
        if (anySheetOpen()) return
        if (viewMode === "harbor") {
            harborView.forceActiveFocus()
            return
        }
        if (bridge.hasSelection) sidebar.focusList()
        else sidebar.focusSearch()
    }

    function openOrderEditor(name) {
        bridge.reloadSettings()
        orderEditor.orderData = bridge.orderFor(name || "")
        orderEditor.editing = name !== ""
        orderEditor.open()
    }

    function askDeleteOrder(name) {
        confirmSheet.title = "Delete order"
        confirmSheet.message = "Delete " + name + "? Another order that depends on it will block the delete."
        confirmSheet.confirmText = "Delete order"
        confirmSheet.destructive = true
        confirmSheet.action = function() {
            var problem = bridge.deleteOrder(name)
            if (problem !== "") bridge.toast(problem, "error")
        }
        confirmSheet.open()
    }

    function openPrompt(mode) {
        if (!bridge.hasSelection || (bridge.selected.agentId || "") === "") {
            bridge.toast("Select an agent with a conversation first.", "warning")
            return
        }
        promptSheet.mode = mode
        promptSheet.open()
    }

    function askDelete() {
        if (bridge.hasSelection) bridge.prepareDelete()
    }

    function askRebuild() {
        confirmSheet.title = "Rebuild base image"
        confirmSheet.message = "A fresh sandbox runs the base script, then replaces the saved snapshot once it is ready. This can take minutes."
        confirmSheet.confirmText = "Build"
        confirmSheet.destructive = false
        confirmSheet.action = function() { bridge.rebuildBase() }
        confirmSheet.open()
    }

    function askDeleteSnapshot(name) {
        confirmSheet.title = "Delete snapshot"
        confirmSheet.message = "Delete the saved snapshot " + name + " for good? New agents can no longer start from it."
        confirmSheet.confirmText = "Delete snapshot"
        confirmSheet.destructive = true
        confirmSheet.action = function() { bridge.deleteSnapshot(name) }
        confirmSheet.open()
    }

    // The native menu bar is built in Python (menu.py) and sends commands here.

    function menuAction(kind, arg) {
        if (anySheetOpen() && kind !== "about") return
        switch (kind) {
        case "new":      bridge.beginNewAgent(""); break
        case "snapshots": snapshotsSheet.open(); break
        case "rebuild":  window.askRebuild(); break
        case "prompt":   window.openPrompt(arg || "prompt"); break
        case "steer":    window.openPrompt("steer"); break
        case "delete":   window.askDelete(); break
        case "palette":  palette.open(); break
        case "commands": palette.openCommands(); break
        case "search":   sidebar.focusSearch(); break
        case "tab":      detail.showTab(arg || "conversation"); break
        case "console":  detail.openConsole(); break
        case "about":    aboutSheet.open(); break
        case "settings": settingsSheet.open(); break
        case "orders":   ordersSheet.open(); break
        case "harbor":
            bridge.clearSearch()
            window.viewMode = "harbor"
            Qt.callLater(function() { harborView.forceActiveFocus() })
            break
        case "agents":
            if (bridge.harborBoats.length > 0) {
                window.viewMode = "agents"
                Qt.callLater(window.restoreFocus)
            } else {
                window.viewMode = "harbor"
            }
            break
        }
    }

    onClosing: detail.shutdownConsole()

    Row {
        anchors.fill: parent
        visible: window.viewMode === "agents"

        Sidebar {
            id: sidebar
            width: window.sidebarWidth
            height: parent.height
            onNewAgentRequested: bridge.beginNewAgent("")
            onSettingsRequested: settingsSheet.open()
            onOrdersRequested: ordersSheet.open()
            onHarborRequested: {
                bridge.clearSearch()
                window.viewMode = "harbor"
                Qt.callLater(function() { harborView.forceActiveFocus() })
            }
        }

        Item {
            id: splitter
            width: 7
            height: parent.height

            Rectangle {
                width: 1
                height: parent.height
                anchors.horizontalCenter: parent.horizontalCenter
                color: splitMouse.containsMouse || splitMouse.pressed ? theme.accent : theme.border
                Behavior on color { ColorAnimation { duration: 100 } }
            }

            MouseArea {
                id: splitMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.SplitHCursor
                onPositionChanged: {
                    if (!pressed) return
                    var at = mapToItem(window.contentItem, mouse.x, 0).x
                    window.sidebarWidth = Math.max(250, Math.min(440, at))
                }
            }
        }

        DetailPane {
            id: detail
            width: parent.width - sidebar.width - splitter.width
            height: parent.height
            onPromptRequested: function(mode) { window.openPrompt(mode) }
            onDeleteRequested: window.askDelete()
            onNewAgentRequested: bridge.beginNewAgent("")
        }
    }

    HarborView {
        anchors.fill: parent
        visible: window.viewMode === "harbor"
        onAgentsRequested: {
            if (bridge.harborBoats.length > 0) {
                window.viewMode = "agents"
                Qt.callLater(window.restoreFocus)
            } else {
                window.viewMode = "harbor"
            }
        }
        onNewAgentRequested: bridge.beginNewAgent("")
        onPromptRequested: function(mode) { window.openPrompt(mode) }
        onDeleteRequested: function(boxId) {
            bridge.selectAgent(boxId)
            window.askDelete()
        }
        onOpenAgentRequested: function(boxId, tab) {
            bridge.clearSearch()
            bridge.selectAgent(boxId)
            window.viewMode = "agents"
            if (tab === "console") detail.openConsole()
            else detail.showTab(tab || "conversation")
            Qt.callLater(window.restoreFocus)
        }
    }

    ToastLayer {}
    // The native menu bar is macOS-only; these keep the shortcuts on other platforms.

    Shortcut { sequence: "Ctrl+N"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("new") }
    Shortcut { sequence: "Ctrl+Shift+S"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("snapshots") }
    Shortcut { sequence: "Ctrl+R"; enabled: Qt.platform.os !== "osx"; onActivated: bridge.refresh() }
    Shortcut { sequence: "Ctrl+Return"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("prompt") }
    Shortcut { sequence: "Ctrl+Alt+Return"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("steer") }
    Shortcut { sequence: "Ctrl+."; enabled: Qt.platform.os !== "osx"; onActivated: bridge.interruptSelected() }
    Shortcut { sequence: "Ctrl+T"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("console") }
    Shortcut { sequence: "Ctrl+Backspace"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("delete") }
    Shortcut { sequence: "Ctrl+1"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("tab", "conversation") }
    Shortcut { sequence: "Ctrl+2"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("tab", "artifacts") }
    Shortcut { sequence: "Ctrl+3"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("tab", "console") }
    Shortcut { sequence: "Ctrl+F"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("search") }
    Shortcut { sequence: "Ctrl+K"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("palette") }
    Shortcut { sequence: "Ctrl+P"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("commands") }
    Shortcut { sequence: "Ctrl+,"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("settings") }
    Shortcut { sequence: "Ctrl+L"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("orders") }
    Shortcut { sequence: "Ctrl+Shift+H"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("harbor") }
    Shortcut { sequence: "Ctrl+Shift+A"; enabled: Qt.platform.os !== "osx"; onActivated: window.menuAction("agents") }


    NewAgentSheet { id: newSheet; onClosed: Qt.callLater(window.restoreFocus) }
    PromptSheet { id: promptSheet; onClosed: Qt.callLater(window.restoreFocus) }
    ConfirmSheet { id: confirmSheet; onClosed: Qt.callLater(window.restoreFocus) }
    UrlSheet { id: urlSheet; onClosed: Qt.callLater(window.restoreFocus) }
    SettingsSheet { id: settingsSheet; onClosed: Qt.callLater(window.restoreFocus) }
    OrdersSheet {
        id: ordersSheet
        onClosed: Qt.callLater(window.restoreFocus)
        onNewOrderRequested: window.openOrderEditor("")
        onEditOrderRequested: function(name) { window.openOrderEditor(name) }
        onDeleteOrderRequested: function(name) { window.askDeleteOrder(name) }
    }
    OrderEditorSheet { id: orderEditor; onClosed: Qt.callLater(window.restoreFocus) }
    SnapshotsSheet {
        id: snapshotsSheet
        onClosed: Qt.callLater(window.restoreFocus)
        onDeleteRequested: function(name) { snapshotsSheet.close(); window.askDeleteSnapshot(name) }
        onNewAgentRequested: function(name) { snapshotsSheet.close(); bridge.beginNewAgent(name) }
        onRebuildRequested: window.askRebuild()
    }
    Sheet {
        id: aboutSheet
        objectName: "aboutSheet"
        onClosed: Qt.callLater(window.restoreFocus)
        title: "Harbor"
        message: "A desktop window over Boat sandboxes and the agents that run in them. Each agent gets exactly one sandbox, made when it starts and deleted when you close it."
        confirmText: "Done"
        cancelText: ""
        onConfirmed: aboutSheet.close()

        Column {
            width: parent.width
            spacing: 10
            Text {
                text: "Version " + bridge.version
                color: theme.dim
                font.family: theme.mono
                font.pixelSize: 11
            }
            Text {
                width: parent.width
                text: "Config: " + bridge.configPath + "\nLogs:   " + bridge.logsPath
                color: theme.muted
                font.family: theme.mono
                font.pixelSize: 10
                wrapMode: Text.Wrap
            }
            Row {
                spacing: 10
                HarborButton { text: "Open config"; onClicked: bridge.openConfig() }
                HarborButton { text: "Open logs"; onClicked: bridge.openLogs() }
            }
        }
    }
    PaletteSheet {
        id: palette
        onClosed: {
            palette.commandsMode = false
            Qt.callLater(window.restoreFocus)
        }
        onPromptRequested: function(mode) { window.openPrompt(mode) }
        onDeleteRequested: window.askDelete()
        onSnapshotsRequested: snapshotsSheet.open()
        onRebuildRequested: window.askRebuild()
        onOrdersRequested: ordersSheet.open()
        onSettingsRequested: settingsSheet.open()
        onHarborRequested: {
            bridge.clearSearch()
            window.viewMode = "harbor"
            Qt.callLater(function() { harborView.forceActiveFocus() })
        }
        onAgentsRequested: {
            if (bridge.harborBoats.length > 0) {
                window.viewMode = "agents"
                Qt.callLater(window.restoreFocus)
            } else {
                window.viewMode = "harbor"
            }
        }
        onTabRequested: function(tab) { detail.showTab(tab) }
        onAgentRequested: function(boxId) {
            bridge.selectAgent(boxId)
            detail.showTab("conversation")
        }
    }

    Connections {
        target: bridge
        function onNewAgentRequested(snapshot) {
            newSheet.snapshotOverride = snapshot
            newSheet.open()
        }
        function onDeleteReady(question) {
            confirmSheet.title = "Delete agent"
            confirmSheet.message = question
            confirmSheet.confirmText = "Delete sandbox"
            confirmSheet.destructive = true
            confirmSheet.action = function() { bridge.deleteSelected() }
            confirmSheet.open()
        }
        function onUatReady(title, url) {
            urlSheet.title = title
            urlSheet.url = url
            urlSheet.open()
        }
        function onAgentStarted() {
            detail.showTab("conversation")
        }
        function onMenuCommand(kind, arg) {
            window.menuAction(kind, arg)
        }
        function onAgentsChanged() {
            if (!bridge.fleetLoaded) return
            if (bridge.harborBoats.length === 0) {
                if (window.viewMode !== "harbor") {
                    window.viewMode = "harbor"
                    Qt.callLater(function() { harborView.forceActiveFocus() })
                }
                return
            }
            if (!window.focusedOnce) {
                window.focusedOnce = true
                if (window.viewMode === "agents") Qt.callLater(sidebar.focusList)
            }
        }
    }
}
