import QtQuick 2.15

Item {
    id: sw
    width: 58
    height: 34

    property bool checked: false
    signal toggled(bool nextChecked)

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: sw.checked ? "#48BC67" : "#D3CEC8"

        Behavior on color {
            ColorAnimation { duration: 180 }
        }
    }

    Rectangle {
        id: knob
        width: 28
        height: 28
        radius: 14
        y: 3
        x: sw.checked ? sw.width - width - 3 : 3
        color: "#FFFFFF"

        Behavior on x {
            NumberAnimation { duration: 190; easing.type: Easing.OutCubic }
        }
    }

    MouseArea {
        anchors.fill: parent
        onClicked: {
            sw.toggled(!sw.checked)
        }
    }
}
