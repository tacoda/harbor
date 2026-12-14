import QtQuick

Item {
    id: root
    property string glyph: "✦"
    property string title: ""
    property string body: ""
    property string actionText: ""
    signal action()

    Column {
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 420)
        spacing: 10

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.glyph !== ""
            text: root.glyph
            color: theme.purple
            font.pixelSize: 34
            opacity: 0.9
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.title
            color: theme.white
            font.pixelSize: 17
            font.weight: Font.DemiBold
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: root.body
            color: theme.dim
            font.pixelSize: 12
            wrapMode: Text.Wrap
            lineHeight: 1.35
        }
        HarborButton {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.actionText !== ""
            text: root.actionText
            primary: true
            onClicked: root.action()
        }
    }
}
