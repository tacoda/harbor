import QtQuick
import QtQuick.Controls
import "../components"

Sheet {
    id: sheet
    objectName: "promptSheet"
    property string mode: "prompt"
    title: mode === "steer" ? "Steer the running turn"
                                  : "Prompt " + (bridge.selected.sandbox || "agent")
    message: mode === "steer"
             ? "The agent reads this while it works and adjusts course."
             : "A follow-up prompt. A stopped sandbox wakes first; the reply lands in Results."
    confirmText: mode === "steer" ? "Steer" : "Send"
    width: 580
    confirmEnabled: editor.text.trim() !== ""

    onOpened: {
        editor.text = ""
        sheet.error = ""
        editor.forceActiveFocus()
    }

    onConfirmed: {
        var text = editor.text.trim()
        if (text === "") {
            sheet.error = "Write something first."
            return
        }
        if (sheet.mode === "steer") bridge.steerSelected(text)
        else bridge.promptSelected(text)
        sheet.close()
    }

    TextArea {
        id: editor
        width: parent.width
        height: 132
        placeholderText: "What do you want to tell it?"
        color: theme.text
        font.pixelSize: 13
        wrapMode: TextArea.Wrap
        leftPadding: 10
        topPadding: 9
        palette.placeholderText: theme.muted
        palette.highlight: theme.accent
        palette.highlightedText: theme.white
        background: Rectangle {
            radius: 7
            color: theme.surface2
            border.width: 1
            border.color: editor.activeFocus ? theme.accent : theme.border
        }
        Keys.onPressed: function(event) {
            if (event.key === Qt.Key_Return && (event.modifiers & Qt.ControlModifier)) {
                sheet.confirmed()
                event.accepted = true
            }
        }
    }

    Text {
        text: "⌘↩ sends  ·  Esc cancels"
        color: theme.muted
        font.pixelSize: 10
    }
}
