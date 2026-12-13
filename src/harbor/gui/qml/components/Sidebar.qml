import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    color: theme.sidebar
    clip: true
    signal newAgentRequested()

    function focusSearch() {
        search.forceActiveFocus()
        search.selectAll()
    }

    Rectangle {
        width: 320
        height: 320
        radius: 160
        x: -130
        y: -150
        color: theme.violet
        opacity: 0.10
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        anchors.topMargin: 18
        anchors.bottomMargin: 14
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            spacing: 9

            Image {
                source: "../../assets/harbor.svg"
                sourceSize.width: 26
                sourceSize.height: 26
                Layout.preferredWidth: 26
                Layout.preferredHeight: 26
            }

            Text {
                text: "HARBOR"
                color: theme.text
                font.family: theme.mono
                font.pixelSize: 12
                font.weight: Font.DemiBold
                font.letterSpacing: 2.2
            }

            Item { Layout.fillWidth: true }

            Row {
                spacing: 5
                visible: bridge.liveOn
                Rectangle {
                    width: 5; height: 5; radius: 3
                    color: theme.yellow
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: "live"
                    color: theme.muted
                    font.pixelSize: 9
                    font.family: theme.mono
                }
            }
        }

        Text {
            Layout.fillWidth: true
            text: bridge.summary
            color: theme.muted
            font.pixelSize: 11
            elide: Text.ElideRight
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 34
            radius: 8
            color: theme.surface
            border.width: 1
            border.color: search.activeFocus ? theme.accent : theme.border
            Behavior on border.color { ColorAnimation { duration: 120 } }

            Text {
                anchors.left: parent.left
                anchors.leftMargin: 11
                anchors.verticalCenter: parent.verticalCenter
                text: "⌕"
                color: theme.muted
                font.pixelSize: 15
            }

            TextField {
                id: search
                anchors.fill: parent
                leftPadding: 32
                rightPadding: 40
                background: null
                placeholderText: "Search agents"
                color: theme.text
                font.pixelSize: 12
                selectByMouse: true
                palette.placeholderText: theme.muted
                palette.text: theme.text
                palette.highlight: theme.accent
                palette.highlightedText: theme.white
                onTextChanged: bridge.setSearch(text)
                Keys.onEscapePressed: { text = ""; bridge.clearSearch() }
                Keys.onDownPressed: {
                    if (list.count > 0) {
                        list.forceActiveFocus()
                        list.currentIndex = Math.max(0, list.currentIndex)
                    }
                }
            }

            Text {
                visible: search.text === "" && !search.activeFocus
                anchors.right: parent.right
                anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                text: "⌘F"
                color: theme.muted
                font.pixelSize: 9
                font.family: theme.mono
            }

            Text {
                visible: search.text !== ""
                anchors.right: parent.right
                anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                text: "✕"
                color: theme.muted
                font.pixelSize: 11
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -5
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { search.text = ""; bridge.clearSearch() }
                }
            }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 2
            model: bridge.agentsModel
            delegate: AgentRow {}
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            boundsBehavior: Flickable.StopAtBounds
            activeFocusOnTab: true

            Keys.onUpPressed: {
                currentIndex = Math.max(0, currentIndex - 1)
                if (currentItem) bridge.selectAgent(currentItem.boxId)
            }
            Keys.onDownPressed: {
                currentIndex = Math.min(count - 1, currentIndex + 1)
                if (currentItem) bridge.selectAgent(currentItem.boxId)
            }
            Keys.onReturnPressed: if (currentItem) bridge.selectAgent(currentItem.boxId)

            Connections {
                target: bridge
                function onSelectedChanged() {
                    var i = bridge.agentIndex(bridge.selectedId)
                    if (i >= 0) list.currentIndex = i
                }
                function onAgentsChanged() {
                    var i = bridge.agentIndex(bridge.selectedId)
                    if (i >= 0) list.currentIndex = i
                }
            }

            Text {
                anchors.centerIn: parent
                width: parent.width - 30
                horizontalAlignment: Text.AlignHCenter
                visible: list.count === 0
                text: bridge.search !== "" ? "No agents match." : "No agents yet.\nStart one with ⌘N."
                color: theme.muted
                font.pixelSize: 11
                lineHeight: 1.4
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            radius: 9
            gradient: Gradient {
                GradientStop { position: 0; color: theme.blue }
                GradientStop { position: 1; color: theme.purple }
            }
            scale: newMouse.pressed ? 0.985 : 1
            Behavior on scale { NumberAnimation { duration: 80 } }

            Row {
                anchors.centerIn: parent
                spacing: 8
                Text {
                    text: "＋"
                    color: theme.white
                    font.pixelSize: 14
                }
                Text {
                    text: "New agent"
                    color: theme.white
                    font.pixelSize: 12
                    font.weight: Font.DemiBold
                }
                Text {
                    text: "⌘N"
                    color: Qt.rgba(1, 1, 1, 0.68)
                    font.pixelSize: 9
                    font.family: theme.mono
                }
            }

            MouseArea {
                id: newMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.newAgentRequested()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Text {
                text: "v" + bridge.version
                color: theme.muted
                font.pixelSize: 9
                font.family: theme.mono
            }
            Item { Layout.fillWidth: true }
            Text {
                text: "Boat"
                color: theme.muted
                font.pixelSize: 9
                font.family: theme.mono
            }
        }
    }
}
