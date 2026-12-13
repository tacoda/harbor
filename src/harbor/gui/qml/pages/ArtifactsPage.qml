import QtQuick
import QtQuick.Controls
import "../components"

Item {
    id: root
    objectName: "artifactsPage"
    property int currentIndex: -1

    function kindTone(kind) {
        switch (kind) {
        case "diff":     return theme.purple
        case "file":     return theme.blue
        case "image":    return theme.yellow
        case "document": return theme.cyan
        default:         return theme.dim
        }
    }

    function kindLabel(kind) {
        switch (kind) {
        case "diff":     return "DIFF"
        case "file":     return "FILE"
        case "image":    return "IMAGE"
        case "document": return "DOC"
        default:         return kind.toUpperCase()
        }
    }

    Connections {
        target: bridge
        function onSelectedChanged() { root.currentIndex = -1 }
        function onArtifactsChanged() {
            if (bridge.artifacts.length > 0) root.currentIndex = 0
            else root.currentIndex = -1
        }
    }

    Rectangle {
        id: listPanel
        width: 286
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        color: theme.sidebar
        border.width: 0
        clip: true

        ListView {
            id: list
            anchors.fill: parent
            anchors.topMargin: 8
            anchors.bottomMargin: 8
            clip: true
            spacing: 1
            model: bridge.artifacts
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            delegate: Item {
                id: row
                required property var modelData
                required property int index

                width: list.width
                height: 46

                Rectangle {
                    anchors.fill: parent
                    anchors.leftMargin: 6
                    anchors.rightMargin: 6
                    radius: 7
                    color: root.currentIndex === row.index ? theme.selection
                         : rowMouse.containsMouse ? theme.hover : "transparent"
                }

                Rectangle {
                    width: 3
                    height: 22
                    radius: 2
                    x: 6
                    anchors.verticalCenter: parent.verticalCenter
                    color: root.kindTone(row.modelData.kind)
                    opacity: root.currentIndex === row.index ? 1 : 0.55
                }

                Column {
                    x: 20
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - 32
                    spacing: 3
                    Text {
                        text: root.kindLabel(row.modelData.kind)
                        color: root.kindTone(row.modelData.kind)
                        font.pixelSize: 8
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.8
                    }
                    Text {
                        text: row.modelData.title
                        color: root.currentIndex === row.index ? theme.white : theme.text
                        font.pixelSize: 11
                        elide: Text.ElideMiddle
                        width: parent.width
                    }
                }

                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        root.currentIndex = row.index
                        bridge.selectArtifact(row.index)
                    }
                    onDoubleClicked: bridge.openArtifact(row.index)
                }
            }
        }

        Rectangle {
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            width: 1
            color: theme.border
        }

        Text {
            anchors.centerIn: parent
            visible: list.count === 0
            width: parent.width - 40
            horizontalAlignment: Text.AlignHCenter
            text: "No artifacts yet.\nChanged files, images, and documents appear here."
            color: theme.muted
            font.pixelSize: 11
            lineHeight: 1.4
        }
    }

    Rectangle {
        id: viewerPanel
        anchors.left: listPanel.right
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        color: theme.bg

        Rectangle {
            id: viewerHeader
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 48
            color: theme.surface
            border.width: 0

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: theme.border
            }

            Text {
                id: viewerTitle
                anchors.left: parent.left
                anchors.leftMargin: 20
                anchors.right: viewerActions.left
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: bridge.artifact.title || "No artifact selected"
                color: theme.text
                font.pixelSize: 12
                font.weight: Font.DemiBold
                elide: Text.ElideMiddle
            }

            Row {
                id: viewerActions
                anchors.right: parent.right
                anchors.rightMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                visible: bridge.artifact.title !== undefined && bridge.artifact.title !== ""
                HarborButton {
                    text: "Open"
                    icon: "external-link"
                    small: true
                    visible: bridge.artifact.kind === "image" || bridge.artifact.kind === "document"
                    onClicked: bridge.openArtifact(root.currentIndex)
                }
                HarborButton {
                    text: "Copy"
                    icon: "copy"
                    small: true
                    onClicked: bridge.copyText(bridge.artifact.text || bridge.artifact.ref)
                }
                HarborButton {
                    text: "Save"
                    icon: "download"
                    small: true
                    onClicked: bridge.saveArtifact(root.currentIndex)
                    enabled: root.currentIndex >= 0
                }
            }
        }

        Text {
            anchors.centerIn: parent
            visible: !bridge.artifact.title
            text: "Select an artifact to look at it."
            color: theme.muted
            font.pixelSize: 12
        }

        Text {
            anchors.centerIn: parent
            visible: bridge.artifact.loading === true
            text: "Loading…"
            color: theme.dim
            font.pixelSize: 12
        }

        Image {
            visible: bridge.artifact.kind === "image" && !bridge.artifact.loading
            anchors.fill: parent
            anchors.topMargin: 48
            anchors.margins: 24
            source: bridge.artifact.image || ""
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            cache: false
        }

        Column {
            anchors.centerIn: parent
            width: Math.min(parent.width - 80, 420)
            spacing: 10
            visible: bridge.artifact.kind === "document" && (bridge.artifact.note || "") !== ""
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: bridge.artifact.title || "Document"
                color: theme.white
                font.pixelSize: 16
                font.weight: Font.DemiBold
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: bridge.artifact.note || ""
                color: theme.dim
                font.pixelSize: 12
                wrapMode: Text.Wrap
            }
            HarborButton {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Open document"
                primary: true
                onClicked: bridge.openArtifact(root.currentIndex)
            }
        }

        Flickable {
            id: flick
            visible: (bridge.artifact.title || "") !== "" && bridge.artifact.kind !== "image"
                     && (bridge.artifact.html || bridge.artifact.kind === "file"
                         || bridge.artifact.kind === "diff"
                         || (bridge.artifact.kind === "document" && bridge.artifact.html))
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: viewerHeader.bottom
            anchors.bottom: parent.bottom
            anchors.margins: 16
            clip: true
            contentWidth: Math.max(width, viewer.implicitWidth)
            contentHeight: viewer.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

            Text {
                id: viewer
                text: bridge.artifact.html || bridge.artifact.text || ""
                textFormat: bridge.artifact.html ? Text.RichText : Text.PlainText
                font.family: theme.mono
                font.pixelSize: 12
                color: theme.text
                wrapMode: Text.NoWrap
            }
        }
    }
}
