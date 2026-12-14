import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string boxId: ""
    property string zone: "slips"
    property string status: "done"
    property string task: ""
    property string repo: ""
    property string harness: ""
    property string model: ""
    property string statusLabel: ""
    property bool live: true
    property bool stopSoon: false
    property bool animate: true
    property bool selected: false
    property real scaleFactor: 1.0
    signal opened(string boxId)
    signal hovered(string boxId)
    signal unhovered()

    width: 92
    height: 96
    scale: scaleFactor
    transformOrigin: Item.Center

    function zoneTone() {
        switch (zone) {
        case "shipyard":  return theme.purple
        case "water":     return theme.blue
        case "drydock":   return theme.red
        case "quay":      return theme.yellow
        case "slips":     return theme.white
        case "anchorage": return theme.muted
        default:          return theme.muted
        }
    }

    function harnessCode() {
        switch (harness) {
        case "prime-agent": return "PA"
        case "opencode":    return "OC"
        case "claude":      return "CL"
        case "codex":       return "CX"
        case "pi":          return "PI"
        case "kimi":        return "KM"
        case "mistral":     return "MI"
        case "gemini":      return "GM"
        case "opencode-go": return "OG"
        }
        return (harness || "?").slice(0, 2).toUpperCase()
    }

    function repoToneHex() {
        if (!repo) return "#767ea3"
        var hash = 0
        for (var i = 0; i < repo.length; i++) hash = (hash * 31 + repo.charCodeAt(i)) % 997
        var tones = ["#5b9dff", "#b18cff", "#f6d365", "#67e8f9", "#f7f8ff"]
        return tones[hash % tones.length]
    }

    function statusTone() {
        switch (status) {
        case "error":     return theme.red
        case "working":   return theme.blue
        case "needs-you": return theme.yellow
        case "building":  return theme.purple
        case "done":      return theme.white
        default:          return theme.muted
        }
    }

    Item {
        id: bob
        anchors.fill: parent

        SequentialAnimation on y {
            running: root.animate && root.zone === "water"
            loops: Animation.Infinite
            NumberAnimation { to: -2.5; duration: 1400; easing.type: Easing.InOutSine }
            NumberAnimation { to: 0.0; duration: 1400; easing.type: Easing.InOutSine }
        }

        Rectangle {
            anchors.fill: parent
            anchors.bottomMargin: 22
            radius: 10
            color: root.selected ? Qt.rgba(theme.accent.r, theme.accent.g, theme.accent.b, 0.12)
                                 : hover.hovered ? theme.hover : "transparent"
            border.width: root.selected ? 1 : 0
            border.color: Qt.rgba(theme.accent.r, theme.accent.g, theme.accent.b, 0.75)
        }

        Rectangle {
            x: 15
            y: 59
            width: 62
            height: 9
            radius: 4
            color: "#0d1424"
        }

        Canvas {
            id: hull
            width: 92
            height: 70
            anchors.top: parent.top

            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)

                // Wake for a boat at work.
                if (root.zone === "water") {
                    ctx.beginPath()
                    ctx.moveTo(8, 52)
                    ctx.lineTo(-4, 58)
                    ctx.moveTo(8, 58)
                    ctx.lineTo(0, 64)
                    ctx.strokeStyle = "rgba(91,157,255,0.35)"
                    ctx.lineWidth = 1.4
                    ctx.stroke()
                }

                // Hull. The same silhouette for every boat.
                ctx.beginPath()
                ctx.moveTo(8, 45)
                ctx.lineTo(80, 45)
                ctx.quadraticCurveTo(70, 62, 46, 62)
                ctx.quadraticCurveTo(24, 62, 14, 54)
                ctx.closePath()
                ctx.fillStyle = "#141b2e"
                ctx.fill()
                ctx.strokeStyle = "#3b4472"
                ctx.lineWidth = 1.4
                ctx.stroke()

                ctx.beginPath()
                ctx.moveTo(9, 45)
                ctx.lineTo(79, 45)
                ctx.strokeStyle = "#4a5688"
                ctx.lineWidth = 1
                ctx.stroke()

                // Small cabin.
                ctx.beginPath()
                ctx.rect(31, 32, 23, 13)
                ctx.fillStyle = "#1a2238"
                ctx.fill()
                ctx.strokeStyle = "#3b4472"
                ctx.stroke()

                // Mast and a quiet sail.
                ctx.beginPath()
                ctx.moveTo(42, 12)
                ctx.lineTo(42, 32)
                ctx.strokeStyle = "#4b5685"
                ctx.lineWidth = 1.4
                ctx.stroke()

                ctx.beginPath()
                ctx.moveTo(43, 13)
                ctx.lineTo(63, 32)
                ctx.lineTo(43, 32)
                ctx.closePath()
                ctx.fillStyle = "#1b2440"
                ctx.fill()
                ctx.strokeStyle = "#303a60"
                ctx.lineWidth = 1
                ctx.stroke()

                // A small bow light.
                ctx.beginPath()
                ctx.arc(78, 42, 1.4, 0, Math.PI * 2)
                ctx.fillStyle = "#5f6b98"
                ctx.fill()

                // Repo pennant at the bow: same flag, stable color per repo.
                ctx.beginPath()
                ctx.moveTo(76, 27)
                ctx.lineTo(76, 43)
                ctx.strokeStyle = "#4b5685"
                ctx.lineWidth = 1
                ctx.stroke()
                ctx.beginPath()
                ctx.moveTo(76, 28)
                ctx.lineTo(87, 31.5)
                ctx.lineTo(76, 35)
                ctx.closePath()
                ctx.fillStyle = root.repoToneHex()
                ctx.fill()
                ctx.strokeStyle = "rgba(10,12,20,0.5)"
                ctx.lineWidth = 0.7
                ctx.stroke()

                // A soft reflection and ripple lines ground the boat in the water.
                ctx.save()
                ctx.translate(46, 61)
                ctx.scale(1, 0.18)
                ctx.beginPath()
                ctx.arc(0, 0, 30, 0, Math.PI * 2)
                ctx.fillStyle = "rgba(91,157,255,0.055)"
                ctx.fill()
                ctx.restore()
                ctx.strokeStyle = "rgba(91,157,255,0.10)"
                ctx.lineWidth = 1
                ctx.beginPath()
                ctx.moveTo(22, 64)
                ctx.lineTo(70, 64)
                ctx.moveTo(28, 68)
                ctx.lineTo(64, 68)
                ctx.stroke()

                // Docked boats have lines to the pier; a quay boat leans on the wall.
                ctx.strokeStyle = "rgba(148,163,184,0.22)"
                ctx.lineWidth = 1
                if (root.zone === "slips") {
                    ctx.beginPath()
                    ctx.moveTo(15, 55)
                    ctx.lineTo(4, 62)
                    ctx.moveTo(77, 55)
                    ctx.lineTo(88, 62)
                    ctx.stroke()
                } else if (root.zone === "quay") {
                    ctx.beginPath()
                    ctx.moveTo(12, 55)
                    ctx.lineTo(1, 61)
                    ctx.stroke()
                }
            }

            Component.onCompleted: requestPaint()
        }

        // Harness monogram on the sail.
        Text {
            x: 46
            y: 21
            width: 15
            height: 10
            horizontalAlignment: Text.AlignHCenter
            text: root.harnessCode()
            color: root.selected ? theme.text : theme.dim
            font.family: theme.mono
            font.pixelSize: 7
            font.weight: Font.DemiBold
        }

        // A quiet clock when the sandbox will sleep soon.
        Icon {
            visible: root.stopSoon
            name: "clock"
            size: 9
            x: 2
            y: 3
            color: theme.yellow
        }

        // The one small thing that carries the state.
        Rectangle {
            id: lamp
            width: 16
            height: 16
            radius: 8
            x: 34
            y: 3
            color: Qt.rgba(root.zoneTone().r, root.zoneTone().g, root.zoneTone().b, 0.16)
            SequentialAnimation on opacity {
                running: root.animate && (root.status === "working" ||
                         root.status === "needs-you" || root.status === "error")
                loops: Animation.Infinite
                NumberAnimation { to: 0.35; duration: 900; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1.0; duration: 900; easing.type: Easing.InOutSine }
            }
        }
        Rectangle {
            width: 6
            height: 6
            radius: 3
            x: 39
            y: 8
            color: root.zoneTone()
            opacity: root.live ? 1.0 : 0.55
        }

        Column {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.topMargin: 68
            spacing: 2

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: root.task || "boat"
                color: root.selected ? theme.white : theme.text
                font.pixelSize: 9
                elide: Text.ElideRight
                maximumLineCount: 1
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: root.statusLabel.toUpperCase()
                color: root.statusTone()
                font.pixelSize: 7
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 0.7
                elide: Text.ElideRight
            }
        }
    }

    onZoneChanged: hull.requestPaint()
    onStatusChanged: hull.requestPaint()
    onRepoChanged: hull.requestPaint()

    HoverHandler {
        id: hover
        onHoveredChanged: {
            if (hovered) root.hovered(root.boxId)
            else root.unhovered()
        }
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: root.opened(root.boxId)
    }

    Accessible.name: root.task
    Accessible.description: root.statusLabel
}
