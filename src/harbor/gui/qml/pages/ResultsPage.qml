import QtQuick
import QtQuick.Controls
import "../components"

Item {
    id: root
    objectName: "resultsPage"

    ListView {
        id: list
        anchors.fill: parent
        anchors.topMargin: 16
        anchors.bottomMargin: 16
        clip: true
        spacing: 12
        model: bridge.results
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        boundsBehavior: Flickable.StopAtBounds
        cacheBuffer: 800
        onCountChanged: if (contentY < 1) positionViewAtBeginning()

        delegate: Rectangle {
            id: card
            required property var modelData
            required property int index

            width: ListView.view.width - 48
            x: 24
            height: column.implicitHeight + 24
            radius: 10
            color: theme.surface
            border.width: 1
            border.color: theme.border

            Column {
                id: column
                x: 16
                y: 12
                width: parent.width - 32
                spacing: 8

                Item {
                    width: parent.width
                    height: 18

                    Text {
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        text: card.modelData.time + (card.modelData.date ? "  ·  " + card.modelData.date : "")
                        color: theme.muted
                        font.family: theme.mono
                        font.pixelSize: 10
                    }

                    Row {
                        id: copy
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 4
                        Icon {
                            name: "copy"
                            size: 11
                            color: copyMouse.containsMouse ? theme.white : theme.muted
                        }
                        Text {
                            text: "Copy"
                            color: copyMouse.containsMouse ? theme.white : theme.muted
                            font.pixelSize: 10
                            opacity: copyMouse.containsMouse ? 1 : 0.75
                        }
                        MouseArea {
                            id: copyMouse
                            anchors.fill: parent
                            anchors.margins: -6
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: bridge.copyText(card.modelData.text)
                        }
                    }
                }

                TextEdit {
                    width: parent.width
                    height: contentHeight
                    text: card.modelData.text
                    readOnly: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    color: theme.text
                    selectionColor: theme.accent
                    selectedTextColor: theme.white
                    font.pixelSize: 13
                    leftPadding: 0
                    topPadding: 0
                    bottomPadding: 0
                }
            }
        }
    }

    EmptyState {
        anchors.fill: parent
        visible: list.count === 0
        glyph: "✧"
        title: "No replies yet"
        body: "Send it a prompt with ⌘↩ and the answer lands here, newest first."
        actionText: ""
    }
}
