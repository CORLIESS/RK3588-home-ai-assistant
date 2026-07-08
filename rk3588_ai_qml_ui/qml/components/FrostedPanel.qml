import QtQuick 2.15
import QtGraphicalEffects 1.15

Rectangle {
    id: panel

    property real radiusSize: 32
    property color panelColor: "#B8FFFFFF"
    property color lineColor: "#70FFFFFF"
    property bool enableShadow: true

    radius: radiusSize
    color: panelColor
    border.width: 1
    border.color: lineColor

    layer.enabled: enableShadow
    layer.effect: DropShadow {
        transparentBorder: true
        horizontalOffset: 0
        verticalOffset: 14
        radius: 34
        samples: 32
        color: "#1A6D5B4A"
    }
}
