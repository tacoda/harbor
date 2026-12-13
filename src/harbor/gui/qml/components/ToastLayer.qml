import QtQuick

Item {
    id: root
    anchors.fill: parent
    z: 300
    visible: toasts.count > 0

    ListModel { id: toasts }

    function push(text, kind) {
        toasts.append({ "message": text, "kind": kind, "stamp": Date.now() + Math.random() })
        while (toasts.count > 4)
            toasts.remove(0)
    }

    Connections {
        target: bridge
        function onToast(text, kind) { root.push(text, kind) }
    }

    ListView {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 24
        width: Math.min(parent.width - 80, 520)
        height: Math.min(contentHeight, 280)
        spacing: 8
        model: toasts
        interactive: false
        add: Transition {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 }
            NumberAnimation { property: "y"; from: 8; duration: 160; easing.type: Easing.OutCubic }
        }
        remove: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 140 } }

        delegate: Rectangle {
            id: card
            required property int index
            required property string message
            required property string kind
            required property real stamp

            width: ListView.view.width
            height: Math.max(38, label.implicitHeight + 18)
            radius: 9
            color: kind === "error" ? "#2b1420" : theme.surface2
            border.width: 1
            border.color: kind === "error" ? "#5b2638"
                        : kind === "success" ? "#2c3560"
                        : kind === "warning" ? "#4a3c22"
                        : theme.border

            Rectangle {
                width: 3
                height: parent.height - 16
                radius: 2
                x: 8
                anchors.verticalCenter: parent.verticalCenter
                color: kind === "error" ? theme.red
                     : kind === "warning" ? theme.yellow
                     : kind === "success" ? theme.blue
                     : theme.purple
            }
            Text {
                id: label
                anchors.left: parent.left
                anchors.leftMargin: 20
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: card.message
                color: kind === "error" ? "#ffd9e1" : theme.text
                font.pixelSize: 12
                wrapMode: Text.Wrap
            }
            Timer {
                interval: 4600
                running: true
                onTriggered: {
                    for (var i = 0; i < toasts.count; i++) {
                        if (toasts.get(i).stamp === card.stamp) { toasts.remove(i); return }
                    }
                }
            }
        }
    }
}
