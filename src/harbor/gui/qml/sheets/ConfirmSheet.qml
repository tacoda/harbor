import QtQuick
import "../components"

Sheet {
    id: sheet
    objectName: "confirmSheet"
    property var action: null
    confirmText: "Delete"
    destructive: true

    onConfirmed: {
        var run = sheet.action
        sheet.close()
        if (run) run()
    }
}
