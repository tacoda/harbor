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
                GradientStop { position: 0.0; color: "#081b2d" }
                GradientStop { position: 0.32; color: "#0a2b42" }
                GradientStop { position: 0.60; color: "#0c354b" }
                GradientStop { position: 1.0; color: "#071a27" }
            }
        }

        Canvas {
            id: waterArt
            anchors.fill: parent
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            Component.onCompleted: requestPaint()

            onPaint: {
                var ctx = getContext("2d")
                var w = width
                var h = height
                ctx.clearRect(0, 0, w, h)

                // Long swells in the open sea; short ripples in the basin.
                for (var y = 0.02 * h; y < h; y += 27) {
                    var openSea = y < 0.44 * h
                    var amp = openSea ? 2.2 : 0.85
                    ctx.beginPath()
                    for (var x = -20; x <= w + 20; x += 34) {
                        var yy = y + Math.sin(x * 0.012 + y * 0.021 + root.waterPhase) * amp
                        if (x === -20) ctx.moveTo(x, yy)
                        else ctx.lineTo(x, yy)
                    }
                    ctx.strokeStyle = openSea ? "rgba(124,196,236,0.075)"
                                               : "rgba(124,196,236,0.045)"
                    ctx.lineWidth = 1
                    ctx.stroke()
                }
                for (var y2 = 0.06 * h; y2 < h; y2 += 53) {
                    var sea2 = y2 < 0.44 * h
                    ctx.beginPath()
                    for (var x2 = -16; x2 <= w + 16; x2 += 46) {
                        var yy2 = y2 + 9 + Math.sin(x2 * 0.008 - y2 * 0.017 + root.waterPhase * 0.8) *
                                  (sea2 ? 3.0 : 1.2)
                        if (x2 === -16) ctx.moveTo(x2, yy2)
                        else ctx.lineTo(x2, yy2)
                    }
                    ctx.strokeStyle = sea2 ? "rgba(150,215,240,0.032)"
                                           : "rgba(150,215,240,0.020)"
                    ctx.lineWidth = 1.2
                    ctx.stroke()
                }

                // Sparse glints on the water.
                for (var i = 0; i < 78; i++) {
                    var sx = ((i * 137.31) % (w - 36)) + 18
                    var sy = ((i * 89.73 + 41) % (h - 28)) + 14
                    var a = 0.028 + 0.026 * Math.sin(root.waterPhase * 0.7 + i * 1.73)
                    if (a <= 0) continue
                    ctx.beginPath()
                    ctx.moveTo(sx, sy)
                    ctx.lineTo(sx + 5 + (i % 4) * 2, sy)
                    ctx.strokeStyle = "rgba(190,230,255," + a.toFixed(3) + ")"
                    ctx.lineWidth = 1
                    ctx.stroke()
                }

                // Warm reflections under the quay and dock lamps.
                var lights = [
                    [0.246, 0.475], [0.246, 0.545], [0.246, 0.615],
                    [0.442, 0.705], [0.505, 0.705], [0.568, 0.705],
                    [0.631, 0.705], [0.694, 0.705], [0.757, 0.705]
                ]
                for (var j = 0; j < lights.length; j++) {
                    var lx = lights[j][0] * w
                    var ly = lights[j][1] * h
                    var fl = 0.045 + 0.020 * Math.sin(root.waterPhase * 0.8 + j)
                    ctx.beginPath()
                    ctx.moveTo(lx - 2, ly)
                    ctx.lineTo(lx + 2, ly)
                    ctx.lineTo(lx + 6, ly + 30)
                    ctx.lineTo(lx - 6, ly + 30)
                    ctx.closePath()
                    ctx.fillStyle = "rgba(246,211,101," + fl.toFixed(3) + ")"
                    ctx.fill()
                }
                // Lighthouse reflection on the basin.
                var lr = ctx.createLinearGradient(0.662 * w, 0.452 * h, 0.662 * w, 0.560 * h)
                lr.addColorStop(0, "rgba(246,211,101,0.10)")
                lr.addColorStop(0.45, "rgba(246,211,101,0.045)")
                lr.addColorStop(1, "rgba(246,211,101,0)")
                ctx.fillStyle = lr
                ctx.fillRect(0.662 * w - 5, 0.452 * h, 10, 0.110 * h)
            }
        }

        Canvas {
            id: harborArt
            anchors.fill: parent
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            Component.onCompleted: requestPaint()

            onPaint: {
                var ctx = getContext("2d")
                var w = width
                var h = height
                if (w < 10 || h < 10) return
                ctx.clearRect(0, 0, w, h)

                function dot(x, y, r, color) {
                    ctx.beginPath()
                    ctx.arc(x, y, r, 0, Math.PI * 2)
                    ctx.fillStyle = color
                    ctx.fill()
                }
                function box(x, y, bw, bh, fill, stroke, lw) {
                    ctx.beginPath()
                    ctx.rect(x, y, bw, bh)
                    if (fill) { ctx.fillStyle = fill; ctx.fill() }
                    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw || 1; ctx.stroke() }
                }
                function glow(x, y, r, inner, outer) {
                    var g = ctx.createRadialGradient(x, y, 0, x, y, r)
                    g.addColorStop(0, inner)
                    g.addColorStop(1, outer)
                    ctx.fillStyle = g
                    ctx.fillRect(x - r, y - r, r * 2, r * 2)
                }
                function lamp(x, y) {
                    glow(x, y, 20, "rgba(246,211,101,0.28)", "rgba(246,211,101,0)")
                    dot(x, y, 1.7, "#f6d365")
                }
                function tree(x, y, r) {
                    dot(x, y, r * 1.5, "rgba(7,16,11,0.65)")
                    dot(x - r * 0.5, y + r * 0.2, r * 0.9, "rgba(24,50,35,0.8)")
                    dot(x + r * 0.4, y - r * 0.2, r * 0.8, "rgba(30,62,42,0.75)")
                }
                function leftShore() {
                    ctx.beginPath()
                    ctx.moveTo(-12, -12)
                    ctx.lineTo(0.228 * w, -12)
                    ctx.quadraticCurveTo(0.232 * w, 0.08 * h, 0.240 * w, 0.14 * h)
                    ctx.quadraticCurveTo(0.250 * w, 0.24 * h, 0.232 * w, 0.31 * h)
                    ctx.quadraticCurveTo(0.218 * w, 0.37 * h, 0.242 * w, 0.42 * h)
                    ctx.quadraticCurveTo(0.258 * w, 0.455 * h, 0.246 * w, 0.50 * h)
                    ctx.quadraticCurveTo(0.234 * w, 0.56 * h, 0.246 * w, 0.60 * h)
                    ctx.quadraticCurveTo(0.268 * w, 0.655 * h, 0.286 * w, 0.70 * h)
                    ctx.lineTo(0.286 * w, 0.962 * h)
                    ctx.quadraticCurveTo(0.15 * w, 0.972 * h, -12, 0.965 * h)
                    ctx.closePath()
                }
                function rightShore() {
                    ctx.beginPath()
                    ctx.moveTo(0.875 * w, 0.44 * h)
                    ctx.quadraticCurveTo(0.90 * w, 0.43 * h, 0.928 * w, 0.44 * h)
                    ctx.lineTo(w + 12, 0.44 * h)
                    ctx.lineTo(w + 12, h + 12)
                    ctx.lineTo(0.858 * w, h + 12)
                    ctx.quadraticCurveTo(0.850 * w, 0.82 * h, 0.862 * w, 0.72 * h)
                    ctx.quadraticCurveTo(0.876 * w, 0.62 * h, 0.866 * w, 0.54 * h)
                    ctx.quadraticCurveTo(0.864 * w, 0.48 * h, 0.875 * w, 0.44 * h)
                    ctx.closePath()
                }

                // Broad sea and basin light.
                var sea = ctx.createRadialGradient(0.72 * w, 0.02 * h, 0,
                                                   0.72 * w, 0.02 * h, 0.62 * w)
                sea.addColorStop(0, "rgba(88,168,198,0.14)")
                sea.addColorStop(0.55, "rgba(34,96,128,0.035)")
                sea.addColorStop(1, "rgba(0,0,0,0)")
                ctx.fillStyle = sea
                ctx.fillRect(0, 0, w, h)

                var basin = ctx.createRadialGradient(0.55 * w, 0.68 * h, 0.02 * w,
                                                     0.55 * w, 0.68 * h, 0.38 * w)
                basin.addColorStop(0, "rgba(52,150,165,0.14)")
                basin.addColorStop(1, "rgba(20,70,95,0)")
                ctx.fillStyle = basin
                ctx.fillRect(0, 0, w, h)

                // Soft depth contours in the basin.
                ctx.strokeStyle = "rgba(120,205,205,0.035)"
                ctx.lineWidth = 1
                for (var dc = 0; dc < 3; dc++) {
                    ctx.beginPath()
                    ctx.moveTo(0.30 * w, 0.51 * h + dc * 0.05 * h)
                    ctx.quadraticCurveTo(0.45 * w, 0.44 * h + dc * 0.05 * h,
                                         0.62 * w, 0.52 * h + dc * 0.05 * h)
                    ctx.quadraticCurveTo(0.78 * w, 0.60 * h + dc * 0.05 * h,
                                         0.84 * w, 0.72 * h + dc * 0.05 * h)
                    ctx.stroke()
                }

                // Small rocky islet in the open water outside the berth grid.
                var ix = 0.338 * w
                var iy = 0.086 * h
                var ir = 0.030 * w
                ctx.save()
                ctx.translate(ix, iy)
                ctx.scale(1, 0.55)
                ctx.beginPath()
                ctx.arc(0, 0, ir * 1.45, 0, Math.PI * 2)
                ctx.fillStyle = "rgba(180,225,230,0.055)"
                ctx.fill()
                ctx.restore()
                ctx.beginPath()
                ctx.moveTo(ix - ir, iy + 4)
                ctx.quadraticCurveTo(ix - ir * 0.7, iy - ir * 0.55, ix, iy - ir * 0.5)
                ctx.quadraticCurveTo(ix + ir * 0.8, iy - ir * 0.4, ix + ir, iy + 2)
                ctx.quadraticCurveTo(ix + ir * 0.55, iy + ir * 0.45, ix - ir * 0.2, iy + ir * 0.35)
                ctx.closePath()
                ctx.fillStyle = "#18241d"
                ctx.fill()
                ctx.strokeStyle = "rgba(120,160,145,0.30)"
                ctx.lineWidth = 1
                ctx.stroke()
                tree(ix - ir * 0.3, iy - 1, 4.2)
                tree(ix + ir * 0.26, iy + 1, 3.0)
                dot(ix - ir * 0.8, iy + ir * 0.22, 1.4, "rgba(130,140,135,0.5)")

                function bird(x, y, s) {
                    ctx.beginPath()
                    ctx.moveTo(x - s, y)
                    ctx.quadraticCurveTo(x - s * 0.45, y - s * 0.65, x, y)
                    ctx.quadraticCurveTo(x + s * 0.45, y - s * 0.65, x + s, y)
                    ctx.strokeStyle = "rgba(214,230,238,0.30)"
                    ctx.lineWidth = 1
                    ctx.stroke()
                }
                bird(0.420 * w, 0.125 * h, 5)
                bird(0.468 * w, 0.098 * h, 3.5)
                bird(0.725 * w, 0.155 * h, 5.5)
                bird(0.780 * w, 0.118 * h, 3.5)

                // Left shore, with a shallow-water halo under the land.
                leftShore()
                ctx.strokeStyle = "rgba(72,162,178,0.075)"
                ctx.lineWidth = 20
                ctx.stroke()
                var land = ctx.createLinearGradient(0, 0, 0.30 * w, 0)
                land.addColorStop(0, "#101b15")
                land.addColorStop(0.55, "#17251c")
                land.addColorStop(1, "#24331f")
                ctx.fillStyle = land
                ctx.fill()
                ctx.save()
                leftShore()
                ctx.clip()
                for (var i = 0; i < 65; i++) {
                    var gx = ((i * 97.5 + 11) % (0.30 * w))
                    var gy = ((i * 53.7 + 17) % (0.96 * h))
                    dot(gx, gy, 0.8 + (i % 3) * 0.55, "rgba(30,56,41,0.38)")
                }
                // Concrete apron around the quay sheds.
                ctx.beginPath()
                ctx.moveTo(0.125 * w, 0.430 * h)
                ctx.lineTo(0.246 * w, 0.430 * h)
                ctx.lineTo(0.252 * w, 0.670 * h)
                ctx.lineTo(0.112 * w, 0.680 * h)
                ctx.closePath()
                ctx.fillStyle = "rgba(51,57,54,0.58)"
                ctx.fill()
                ctx.strokeStyle = "rgba(160,170,160,0.16)"
                ctx.lineWidth = 1
                ctx.stroke()
                ctx.beginPath()
                ctx.moveTo(0.02 * w, 0.17 * h)
                ctx.quadraticCurveTo(0.12 * w, 0.22 * h, 0.17 * w, 0.34 * h)
                ctx.quadraticCurveTo(0.21 * w, 0.43 * h, 0.19 * w, 0.52 * h)
                ctx.quadraticCurveTo(0.18 * w, 0.62 * h, 0.12 * w, 0.68 * h)
                ctx.quadraticCurveTo(0.07 * w, 0.72 * h, 0.05 * w, 0.78 * h)
                ctx.strokeStyle = "rgba(96,102,98,0.42)"
                ctx.lineWidth = 13
                ctx.lineCap = "round"
                ctx.stroke()
                ctx.strokeStyle = "#24282a"
                ctx.lineWidth = 10
                ctx.stroke()
                ctx.strokeStyle = "rgba(214,204,165,0.22)"
                ctx.lineWidth = 1
                ctx.stroke()
                ctx.restore()
                leftShore()
                ctx.strokeStyle = "rgba(170,225,235,0.10)"
                ctx.lineWidth = 9
                ctx.stroke()
                leftShore()
                ctx.strokeStyle = "rgba(165,150,105,0.34)"
                ctx.lineWidth = 3
                ctx.stroke()
                leftShore()
                ctx.strokeStyle = "rgba(155,190,165,0.45)"
                ctx.lineWidth = 1.2
                ctx.stroke()

                // Right headland, with the same shallow-water halo.
                rightShore()
                ctx.strokeStyle = "rgba(72,162,178,0.070)"
                ctx.lineWidth = 20
                ctx.stroke()
                var rightLand = ctx.createLinearGradient(0.86 * w, 0, w, h)
                rightLand.addColorStop(0, "#16231b")
                rightLand.addColorStop(0.55, "#111d17")
                rightLand.addColorStop(1, "#20301f")
                ctx.fillStyle = rightLand
                ctx.fill()
                ctx.save()
                rightShore()
                ctx.clip()
                for (var j = 0; j < 32; j++) {
                    var rx = 0.89 * w + ((j * 37.1) % (0.11 * w))
                    var ry = 0.50 * h + ((j * 43.7) % (0.44 * h))
                    dot(rx, ry, 1.0 + (j % 3) * 0.5, "rgba(32,58,42,0.35)")
                }
                ctx.restore()
                rightShore()
                ctx.strokeStyle = "rgba(170,225,235,0.09)"
                ctx.lineWidth = 8
                ctx.stroke()
                rightShore()
                ctx.strokeStyle = "rgba(165,150,105,0.32)"
                ctx.lineWidth = 3
                ctx.stroke()
                rightShore()
                ctx.strokeStyle = "rgba(155,190,165,0.42)"
                ctx.lineWidth = 1.2
                ctx.stroke()

                // Right headland path, keeper's house and a small stone jetty.
                ctx.beginPath()
                ctx.moveTo(0.888 * w, 0.455 * h)
                ctx.quadraticCurveTo(0.910 * w, 0.485 * h, 0.930 * w, 0.545 * h)
                ctx.quadraticCurveTo(0.942 * w, 0.580 * h, 0.950 * w, 0.610 * h)
                ctx.strokeStyle = "rgba(78,84,80,0.44)"
                ctx.lineWidth = 7
                ctx.lineCap = "round"
                ctx.stroke()
                ctx.strokeStyle = "rgba(214,204,165,0.16)"
                ctx.lineWidth = 1
                ctx.stroke()
                var kx = 0.898 * w
                var ky = 0.462 * h
                var kw = 0.034 * w
                var kh = 0.030 * h
                box(kx + 2, ky + 2, kw, kh, "rgba(0,0,0,0.24)", null, 0)
                box(kx, ky, kw, kh, "#1d2930", "rgba(145,160,155,0.24)", 1)
                ctx.beginPath()
                ctx.moveTo(kx, ky)
                ctx.lineTo(kx + kw * 0.5, ky - kh * 0.30)
                ctx.lineTo(kx + kw, ky)
                ctx.closePath()
                ctx.fillStyle = "#2c393d"
                ctx.fill()
                dot(kx + kw * 0.72, ky + kh * 0.58, 1.2, "#f6d365")
                // Short stone jetty into the basin.
                box(0.866 * w, 0.525 * h, 0.030 * w, 5, "#30383a",
                    "rgba(165,175,170,0.22)", 1)
                for (var jt = 0; jt < 3; jt++) {
                    dot(0.868 * w + jt * 0.010 * w, 0.525 * h + 6,
                        1.2, "rgba(150,160,155,0.38)")
                }
                lamp(0.895 * w, 0.532 * h)
                // A small beach and a parked vehicle by the station.
                ctx.beginPath()
                ctx.moveTo(0.866 * w, 0.560 * h)
                ctx.quadraticCurveTo(0.878 * w, 0.600 * h, 0.876 * w, 0.640 * h)
                ctx.lineTo(0.884 * w, 0.655 * h)
                ctx.lineTo(0.868 * w, 0.655 * h)
                ctx.quadraticCurveTo(0.862 * w, 0.610 * h, 0.866 * w, 0.560 * h)
                ctx.closePath()
                ctx.fillStyle = "rgba(166,150,104,0.16)"
                ctx.fill()
                box(0.924 * w, 0.638 * h, 0.018 * w, 0.010 * h,
                    "#3b4d66", "rgba(180,195,200,0.20)", 1)
                dot(0.927 * w, 0.640 * h, 0.7, "rgba(190,215,225,0.45)")
                lamp(0.905 * w, 0.650 * h)

                // Bottom waterfront.
                box(0.286 * w, 0.960 * h, w, 0.045 * h, "#121d16", "rgba(155,175,155,0.22)", 1)
                box(0.286 * w, 0.956 * h, w, 3, "rgba(190,205,195,0.22)", null, 0)
                box(0.286 * w, 0.946 * h, w, 0.012 * h,
                    "#2d3531", "rgba(180,190,180,0.22)", 1)
                box(0.286 * w, 0.946 * h, w, 2,
                    "rgba(190,200,190,0.20)", null, 0)
                for (var pl = 0; pl < 6; pl++) {
                    lamp(0.322 * w + pl * 0.094 * w, 0.949 * h)
                }
                for (var bw2 = 0; bw2 < 5; bw2++) {
                    var bwx = 0.300 * w + bw2 * 0.135 * w
                    box(bwx, 0.964 * h, 0.092 * w, 0.030 * h,
                        "#1b272c", "rgba(135,150,145,0.18)", 1)
                    ctx.beginPath()
                    ctx.moveTo(bwx, 0.964 * h)
                    ctx.lineTo(bwx + 0.046 * w, 0.956 * h)
                    ctx.lineTo(bwx + 0.092 * w, 0.964 * h)
                    ctx.closePath()
                    ctx.fillStyle = "#2a3639"
                    ctx.fill()
                    dot(bwx + 0.018 * w, 0.970 * h, 1.1, "#f6d365")
                    dot(bwx + 0.074 * w, 0.970 * h, 1.1, "#f6d365")
                }


                // Shipyard: warehouses, cranes, containers and a slipway.
                var sy = root.zoneRect("shipyard")
                ctx.beginPath()
                ctx.moveTo(sy.x + 0.02 * sy.w, sy.y + 0.18 * sy.h)
                ctx.lineTo(sy.x + 0.86 * sy.w, sy.y + 0.10 * sy.h)
                ctx.lineTo(sy.x + 0.96 * sy.w, sy.y + 0.82 * sy.h)
                ctx.lineTo(sy.x + 0.10 * sy.w, sy.y + 0.88 * sy.h)
                ctx.closePath()
                ctx.fillStyle = "rgba(45,54,50,0.54)"
                ctx.fill()
                ctx.strokeStyle = "rgba(150,160,150,0.16)"
                ctx.lineWidth = 1
                ctx.stroke()

                var bx = sy.x + 0.06 * sy.w
                var by = sy.y + 0.27 * sy.h
                var bw = 0.38 * sy.w
                var bh = 0.19 * sy.h
                box(bx + 4, by + 4, bw, bh, "rgba(0,0,0,0.26)", null, 0)
                box(bx, by, bw, bh, "#1b2730", "rgba(120,140,140,0.25)", 1)
                ctx.beginPath()
                ctx.moveTo(bx, by)
                ctx.lineTo(bx + bw * 0.5, by - bh * 0.30)
                ctx.lineTo(bx + bw, by)
                ctx.closePath()
                ctx.fillStyle = "#26343b"
                ctx.fill()
                ctx.strokeStyle = "rgba(150,165,160,0.25)"
                ctx.lineWidth = 1
                ctx.stroke()
                for (var k = 0; k < 3; k++) {
                    box(bx + bw * (0.12 + k * 0.27), by + bh * 0.34,
                        bw * 0.16, bh * 0.56, "#0c1216", null, 0)
                }
                dot(bx + bw * 0.05, by + bh * 0.14, 1.2, "#f6d365")
                dot(bx + bw * 0.95, by + bh * 0.14, 1.2, "#f6d365")

                var cx = sy.x + 0.63 * sy.w
                var cy = sy.y + 0.07 * sy.h
                var cw = 0.30 * sy.w
                var ch = 0.36 * sy.h
                ctx.strokeStyle = "rgba(100,112,140,0.72)"
                ctx.lineWidth = 2.4
                ctx.beginPath()
                ctx.moveTo(cx, cy + ch)
                ctx.lineTo(cx, cy)
                ctx.lineTo(cx + cw, cy)
                ctx.lineTo(cx + cw, cy + ch * 0.55)
                ctx.moveTo(cx, cy + ch * 0.50)
                ctx.lineTo(cx + cw, cy + ch * 0.50)
                ctx.moveTo(cx + 6, cy + ch)
                ctx.lineTo(cx + 18, cy + ch * 0.60)
                ctx.moveTo(cx + cw - 6, cy + ch)
                ctx.lineTo(cx + cw - 18, cy + ch * 0.60)
                ctx.stroke()
                box(cx + cw * 0.53, cy - 4, 13, 6, "#2b3448", null, 0)
                ctx.strokeStyle = "rgba(100,112,140,0.70)"
                ctx.lineWidth = 1
                ctx.beginPath()
                ctx.moveTo(cx + cw * 0.53 + 6, cy + 2)
                ctx.lineTo(cx + cw * 0.53 + 6, cy + ch * 0.45)
                ctx.stroke()
                dot(cx + cw * 0.53 + 6, cy + ch * 0.45, 1.8, "#f6d365")

                var qx = sy.x + 0.44 * sy.w
                var qy = sy.y + 0.62 * sy.h
                var colors = ["#5a3a2e", "#23565a", "#263b5c", "#5d5231"]
                for (var row = 0; row < 2; row++) {
                    for (var col = 0; col < 3; col++) {
                        var cw2 = sy.w * 0.075
                        var ch2 = sy.h * 0.038
                        var qxx = qx + col * cw2 * 1.08
                        var qyy = qy + row * ch2 * 1.10
                        box(qxx + 2, qyy + 2, cw2, ch2, "rgba(0,0,0,0.30)", null, 0)
                        box(qxx, qyy, cw2, ch2, colors[(row * 3 + col) % colors.length], null, 0)
                        ctx.beginPath()
                        ctx.moveTo(qxx + 2, qyy + ch2 * 0.30)
                        ctx.lineTo(qxx + cw2 - 2, qyy + ch2 * 0.30)
                        ctx.strokeStyle = "rgba(255,255,255,0.07)"
                        ctx.lineWidth = 1
                        ctx.stroke()
                    }
                }
                ctx.strokeStyle = "rgba(160,170,175,0.22)"
                ctx.lineWidth = 2
                ctx.beginPath()
                ctx.moveTo(sy.x + 0.78 * sy.w, sy.y + 0.82 * sy.h)
                ctx.lineTo(sy.x + 0.94 * sy.w, sy.y + 0.99 * sy.h)
                ctx.moveTo(sy.x + 0.84 * sy.w, sy.y + 0.80 * sy.h)
                ctx.lineTo(sy.x + 0.99 * sy.w, sy.y + 0.96 * sy.h)
                ctx.stroke()
                // A few yard vehicles and a small parking apron.
                box(sy.x + 0.05 * sy.w, sy.y + 0.52 * sy.h,
                    0.16 * sy.w, 0.045 * sy.h, "rgba(38,43,44,0.72)",
                    "rgba(150,160,155,0.16)", 1)
                var carTones = ["#3b4d66", "#5b3c33", "#42584a", "#4a4a56"]
                for (var cv = 0; cv < 4; cv++) {
                    var carx = sy.x + 0.065 * sy.w + cv * 0.035 * sy.w
                    var cary = sy.y + 0.532 * sy.h
                    box(carx, cary, 0.024 * sy.w, 0.014 * sy.h,
                        carTones[cv], null, 0)
                    dot(carx + 0.006 * sy.w, cary + 0.004 * sy.h,
                        0.7, "rgba(190,215,225,0.45)")
                }
                lamp(sy.x + 0.15 * sy.w, sy.y + 0.55 * sy.h)
                lamp(sy.x + 0.70 * sy.w, sy.y + 0.80 * sy.h)

                // Transit shed and two small tanks between the shipyard and quay.
                box(0.016 * w, 0.338 * h, 0.172 * w, 0.078 * h,
                    "rgba(46,53,50,0.54)", "rgba(150,160,150,0.14)", 1)
                var tbx = 0.026 * w
                var tby = 0.345 * h
                var tbw = 0.095 * w
                var tbh = 0.045 * h
                box(tbx + 3, tby + 3, tbw, tbh, "rgba(0,0,0,0.24)", null, 0)
                box(tbx, tby, tbw, tbh, "#1c2830", "rgba(135,150,145,0.22)", 1)
                ctx.beginPath()
                ctx.moveTo(tbx, tby)
                ctx.lineTo(tbx + tbw * 0.5, tby - tbh * 0.28)
                ctx.lineTo(tbx + tbw, tby)
                ctx.closePath()
                ctx.fillStyle = "#2a373b"
                ctx.fill()
                for (var td = 0; td < 3; td++) {
                    box(tbx + tbw * (0.12 + td * 0.27), tby + tbh * 0.36,
                        tbw * 0.16, tbh * 0.52, "#0c1216", null, 0)
                }
                dot(tbx + tbw * 0.05, tby + tbh * 0.14, 1.1, "#f6d365")
                dot(tbx + tbw * 0.95, tby + tbh * 0.14, 1.1, "#f6d365")
                var tankx = 0.157 * w
                var tanky = 0.365 * h
                for (var tk = 0; tk < 2; tk++) {
                    var tx = tankx + tk * 0.024 * w
                    dot(tx + 2, tanky + 2, 8.5, "rgba(0,0,0,0.28)")
                    dot(tx, tanky, 8.0, "#3b4448")
                    dot(tx, tanky, 6.0, "#242d31")
                    dot(tx - 2, tanky - 2, 2.0, "rgba(180,195,195,0.25)")
                }
                lamp(0.145 * w, 0.405 * h)

                // Dry dock: a cut stone basin with a gantry over it.
                var dd = root.zoneRect("drydock")
                box(dd.x + 0.02 * dd.w, dd.y + 0.06 * dd.h,
                    0.92 * dd.w, 0.88 * dd.h, "rgba(52,58,56,0.62)",
                    "rgba(160,170,160,0.18)", 1)
                var dx = dd.x + 0.13 * dd.w
                var dy = dd.y + 0.24 * dd.h
                var dw = 0.68 * dd.w
                var dh = 0.48 * dd.h
                box(dx, dy, dw, dh, "#070d10", "rgba(95,110,115,0.62)", 5)
                box(dx + 4, dy + 4, dw - 8, dh - 8, null, "rgba(160,175,175,0.20)", 1)
                ctx.save()
                ctx.beginPath()
                ctx.rect(dx + 4, dy + 4, dw - 8, dh - 8)
                ctx.clip()
                ctx.strokeStyle = "rgba(251,113,133,0.10)"
                ctx.lineWidth = 1
                for (var hx = dx - dh; hx < dx + dw; hx += 18) {
                    ctx.beginPath()
                    ctx.moveTo(hx, dy + dh)
                    ctx.lineTo(hx + dh, dy)
                    ctx.stroke()
                }
                ctx.restore()
                ctx.strokeStyle = "rgba(140,150,155,0.20)"
                ctx.lineWidth = 1
                ctx.beginPath()
                ctx.moveTo(dx + dw * 0.15, dy + dh * 0.50)
                ctx.lineTo(dx + dw * 0.85, dy + dh * 0.50)
                ctx.stroke()
                for (var b = 0; b < 5; b++) {
                    box(dx + dw * 0.26 + b * dw * 0.10, dy + dh * 0.46, 8, 3,
                        "rgba(170,180,180,0.22)", null, 0)
                }
                ctx.strokeStyle = "rgba(110,120,140,0.72)"
                ctx.lineWidth = 2
                ctx.beginPath()
                ctx.moveTo(dx + 4, dy - 8)
                ctx.lineTo(dx + 4, dy - 30)
                ctx.lineTo(dx + dw - 4, dy - 30)
                ctx.lineTo(dx + dw - 4, dy - 8)
                ctx.moveTo(dx + dw * 0.50, dy - 30)
                ctx.lineTo(dx + dw * 0.50, dy - 12)
                ctx.stroke()
                box(dx + dw * 0.42, dy - 34, 14, 6, "#2b3448", null, 0)
                box(dd.x + 0.03 * dd.w, dd.y + 0.07 * dd.h,
                    0.16 * dd.w, 0.10 * dd.h, "#1a252c",
                    "rgba(140,150,150,0.25)", 1)
                dot(dd.x + 0.06 * dd.w, dd.y + 0.10 * dd.h, 1.3, "#f6d365")
                lamp(dx - 6, dy - 16)
                lamp(dx + dw + 6, dy - 16)

                // Quay wall, walkway, warehouse, office and lamps.
                var q = root.zoneRect("quay")
                box(q.x - 0.040 * w, q.y + 0.02 * h, 0.034 * w, q.h * 0.92,
                    "rgba(42,45,46,0.72)", "rgba(140,150,150,0.16)", 1)
                box(q.x - 3, q.y + 8, 9, q.h - 16, "#2b3338",
                    "rgba(150,160,165,0.35)", 1)
                ctx.strokeStyle = "rgba(170,180,180,0.16)"
                ctx.lineWidth = 1
                for (var jy = q.y + 20; jy < q.y + q.h - 12; jy += 13) {
                    ctx.beginPath()
                    ctx.moveTo(q.x - 3, jy)
                    ctx.lineTo(q.x + 6, jy)
                    ctx.stroke()
                }
                for (var fy = q.y + 24; fy < q.y + q.h - 14; fy += 26) {
                    box(q.x + 6, fy, 3, 7, "rgba(12,16,18,0.75)", null, 0)
                    dot(q.x + 2, fy - 8, 1.5, "rgba(170,180,180,0.45)")
                }
                for (var ly = q.y + 40; ly < q.y + q.h - 12; ly += 48) {
                    lamp(q.x - 12, ly)
                }
                var wx = q.x - 0.098 * w
                var wy = q.y + 0.03 * h
                var ww = 0.065 * w
                var wh = q.h * 0.26
                box(wx + 3, wy + 3, ww, wh, "rgba(0,0,0,0.26)", null, 0)
                box(wx, wy, ww, wh, "#1b2630", "rgba(140,155,155,0.25)", 1)
                ctx.beginPath()
                ctx.moveTo(wx, wy)
                ctx.lineTo(wx + ww * 0.5, wy - wh * 0.26)
                ctx.lineTo(wx + ww, wy)
                ctx.closePath()
                ctx.fillStyle = "#26343b"
                ctx.fill()
                for (var k = 0; k < 3; k++) {
                    box(wx + ww * (0.12 + k * 0.27), wy + wh * 0.36,
                        ww * 0.16, wh * 0.54, "#0c1216", null, 0)
                }
                dot(wx + ww * 0.05, wy + wh * 0.13, 1.1, "#f6d365")
                dot(wx + ww * 0.95, wy + wh * 0.13, 1.1, "#f6d365")
                var ox = q.x - 0.075 * w
                var oy = q.y + 0.17 * h
                var ow = 0.035 * w
                var oh = q.h * 0.13
                box(ox + 2, oy + 2, ow, oh, "rgba(0,0,0,0.24)", null, 0)
                box(ox, oy, ow, oh, "#1a252c", "rgba(150,160,160,0.22)", 1)
                ctx.beginPath()
                ctx.moveTo(ox, oy)
                ctx.lineTo(ox + ow * 0.5, oy - oh * 0.30)
                ctx.lineTo(ox + ow, oy)
                ctx.closePath()
                ctx.fillStyle = "#26343b"
                ctx.fill()
                dot(ox + ow * 0.7, oy + oh * 0.55, 1.3, "#f6d365")
                // A small quay crane reaching over the berth.
                var qmx = q.x - 0.055 * w
                var qmy = q.y + 0.055 * h
                ctx.strokeStyle = "rgba(110,122,140,0.70)"
                ctx.lineWidth = 2
                ctx.beginPath()
                ctx.moveTo(qmx, qmy + 30)
                ctx.lineTo(qmx, qmy)
                ctx.lineTo(qmx + 0.035 * w, qmy - 4)
                ctx.stroke()
                ctx.strokeStyle = "rgba(110,122,140,0.55)"
                ctx.lineWidth = 1
                ctx.beginPath()
                ctx.moveTo(qmx + 0.032 * w, qmy - 3)
                ctx.lineTo(qmx + 0.032 * w, qmy + 16)
                ctx.stroke()
                dot(qmx + 0.032 * w, qmy + 17, 1.8, "#f6d365")

                // Finger piers and the main dock walkway.
                var sl = root.zoneRect("slips")
                var wy2 = sl.y + 0.012 * h
                box(sl.x + 0.02 * w, wy2 + 7, sl.w - 0.04 * w, 15, "rgba(0,0,0,0.28)", null, 0)
                box(sl.x - 0.012 * w, wy2, sl.w + 0.024 * w, 14, "#3b2e22",
                    "rgba(235,205,160,0.22)", 1)
                box(sl.x - 0.012 * w, wy2, sl.w + 0.024 * w, 2, "#7c5b3d", null, 0)
                ctx.strokeStyle = "rgba(235,205,160,0.14)"
                ctx.lineWidth = 1
                for (var px = sl.x - 0.012 * w; px < sl.x + sl.w + 0.012 * w; px += 13) {
                    ctx.beginPath()
                    ctx.moveTo(px, wy2 + 2)
                    ctx.lineTo(px, wy2 + 13)
                    ctx.stroke()
                }
                for (var f = 0; f < 7; f++) {
                    var fx = sl.x + sl.w * (0.06 + f * 0.13)
                    var fy = wy2 + 12
                    var fh = sl.h - 0.026 * h
                    box(fx - 2, fy + 3, 11, fh, "rgba(0,0,0,0.28)", null, 0)
                    box(fx, fy, 9, fh, "#33271e", "rgba(235,205,160,0.24)", 1)
                    box(fx, fy, 9, 2, "#805f3f", null, 0)
                    ctx.strokeStyle = "rgba(235,205,160,0.12)"
                    ctx.lineWidth = 1
                    for (var pp = fy + 12; pp < fy + fh - 4; pp += 10) {
                        ctx.beginPath()
                        ctx.moveTo(fx + 1, pp)
                        ctx.lineTo(fx + 8, pp)
                        ctx.stroke()
                    }
                    if (f % 2 === 0) {
                        box(fx - 3, fy + 7, 15, 8, "#434b4c", "rgba(185,195,190,0.22)", 1)
                        dot(fx + 4.5, fy + 11, 1.3, "rgba(190,205,205,0.45)")
                    }
                    dot(fx + 4.5, fy + fh - 4, 2.0, "rgba(185,195,200,0.55)")
                    dot(fx + 4.5, fy + fh + 1, 3.0, "rgba(200,225,230,0.10)")
                    if (f % 2 === 0) lamp(fx + 4.5, wy2 + 5)
                }
                // Pilings, railings and the dock entrance.
                for (var dp = sl.x; dp < sl.x + sl.w; dp += 0.042 * w) {
                    dot(dp, wy2 + 17, 2.4, "rgba(24,30,30,0.65)")
                    dot(dp, wy2 + 17, 1.0, "rgba(180,200,205,0.18)")
                }
                ctx.strokeStyle = "rgba(205,190,155,0.18)"
                ctx.lineWidth = 1
                ctx.beginPath()
                ctx.moveTo(sl.x - 0.012 * w, wy2 + 2)
                ctx.lineTo(sl.x + sl.w + 0.012 * w, wy2 + 2)
                ctx.stroke()
                box(sl.x - 0.018 * w, wy2 - 12, 3, 15, "#3b3b38", null, 0)
                box(sl.x + sl.w + 0.015 * w, wy2 - 12, 3, 15, "#3b3b38", null, 0)
                lamp(sl.x - 0.016 * w, wy2 - 13)
                lamp(sl.x + sl.w + 0.017 * w, wy2 - 13)
                box(0.286 * w, 0.958 * h, w, 3, "rgba(150,165,155,0.18)", null, 0)

                // Anchorage buoys and a faint swinging circle.
                var a = root.zoneRect("anchorage")
                ctx.strokeStyle = "rgba(160,170,185,0.10)"
                ctx.lineWidth = 1
                for (var t = 0; t < 28; t++) {
                    var aa = t / 28 * Math.PI * 2
                    ctx.beginPath()
                    ctx.arc(a.x + a.w * 0.5, a.y + a.h * 0.5,
                            Math.min(a.w, a.h) * 0.45, aa, aa + 0.10)
                    ctx.stroke()
                }
                for (var ab = 0; ab < 3; ab++) {
                    var ax = a.x + 0.18 * a.w + ab * 0.24 * a.w
                    var ay = a.y + 0.22 * a.h + (ab % 2) * 0.18 * a.h
                    ctx.strokeStyle = "rgba(150,165,175,0.22)"
                    ctx.lineWidth = 1
                    ctx.beginPath()
                    ctx.moveTo(ax, ay + 2)
                    ctx.lineTo(ax - 6, ay + 14)
                    ctx.stroke()
                    dot(ax, ay, 3.2, "rgba(220,225,230,0.45)")
                    dot(ax, ay, 1.2, "#f6d365")
                    ctx.save()
                    ctx.translate(ax, ay)
                    ctx.scale(1, 0.45)
                    ctx.beginPath()
                    ctx.arc(0, 0, 9, 0, Math.PI * 2)
                    ctx.strokeStyle = "rgba(190,220,225,0.12)"
                    ctx.lineWidth = 1
                    ctx.stroke()
                    ctx.restore()
                }

                // Channel centreline and buoys.
                ctx.strokeStyle = "rgba(246,211,101,0.13)"
                ctx.lineWidth = 1
                for (var c = 0; c < 9; c++) {
                    var tt = c / 9
                    var chx = 0.60 * w - Math.sin(tt * Math.PI) * 0.035 * w
                    var chy = 0.41 * h + tt * 0.19 * h
                    ctx.beginPath()
                    ctx.moveTo(chx, chy)
                    ctx.lineTo(chx, chy + 4)
                    ctx.stroke()
                }
                glow(0.43 * w, 0.412 * h, 16, "rgba(251,113,133,0.24)", "rgba(251,113,133,0)")
                dot(0.43 * w, 0.412 * h, 2.4, "rgba(251,113,133,0.95)")
                glow(0.70 * w, 0.408 * h, 16, "rgba(94,234,212,0.22)", "rgba(94,234,212,0)")
                dot(0.70 * w, 0.408 * h, 2.4, "rgba(94,234,212,0.9)")

                // Breakwater: stone body, walkway, railings and the lighthouse.
                ctx.beginPath()
                ctx.moveTo(0.882 * w, 0.424 * h)
                ctx.lineTo(0.680 * w, 0.424 * h)
                ctx.quadraticCurveTo(0.660 * w, 0.424 * h, 0.658 * w, 0.443 * h)
                ctx.quadraticCurveTo(0.660 * w, 0.462 * h, 0.680 * w, 0.462 * h)
                ctx.lineTo(0.882 * w, 0.462 * h)
                ctx.closePath()
                ctx.fillStyle = "rgba(0,0,0,0.30)"
                ctx.save()
                ctx.translate(0, 4)
                ctx.fill()
                ctx.restore()
                ctx.fillStyle = "#2b3335"
                ctx.fill()
                ctx.strokeStyle = "rgba(145,158,155,0.30)"
                ctx.lineWidth = 1
                ctx.stroke()
                for (var sx = 0.682 * w; sx < 0.878 * w; sx += 7) {
                    dot(sx + Math.sin(sx * 0.05) * 2, 0.427 * h, 1.3, "rgba(135,145,140,0.34)")
                    dot(sx + Math.cos(sx * 0.04) * 2, 0.453 * h, 1.7, "rgba(125,135,130,0.30)")
                }
                box(0.680 * w, 0.431 * h, 0.200 * w, 0.009 * h,
                    "#555a56", "rgba(205,205,195,0.25)", 1)
                ctx.strokeStyle = "rgba(210,210,200,0.20)"
                ctx.lineWidth = 1
                ctx.beginPath()
                ctx.moveTo(0.681 * w, 0.430 * h)
                ctx.lineTo(0.879 * w, 0.430 * h)
                ctx.moveTo(0.681 * w, 0.441 * h)
                ctx.lineTo(0.879 * w, 0.441 * h)
                ctx.stroke()
                for (var bl = 0; bl < 5; bl++) {
                    var blx = 0.700 * w + bl * 0.042 * w
                    glow(blx, 0.431 * h, 11, "rgba(246,211,101,0.16)", "rgba(246,211,101,0)")
                    dot(blx, 0.431 * h, 1.2, "#f6d365")
                }
                for (var rx = 0.682 * w; rx < 0.878 * w; rx += 9) {
                    dot(rx, 0.423 * h, 1.4, "rgba(170,180,175,0.30)")
                    dot(rx + 3, 0.463 * h, 1.7, "rgba(180,195,190,0.24)")
                }
                // Foam where the breakwater meets the basin.
                ctx.strokeStyle = "rgba(190,225,230,0.10)"
                ctx.lineWidth = 3
                ctx.beginPath()
                ctx.moveTo(0.680 * w, 0.464 * h)
                ctx.lineTo(0.880 * w, 0.464 * h)
                ctx.stroke()
                var lx = 0.660 * w
                var ly = 0.443 * h
                glow(lx, ly, 36, "rgba(246,211,101,0.36)", "rgba(246,211,101,0)")
                dot(lx, ly, 11, "rgba(28,36,40,0.95)")
                dot(lx, ly, 7.2, "#dfe5e6")
                ctx.strokeStyle = "rgba(251,113,133,0.70)"
                ctx.lineWidth = 2
                ctx.beginPath()
                ctx.arc(lx, ly, 8.0, 0, Math.PI * 2)
                ctx.stroke()
                dot(lx, ly, 3.0, "#f6d365")
                dot(lx - 1, ly - 1, 1.0, "#fff6cf")

                // Right headland trees, rocks and coastguard station.
                for (var tr = 0; tr < 11; tr++) {
                    tree(0.892 * w + (tr % 4) * 0.021 * w,
                         0.655 * h + Math.floor(tr / 4) * 0.038 * h,
                         3.4 + (tr % 3) * 1.1)
                }
                for (var rr = 0; rr < 24; rr++) {
                    dot(0.866 * w + Math.sin(rr * 1.7) * 3.5,
                        0.50 * h + rr * 0.019 * h,
                        1.2 + (rr % 3) * 0.5, "rgba(134,143,135,0.46)")
                }
                // Trees and shrubs on the left shore.
                tree(0.022 * w, 0.385 * h, 5.2)
                tree(0.048 * w, 0.408 * h, 3.8)
                tree(0.012 * w, 0.560 * h, 4.6)
                tree(0.036 * w, 0.588 * h, 3.4)
                tree(0.014 * w, 0.900 * h, 4.8)
                tree(0.008 * w, 0.938 * h, 3.2)
                for (var lr = 0; lr < 16; lr++) {
                    dot(0.238 * w + Math.sin(lr * 2.1) * 3,
                        0.12 * h + lr * 0.052 * h,
                        1.0 + (lr % 3) * 0.4, "rgba(135,142,132,0.34)")
                }
                box(0.906 * w, 0.548 * h, 0.072 * w, 0.100 * h,
                    "rgba(49,56,53,0.54)", "rgba(150,160,150,0.14)", 1)
                var cgx = 0.916 * w
                var cgy = 0.575 * h
                var cgw = 0.052 * w
                var cgh = 0.055 * h
                box(cgx + 3, cgy + 3, cgw, cgh, "rgba(0,0,0,0.24)", null, 0)
                box(cgx, cgy, cgw, cgh, "#1a252c", "rgba(140,155,150,0.24)", 1)
                ctx.beginPath()
                ctx.moveTo(cgx, cgy)
                ctx.lineTo(cgx + cgw * 0.5, cgy - cgh * 0.28)
                ctx.lineTo(cgx + cgw, cgy)
                ctx.closePath()
                ctx.fillStyle = "#29363b"
                ctx.fill()
                dot(cgx + cgw * 0.7, cgy + cgh * 0.55, 1.4, "#f6d365")
                ctx.strokeStyle = "rgba(160,175,170,0.35)"
                ctx.lineWidth = 1
                ctx.beginPath()
                ctx.moveTo(cgx + cgw * 0.5, cgy - cgh * 0.28)
                ctx.lineTo(cgx + cgw * 0.5, cgy - cgh * 0.7)
                ctx.stroke()
                lamp(cgx + cgw * 0.5, cgy + cgh * 0.1)

                // A soft vignette gives the chart depth at the edges.
                var vig = ctx.createRadialGradient(0.50 * w, 0.50 * h, 0.30 * w,
                                                   0.50 * w, 0.50 * h, 0.82 * w)
                vig.addColorStop(0, "rgba(0,0,0,0)")
                vig.addColorStop(1, "rgba(0,0,0,0.28)")
                ctx.fillStyle = vig
                ctx.fillRect(0, 0, w, h)
            }
        }

        Item {
            id: beam
            visible: root.visible && scene.width > 0
            width: 280
            height: 280
            x: 0.662 * scene.width - 140
            y: 0.443 * scene.height - 140
            z: 1

            Canvas {
                anchors.fill: parent
                onPaint: {
                    var ctx = getContext("2d")
                    var c = width / 2
                    ctx.clearRect(0, 0, width, height)
                    var g = ctx.createLinearGradient(c, c, 6, c)
                    g.addColorStop(0, "rgba(246,211,101,0.10)")
                    g.addColorStop(1, "rgba(246,211,101,0.0)")
                    ctx.beginPath()
                    ctx.moveTo(c, c)
                    ctx.lineTo(6, c - 30)
                    ctx.lineTo(6, c + 30)
                    ctx.closePath()
                    ctx.fillStyle = g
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
                waterArt.requestPaint()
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
                        color: modelData === "quay" ? theme.yellow
                             : modelData === "drydock" ? theme.red : theme.dim
                        font.family: theme.mono
                        font.pixelSize: 8
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.8
                        elide: Text.ElideRight
                        style: Text.Outline
                        styleColor: "#04080f"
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
                        style: Text.Outline
                        styleColor: "#04080f"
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

        Rectangle {
            visible: bridge.harborBoats.length === 0
            x: scene.width * 0.245 - 1
            y: emptyNotice.y + 20
            width: 2
            height: 34
            color: Qt.rgba(0.66, 0.58, 0.42, 0.46)
            z: 29
        }

        Rectangle {
            visible: bridge.harborBoats.length === 0
            x: scene.width * 0.245
            y: emptyNotice.y + 35
            width: Math.max(0, emptyNotice.x - x - 2)
            height: 1
            color: Qt.rgba(0.66, 0.58, 0.42, 0.34)
            z: 29
        }

        Rectangle {
            id: emptyNotice
            visible: bridge.harborBoats.length === 0
            x: Math.max(18, scene.width * 0.268)
            y: Math.max(18, scene.height * 0.470)
            width: 300
            height: noticeColumn.implicitHeight + 26
            radius: 9
            color: Qt.rgba(0.018, 0.032, 0.050, 0.90)
            border.width: 1
            border.color: Qt.rgba(0.72, 0.62, 0.42, 0.38)
            z: 30

            Column {
                id: noticeColumn
                x: 16
                y: 13
                width: parent.width - 32
                spacing: 7

                Row {
                    spacing: 6
                    Rectangle {
                        width: 5; height: 5; radius: 3
                        anchors.verticalCenter: parent.verticalCenter
                        color: theme.yellow
                    }
                    Text {
                        text: "DOCKMASTER"
                        color: theme.muted
                        font.family: theme.mono
                        font.pixelSize: 8
                        font.letterSpacing: 1.0
                    }
                }
                Text {
                    width: parent.width
                    text: "The harbor is quiet"
                    color: theme.white
                    font.pixelSize: 15
                    font.weight: Font.DemiBold
                }
                Text {
                    width: parent.width
                    text: "The water is calm. Launch a boat and it will get to work."
                    color: theme.dim
                    font.pixelSize: 10
                    wrapMode: Text.Wrap
                    lineHeight: 1.3
                }
                HarborButton {
                    text: "Launch a boat"
                    icon: "plus"
                    primary: true
                    onClicked: root.newAgentRequested()
                }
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
