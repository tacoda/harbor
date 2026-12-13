import QtQuick
import QtQuick.Controls
import "../components"

Popup {
    id: root
    property string title: ""
    property string message: ""
    property string confirmText: "Continue"
    property string cancelText: "Cancel"
    property bool destructive: false
    property string error: ""
    property bool confirmEnabled: true
    signal confirmed()
    signal cancelled()

    function cancel() {
        cancelled()
        close()
    }

    default property alias body: bodyColumn.data

    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: 540
    height: frame.implicitHeight + 48
    padding: 24
    background: Rectangle {
        color: theme.surface
        radius: 12
        border.width: 1
        border.color: theme.borderBright
    }

    Overlay.modal: Rectangle {
        color: "#04050a"
        opacity: 0.62
    }

    contentItem: Column {
        id: frame
        spacing: 16

        Text {
            width: parent.width
            text: root.title
            color: theme.white
            font.pixelSize: 18
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }

        Text {
            visible: root.message !== ""
            width: parent.width
            text: root.message
            color: theme.dim
            font.pixelSize: 12
            wrapMode: Text.Wrap
            lineHeight: 1.4
        }

        Column {
            id: bodyColumn
            width: parent.width
            spacing: 12
        }

        Text {
            visible: root.error !== ""
            width: parent.width
            text: root.error
            color: theme.red
            font.pixelSize: 11
            wrapMode: Text.Wrap
        }

        Item {
            width: parent.width
            height: 36

            Row {
                anchors.right: parent.right
                spacing: 10

                HarborButton {
                    visible: root.cancelText !== ""
                    text: root.cancelText
                    icon: "x"
                    onClicked: root.cancel()
                }
                HarborButton {
                    text: root.confirmText
                    icon: root.destructive ? "trash-2" : "check"
                    primary: !root.destructive
                    danger: root.destructive
                    enabled: root.confirmEnabled
                    onClicked: root.confirmed()
                }
            }
        }
    }

    onClosed: root.error = ""
}
