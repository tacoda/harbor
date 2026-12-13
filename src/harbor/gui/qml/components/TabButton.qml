import QtQuick

Item {
    id: root
    property string text: ""
    property string icon: ""
    property bool active: false
    property int count: -1
    property bool live: false
    signal clicked()

    implicitHeight: 42
    implicitWidth: row.implicitWidth + 26

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 7
        Icon {
            visible: root.icon !== ""
            name: root.icon
            size: 14
            color: root.active ? theme.white : theme.dim
        }
        Text {
            text: root.text
            color: root.active ? theme.white : theme.dim
            font.pixelSize: 12
            font.weight: root.active ? Font.DemiBold : Font.Normal
            Behavior on color { ColorAnimation { duration: 120 } }
        }
        Rectangle {
            visible: root.count >= 0
            width: countText.implicitWidth + 10
            height: 16
            radius: 8
            color: root.active ? theme.surface3 : theme.surface
            anchors.verticalCenter: parent.verticalCenter
            Text {
                id: countText
                anchors.centerIn: parent
                text: root.count
                color: root.active ? theme.text : theme.muted
                font.pixelSize: 9
                font.family: theme.mono
            }
        }
        Rectangle {
            visible: root.live
            width: 6; height: 6; radius: 3
            color: theme.yellow
            anchors.verticalCenter: parent.verticalCenter
            SequentialAnimation on opacity {
                running: root.live
                loops: Animation.Infinite
                NumberAnimation { to: 0.3; duration: 700 }
                NumberAnimation { to: 1.0; duration: 700 }
            }
        }
    }

    Rectangle {
        height: 2
        width: root.active ? parent.width - 18 : 0
        radius: 1
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        gradient: Gradient {
            GradientStop { position: 0; color: theme.blue }
            GradientStop { position: 1; color: theme.purple }
        }
        Behavior on width { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
