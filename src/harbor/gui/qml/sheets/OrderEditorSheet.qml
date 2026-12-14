import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Sheet {
    id: sheet
    objectName: "orderEditorSheet"
    property var orderData: ({})
    property bool editing: false
    property var selectedDeps: []
    property var providerOptions: bridge.providerChoices
    property string scheduleMode: "none"
    title: editing ? "Edit order" : "New order"
    message: "Each order launches its own boat: an agent and a fresh sandbox. A dependency means this order waits for that order's turn to finish."
    confirmText: editing ? "Save order" : "Add order"
    width: 760

    function modeIndex() {
        if (orderData.every) return 1
        if (orderData.at) return 2
        return 0
    }

    function load() {
        nameField.text = orderData.name || ""
        promptField.text = orderData.prompt || ""
        var choices = []
        for (var i = 0; i < bridge.providerChoices.length; i++) choices.push(bridge.providerChoices[i])
        var want = orderData.provider || bridge.defaultProvider || bridge.lastProvider
        if (want !== "" && choices.indexOf(want) < 0) choices.unshift(want)
        providerOptions = choices
        providerBox.currentIndex = want !== "" && choices.indexOf(want) >= 0
                                  ? choices.indexOf(want) : (choices.length > 0 ? 0 : -1)
        repoField.text = orderData.repo || ""
        modelField.text = orderData.model || ""
        snapshotField.text = orderData.snapshot || ""
        enabledSwitch.checked = orderData.enabled !== false
        everyField.text = orderData.every || ""
        atField.text = orderData.at || ""
        daysField.text = (orderData.days || []).join(", ")
        scheduleMode = orderData.every ? "every" : orderData.at ? "at" : "none"
        modeBox.currentIndex = modeIndex()
        selectedDeps = (orderData.depends_on || []).slice()
        sheet.error = ""
    }

    onOpened: load()
    onConfirmed: {
        if (sheet.scheduleMode === "every" && everyField.text.trim() === "") {
            sheet.error = "Write the interval, for example 24h."
            return
        }
        if (sheet.scheduleMode === "at" && atField.text.trim() === "") {
            sheet.error = "Write the time, for example 09:00."
            return
        }
        var problem = bridge.saveOrder({
            "name": nameField.text,
            "prompt": promptField.text,
            "provider": providerBox.currentText,
            "repo": repoField.text,
            "model": modelField.text,
            "snapshot": snapshotField.text,
            "enabled": enabledSwitch.checked,
            "depends_on": selectedDeps,
            "every": scheduleMode === "every" ? everyField.text : "",
            "at": scheduleMode === "at" ? atField.text : "",
            "days": scheduleMode === "at" ? daysField.text : ""
        })
        if (problem !== "") sheet.error = problem
        else sheet.close()
    }

    Flickable {
        width: parent.width
        height: Math.max(300, Math.min(540, (Overlay.overlay ? Overlay.overlay.height : 800) - 300))
        contentWidth: width
        contentHeight: form.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
            id: form
            width: parent.width
            spacing: 12

            RowLayout {
                width: parent.width
                spacing: 12
                SettingsField {
                    id: nameField
                    Layout.fillWidth: true
                    label: "Name"
                    placeholder: "docs, review, release"
                    field.readOnly: sheet.editing
                }
                Column {
                    Layout.preferredWidth: 150
                    spacing: 4
                    Text {
                        text: "ENABLED"
                        color: theme.muted
                        font.pixelSize: 9
                        font.family: theme.mono
                        font.letterSpacing: 1.1
                    }
                    Switch {
                        id: enabledSwitch
                        font.pixelSize: 10
                        palette.window: theme.surface
                        palette.windowText: theme.text
                        palette.buttonText: theme.text
                        palette.highlight: theme.accent
                        palette.highlightedText: theme.white
                    }
                }
            }

            Column {
                width: parent.width
                spacing: 4
                Text {
                    text: "PROMPT"
                    color: theme.muted
                    font.pixelSize: 9
                    font.family: theme.mono
                    font.letterSpacing: 1.1
                }
                TextArea {
                    id: promptField
                    width: parent.width
                    height: 84
                    placeholderText: "What should this boat do?"
                    color: theme.text
                    font.pixelSize: 12
                    wrapMode: TextArea.Wrap
                    leftPadding: 9
                    topPadding: 7
                    palette.placeholderText: theme.muted
                    palette.highlight: theme.accent
                    palette.highlightedText: theme.white
                    background: Rectangle {
                        radius: 7
                        color: theme.surface2
                        border.width: 1
                        border.color: promptField.activeFocus ? theme.accent : theme.border
                    }
                }
            }

            RowLayout {
                width: parent.width
                spacing: 12
                Column {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 220
                    spacing: 4
                    Text {
                        text: "PROVIDER"
                        color: theme.muted
                        font.pixelSize: 9
                        font.family: theme.mono
                        font.letterSpacing: 1.1
                    }
                    ComboBox {
                        id: providerBox
                        objectName: "orderProviderBox"
                        width: parent.width
                        height: 32
                        editable: false
                        currentIndex: -1
                        model: sheet.providerOptions
                        font.pixelSize: 12
                        palette.text: theme.text
                        palette.buttonText: theme.text
                        palette.base: theme.surface2
                        palette.window: theme.surface2
                        palette.highlight: theme.accent
                        palette.highlightedText: theme.white
                        background: Rectangle {
                            radius: 7
                            color: theme.surface2
                            border.width: 1
                            border.color: providerBox.activeFocus ? theme.accent : theme.border
                        }
                        contentItem: Text {
                            leftPadding: 10
                            rightPadding: 28
                            text: providerBox.displayText || "provider (required)"
                            color: providerBox.currentIndex >= 0 ? theme.text : theme.muted
                            font.pixelSize: 12
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        indicator: Text {
                            x: parent.width - width - 12
                            y: (parent.height - height) / 2
                            text: "⌄"
                            color: theme.muted
                            font.pixelSize: 12
                        }
                        popup: Popup {
                            y: providerBox.height + 4
                            width: providerBox.width
                            implicitHeight: Math.min(contentItem.implicitHeight + 8, 220)
                            palette.window: theme.surface2
                            palette.windowText: theme.text
                            palette.highlight: theme.selection
                            palette.highlightedText: theme.white
                            background: Rectangle { color: theme.surface2; radius: 8; border.width: 1; border.color: theme.borderBright }
                            contentItem: ListView {
                                clip: true
                                implicitHeight: contentHeight
                                model: providerBox.delegateModel
                                currentIndex: providerBox.highlightedIndex
                            }
                        }
                    }
                }
                SettingsField {
                    id: repoField
                    Layout.fillWidth: true
                    label: "Repo"
                    placeholder: "owner/name (optional)"
                }
            }

            RowLayout {
                width: parent.width
                spacing: 12
                SettingsField {
                    id: modelField
                    Layout.fillWidth: true
                    label: "Model"
                    placeholder: "Boat harness default"
                }
                SettingsField {
                    id: snapshotField
                    Layout.fillWidth: true
                    label: "Snapshot"
                    placeholder: "base (blank: start empty)"
                }
            }
            Text {
                width: parent.width
                text: "Leave model blank to use the harness default in Boat."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            Text {
                text: "SCHEDULE"
                color: theme.purple
                font.pixelSize: 9
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            RowLayout {
                width: parent.width
                spacing: 10
                ComboBox {
                    id: modeBox
                    Layout.preferredWidth: 150
                    height: 30
                    model: ["No schedule", "Every", "Daily at"]
                    font.pixelSize: 11
                    currentIndex: 0
                    palette.window: theme.surface2
                    palette.windowText: theme.text
                    palette.buttonText: theme.text
                    palette.base: theme.surface2
                    palette.highlight: theme.accent
                    palette.highlightedText: theme.white
                    background: Rectangle { color: theme.surface2; radius: 6; border.width: 1; border.color: theme.border }
                    onActivated: {
                        sheet.scheduleMode = currentIndex === 1 ? "every" : currentIndex === 2 ? "at" : "none"
                    }
                }
                TextField {
                    id: everyField
                    visible: sheet.scheduleMode === "every"
                    Layout.fillWidth: true
                    height: 30
                    placeholderText: "every 24h"
                    color: theme.text
                    font.pixelSize: 11
                    leftPadding: 8
                    palette.placeholderText: theme.muted
                    background: Rectangle { color: theme.surface2; radius: 6; border.width: 1; border.color: theme.border }
                }
                TextField {
                    id: atField
                    visible: sheet.scheduleMode === "at"
                    Layout.preferredWidth: 110
                    height: 30
                    placeholderText: "09:00"
                    color: theme.text
                    font.pixelSize: 11
                    leftPadding: 8
                    palette.placeholderText: theme.muted
                    background: Rectangle { color: theme.surface2; radius: 6; border.width: 1; border.color: theme.border }
                }
                TextField {
                    id: daysField
                    visible: sheet.scheduleMode === "at"
                    Layout.fillWidth: true
                    height: 30
                    placeholderText: "mon, wed (blank: every day)"
                    color: theme.text
                    font.pixelSize: 11
                    leftPadding: 8
                    palette.placeholderText: theme.muted
                    background: Rectangle { color: theme.surface2; radius: 6; border.width: 1; border.color: theme.border }
                }
            }
            Text {
                width: parent.width
                text: "Leave it on No schedule to run this order only when you press Run or Run all."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            Text {
                text: "DEPENDS ON"
                color: theme.purple
                font.pixelSize: 9
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            Flow {
                width: parent.width
                spacing: 4
                Repeater {
                    model: bridge.orders
                    delegate: CheckBox {
                        required property var modelData
                        visible: !sheet.editing || modelData.name !== sheet.orderData.name
                        text: modelData.name
                        font.pixelSize: 11
                        checked: sheet.selectedDeps.indexOf(modelData.name) >= 0
                        palette.window: theme.surface
                        palette.windowText: theme.text
                        palette.buttonText: theme.text
                        palette.highlight: theme.accent
                        palette.highlightedText: theme.white
                        onToggled: {
                            var kept = sheet.selectedDeps.slice()
                            var at = kept.indexOf(modelData.name)
                            if (checked && at < 0) kept.push(modelData.name)
                            if (!checked && at >= 0) kept.splice(at, 1)
                            sheet.selectedDeps = kept
                        }
                    }
                }
            }
            Text {
                visible: bridge.orders.length <= (sheet.editing ? 1 : 0)
                width: parent.width
                text: "No other orders yet."
                color: theme.muted
                font.pixelSize: 9
            }
            Text {
                width: parent.width
                text: "This order starts only after every checked order has finished its turn."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }
        }
    }
}
