import QtQuick
import QtQuick.Controls
import "../components"

Item {
    id: root
    objectName: "transcriptPage"
    property bool follow: true

    Rectangle {
        id: note
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: bridge.hasSelection && !bridge.selected.live ? 30 : 0
        visible: height > 0
        color: theme.surface
        Text {
            anchors.left: parent.left
            anchors.leftMargin: 24
            anchors.verticalCenter: parent.verticalCenter
            text: "Sandbox stopped — the history still reads. Prompt the agent to wake it."
            color: theme.muted
            font.pixelSize: 11
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.topMargin: note.height + 10
        anchors.bottomMargin: 16
        clip: true
        spacing: 8
        model: bridge.transcriptModel
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        boundsBehavior: Flickable.StopAtBounds
        cacheBuffer: 600

        onContentYChanged: follow = (contentY >= contentHeight - height - 50)
        onCountChanged: if (follow) Qt.callLater(positionViewAtEnd)

        delegate: Item {
            id: line
            required property string kind
            required property string text

            width: ListView.view.width
            height: body.implicitHeight + 12

            Rectangle {
                visible: kind === "error"
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                radius: 8
                color: "#2b1420"
                border.width: 1
                border.color: "#5b2638"
            }

            Column {
                id: body
                x: 24
                y: 6
                width: parent.width - 48
                spacing: 4

                Row {
                    visible: kind === "prompt" || kind === "steer"
                    spacing: 7

                    Rectangle {
                        height: 16
                        width: badge.implicitWidth + 12
                        radius: 5
                        color: kind === "prompt"
                               ? Qt.rgba(theme.blue.r, theme.blue.g, theme.blue.b, 0.16)
                               : Qt.rgba(theme.purple.r, theme.purple.g, theme.purple.b, 0.16)
                        Text {
                            id: badge
                            anchors.centerIn: parent
                            text: kind === "prompt" ? "YOU" : "STEER"
                            color: kind === "prompt" ? theme.blue : theme.purple
                            font.pixelSize: 9
                            font.weight: Font.DemiBold
                            font.letterSpacing: 0.7
                        }
                    }
                }

                Text {
                    width: parent.width
                    text: line.text
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    lineHeight: 1.35
                    color: line.kind === "error" ? "#ffd9e1"
                         : line.kind === "tool" ? theme.dim
                         : line.kind === "info" ? theme.muted
                         : theme.text
                    font.pixelSize: line.kind === "tool" ? 12
                                 : line.kind === "info" ? 10 : 13
                    font.family: line.kind === "tool" ? theme.mono : Qt.application.font.family
                }
            }
        }
    }

    EmptyState {
        anchors.fill: parent
        visible: list.count === 0
        glyph: "⌁"
        title: "No transcript yet"
        body: "This is everything the agent did: your prompts, its text, and one line per tool call."
    }
}
