import QtQuick

// Заставка: лилия распускается, ноты взлетают с лепестков и превращаются в название
Rectangle {
    id: splash
    color: Theme.bg
    property real t: 0                       // время в секундах, им управляется всё
    readonly property real end: 5.0
    readonly property real unit: Math.min(width / 1180, height / 740)
    readonly property real flowerY: height * 0.64
    readonly property real textY: height * 0.22

    // 0..1 на отрезке [from, to] с мягким началом и концом
    function phase(from, to) {
        const x = Math.max(0, Math.min(1, (t - from) / (to - from)))
        return x * x * (3 - 2 * x)
    }
    function mix(a, b, k) { return a + (b - a) * k }
    function skip() { if (t < end - 0.5) { timeline.stop(); fade.start() } }

    opacity: 1 - phase(end - 0.5, end)
    visible: opacity > 0

    NumberAnimation { id: timeline; target: splash; property: "t"; from: 0; to: splash.end; duration: splash.end * 1000; running: true }
    NumberAnimation { id: fade; target: splash; property: "t"; from: splash.end - 0.5; to: splash.end; duration: 500 }
    MouseArea { anchors.fill: parent; hoverEnabled: true; onClicked: splash.skip(); onWheel: wheel => wheel.accepted = true }

    FontLoader { id: gothic; source: "../fonts/UnifrakturMaguntia.ttf" }

    // Лилия: стебель, свечение, 3 узких задних и 3 широких передних лепестка
    Item {
        x: splash.width / 2
        y: splash.flowerY
        scale: splash.unit * (0.96 + 0.04 * splash.phase(0, 4))

        Canvas {  // свечение
            x: -320; y: -320; width: 640; height: 640
            opacity: splash.phase(0.3, 1.8)
            onPaint: {
                const c = getContext("2d")
                const g = c.createRadialGradient(320, 320, 20, 320, 320, 320)
                g.addColorStop(0, "rgba(255,111,174,0.34)")
                g.addColorStop(1, "rgba(255,111,174,0)")
                c.fillStyle = g
                c.fillRect(0, 0, width, height)
            }
        }
        Canvas {  // стебель и листья
            x: -200; y: 0; width: 400; height: 300
            opacity: splash.phase(0, 0.8)
            onPaint: {
                const c = getContext("2d")
                c.lineCap = "round"
                c.strokeStyle = "#3f6b4c"; c.lineWidth = 9
                c.beginPath(); c.moveTo(200, 10); c.bezierCurveTo(196, 100, 224, 180, 206, 300); c.stroke()
                function leaf(sx, sy, tipX, tipY, c1x, c1y, c2x, c2y) {
                    const g = c.createLinearGradient(sx, sy, tipX, tipY)
                    g.addColorStop(0, "#244a33"); g.addColorStop(1, "#6a9c73")
                    c.fillStyle = g
                    c.beginPath(); c.moveTo(sx, sy)
                    c.quadraticCurveTo(c1x, c1y, tipX, tipY)
                    c.quadraticCurveTo(c2x, c2y, sx, sy)
                    c.fill()
                }
                leaf(208, 262, 66, 150, 100, 252, 148, 182)
                leaf(210, 232, 338, 122, 316, 224, 252, 142)
            }
        }
        Repeater {
            model: [0, 120, 240, 60, 180, 300]
            Item {
                required property int index
                required property int modelData
                readonly property bool front: index >= 3
                readonly property real bloom: splash.phase(0.1 + index * 0.1, 1.2 + index * 0.1)
                rotation: modelData - (1 - bloom) * 70
                scale: 0.25 + 0.75 * bloom
                opacity: Math.min(1, bloom * 2.5)

                Canvas {
                    x: -110; y: -240; width: 220; height: 250
                    transform: Scale { origin.x: 110; xScale: 0.3 + 0.7 * bloom }  // лепесток раскрывается
                    onPaint: {
                        const c = getContext("2d")
                        c.translate(110, 240)
                        const w = front ? 78 : 56, h = front ? 205 : 222
                        const bend = front ? 8 : -7          // изгиб кончика
                        function outline() {
                            c.beginPath()
                            c.moveTo(-6, 0)
                            c.bezierCurveTo(-w * 0.35, -h * 0.18, -w, -h * 0.36, -w * 0.72, -h * 0.62)
                            c.bezierCurveTo(-w * 0.52, -h * 0.82, bend - 12, -h * 0.84, bend, -h)
                            c.bezierCurveTo(bend + 6, -h * 0.84, w * 0.52, -h * 0.82, w * 0.72, -h * 0.62)
                            c.bezierCurveTo(w, -h * 0.36, w * 0.35, -h * 0.18, 6, 0)
                            c.closePath()
                        }
                        const g = c.createLinearGradient(0, 0, 0, -h)
                        g.addColorStop(0, "#6d0f3f")
                        g.addColorStop(0.35, front ? "#e6508f" : "#b93470")
                        g.addColorStop(0.72, front ? "#ffa3c9" : "#e9739f")
                        g.addColorStop(1, front ? "#fff0f6" : "#ffc2da")
                        c.shadowColor = "rgba(30,0,15,0.55)"; c.shadowBlur = 14
                        c.fillStyle = g; outline(); c.fill()
                        c.shadowColor = "transparent"
                        c.strokeStyle = "rgba(255,235,243,0.75)"; c.lineWidth = 1.4; c.stroke()

                        c.lineCap = "round"
                        for (let side = -3; side <= 3; side++) {    // прожилки
                            c.strokeStyle = side === 0 ? "rgba(255,240,246,0.85)" : "rgba(122,16,70,0.28)"
                            c.lineWidth = side === 0 ? 2.4 : 1
                            c.beginPath(); c.moveTo(side, -10)
                            c.quadraticCurveTo(side * w * 0.2, -h * 0.5, bend * 0.6 + side * 4, -h * (0.9 - Math.abs(side) * 0.07))
                            c.stroke()
                        }
                        c.fillStyle = "rgba(112,8,58,0.8)"          // крапинки
                        for (let i = 0; i < (front ? 26 : 16); i++) {
                            const px = Math.sin(i * 12.9) * w * 0.34
                            const py = -h * (0.16 + 0.34 * Math.abs(Math.sin(i * 4.7)))
                            c.beginPath(); c.arc(px, py, 1.1 + (i % 3) * 0.7, 0, Math.PI * 2); c.fill()
                        }
                    }
                }
            }
        }
        Item {  // тычинки и пестик
            scale: splash.phase(1.0, 1.8)
            Canvas {
                x: -130; y: -150; width: 260; height: 190
                onPaint: {
                    const c = getContext("2d")
                    c.translate(130, 150)
                    c.lineCap = "round"
                    const tips = [[-88, -66], [-54, -108], [-14, -126], [42, -112], [86, -70], [66, -22]]
                    tips.forEach((tip, i) => {
                        c.strokeStyle = "#ffe6ef"; c.lineWidth = 2.6
                        c.beginPath(); c.moveTo(0, 0)
                        c.quadraticCurveTo(tip[0] * 0.2, tip[1] * 0.85, tip[0], tip[1])
                        c.stroke()
                        c.save()
                        c.translate(tip[0], tip[1]); c.rotate(i * 0.7 - 1.6)
                        c.strokeStyle = "#a8431c"; c.lineWidth = 7
                        c.beginPath(); c.moveTo(-7, 0); c.lineTo(7, 0); c.stroke()
                        c.restore()
                    })
                    c.strokeStyle = "#cfe3a8"; c.lineWidth = 4
                    c.beginPath(); c.moveTo(0, 0); c.quadraticCurveTo(-4, -90, 14, -142); c.stroke()
                    c.fillStyle = "#b8d27a"
                    c.beginPath(); c.arc(14, -142, 6, 0, Math.PI * 2); c.fill()
                }
            }
        }
    }

    // Ноты: появляются на лепестках, взлетают, смешиваются и слетаются в строку
    Repeater {
        model: 36
        Text {
            required property int index
            readonly property real petal: (index % 6) * Math.PI / 3
            readonly property real reach: (80 + (index % 4) * 32) * splash.unit
            readonly property real startX: splash.width / 2 + Math.sin(petal) * reach
            readonly property real startY: splash.flowerY - Math.cos(petal) * reach
            readonly property real targetX: splash.width / 2 + (index / 35 - 0.5) * 460 * splash.unit
            readonly property real delay: (index % 9) * 0.04
            readonly property real born: splash.phase(1.0 + delay, 1.4 + delay)
            readonly property real fly: splash.phase(1.5 + delay, 2.9 + delay)
            readonly property real swirl: Math.sin(fly * Math.PI)   // 0 в начале и в конце
            readonly property real angle: fly * Math.PI * 4 + index * 0.9

            x: splash.mix(startX, targetX, fly) + Math.cos(angle) * swirl * 130 * splash.unit - width / 2
            y: splash.mix(startY, splash.textY, fly) + Math.sin(angle) * swirl * 60 * splash.unit - height / 2
            text: ["♪", "♫", "♩", "♬"][index % 4]
            color: ["#ffafd2", "#ffd9e8", "#ff7fb6"][index % 3]
            font.pixelSize: Math.max(1, (20 + (index % 3) * 8) * splash.unit)
            rotation: Math.sin(angle) * 30 * swirl
            scale: born
            opacity: born * (1 - splash.phase(2.85 + delay, 3.3 + delay))
        }
    }

    // Название проявляется слева направо там, куда слетелись ноты
    Item {
        readonly property real show: splash.phase(2.9, 3.8)
        x: (splash.width - title.width) / 2
        y: splash.textY - height / 2
        width: title.width * show
        height: title.height
        clip: true
        opacity: Math.min(1, show * 2)
        Text {
            id: title
            text: "Lily Player"
            leftPadding: 12; rightPadding: 12
            color: Theme.primary
            style: Text.Raised; styleColor: "#7a1a4c"
            font.family: gothic.name
            font.pixelSize: Math.max(1, 96 * splash.unit)
        }
    }
}
