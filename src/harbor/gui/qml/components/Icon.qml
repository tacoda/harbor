import QtQuick

Item {
    id: root
    property string name: ""
    property color color: theme.text
    property int size: 16

    implicitWidth: size
    implicitHeight: size

    Image {
        anchors.fill: parent
        source: root.name !== ""
                ? "image://icon/" + root.name + "?c=" + root.color.toString().slice(1) + "&s=" + root.size
                : ""
        sourceSize.width: root.size
        sourceSize.height: root.size
        fillMode: Image.PreserveAspectFit
        smooth: true
        cache: true
    }
}
