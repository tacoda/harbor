import QtQuick

Rectangle {
    id: root
    property int markSize: 34
    implicitWidth: markSize
    implicitHeight: markSize
    radius: Math.round(markSize * 0.29)
    gradient: Gradient {
        GradientStop { position: 0.0; color: "#1c2238" }
        GradientStop { position: 1.0; color: "#0b0e18" }
    }
    border.width: 1
    border.color: theme.borderBright

    Image {
        anchors.centerIn: parent
        source: "../../assets/anchor.svg"
        sourceSize.width: Math.round(root.markSize * 0.65)
        sourceSize.height: Math.round(root.markSize * 0.65)
    }
}
