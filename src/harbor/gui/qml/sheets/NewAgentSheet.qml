import QtQuick
import QtQuick.Controls
import "../components"

Sheet {
    id: sheet
    objectName: "newAgentSheet"
    title: "New boat"
    message: "It gets its own sandbox: the repo is cloned at ~/name, the repo's setup runs, then the boat is launched."
    confirmText: "Launch boat"
    width: 620
    confirmEnabled: taskField.text.trim() !== "" && providerBox.currentIndex >= 0

    property string snapshotOverride: ""
    property var snapshotNames: ["None"]
    property var providerOptions: bridge.providerChoices
    property bool repoPicked: false

    function refreshSnapshots() {
        var names = ["None"]
        for (var i = 0; i < bridge.snapshots.length; i++) names.push(bridge.snapshots[i].name)
        snapshotNames = names
        var want = sheet.snapshotOverride || bridge.lastSnapshot
        var at = names.indexOf(want)
        snapshotBox.currentIndex = at >= 0 ? at : 0
    }

    function openRepoPopup() { repoBox.popup.open() }

    function reset() {
        repoPicked = false
        repoBox.editText = ""
        var choices = []
        for (var i = 0; i < bridge.providerChoices.length; i++) choices.push(bridge.providerChoices[i])
        var want = bridge.lastProvider || bridge.defaultProvider
        if (want !== "" && choices.indexOf(want) < 0) choices.unshift(want)
        providerOptions = choices
        providerBox.currentIndex = want !== "" && choices.indexOf(want) >= 0
                                  ? choices.indexOf(want) : (choices.length > 0 ? 0 : -1)
        modelField.text = ""
        taskField.text = ""
        sheet.error = ""
        refreshSnapshots()
    }

    onOpened: {
        bridge.reloadSettings()
        bridge.loadRepos()
        bridge.loadSnapshots()
        reset()
        repoBox.forceActiveFocus()
    }

    onConfirmed: {
        var repo = repoBox.editText !== "" ? repoBox.editText : (repoBox.currentIndex >= 0 ? repoBox.textAt(repoBox.currentIndex) : "")
        var provider = providerBox.currentText
        var snapshot = snapshotBox.currentIndex > 0 ? snapshotNames[snapshotBox.currentIndex] : ""
        var problem = bridge.startAgent(repo, provider, modelField.text, taskField.text, snapshot)
        if (problem !== "") {
            sheet.error = problem
        } else {
            sheet.snapshotOverride = ""
            sheet.close()
        }
    }

    Connections {
        target: bridge
        function onSnapshotsChanged() { if (sheet.opened) sheet.refreshSnapshots() }
        function onNewAgentFailed(message) { if (sheet.opened) sheet.error = message }
    }

    Column {
        width: parent.width
        spacing: 6
        Item {
            width: parent.width
            height: 14
            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: "REPOSITORY"
                color: theme.muted
                font.pixelSize: 9
                font.family: theme.mono
                font.letterSpacing: 1.1
            }
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: bridge.reposLoading ? "Loading…" : "Refresh"
                color: refreshMouse.containsMouse ? theme.text : theme.muted
                font.pixelSize: 9
                MouseArea {
                    id: refreshMouse
                    anchors.fill: parent
                    anchors.margins: -4
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: bridge.loadRepos()
                }
            }
        }
        ComboBox {
            id: repoBox
            objectName: "repoBox"
            width: parent.width
            height: 34
            editable: true
            currentIndex: -1
            model: bridge.repos
            onModelChanged: if (!sheet.repoPicked) currentIndex = -1
            font.pixelSize: 12
            palette.text: theme.text
            palette.buttonText: theme.text
            palette.base: theme.surface2
            palette.window: theme.surface2
            palette.highlight: theme.accent
            palette.highlightedText: theme.white
            background: Rectangle {
                radius: 7
                color: theme.surface2
                border.width: 1
                border.color: repoBox.activeFocus ? theme.accent : theme.border
            }
            onActivated: sheet.repoPicked = true
            indicator: Text {
                x: parent.width - width - 12
                y: (parent.height - height) / 2
                text: "⌄"
                color: theme.muted
                font.pixelSize: 12
            }
            contentItem: TextField {
                leftPadding: 10
                rightPadding: 28
                text: repoBox.editable ? repoBox.editText : ""
                color: theme.text
                font.pixelSize: 12
                selectByMouse: true
                placeholderText: bridge.reposLoading ? "Loading repos…" : "owner/name, or a GitHub URL (optional)"
                palette.placeholderText: theme.muted
                palette.highlight: theme.accent
                palette.highlightedText: theme.white
                background: null
                onTextEdited: {
                    repoBox.editText = text
                    sheet.repoPicked = true
                }
            }
            popup: Popup {
                y: repoBox.height + 4
                width: repoBox.width
                implicitHeight: Math.min(contentItem.implicitHeight + 8, 260)
                palette.window: theme.surface2
                palette.windowText: theme.text
                palette.highlight: theme.selection
                palette.highlightedText: theme.white
                background: Rectangle { color: theme.surface2; radius: 8; border.width: 1; border.color: theme.borderBright }
                contentItem: ListView {
                    clip: true
                    implicitHeight: contentHeight
                    model: repoBox.delegateModel
                    currentIndex: repoBox.highlightedIndex
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                }
            }
        }
        Text {
            visible: !bridge.reposLoading && bridge.repos.length === 0
            width: parent.width
            text: bridge.reposError !== ""
                  ? "Could not list repos. Type owner/name or a GitHub URL."
                  : "No repos found. Type owner/name or a GitHub URL."
            color: bridge.reposError !== "" ? theme.yellow : theme.muted
            font.pixelSize: 9
            wrapMode: Text.Wrap
        }
    }

    Column {
        width: parent.width
        spacing: 6
        Text { text: "PROVIDER"; color: theme.muted; font.pixelSize: 9; font.family: theme.mono; font.letterSpacing: 1.1 }
        ComboBox {
            id: providerBox
            objectName: "providerBox"
            width: parent.width
            height: 34
            editable: false
            currentIndex: -1
            model: sheet.providerOptions
            font.pixelSize: 12
            palette.text: theme.text
            palette.buttonText: theme.text
            palette.base: theme.surface2
            palette.window: theme.surface2
            palette.highlight: theme.accent
            palette.highlightedText: theme.white
            background: Rectangle {
                radius: 7
                color: theme.surface2
                border.width: 1
                border.color: providerBox.activeFocus ? theme.accent : theme.border
            }
            contentItem: Text {
                leftPadding: 10
                rightPadding: 28
                text: providerBox.displayText || "provider (required)"
                color: providerBox.currentIndex >= 0 ? theme.text : theme.muted
                font.pixelSize: 12
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            indicator: Text {
                x: parent.width - width - 12
                y: (parent.height - height) / 2
                text: "⌄"
                color: theme.muted
                font.pixelSize: 12
            }
            popup: Popup {
                y: providerBox.height + 4
                width: providerBox.width
                implicitHeight: Math.min(contentItem.implicitHeight + 8, 240)
                palette.window: theme.surface2
                palette.windowText: theme.text
                palette.highlight: theme.selection
                palette.highlightedText: theme.white
                background: Rectangle { color: theme.surface2; radius: 8; border.width: 1; border.color: theme.borderBright }
                contentItem: ListView {
                    clip: true
                    implicitHeight: contentHeight
                    model: providerBox.delegateModel
                    currentIndex: providerBox.highlightedIndex
                }
            }
        }
    }

    Column {
        width: parent.width
        spacing: 6
        Text { text: "MODEL"; color: theme.muted; font.pixelSize: 9; font.family: theme.mono; font.letterSpacing: 1.1 }
        TextField {
            id: modelField
            objectName: "modelField"
            width: parent.width
            height: 34
            placeholderText: "Boat harness default"
            color: theme.text
            font.pixelSize: 12
            leftPadding: 10
            palette.placeholderText: theme.muted
            palette.highlight: theme.accent
            palette.highlightedText: theme.white
            background: Rectangle {
                radius: 7
                color: theme.surface2
                border.width: 1
                border.color: modelField.activeFocus ? theme.accent : theme.border
            }
        }
        Text {
            width: parent.width
            text: "Leave blank to use the harness default in Boat."
            color: theme.muted
            font.pixelSize: 9
            wrapMode: Text.Wrap
        }
    }

    Column {
        width: parent.width
        spacing: 6
        Text { text: "SNAPSHOT"; color: theme.muted; font.pixelSize: 9; font.family: theme.mono; font.letterSpacing: 1.1 }
        ComboBox {
            id: snapshotBox
            objectName: "snapshotBox"
            width: parent.width
            height: 34
            model: sheet.snapshotNames
            font.pixelSize: 12
            palette.text: theme.text
            palette.buttonText: theme.text
            palette.base: theme.surface2
            palette.window: theme.surface2
            palette.highlight: theme.accent
            palette.highlightedText: theme.white
            background: Rectangle {
                radius: 7
                color: theme.surface2
                border.width: 1
                border.color: snapshotBox.activeFocus ? theme.accent : theme.border
            }
            contentItem: Text {
                leftPadding: 10
                text: snapshotBox.displayText
                color: theme.text
                font.pixelSize: 12
                verticalAlignment: Text.AlignVCenter
            }
            onActivated: sheet.repoPicked = true
            indicator: Text {
                x: parent.width - width - 12
                y: (parent.height - height) / 2
                text: "⌄"
                color: theme.muted
                font.pixelSize: 12
            }
            popup: Popup {
                y: snapshotBox.height + 4
                width: snapshotBox.width
                implicitHeight: Math.min(contentItem.implicitHeight + 8, 240)
                palette.window: theme.surface2
                palette.windowText: theme.text
                palette.highlight: theme.selection
                palette.highlightedText: theme.white
                background: Rectangle { color: theme.surface2; radius: 8; border.width: 1; border.color: theme.borderBright }
                contentItem: ListView {
                    clip: true
                    implicitHeight: contentHeight
                    model: snapshotBox.delegateModel
                    currentIndex: snapshotBox.highlightedIndex
                }
            }
        }
    }

    Column {
        width: parent.width
        spacing: 6
        Text { text: "TASK"; color: theme.muted; font.pixelSize: 9; font.family: theme.mono; font.letterSpacing: 1.1 }
        TextArea {
            id: taskField
            objectName: "taskField"
            width: parent.width
            height: 104
            placeholderText: "What should the boat do?"
            color: theme.text
            font.pixelSize: 13
            wrapMode: TextArea.Wrap
            leftPadding: 10
            topPadding: 9
            palette.placeholderText: theme.muted
            palette.highlight: theme.accent
            palette.highlightedText: theme.white
            background: Rectangle {
                radius: 7
                color: theme.surface2
                border.width: 1
                border.color: taskField.activeFocus ? theme.accent : theme.border
            }
            Keys.onPressed: function(event) {
                if (event.key === Qt.Key_Return && (event.modifiers & Qt.ControlModifier)) {
                    sheet.confirmed()
                    event.accepted = true
                }
            }
        }
    }
}
