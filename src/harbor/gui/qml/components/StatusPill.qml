import QtQuick

Rectangle {
    id: root
    property string status: "empty"
    property string label: ""
    property bool compact: false

    function tone() {
        switch (status) {
        case "error":     return theme.red
        case "working":   return theme.blue
        case "needs-you": return theme.yellow
        case "building":  return theme.purple
        case "done":      return theme.white
        default:          return theme.muted
        }
    }

    implicitHeight: compact ? 19 : 22
    implicitWidth: row.implicitWidth + (compact ? 14 : 18)
    radius: height / 2
    color: Qt.rgba(tone().r, tone().g, tone().b, 0.13)
    border.width: 1
    border.color: Qt.rgba(tone().r, tone().g, tone().b, 0.28)

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 5
        Rectangle {
            width: compact ? 5 : 6
            height: width
            radius: width / 2
            color: root.tone()
            anchors.verticalCenter: parent.verticalCenter
            SequentialAnimation on opacity {
                running: root.status === "working"
                loops: Animation.Infinite
                NumberAnimation { to: 0.35; duration: 700 }
                NumberAnimation { to: 1.0; duration: 700 }
            }
        }
        Text {
            text: root.label.toUpperCase()
            color: root.tone()
            font.pixelSize: root.compact ? 9 : 10
            font.weight: Font.DemiBold
            font.letterSpacing: 0.7
        }
    }
}
