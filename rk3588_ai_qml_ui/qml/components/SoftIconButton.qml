import QtQuick 2.15

FrostedPanel {
    id: btn
    width: 64
    height: 64
    radiusSize: width / 2
    panelColor: "#55FFFFFF"
    lineColor: "#54FFFFFF"

    property string text: "⚙"
    signal clicked()

    Text {
        anchors.centerIn: parent
        text: btn.text
        font.pixelSize: 27
        color: "#FFFFFF"
    }

    scale: mouseArea.pressed ? 0.94 : 1

    Behavior on scale {
        NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
    }

    MouseArea {
        id: mouseArea
        anchors.fill: parent
        onClicked: btn.clicked()
    }
}
