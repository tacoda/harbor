import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Sheet {
    id: sheet
    objectName: "ordersSheet"
    title: "Orders"
    message: "Each order launches its own boat: an agent and a fresh sandbox. Run one, run the whole list, or schedule them. Dependencies wait for the order they rely on to finish."
    confirmText: "Close"
    cancelText: ""
    width: 940

    property string logLine: ""

    signal newOrderRequested()
    signal editOrderRequested(string name)
    signal deleteOrderRequested(string name)

    function loadSchedule() {
        var form = bridge.orderListForm
        listEvery.text = form.every || ""
        listAt.text = form.at || ""
        listDays.text = (form.days || []).join(", ")
        listEnabled.checked = !!form.enabled
        listSummary.text = form.schedule +
                           (form.nextRun ? "  ·  next " + form.nextRun : "") +
                           (form.lastStatus ? "  ·  last " + form.lastStatus : "")
    }

    function statusTone(status) {
        if (status === "ok") return theme.blue
        if (status === "failed") return theme.red
        if (status === "skipped") return theme.yellow
        return theme.muted
    }

    onOpened: {
        sheet.error = ""
        sheet.logLine = ""
        bridge.loadOrders()
        loadSchedule()
    }
    onConfirmed: sheet.close()

    Connections {
        target: bridge
        function onOrderLog(text) { sheet.logLine = text }
        function onOrdersChanged() { if (sheet.opened) sheet.loadSchedule() }
    }

    RowLayout {
        width: parent.width
        spacing: 8
        Text {
            text: bridge.orders.length + " order(s)"
            color: theme.dim
            font.pixelSize: 11
        }
        Item { Layout.fillWidth: true }
        Text {
            visible: bridge.ordersBusy
            text: sheet.logLine || "Running…"
            color: theme.yellow
            font.pixelSize: 10
            font.family: theme.mono
            elide: Text.ElideRight
            Layout.maximumWidth: 360
        }
        HarborButton { text: "Refresh"; icon: "refresh-cw"; small: true; onClicked: bridge.loadOrders() }
        HarborButton { text: "Open file"; icon: "external-link"; small: true; onClicked: bridge.openOrdersFile() }
        HarborButton {
            text: "Run all"
            icon: "play-circle"
            primary: true
            small: true
            enabled: !bridge.ordersBusy
            onClicked: bridge.runAllOrders()
        }
        HarborButton {
            text: "New order"
            icon: "plus"
            small: true
            enabled: !bridge.ordersBusy
            onClicked: sheet.newOrderRequested()
        }
    }

    Rectangle {
        width: parent.width
        height: Math.max(190, Math.min(360, (Overlay.overlay ? Overlay.overlay.height : 800) - 430))
        radius: 9
        color: theme.surface2
        border.width: 1
        border.color: theme.border
        clip: true

        ListView {
            id: list
            anchors.fill: parent
            anchors.margins: 6
            clip: true
            spacing: 2
            model: bridge.orders
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            delegate: Rectangle {
                id: card
                required property var modelData
                required property int index
                width: list.width
                height: 92
                radius: 8
                color: rowMouse.containsMouse ? theme.surface3 : theme.surface

                Column {
                    anchors.left: parent.left
                    anchors.leftMargin: 14
                    anchors.right: actions.left
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4

                    Row {
                        spacing: 8
                        Text {
                            text: card.modelData.name
                            color: theme.white
                            font.family: theme.mono
                            font.pixelSize: 12
                            font.weight: Font.DemiBold
                        }
                        Text {
                            text: card.modelData.enabled ? "" : "OFF"
                            color: theme.muted
                            font.pixelSize: 9
                            font.family: theme.mono
                        }
                        Text {
                            visible: card.modelData.lastStatus !== ""
                            text: card.modelData.lastStatus.toUpperCase()
                            color: sheet.statusTone(card.modelData.lastStatus)
                            font.pixelSize: 9
                            font.weight: Font.DemiBold
                            font.letterSpacing: 0.6
                        }
                    }
                    Text {
                        width: parent.width
                        text: card.modelData.prompt
                        color: theme.text
                        font.pixelSize: 12
                        elide: Text.ElideRight
                        maximumLineCount: 1
                    }
                    Text {
                        width: parent.width
                        text: (card.modelData.provider || "?") +
                              (card.modelData.model ? " / " + card.modelData.model : "") +
                              (card.modelData.repo ? "  ·  " + card.modelData.repo : "")
                        color: theme.muted
                        font.pixelSize: 10
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: card.modelData.schedule +
                              (card.modelData.nextRun ? "  ·  next " + card.modelData.nextRun : "") +
                              (card.modelData.dependsOn ? "  ·  after " + card.modelData.dependsOn : "") +
                              (card.modelData.lastRun ? "  ·  last " + card.modelData.lastRun : "")
                        color: theme.muted
                        font.pixelSize: 9
                        elide: Text.ElideRight
                    }
                }

                Row {
                    id: actions
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6

                    Switch {
                        checked: card.modelData.enabled
                        font.pixelSize: 10
                        palette.window: theme.surface
                        palette.windowText: theme.text
                        palette.buttonText: theme.text
                        palette.highlight: theme.accent
                        palette.highlightedText: theme.white
                        onToggled: bridge.setOrderEnabled(card.modelData.name, checked)
                    }
                    HarborButton {
                        text: "Run"
                        icon: "play"
                        small: true
                        enabled: !bridge.ordersBusy
                        onClicked: bridge.runOrder(card.modelData.name)
                    }
                    HarborButton {
                        text: "Edit"
                        icon: "pencil"
                        small: true
                        enabled: !bridge.ordersBusy
                        onClicked: sheet.editOrderRequested(card.modelData.name)
                    }
                    HarborButton {
                        text: "Delete"
                        icon: "trash-2"
                        small: true
                        danger: true
                        enabled: !bridge.ordersBusy
                        onClicked: sheet.deleteOrderRequested(card.modelData.name)
                    }
                }

                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.NoButton
                }

                ToolTip.visible: rowMouse.containsMouse &&
                                  (card.modelData.lastMessage !== "" || card.modelData.prompt.length > 70)
                ToolTip.text: card.modelData.lastMessage !== ""
                              ? card.modelData.lastMessage
                              : card.modelData.prompt
            }
        }

        Text {
            anchors.centerIn: parent
            width: parent.width - 60
            horizontalAlignment: Text.AlignHCenter
            visible: list.count === 0
            text: "No orders yet.\nAdd one, then run it now or give it a schedule."
            color: theme.muted
            font.pixelSize: 11
            lineHeight: 1.4
        }
    }

    Rectangle {
        width: parent.width
        height: 108
        radius: 9
        color: theme.surface2
        border.width: 1
        border.color: theme.border

        Column {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8

            RowLayout {
                width: parent.width
                Text {
                    text: "LIST SCHEDULE"
                    color: theme.purple
                    font.pixelSize: 9
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                    font.letterSpacing: 1.1
                }
                Text {
                    id: listSummary
                    color: theme.muted
                    font.pixelSize: 9
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                Switch {
                    id: listEnabled
                    font.pixelSize: 10
                    palette.window: theme.surface2
                    palette.windowText: theme.text
                    palette.buttonText: theme.text
                    palette.highlight: theme.accent
                    palette.highlightedText: theme.white
                }
            }

            RowLayout {
                width: parent.width
                spacing: 8
                TextField {
                    id: listEvery
                    Layout.preferredWidth: 120
                    height: 30
                    placeholderText: "every 24h"
                    color: theme.text
                    font.pixelSize: 11
                    leftPadding: 8
                    palette.placeholderText: theme.muted
                    background: Rectangle { color: theme.surface; radius: 6; border.width: 1; border.color: theme.border }
                }
                TextField {
                    id: listAt
                    Layout.preferredWidth: 110
                    height: 30
                    placeholderText: "at 09:00"
                    color: theme.text
                    font.pixelSize: 11
                    leftPadding: 8
                    palette.placeholderText: theme.muted
                    background: Rectangle { color: theme.surface; radius: 6; border.width: 1; border.color: theme.border }
                }
                TextField {
                    id: listDays
                    Layout.fillWidth: true
                    height: 30
                    placeholderText: "days for at: mon, wed"
                    color: theme.text
                    font.pixelSize: 11
                    leftPadding: 8
                    palette.placeholderText: theme.muted
                    background: Rectangle { color: theme.surface; radius: 6; border.width: 1; border.color: theme.border }
                }
                HarborButton {
                    text: "Save schedule"
                    icon: "check"
                    small: true
                    onClicked: {
                        var problem = bridge.saveOrderList({
                            "enabled": listEnabled.checked,
                            "every": listEvery.text,
                            "at": listAt.text,
                            "days": listDays.text
                        })
                        sheet.error = problem
                    }
                }
            }
            Text {
                width: parent.width
                text: "Leave every and at blank to run the list only when you press Run all. Each order can also have its own schedule."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }
        }
    }

    Text {
        visible: !bridge.schedulerActive
        width: parent.width
        text: "A background scheduler is running; this window will not run schedules twice."
        color: theme.yellow
        font.pixelSize: 9
        wrapMode: Text.Wrap
    }
}
