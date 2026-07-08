import QtQuick 2.15
import "../theme"

FrostedPanel {
    id: tile
    width: 154
    height: 82
    radiusSize: 22
    panelColor: "#86FFFFFF"
    lineColor: "#5EFFFFFF"

    property string deviceId: ""
    property string iconText: "●"
    property string iconName: ""
    property string title: "客厅照明"
    property string value: "开"
    property bool checked: false
    property color iconColor: AppTheme.orange

    AssetIcon {
        x: 22
        anchors.verticalCenter: parent.verticalCenter
        width: 38
        height: 38
        iconName: tile.iconName
        opacity: tile.checked ? 1.0 : 0.72
        visible: tile.iconName.length > 0
    }

    Text {
        x: 22
        anchors.verticalCenter: parent.verticalCenter
        text: tile.iconText
        font.pixelSize: 30
        color: tile.iconColor
        visible: tile.iconName.length === 0
    }

    Text {
        x: 78
        y: 16
        width: parent.width - 210
        text: tile.title
        font.pixelSize: 20
        elide: Text.ElideRight
        color: AppTheme.ink
    }

    Text {
        x: 78
        y: 46
        width: parent.width - 210
        text: tile.checked ? "已开启" : "已关闭"
        font.pixelSize: 18
        elide: Text.ElideRight
        color: tile.checked ? AppTheme.green : AppTheme.inkMuted
    }

    SmartSwitch {
        anchors.right: parent.right
        anchors.rightMargin: 24
        checked: tile.checked
        anchors.verticalCenter: parent.verticalCenter
        onToggled: {
            backend.toggleDevice(tile.deviceId, nextChecked)
        }
    }
}
