import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Item {
    id: root
    objectName: "harborView"
    focus: visible
    signal agentsRequested()
    signal newAgentRequested()
    signal promptRequested(string mode)
    signal deleteRequested(string boxId)
    signal openAgentRequested(string boxId, string tab)

    property var zoneNames: ["shipyard", "water", "drydock", "quay", "slips", "anchorage"]
    property bool inspectorOpen: false
    property string hoverBoatId: ""
    property real hoverX: 0
    property real hoverY: 0
    property real waterPhase: 0

    function boatData(id) {
        var boats = bridge.harborBoats
        for (var i = 0; i < boats.length; i++)
            if (boats[i].boxId === id) return boats[i]
        return null
    }

    function hasBoat(id) {
        return boatData(id) !== null
    }

    function showHover(id, x, y) {
        if (inspectorOpen) return
        hoverBoatId = id
        hoverX = x
        hoverY = y
    }

    function hideHover() {
        hoverBoatId = ""
    }

    function inspect(id) {
        bridge.selectAgent(id)
        hoverBoatId = ""
        inspectorOpen = true
    }

    function closeInspector() {
        inspectorOpen = false
    }

    Keys.onEscapePressed: function(event) {
        if (inspectorOpen) {
            closeInspector()
            event.accepted = true
        }
    }

    function zoneRect(zone) {
        var w = scene.width
        var h = scene.height
        switch (zone) {
        case "shipyard":   return { "x": 0.015 * w, "y": 0.02 * h, "w": 0.21 * w, "h": 0.31 * h }
        case "water":      return { "x": 0.52 * w,  "y": 0.03 * h, "w": 0.45 * w, "h": 0.40 * h }
        case "drydock":    return { "x": 0.015 * w, "y": 0.62 * h, "w": 0.19 * w, "h": 0.32 * h }
        case "quay":       return { "x": 0.25 * w,  "y": 0.43 * h, "w": 0.16 * w, "h": 0.23 * h }
        case "anchorage":  return { "x": 0.45 * w,  "y": 0.44 * h, "w": 0.20 * w, "h": 0.20 * h }
        case "slips":      return { "x": 0.42 * w,  "y": 0.68 * h, "w": 0.38 * w, "h": 0.28 * h }
        }
        return { "x": 0, "y": 0, "w": 0, "h": 0 }
    }

    function zoneLabel(zone) {
        switch (zone) {
        case "shipyard":  return "SHIPYARD · BUILDING"
        case "water":     return "OPEN SEA · WORKING"
        case "drydock":   return "DRY DOCK · ERRORS"
        case "quay":      return "QUAY · NEEDS YOU"
        case "slips":     return "DOCKS · DONE"
        case "anchorage": return "ANCHORAGE · STOPPED"
        }
        return zone
    }

    function zoneTone(zone) {
        switch (zone) {
        case "shipyard":  return theme.purple
        case "water":     return theme.blue
        case "drydock":   return theme.red
        case "quay":      return theme.yellow
        case "slips":     return theme.white
        case "anchorage": return theme.muted
        }
        return theme.dim
    }

    function statusTone(status) {
        switch (status) {
        case "error":     return theme.red
        case "working":   return theme.blue
        case "needs-you": return theme.yellow
        case "building":  return theme.purple
        case "done":      return theme.white
        default:          return theme.muted
        }
    }

    function zoneFill(zone) {
        var tone = zoneTone(zone)
        var alpha = zone === "water" ? 0.035 : 0.028
        return Qt.rgba(tone.r, tone.g, tone.b, alpha)
    }

    function zoneCount(zone) {
        var total = 0
        var boats = bridge.harborBoats
        for (var i = 0; i < boats.length; i++)
            if (boats[i].zone === zone) total++
        return total
    }

    function zoneBoats(zone) {
        var out = []
        var boats = bridge.harborBoats
        for (var i = 0; i < boats.length; i++)
            if (boats[i].zone === zone) out.push(boats[i])
        return out
    }

    function zoneMenuBoats(zone) {
        return zoneBoats(zone).slice(0, 6)
    }

    function zoneMore(zone) {
        return zoneBoats(zone).length > 6
    }

    function boatCountText(n) {
        return n + (n === 1 ? " boat" : " boats")
    }

    function zoneActionText(zone) {
        switch (zone) {
        case "shipyard":  return "Launch a boat"
        case "water":     return "Launch a boat"
        case "quay":      return "Inspect next waiting boat"
        case "slips":     return "Inspect a docked boat"
        case "drydock":   return "Inspect an error"
        case "anchorage": return "Inspect a stopped boat"
        }
        return ""
    }

    function zoneActionIcon(zone) {
        return zone === "shipyard" || zone === "water" ? "plus" : ""
    }

    function zoneActionPrimary(zone) {
        return zone === "shipyard" || zone === "water"
    }

    function hasZoneAction(zone) {
        return zone === "shipyard" || zone === "water" || zoneBoats(zone).length > 0
    }

    function openZoneMenu(zone, anchor) {
        zoneMenu.zone = zone
        var at = anchor.mapToItem(root, 0, anchor.height)
        zoneMenu.x = Math.max(10, Math.min(at.x, root.width - zoneMenu.width - 10))
        zoneMenu.y = at.y + 4
        zoneMenu.open()
        Qt.callLater(function() {
            if (zoneMenu.y + zoneMenu.height > root.height - 8)
                zoneMenu.y = Math.max(8, at.y - zoneMenu.height - 4)
        })
    }

    function runZoneAction() {
        var zone = zoneMenu.zone
        zoneMenu.close()
        if (zone === "shipyard" || zone === "water") {
            root.newAgentRequested()
            return
        }
        var boats = zoneBoats(zone)
        if (boats.length > 0) root.inspect(boats[0].boxId)
    }

    function place(zone, slot, count) {
        var r = zoneRect(zone)
        var cols = Math.max(1, Math.min(4, Math.ceil(Math.sqrt(Math.max(1, count) * 1.4))))
        var rows = Math.ceil(Math.max(1, count) / cols)
        var scale = Math.min(1.0, (r.w - 24) / (cols * 92), (r.h - 48) / (rows * 96))
        scale = Math.max(0.55, scale)
        var cellW = (r.w - 24) / cols
        var cellH = (r.h - 48) / Math.max(1, rows)
        var col = slot % cols
        var row = Math.floor(slot / cols)
        return {
            "x": r.x + 12 + col * cellW + (cellW - 92 * scale) / 2,
            "y": r.y + 34 + row * cellH + (cellH - 96 * scale) / 2,
            "scale": scale
        }
    }

    Rectangle {
        id: topBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 68
        color: theme.surface

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: theme.border
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 20
            anchors.rightMargin: 18
            spacing: 12

            Text {
                text: "HARBOR"
                color: theme.white
                font.family: theme.mono
                font.pixelSize: 14
                font.weight: Font.DemiBold
                font.letterSpacing: 2.6
                Layout.alignment: Qt.AlignVCenter
            }

            Item { Layout.fillWidth: true }

            Column {
                spacing: 2
                Text {
                    anchors.right: parent.right
                    text: bridge.harborBoats.length + " boats  ·  " + bridge.summary
                    color: theme.dim
                    font.pixelSize: 11
                }
                Row {
                    anchors.right: parent.right
                    spacing: 5
                    Rectangle {
                        width: 5; height: 5; radius: 3
                        color: bridge.liveOn ? theme.yellow : theme.muted
                    }
                    Text {
                        text: bridge.liveOn ? "live events" : "polling"
                        color: theme.muted
                        font.pixelSize: 9
                        font.family: theme.mono
                    }
                }
            }

            HarborButton { text: "Refresh"; icon: "refresh-cw"; small: true; onClicked: bridge.refresh() }
            HarborButton {
                visible: bridge.harborBoats.length > 0
                text: "Boats"
                icon: "list"
                primary: true
                onClicked: root.agentsRequested()
            }
        }
    }

    Item {
        id: scene
        anchors.left: parent.left
        anchors.right: inspector.left
        anchors.top: topBar.bottom
        anchors.bottom: parent.bottom

        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#08101f" }
                GradientStop { position: 1.0; color: "#05070d" }
            }
        }

        Repeater {
            model: root.zoneNames
            delegate: Rectangle {
                required property string modelData
                readonly property var r: root.zoneRect(modelData)
                x: r.x; y: r.y; width: r.w; height: r.h
                radius: 10
                color: root.zoneFill(modelData)
                border.width: 1
                border.color: Qt.rgba(root.zoneTone(modelData).r,
                                      root.zoneTone(modelData).g,
                                      root.zoneTone(modelData).b, 0.16)
            }
        }

        Rectangle {
            x: 0.235 * scene.width
            y: 0.44 * scene.height
            width: 0.64 * scene.width
            height: 0.52 * scene.height
            radius: 16
            color: "#081426"
            border.width: 1
            border.color: Qt.rgba(0.356, 0.616, 1.0, 0.10)
        }

        Canvas {
            id: scenery
            anchors.fill: parent

            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            Component.onCompleted: requestPaint()

            onPaint: {
                var ctx = getContext("2d")
                var w = width
                var h = height
                ctx.clearRect(0, 0, w, h)

                // Water: open sea above the harbor mouth, calmer basin below it.
                for (var y = 0.04 * h; y < h; y += 38) {
                    var sea = y < 0.44 * h
                    ctx.beginPath()
                    for (var x = 0; x <= w; x += 48) {
                        var yy = y + Math.sin(x * 0.011 + y * 0.019 + root.waterPhase) * (sea ? 2.5 : 1.1)
                        if (x === 0) ctx.moveTo(x, yy)
                        else ctx.lineTo(x, yy)
                    }
                    ctx.strokeStyle = sea ? "rgba(91,157,255,0.07)" : "rgba(91,157,255,0.045)"
                    ctx.lineWidth = 1
                    ctx.stroke()
                }

                // The left shore and the bottom shore.
                ctx.beginPath()
                ctx.moveTo(0, 0)
                ctx.lineTo(0.225 * w, 0)
                ctx.lineTo(0.238 * w, 0.15 * h)
                ctx.lineTo(0.216 * w, 0.34 * h)
                ctx.lineTo(0.242 * w, 0.42 * h)
                ctx.lineTo(0.258 * w, 0.46 * h)
                ctx.lineTo(0.240 * w, 0.60 * h)
                ctx.lineTo(0.286 * w, 0.70 * h)
                ctx.lineTo(0.286 * w, 0.97 * h)
                ctx.lineTo(0, 0.97 * h)
                ctx.closePath()
                ctx.fillStyle = "#0a0f1b"
                ctx.fill()
                ctx.strokeStyle = "rgba(139,140,249,0.15)"
                ctx.lineWidth = 1.5
                ctx.stroke()

                ctx.fillStyle = "#0a0f1b"
                ctx.fillRect(0, 0.97 * h, w, 0.03 * h)
                ctx.beginPath()
                ctx.moveTo(0, 0.97 * h)
                ctx.lineTo(w, 0.97 * h)
                ctx.strokeStyle = "rgba(139,140,249,0.12)"
                ctx.lineWidth = 1
                ctx.stroke()

                // The right headland and breakwater: it encloses the basin and
                // leaves the harbor mouth open at the top.
                ctx.beginPath()
                ctx.moveTo(0.875 * w, 0.44 * h)
                ctx.lineTo(w, 0.44 * h)
                ctx.lineTo(w, h)
                ctx.lineTo(0.88 * w, h)
                ctx.lineTo(0.862 * w, 0.74 * h)
                ctx.closePath()
                ctx.fillStyle = "#0a0f1b"
                ctx.fill()
                ctx.strokeStyle = "rgba(139,140,249,0.15)"
                ctx.lineWidth = 1.5
                ctx.stroke()

                // A thin foam line where the basin meets the land.
                ctx.strokeStyle = "rgba(180,220,255,0.06)"
                ctx.lineWidth = 3
                ctx.beginPath()
                ctx.moveTo(0, 0.985 * h)
                ctx.lineTo(w, 0.985 * h)
                ctx.stroke()

                // The north breakwater arm narrows the harbor mouth.
                ctx.beginPath()
                ctx.moveTo(0.875 * w, 0.43 * h)
                ctx.lineTo(0.705 * w, 0.43 * h)
                ctx.lineTo(0.700 * w, 0.456 * h)
                ctx.lineTo(0.875 * w, 0.456 * h)
                ctx.closePath()
                ctx.fillStyle = "#0a0f1b"
                ctx.fill()
                ctx.strokeStyle = "rgba(139,140,249,0.15)"
                ctx.lineWidth = 1.5
                ctx.stroke()
                ctx.beginPath()
                ctx.arc(0.705 * w, 0.443 * h, 7, 0, Math.PI * 2)
                ctx.fillStyle = "#0a0f1b"
                ctx.fill()
                ctx.stroke()
                for (var rx = 0.72 * w; rx < 0.87 * w; rx += 12) {
                    ctx.beginPath()
                    ctx.arc(rx, 0.458 * h, 2, 0, Math.PI * 2)
                    ctx.fillStyle = "rgba(59,68,114,0.45)"
                    ctx.fill()
                }

                // Riprap along the breakwater face.
                for (var ry = 0.47 * h; ry < 0.965 * h; ry += 14) {
                    var rx = 0.872 * w + Math.sin(ry * 0.09) * 3
                    ctx.beginPath()
                    ctx.arc(rx, ry, 2.2, 0, Math.PI * 2)
                    ctx.fillStyle = "rgba(59,68,114,0.45)"
                    ctx.fill()
                }

                // Channel markers at the harbor mouth.
                ctx.strokeStyle = "rgba(148,163,184,0.35)"
                ctx.lineWidth = 1.2
                ctx.beginPath()
                ctx.moveTo(0.43 * w, 0.405 * h)
                ctx.lineTo(0.43 * w, 0.455 * h)
                ctx.moveTo(0.680 * w, 0.405 * h)
                ctx.lineTo(0.680 * w, 0.455 * h)
                ctx.stroke()
                ctx.beginPath()
                ctx.moveTo(0.43 * w, 0.407 * h)
                ctx.lineTo(0.438 * w, 0.417 * h)
                ctx.lineTo(0.422 * w, 0.417 * h)
                ctx.closePath()
                ctx.fillStyle = "rgba(251,113,133,0.8)"
                ctx.fill()
                ctx.beginPath()
                ctx.moveTo(0.680 * w, 0.407 * h)
                ctx.lineTo(0.688 * w, 0.417 * h)
                ctx.lineTo(0.672 * w, 0.417 * h)
                ctx.closePath()
                ctx.fillStyle = "rgba(94,234,212,0.75)"
                ctx.fill()

                // Dashed channel from the mouth into the basin.
                ctx.strokeStyle = "rgba(246,211,101,0.10)"
                ctx.lineWidth = 1
                for (var cy = 0.45 * h; cy < 0.61 * h; cy += 10) {
                    ctx.beginPath()
                    ctx.moveTo(0.60 * w, cy)
                    ctx.lineTo(0.60 * w, cy + 4)
                    ctx.stroke()
                }

                // Shipyard crane and containers on the left shore.
                var s = root.zoneRect("shipyard")
                ctx.strokeStyle = "rgba(177,140,255,0.20)"
                ctx.lineWidth = 2
                ctx.beginPath()
                ctx.moveTo(s.x + 24, s.y + s.h - 20)
                ctx.lineTo(s.x + 24, s.y + 18)
                ctx.lineTo(s.x + s.w - 18, s.y + 18)
                ctx.stroke()
                ctx.beginPath()
                ctx.moveTo(s.x + s.w - 32, s.y + 18)
                ctx.lineTo(s.x + s.w - 32, s.y + 52)
                ctx.stroke()
                ctx.fillStyle = "rgba(28,35,64,0.55)"
                ctx.fillRect(s.x + s.w - 66, s.y + s.h - 62, 30, 14)
                ctx.fillRect(s.x + s.w - 62, s.y + s.h - 78, 22, 14)

                // Dry dock hatch on the lower left shore.
                var d = root.zoneRect("drydock")
                ctx.save()
                ctx.beginPath()
                ctx.rect(d.x, d.y, d.w, d.h)
                ctx.clip()
                ctx.strokeStyle = "rgba(251,113,133,0.12)"
                ctx.lineWidth = 1
                for (var x = d.x - d.h; x < d.x + d.w; x += 20) {
                    ctx.beginPath()
                    ctx.moveTo(x, d.y + d.h)
                    ctx.lineTo(x + d.h, d.y)
                    ctx.stroke()
                }
                ctx.restore()

                // Quay wall, pilings and a few warm dock lamps.
                var q = root.zoneRect("quay")
                ctx.strokeStyle = "rgba(148,163,184,0.28)"
                ctx.lineWidth = 2
                ctx.beginPath()
                ctx.moveTo(q.x + 8, q.y + 12)
                ctx.lineTo(q.x + 8, q.y + q.h - 10)
                ctx.stroke()
                for (var py = q.y + 22; py < q.y + q.h - 14; py += 22) {
                    ctx.beginPath()
                    ctx.moveTo(q.x + 8, py)
                    ctx.lineTo(q.x, py)
                    ctx.strokeStyle = "rgba(148,163,184,0.22)"
                    ctx.lineWidth = 1.2
                    ctx.stroke()
                    ctx.beginPath()
                    ctx.arc(q.x + 3, py, 1.6, 0, Math.PI * 2)
                    ctx.fillStyle = "rgba(246,211,101,0.45)"
                    ctx.fill()
                }

                // Finger piers in the docks, with a warm timber edge and cleats.
                var sl = root.zoneRect("slips")
                ctx.strokeStyle = "rgba(202,168,120,0.22)"
                ctx.lineWidth = 2
                ctx.beginPath()
                ctx.moveTo(sl.x + 12, sl.y + 12)
                ctx.lineTo(sl.x + sl.w - 12, sl.y + 12)
                ctx.stroke()
                ctx.strokeStyle = "rgba(226,232,240,0.11)"
                ctx.lineWidth = 1.2
                for (var sx = sl.x + 34; sx < sl.x + sl.w - 20; sx += 64) {
                    ctx.beginPath()
                    ctx.moveTo(sx, sl.y + 12)
                    ctx.lineTo(sx, sl.y + sl.h - 8)
                    ctx.stroke()
                    ctx.beginPath()
                    ctx.arc(sx + 2, sl.y + 18, 1.6, 0, Math.PI * 2)
                    ctx.fillStyle = "rgba(202,168,120,0.35)"
                    ctx.fill()
                }

                // Anchorage buoys.
                var a = root.zoneRect("anchorage")
                ctx.strokeStyle = "rgba(148,163,184,0.20)"
                ctx.fillStyle = "rgba(148,163,184,0.20)"
                for (var i = 0; i < 3; i++) {
                    var ax = a.x + 18 + i * 34
                    var ay = a.y + 18 + (i % 2) * 16
                    ctx.beginPath()
                    ctx.arc(ax, ay, 2.4, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.beginPath()
                    ctx.moveTo(ax, ay + 2)
                    ctx.lineTo(ax - 6, ay + 12)
                    ctx.stroke()
                }

                // Lighthouse at the breakwater tip. Its beam is a separate
                // rotating item so the light sweeps across the harbor.
                var lx = 0.928 * w
                var ly = 0.475 * h

                ctx.beginPath()
                ctx.moveTo(lx - 10, ly + 54)
                ctx.lineTo(lx + 10, ly + 54)
                ctx.lineTo(lx + 6, ly + 16)
                ctx.lineTo(lx - 6, ly + 16)
                ctx.closePath()
                ctx.fillStyle = "#121a2e"
                ctx.fill()
                ctx.strokeStyle = "#3b4472"
                ctx.lineWidth = 1.2
                ctx.stroke()

                ctx.beginPath()
                ctx.arc(lx, ly + 13, 3.2, 0, Math.PI * 2)
                ctx.fillStyle = "#f6d365"
                ctx.fill()
            }
        }

        Item {
            id: beam
            visible: root.visible && scene.width > 0
            width: 240
            height: 240
            x: 0.928 * scene.width - 120
            y: 0.475 * scene.height + 13 - 120
            z: 1

            Canvas {
                anchors.fill: parent
                onPaint: {
                    var ctx = getContext("2d")
                    var c = width / 2
                    ctx.clearRect(0, 0, width, height)
                    ctx.beginPath()
                    ctx.moveTo(c, c)
                    ctx.lineTo(8, c - 24)
                    ctx.lineTo(8, c + 24)
                    ctx.closePath()
                    ctx.fillStyle = "rgba(246,211,101,0.045)"
                    ctx.fill()
                }
            }

            transformOrigin: Item.Center
            SequentialAnimation on rotation {
                running: root.visible
                loops: Animation.Infinite
                NumberAnimation { from: -26; to: 26; duration: 7000; easing.type: Easing.InOutSine }
                NumberAnimation { from: 26; to: -26; duration: 7000; easing.type: Easing.InOutSine }
            }
        }

        Timer {
            interval: 120
            repeat: true
            running: root.visible && scene.width > 0
            onTriggered: {
                root.waterPhase += 0.16
                scenery.requestPaint()
            }
        }

        Repeater {
            model: bridge.harborBoats
            delegate: Boat {
                required property var modelData
                readonly property var pos: root.place(modelData.zone, modelData.slot, modelData.count)

                x: pos.x
                y: pos.y
                scaleFactor: pos.scale
                boxId: modelData.boxId || ""
                zone: modelData.zone || "slips"
                status: modelData.status || "done"
                task: modelData.task || ""
                repo: modelData.repo || ""
                harness: modelData.harness || ""
                model: modelData.model || ""
                statusLabel: modelData.statusLabel || ""
                live: modelData.live === true
                stopSoon: modelData.stopSoon === true
                animate: root.visible
                selected: bridge.selectedId === modelData.boxId
                onOpened: function(boxId) { root.inspect(boxId) }
                onHovered: function(boxId) { root.showHover(boxId, pos.x, pos.y) }
                onUnhovered: root.hideHover()
            }
        }

        Repeater {
            model: root.zoneNames
            delegate: Item {
                id: zoneHeader
                required property string modelData
                readonly property var r: root.zoneRect(modelData)
                x: r.x; y: r.y; width: r.w; height: 24
                HoverHandler { id: zoneHover }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.openZoneMenu(modelData, zoneHeader)
                }

                Row {
                    anchors.left: parent.left
                    anchors.leftMargin: 10
                    anchors.right: actions.left
                    anchors.rightMargin: 6
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6
                    Rectangle {
                        width: 5; height: 5; radius: 3
                        color: root.zoneTone(modelData)
                    }
                    Text {
                        width: parent.width - 12
                        text: root.zoneLabel(modelData)
                        color: root.zoneTone(modelData)
                        font.family: theme.mono
                        font.pixelSize: 8
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.8
                        elide: Text.ElideRight
                    }
                }

                Row {
                    id: actions
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6

                    Item {
                        id: zoneActionItem
                        width: 16
                        height: 16
                        anchors.verticalCenter: parent.verticalCenter
                        Icon {
                            anchors.centerIn: parent
                            name: "more-horizontal"
                            size: 12
                            color: zoneHover.hovered || zoneMenu.zone === modelData
                                   ? root.zoneTone(modelData) : theme.dim
                            opacity: zoneHover.hovered ? 1.0 : 0.72
                        }
                        MouseArea {
                            anchors.fill: parent
                            anchors.margins: -3
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.openZoneMenu(modelData, zoneActionItem)
                        }
                        ToolTip.visible: zoneHover.hovered
                        ToolTip.text: "Area actions"
                        ToolTip.delay: 500
                    }

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.zoneCount(modelData)
                        color: theme.muted
                        font.family: theme.mono
                        font.pixelSize: 8
                    }
                }
            }
        }

        Text {
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 9
            anchors.horizontalCenter: parent.horizontalCenter
            visible: bridge.harborBoats.length > 0
            text: "Hover a boat for details  ·  click to inspect"
            color: theme.muted
            font.pixelSize: 9
            font.family: theme.mono
        }

        Rectangle {
            id: hoverCard
            visible: opacity > 0.01
            opacity: (root.hoverBoatId !== "" && !root.inspectorOpen) ? 1 : 0
            property var boat: root.boatData(root.hoverBoatId)
            width: 236
            height: hoverColumn.implicitHeight + 20
            x: Math.max(8, Math.min(root.hoverX + 52, scene.width - width - 8))
            y: Math.max(8, Math.min(root.hoverY - 8, scene.height - height - 8))
            radius: 9
            color: theme.surface
            border.width: 1
            border.color: theme.borderBright
            z: 40
            Behavior on opacity { NumberAnimation { duration: 120 } }

            Column {
                id: hoverColumn
                x: 12
                y: 10
                width: parent.width - 24
                spacing: 5

                Row {
                    spacing: 6
                    Rectangle {
                        width: 6; height: 6; radius: 3
                        color: hoverCard.boat ? root.statusTone(hoverCard.boat.status) : theme.muted
                    }
                    Text {
                        text: hoverCard.boat ? hoverCard.boat.statusLabel.toUpperCase() : ""
                        color: hoverCard.boat ? root.statusTone(hoverCard.boat.status) : theme.muted
                        font.pixelSize: 8
                        font.family: theme.mono
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.7
                    }
                }
                Text {
                    width: parent.width
                    text: hoverCard.boat ? hoverCard.boat.task : ""
                    color: theme.white
                    font.pixelSize: 12
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: hoverCard.boat ? hoverCard.boat.repo : ""
                    color: theme.muted
                    font.pixelSize: 9
                    font.family: theme.mono
                    elide: Text.ElideMiddle
                }
                Text {
                    width: parent.width
                    text: hoverCard.boat
                          ? (hoverCard.boat.harness || "boat") +
                            (hoverCard.boat.model ? " / " + hoverCard.boat.model : "")
                          : ""
                    color: theme.dim
                    font.pixelSize: 10
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: hoverCard.boat
                          ? hoverCard.boat.age +
                            (hoverCard.boat.cost >= 0 ? "  ·  $" + Number(hoverCard.boat.cost).toFixed(2) : "") +
                            (hoverCard.boat.stopSoon ? "  ·  auto-stop soon" : "")
                          : ""
                    color: hoverCard.boat && hoverCard.boat.stopSoon ? theme.yellow : theme.muted
                    font.pixelSize: 9
                    elide: Text.ElideRight
                }
                Text {
                    text: "Click to inspect"
                    color: theme.muted
                    font.pixelSize: 8
                    font.family: theme.mono
                    font.letterSpacing: 0.5
                }
            }
        }

        Column {
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height * 0.56 - height / 2
            spacing: 8
            visible: bridge.harborBoats.length === 0
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "The harbor is quiet"
                color: theme.white
                font.pixelSize: 17
                font.weight: Font.DemiBold
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "The water is calm. Launch a boat and it will get to work."
                color: theme.dim
                font.pixelSize: 11
            }
            HarborButton {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Launch a boat"
                icon: "plus"
                primary: true
                onClicked: root.newAgentRequested()
            }
        }
    }
    Popup {
        id: zoneMenu
        objectName: "zoneMenu"
        parent: root
        width: 300
        height: zoneMenuColumn.implicitHeight
        padding: 0
        modal: false
        focus: true
        dim: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        property string zone: ""

        background: Rectangle {
            color: theme.surface2
            radius: 10
            border.width: 1
            border.color: theme.borderBright
        }

        contentItem: Column {
            id: zoneMenuColumn
            width: zoneMenu.availableWidth
            spacing: 0

            Item {
                width: parent.width
                height: 38
                Row {
                    anchors.left: parent.left
                    anchors.leftMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6
                    Rectangle {
                        width: 5; height: 5; radius: 3
                        color: root.zoneTone(zoneMenu.zone)
                    }
                    Text {
                        text: root.zoneLabel(zoneMenu.zone)
                        color: root.zoneTone(zoneMenu.zone)
                        font.family: theme.mono
                        font.pixelSize: 8
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.8
                    }
                }
                Text {
                    anchors.right: parent.right
                    anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.boatCountText(root.zoneCount(zoneMenu.zone))
                    color: theme.muted
                    font.family: theme.mono
                    font.pixelSize: 8
                }
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            Repeater {
                model: root.zoneMenuBoats(zoneMenu.zone)
                delegate: Item {
                    required property var modelData
                    width: zoneMenuColumn.width
                    height: 44
                    HoverHandler { id: rowHover }
                    Rectangle {
                        anchors.fill: parent
                        color: rowHover.hovered ? theme.surface3 : "transparent"
                    }
                    Rectangle {
                        width: 6; height: 6; radius: 3
                        anchors.left: parent.left
                        anchors.leftMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        color: root.statusTone(modelData.status)
                    }
                    Column {
                        anchors.left: parent.left
                        anchors.leftMargin: 28
                        anchors.right: parent.right
                        anchors.rightMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Text {
                            width: parent.width
                            text: modelData.task || "boat"
                            color: theme.text
                            font.pixelSize: 11
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }
                        Text {
                            width: parent.width
                            text: (modelData.statusLabel || "").toUpperCase() +
                                  (modelData.repo ? "  ·  " + modelData.repo : "")
                            color: root.statusTone(modelData.status)
                            font.pixelSize: 8
                            font.family: theme.mono
                            elide: Text.ElideRight
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            zoneMenu.close()
                            root.inspect(modelData.boxId)
                        }
                    }
                }
            }

            Text {
                width: parent.width - 28
                x: 14
                height: visible ? 40 : 0
                visible: root.zoneBoats(zoneMenu.zone).length === 0
                verticalAlignment: Text.AlignVCenter
                text: "No boats in this area."
                color: theme.muted
                font.pixelSize: 10
            }

            Item {
                width: parent.width
                height: visible ? 32 : 0
                visible: root.zoneMore(zoneMenu.zone)
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Show all " + root.zoneCount(zoneMenu.zone) + " boats"
                    color: theme.accent
                    font.pixelSize: 10
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        zoneMenu.close()
                        root.agentsRequested()
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: 1
                color: theme.border
                visible: root.hasZoneAction(zoneMenu.zone)
            }

            Item {
                width: parent.width
                height: root.hasZoneAction(zoneMenu.zone) ? 50 : 0
                visible: root.hasZoneAction(zoneMenu.zone)

                HarborButton {
                    anchors.centerIn: parent
                    width: parent.width - 28
                    text: root.zoneActionText(zoneMenu.zone)
                    icon: root.zoneActionIcon(zoneMenu.zone)
                    primary: root.zoneActionPrimary(zoneMenu.zone)
                    onClicked: root.runZoneAction()
                }
            }
        }
    }

    Item {
        id: inspector
        anchors.right: parent.right
        anchors.top: topBar.bottom
        anchors.bottom: parent.bottom
        width: root.inspectorOpen && bridge.hasSelection ? 380 : 0
        clip: true
        z: 60
        Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        Rectangle {
            width: 380
            height: parent.height
            color: theme.surface
            Rectangle {
                width: 1
                height: parent.height
                anchors.left: parent.left
                color: theme.border
            }
        }

        Flickable {
            anchors.fill: parent
            contentWidth: width
            contentHeight: panelColumn.implicitHeight + 36
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            Column {
                id: panelColumn
                x: 20
                y: 16
                width: 340
                spacing: 11

                RowLayout {
                    width: parent.width
                    Text {
                        text: "BOAT"
                        color: theme.purple
                        font.pixelSize: 9
                        font.family: theme.mono
                        font.weight: Font.DemiBold
                        font.letterSpacing: 1.2
                    }
                    Item { Layout.fillWidth: true }
                    HarborButton {
                        text: ""
                        icon: "x"
                        small: true
                        tooltip: "Close inspector"
                        onClicked: root.closeInspector()
                    }
                }

                Text {
                    width: parent.width
                    text: bridge.selected.task || ""
                    color: theme.white
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                }

                Text {
                    width: parent.width
                    text: (bridge.selected.repo || "no repo") + "  ·  " + (bridge.selected.sandbox || "")
                    color: theme.muted
                    font.pixelSize: 10
                    font.family: theme.mono
                    elide: Text.ElideMiddle
                }

                Row {
                    spacing: 8
                    StatusPill {
                        compact: true
                        status: bridge.selected.status || "empty"
                        label: bridge.selected.statusLabel || ""
                    }
                    Text {
                        text: (bridge.selected.stateText || "") +
                              (bridge.selected.age ? "  ·  " + bridge.selected.age : "")
                        color: theme.dim
                        font.pixelSize: 10
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                Rectangle {
                    width: parent.width
                    height: 1
                    color: theme.border
                }

                Row {
                    width: parent.width
                    spacing: 8
                    Text {
                        width: 76
                        text: "HARNESS"
                        color: theme.muted
                        font.pixelSize: 8
                        font.family: theme.mono
                    }
                    Text {
                        width: parent.width - 84
                        text: (bridge.selected.harness || "boat") +
                              (bridge.selected.model ? "  /  " + bridge.selected.model : "")
                        color: theme.text
                        font.pixelSize: 10
                        elide: Text.ElideRight
                    }
                }
                Row {
                    width: parent.width
                    spacing: 8
                    Text {
                        width: 76
                        text: "COST"
                        color: theme.muted
                        font.pixelSize: 8
                        font.family: theme.mono
                    }
                    Text {
                        text: bridge.selected.cost >= 0
                              ? "$" + Number(bridge.selected.cost).toFixed(2) + " this month"
                              : "not reported"
                        color: bridge.selected.cost >= 0 ? theme.text : theme.muted
                        font.pixelSize: 10
                    }
                }
                Row {
                    width: parent.width
                    spacing: 8
                    Text {
                        width: 76
                        text: "AUTO-STOP"
                        color: theme.muted
                        font.pixelSize: 8
                        font.family: theme.mono
                    }
                    Text {
                        text: bridge.selected.stopSoon
                              ? "soon" + (bridge.selected.stopAt ? "  ·  " + bridge.selected.stopAt : "")
                              : (bridge.selected.live ? "not soon" : "stopped")
                        color: bridge.selected.stopSoon ? theme.yellow : theme.muted
                        font.pixelSize: 10
                    }
                }

                Text {
                    visible: (bridge.selected.issue || "") !== ""
                    width: parent.width
                    text: bridge.selected.issue || ""
                    color: theme.red
                    font.pixelSize: 10
                    wrapMode: Text.Wrap
                }

                Rectangle {
                    width: parent.width
                    height: 1
                    color: theme.border
                }

                Text {
                    text: "LATEST REPLY"
                    color: theme.purple
                    font.pixelSize: 9
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                    font.letterSpacing: 1.1
                }

                Rectangle {
                    width: parent.width
                    height: Math.min(replyText.contentHeight + 18, 190)
                    radius: 8
                    color: theme.surface2
                    border.width: 1
                    border.color: theme.border

                    Text {
                        id: replyText
                        x: 10
                        y: 9
                        width: parent.width - 20
                        text: bridge.results.length > 0
                              ? bridge.results[0].text
                              : "No replies yet."
                        color: bridge.results.length > 0 ? theme.text : theme.muted
                        font.pixelSize: 11
                        wrapMode: Text.Wrap
                        maximumLineCount: 10
                        elide: Text.ElideRight
                    }
                }

                Flow {
                    width: parent.width
                    spacing: 6

                    HarborButton {
                        text: "Prompt"
                        icon: "message-square"
                        primary: true
                        enabled: (bridge.selected.agentId || "") !== ""
                        onClicked: root.promptRequested("prompt")
                    }
                    HarborButton {
                        text: "Steer"
                        visible: bridge.selected.running === true
                        onClicked: root.promptRequested("steer")
                    }
                    HarborButton {
                        text: "Interrupt"
                        visible: bridge.selected.running === true
                        danger: true
                        onClicked: bridge.interruptSelected()
                    }
                    HarborButton {
                        text: "Console"
                        icon: "terminal"
                        small: true
                        enabled: (bridge.selected.agentId || "") !== ""
                        onClicked: root.openAgentRequested(bridge.selected.boxId, "console")
                    }
                    HarborButton {
                        text: "Conversation"
                        icon: "messages-square"
                        small: true
                        enabled: (bridge.selected.agentId || "") !== ""
                        onClicked: root.openAgentRequested(bridge.selected.boxId, "conversation")
                    }
                    HarborButton {
                        text: "Artifacts"
                        icon: "folder-open"
                        small: true
                        enabled: (bridge.selected.agentId || "") !== ""
                        onClicked: root.openAgentRequested(bridge.selected.boxId, "artifacts")
                    }
                    HarborButton {
                        text: "Delete"
                        icon: "trash-2"
                        small: true
                        danger: true
                        onClicked: root.deleteRequested(bridge.selected.boxId)
                    }
                }
            }
        }
    }

    Connections {
        target: bridge
        function onSelectedChanged() {
            if (!bridge.hasSelection) root.inspectorOpen = false
        }
        function onAgentsChanged() {
            if (root.inspectorOpen && !root.hasBoat(bridge.selectedId))
                root.inspectorOpen = false
        }
    }

}
