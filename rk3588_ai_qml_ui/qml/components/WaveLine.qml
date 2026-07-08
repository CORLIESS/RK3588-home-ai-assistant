import QtQuick 2.15

Canvas {
    id: wave

    property real level: 0.5
    property real phase: 0
    property color primaryColor: "#FFFFFF"
    property color accentColor: "#89D9FF"

    onPaint: {
        var ctx = getContext("2d")
        ctx.clearRect(0, 0, width, height)
        ctx.lineCap = "round"

        for (var layer = 0; layer < 11; layer++) {
            var alpha = 0.54 - layer * 0.035
            var amp = (28 + layer * 7) * level
            var y0 = height / 2
            ctx.beginPath()
            ctx.lineWidth = layer === 0 ? 2.8 : 1.1
            ctx.strokeStyle = layer % 3 === 0 ? accentColor : primaryColor
            ctx.globalAlpha = Math.max(0.08, alpha)

            for (var x = 0; x <= width; x += 5) {
                var t = x / width
                var falloff = Math.sin(Math.PI * t)
                var y = y0
                        + Math.sin(x * 0.012 + phase + layer * 0.39) * amp * falloff
                        + Math.sin(x * 0.027 - phase * 0.7 + layer) * amp * 0.18 * falloff
                if (x === 0) {
                    ctx.moveTo(x, y)
                } else {
                    ctx.lineTo(x, y)
                }
            }
            ctx.stroke()
        }

        ctx.globalAlpha = 0.42
        ctx.lineWidth = 1
        ctx.strokeStyle = "#FFFFFF"
        ctx.beginPath()
        ctx.moveTo(0, height / 2)
        ctx.lineTo(width, height / 2)
        ctx.stroke()
        ctx.globalAlpha = 1
    }

    Timer {
        interval: 16
        repeat: true
        running: true
        onTriggered: {
            wave.phase += 0.042
            wave.requestPaint()
        }
    }

    Behavior on level {
        NumberAnimation { duration: 130; easing.type: Easing.OutCubic }
    }
}
