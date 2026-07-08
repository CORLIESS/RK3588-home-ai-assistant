import QtQuick 2.15

Item {
    id: item
    width: parent ? parent.width : 360
    height: 70

    property string time: "07:00"
    property string content: "打开窗帘，关闭家庭氛围灯"
    property bool done: false
    property bool compact: false
    property string iconText: "○"
    property color textColor: "#5C5147"
    property color mutedTextColor: "#8D8174"
    property int todoIndex: -1
    property var todoModel: null
    property bool deletable: false
    property bool selectable: false
    property bool selected: false

    signal deleteRequested(int todoIndex)
    signal selectionRequested(int todoIndex)

    Rectangle {
        anchors.fill: parent
        radius: 26
        color: compact ? "transparent" : (item.selected ? "#A8F0E7DE" : "#74FFFFFF")
        border.width: compact ? 0 : 1
        border.color: item.selected ? "#B8D9A36E" : "#55FFFFFF"
    }

    Text {
        id: icon
        x: compact ? 0 : 22
        anchors.verticalCenter: parent.verticalCenter
        text: item.done ? "✓" : item.iconText
        font.pixelSize: compact ? 31 : 29
        color: item.done ? "#4CB866" : "#E7AA42"
        width: 42
        horizontalAlignment: Text.AlignHCenter
    }

    Text {
        id: timeText
        anchors.left: icon.right
        anchors.leftMargin: compact ? 18 : 12
        anchors.verticalCenter: parent.verticalCenter
        text: item.time
        font.pixelSize: compact ? 24 : 22
        color: item.done ? "#49B665" : item.mutedTextColor
    }

    Text {
        anchors.left: timeText.right
        anchors.leftMargin: 18
        anchors.right: parent.right
        anchors.rightMargin: compact ? 0 : (item.selectable ? 82 : (item.deletable ? 132 : 70))
        anchors.verticalCenter: parent.verticalCenter
        text: item.content
        font.pixelSize: compact ? 24 : 21
        color: item.done ? "#49B665" : item.textColor
        elide: Text.ElideRight
    }

    SmartSwitch {
        visible: !compact && !item.selectable
        anchors.right: parent.right
        anchors.rightMargin: item.deletable ? 78 : 20
        anchors.verticalCenter: parent.verticalCenter
        checked: item.done
        onToggled: {
            if (item.todoModel && item.todoIndex >= 0) {
                item.todoModel.setProperty(item.todoIndex, "done", nextChecked)
            } else {
                item.done = nextChecked
            }
        }
    }

    Rectangle {
        visible: item.deletable && !compact && !item.selectable
        width: 48
        height: 34
        radius: 17
        anchors.right: parent.right
        anchors.rightMargin: 20
        anchors.verticalCenter: parent.verticalCenter
        color: "#45FFFFFF"
        border.width: 1
        border.color: "#70FFFFFF"

        Text {
            anchors.centerIn: parent
            text: "删"
            font.pixelSize: 18
            color: "#9D6A5F"
        }

        MouseArea {
            anchors.fill: parent
            onClicked: {
                var removed = false
                if (item.todoModel && item.todoIndex >= 0 && item.todoIndex < item.todoModel.count) {
                    item.todoModel.remove(item.todoIndex)
                    removed = true
                }
                item.deleteRequested(removed ? -1 : item.todoIndex)
            }
        }
    }

    Rectangle {
        visible: item.selectable && !compact
        width: 42
        height: 42
        radius: 21
        anchors.right: parent.right
        anchors.rightMargin: 20
        anchors.verticalCenter: parent.verticalCenter
        color: item.selected ? "#4CB866" : "#55FFFFFF"
        border.width: 2
        border.color: item.selected ? "#4CB866" : "#D2C9C0"

        Text {
            anchors.centerIn: parent
            text: item.selected ? "✓" : ""
            font.pixelSize: 24
            color: "#FFFFFF"
        }

        MouseArea {
            anchors.fill: parent
            onClicked: item.selectionRequested(item.todoIndex)
        }
    }
}
