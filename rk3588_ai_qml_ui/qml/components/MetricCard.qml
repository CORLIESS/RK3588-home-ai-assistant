import QtQuick 2.15
import "../theme"

FrostedPanel {
    id: card
    width: 160
    height: 122
    radiusSize: 22
    panelColor: "#73FFFFFF"
    lineColor: "#54FFFFFF"

    property string iconText: "⌂"
    property string iconName: ""
    property string title: "家庭成员"
    property string value: "3人在家"
    property string state: "舒适"
    property color accent: AppTheme.green

    AssetIcon {
        x: 20
        y: 16
        width: 32
        height: 32
        iconName: card.iconName
        visible: card.iconName.length > 0
    }

    Text {
        x: 20
        y: 18
        text: card.iconText
        font.pixelSize: 26
        color: card.accent
        visible: card.iconName.length === 0
    }

    Text {
        x: 58
        y: 18
        width: card.width - 70
        text: card.title
        font.pixelSize: 18
        elide: Text.ElideRight
        color: AppTheme.ink
    }

    Text {
        x: 58
        y: 48
        width: card.width - 70
        text: card.value
        font.pixelSize: 20
        elide: Text.ElideRight
        color: AppTheme.ink
    }

    Text {
        x: 58
        y: 80
        width: card.width - 70
        text: card.state
        font.pixelSize: 18
        elide: Text.ElideRight
        color: card.accent
    }
}
