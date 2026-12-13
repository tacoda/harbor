import QtQuick
import QtQuick.Controls
import "../components"

Sheet {
    id: sheet
    objectName: "snapshotsSheet"
    title: "Saved snapshots"
    message: "New agents can start from a saved snapshot, with your tools and MCP servers already installed."
    confirmText: "Close"
    cancelText: ""
    width: 780

    property string baseLine: ""

    signal deleteRequested(string name)
    signal newAgentRequested(string name)
    signal rebuildRequested()

    onOpened: bridge.loadSnapshots()
    onConfirmed: sheet.close()

    Connections {
        target: bridge
        function onBaseProgress(text) { sheet.baseLine = text }
    }

    Column {
        width: parent.width
        spacing: 10

        Row {
            width: parent.width
            spacing: 8
            Text {
                text: bridge.snapshotsLoading ? "Loading…" : bridge.snapshots.length + " saved"
                color: theme.muted
                font.pixelSize: 11
            }
            Item { width: parent.width - 220; height: 1 }
            HarborButton { text: "Refresh"; icon: "refresh-cw"; small: true; onClicked: bridge.loadSnapshots() }
            HarborButton { text: "Rebuild base image…"; icon: "refresh-cw"; small: true; onClicked: sheet.rebuildRequested() }
        }

        Rectangle {
            width: parent.width
            height: 330
            radius: 9
            color: theme.surface2
            border.width: 1
            border.color: theme.border
            clip: true

            ListView {
                id: list
                anchors.fill: parent
                anchors.margins: 6
                clip: true
                spacing: 2
                model: bridge.snapshots
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                delegate: Item {
                    id: row
                    required property var modelData
                    required property int index

                    width: list.width
                    height: 54

                    Rectangle {
                        anchors.fill: parent
                        radius: 7
                        color: rowMouse.containsMouse ? theme.surface3 : "transparent"
                    }

                    Column {
                        anchors.left: parent.left
                        anchors.leftMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 3
                        Text {
                            text: row.modelData.name
                            color: theme.text
                            font.family: theme.mono
                            font.pixelSize: 12
                            font.weight: Font.DemiBold
                        }
                        Text {
                            text: (row.modelData.size ? row.modelData.size + "  ·  " : "") +
                                  (row.modelData.age || "—") +
                                  (row.modelData.source ? "  ·  from " + row.modelData.source : "")
                            color: theme.muted
                            font.pixelSize: 9
                        }
                    }

                    StatusPill {
                        anchors.right: actions.left
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        compact: true
                        status: row.modelData.status === "ready" ? "done"
                              : row.modelData.status === "saving" ? "working" : "error"
                        label: row.modelData.status
                    }

                    Row {
                        id: actions
                        anchors.right: parent.right
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 6
                        HarborButton {
                            text: "New agent"
                            icon: "plus"
                            small: true
                            enabled: row.modelData.ready
                            onClicked: sheet.newAgentRequested(row.modelData.name)
                        }
                        HarborButton {
                            text: "Delete"
                            icon: "trash-2"
                            small: true
                            danger: true
                            onClicked: sheet.deleteRequested(row.modelData.name)
                        }
                    }

                    MouseArea {
                        id: rowMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.NoButton
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: list.count === 0 && !bridge.snapshotsLoading
                text: "No saved snapshots. `harbor base` builds the base image."
                color: theme.muted
                font.pixelSize: 11
            }
        }

        Rectangle {
            visible: bridge.baseBuilding || sheet.baseLine !== ""
            width: parent.width
            height: visible ? 34 : 0
            radius: 7
            color: theme.surface2
            border.width: 1
            border.color: theme.border

            Row {
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                spacing: 7
                Rectangle {
                    width: 6; height: 6; radius: 3
                    color: theme.yellow
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: sheet.baseLine || "Building the base image…"
                    color: theme.dim
                    font.pixelSize: 10
                    elide: Text.ElideRight
                    width: parent.parent.width - 60
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }
}
