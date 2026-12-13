import QtQuick
import QtQuick.Controls
import "../components"

Sheet {
    id: sheet
    objectName: "urlSheet"
    property string url: ""
    title: "UAT"
    message: "The URL carries a token: anyone holding all of it can open the app. Share it only with your testers."
    confirmText: "Done"
    cancelText: ""

    onConfirmed: sheet.close()

    Column {
        width: parent.width
        spacing: 12

        Rectangle {
            width: parent.width
            height: 62
            radius: 7
            color: theme.surface2
            border.width: 1
            border.color: theme.border

            TextEdit {
                anchors.fill: parent
                anchors.margins: 10
                text: sheet.url
                readOnly: true
                selectByMouse: true
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                color: theme.text
                selectionColor: theme.accent
                selectedTextColor: theme.white
                font.family: theme.mono
                font.pixelSize: 11
            }
        }

        Row {
            spacing: 10
            HarborButton { text: "Copy URL"; icon: "copy"; onClicked: bridge.copyText(sheet.url) }
            HarborButton {
                text: "Open in browser"
                icon: "external-link"
                onClicked: Qt.openUrlExternally(sheet.url)
            }
        }
    }
}
