import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    required property int index
    required property string boxId
    required property string agentId
    required property string task
    required property string repo
    required property string harness
    required property string model
    required property string status
    required property string statusLabel
    required property bool running
    required property bool asks
    required property bool live
    required property bool stopSoon
    required property bool baseBuilding
    required property string sandbox
    required property string state
    required property string issue
    required property string age
    required property real cost

    readonly property bool selected: bridge.selectedId === boxId

    function tone() {
        switch (status) {
        case "error":     return theme.red
        case "working":   return theme.blue
        case "needs-you": return theme.yellow
        case "building":  return theme.purple
        case "done":      return theme.dim
        default:          return theme.muted
        }
    }

    width: ListView.view ? ListView.view.width : 280
    implicitHeight: 64

    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: 3
        anchors.rightMargin: 3
        radius: 8
        color: root.selected ? theme.selection
             : hover.containsMouse ? theme.hover : "transparent"
        border.width: root.selected ? 1 : 0
        border.color: Qt.rgba(theme.accent.r, theme.accent.g, theme.accent.b, 0.32)
        Behavior on color { ColorAnimation { duration: 120 } }
    }

    Rectangle {
        width: 3
        height: 34
        radius: 2
        x: 0
        anchors.verticalCenter: parent.verticalCenter
        color: root.tone()
        opacity: root.selected ? 1.0 : 0.55
        Behavior on opacity { NumberAnimation { duration: 120 } }
    }

    Item {
        anchors.fill: parent
        anchors.leftMargin: 15
        anchors.rightMargin: 12
        anchors.topMargin: 11
        anchors.bottomMargin: 10

        Item {
            id: topLine
            width: parent.width
            height: 18

            Text {
                anchors.left: parent.left
                anchors.right: stateRow.left
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                text: root.task
                color: root.selected ? theme.white : theme.text
                font.pixelSize: 13
                font.weight: Font.DemiBold
                elide: Text.ElideRight
                maximumLineCount: 1
            }

            Row {
                id: stateRow
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 5
                Rectangle {
                    width: 6; height: 6; radius: 3
                    color: root.tone()
                    anchors.verticalCenter: parent.verticalCenter
                    SequentialAnimation on opacity {
                        running: root.running
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.3; duration: 700 }
                        NumberAnimation { to: 1.0; duration: 700 }
                    }
                }
                Text {
                    text: root.statusLabel.toUpperCase()
                    color: root.tone()
                    font.pixelSize: 9
                    font.weight: Font.DemiBold
                    font.letterSpacing: 0.6
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }

        RowLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 15
            spacing: 6

            Text {
                text: root.harness
                color: theme.muted
                font.pixelSize: 10
                font.family: theme.mono
                Layout.alignment: Qt.AlignVCenter
            }
            Text {
                text: "·"
                color: theme.borderBright
                font.pixelSize: 10
                Layout.alignment: Qt.AlignVCenter
            }
            Text {
                text: root.issue !== "" ? root.issue : (root.repo || root.sandbox)
                color: root.issue !== "" ? Qt.rgba(theme.red.r, theme.red.g, theme.red.b, 0.85)
                                         : theme.muted
                font.pixelSize: 10
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.alignment: Qt.AlignVCenter
            }
            Text {
                visible: root.stopSoon
                text: "◷"
                color: theme.yellow
                font.pixelSize: 10
                Layout.alignment: Qt.AlignVCenter
            }
            Text {
                text: root.age
                color: theme.muted
                font.pixelSize: 9
                Layout.alignment: Qt.AlignVCenter
            }
        }
    }

    HoverHandler { id: hover }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: {
            bridge.selectAgent(root.boxId)
            if (ListView.view) ListView.view.forceActiveFocus()
        }
    }

    ToolTip.visible: hover.hovered && (root.issue !== "" || root.task.length > 34)
    ToolTip.text: root.issue !== "" ? root.issue : root.task
    Accessible.name: root.task
    Accessible.description: root.statusLabel
}
