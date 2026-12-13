import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Item {
    id: root
    objectName: "conversationPage"
    property bool repliesOnly: true

    function copyText() {
        if (repliesOnly) return bridge.results.length > 0 ? bridge.results[0].text : ""
        return bridge.transcriptText()
    }

    Rectangle {
        id: switcher
        x: 24
        y: 10
        width: 300
        height: 30
        radius: 8
        color: theme.surface2
        border.width: 1
        border.color: theme.border

        Row {
            anchors.fill: parent
            anchors.margins: 2
            spacing: 2

            Item {
                width: (parent.width - 2) / 2
                height: parent.height
                Rectangle {
                    anchors.fill: parent
                    radius: 6
                    color: root.repliesOnly ? theme.selection : "transparent"
                    border.width: root.repliesOnly ? 1 : 0
                    border.color: theme.borderBright
                    Behavior on color { ColorAnimation { duration: 110 } }
                }
                Text {
                    anchors.centerIn: parent
                    text: "Replies  " + bridge.results.length
                    color: root.repliesOnly ? theme.white : theme.dim
                    font.pixelSize: 11
                    font.weight: root.repliesOnly ? Font.DemiBold : Font.Normal
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.repliesOnly = true
                }
            }

            Item {
                width: (parent.width - 2) / 2
                height: parent.height
                Rectangle {
                    anchors.fill: parent
                    radius: 6
                    color: !root.repliesOnly ? theme.selection : "transparent"
                    border.width: !root.repliesOnly ? 1 : 0
                    border.color: theme.borderBright
                    Behavior on color { ColorAnimation { duration: 110 } }
                }
                Text {
                    anchors.centerIn: parent
                    text: "Full transcript"
                    color: !root.repliesOnly ? theme.white : theme.dim
                    font.pixelSize: 11
                    font.weight: !root.repliesOnly ? Font.DemiBold : Font.Normal
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.repliesOnly = false
                }
            }
        }
    }

    StackLayout {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: 48
        anchors.bottom: parent.bottom
        currentIndex: root.repliesOnly ? 0 : 1

        ResultsPage {}
        TranscriptPage {}
    }
}
