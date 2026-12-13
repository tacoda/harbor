import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string text: ""
    property string glyph: ""
    property string icon: ""
    property bool primary: false
    property bool danger: false
    property bool small: false
    property string tooltip: ""
    signal clicked()

    implicitHeight: small ? 28 : 34
    implicitWidth: content.implicitWidth + (small ? 20 : 28)
    opacity: enabled ? 1 : 0.4
    scale: mouse.pressed ? 0.97 : 1

    Behavior on scale { NumberAnimation { duration: 80 } }

    Rectangle {
        id: chrome
        anchors.fill: parent
        radius: 8
        color: root.primary ? "transparent"
             : root.danger ? (mouse.containsMouse ? "#311724" : "transparent")
             : (mouse.containsMouse ? theme.surface3 : theme.surface2)
        border.width: root.primary ? 0 : 1
        border.color: root.danger ? "#5b2638" : theme.border
        gradient: root.primary ? primaryGradient : null
        Behavior on color { ColorAnimation { duration: 120 } }
    }

    Gradient {
        id: primaryGradient
        GradientStop { position: 0.0; color: theme.blue }
        GradientStop { position: 1.0; color: theme.purple }
    }

    Row {
        id: content
        anchors.centerIn: parent
        spacing: 6
        Icon {
            visible: root.icon !== ""
            name: root.icon
            size: root.small ? 14 : 16
            color: root.primary ? theme.white : root.danger ? theme.red : theme.text
        }
        Text {
            visible: root.glyph !== ""
            text: root.glyph
            color: root.primary ? theme.white : (root.danger ? theme.red : theme.dim)
            font.pixelSize: root.small ? 12 : 13
        }
        Text {
            visible: root.text !== ""
            text: root.text
            color: root.primary ? theme.white : (root.danger ? theme.red : theme.text)
            font.pixelSize: root.small ? 11 : 12
            font.weight: Font.Medium
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        enabled: root.enabled
        onClicked: root.clicked()
    }

    ToolTip.visible: mouse.containsMouse && root.tooltip !== ""
    ToolTip.text: root.tooltip
    ToolTip.delay: 500
}
