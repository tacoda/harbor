import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Column {
    id: root
    property string label: ""
    property string placeholder: ""
    property alias text: field.text
    property alias field: field
    spacing: 4
    Layout.preferredWidth: 220
    Layout.minimumWidth: 140

    Text {
        text: root.label.toUpperCase()
        color: theme.muted
        font.pixelSize: 9
        font.family: theme.mono
        font.letterSpacing: 1.1
    }

    TextField {
        id: field
        width: parent.width
        height: 32
        placeholderText: root.placeholder
        color: field.readOnly ? theme.dim : theme.text
        font.pixelSize: 12
        leftPadding: 10
        selectByMouse: true
        palette.placeholderText: theme.muted
        palette.highlight: theme.accent
        palette.highlightedText: theme.white
        background: Rectangle {
            radius: 7
            color: theme.surface2
            border.width: 1
            border.color: field.activeFocus ? theme.accent : theme.border
        }
    }
}
