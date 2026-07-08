import QtQuick 2.15
import QtQuick.Controls 2.15
import "../components"
import "../theme"

Item {
    id: page
    signal touchedForDevice()
    property var todoModel
    property color standbyInk: backend.nightTime ? "#FFF3E4" : "#5C4A39"
    property color standbyMuted: backend.nightTime ? "#E8D7C7" : "#6F5C49"
    property color panelText: backend.nightTime ? "#FFF5E8" : AppTheme.ink
    property color panelMutedText: backend.nightTime ? "#E4D3C4" : AppTheme.inkMuted
    property color panelFill: backend.nightTime ? "#5C1F2730" : "#60FFFFFF"
    property color panelFillSoft: backend.nightTime ? "#4E1F2730" : "#58FFFFFF"
    property color nightOutline: "#88000000"

    Image {
        anchors.fill: parent
        source: backend.nightTime ? "qrc:/assets/bg_standby_night.png" : "qrc:/assets/bg_standby.png"
        fillMode: Image.PreserveAspectCrop
        smooth: true
        cache: true
    }

    Rectangle {
        anchors.fill: parent
        color: backend.nightTime ? "#18000000" : "#24FFFFFF"
    }

    Rectangle {
        x: 0
        y: 0
        width: parent.width
        height: parent.height
        color: backend.nightTime ? "#10000000" : "#2BFFFFFF"
    }

    MouseArea {
        anchors.fill: parent
        onClicked: page.touchedForDevice()
    }

    Item {
        x: 118
        y: 132
        width: 420
        height: 330
        visible: false

        Rectangle {
            anchors.centerIn: parent
            width: 320
            height: 6
            radius: 3
            color: "#25FFFFFF"
            rotation: -18
        }

        Rectangle {
            x: 90
            y: 132
            width: 150
            height: 245
            radius: 75
            color: "#25BDA17E"
        }

        Rectangle {
            x: 172
            y: 124
            width: 118
            height: 118
            radius: 59
            color: "#D5B38D"
        }
    }

    FrostedPanel {
        x: 82
        y: 102
        width: 538
        height: 324
        radiusSize: 34
        panelColor: page.panelFill

        AssetIcon {
            id: weatherIcon
            x: 48
            y: 54
            width: 178
            height: 178
            iconName: backend.weatherIconName
        }

        Text {
            x: 298
            y: 56
            text: backend.weatherTemperatureText
            font.pixelSize: 78
            font.weight: Font.Light
            color: page.panelText
            style: backend.nightTime ? Text.Outline : Text.Normal
            styleColor: page.nightOutline
        }

        Text {
            x: 408
            y: 72
            text: "°C"
            font.pixelSize: 30
            color: page.panelText
        }

        Text {
            x: 302
            y: 150
            text: backend.weatherConditionText
            font.pixelSize: 31
            color: page.panelText
        }

        Row {
            x: 302
            y: 211
            spacing: 10

            AssetIcon { width: 24; height: 24; iconName: "humidity" }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "湿度 " + backend.humidityText
                font.pixelSize: 24
                color: page.panelMutedText
            }
        }

        Row {
            x: 302
            y: 257
            spacing: 10

            AssetIcon { width: 24; height: 24; iconName: "location" }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: backend.locationText
                font.pixelSize: 24
                color: page.panelMutedText
            }
        }
    }

    Column {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -22
        spacing: 24

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 24

            Text {
                text: backend.timeText
                font.pixelSize: 136
                font.weight: Font.Light
                color: page.standbyInk
                style: backend.nightTime ? Text.Outline : Text.Normal
                styleColor: page.nightOutline
            }

            Text {
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 26
                text: backend.meridiemText
                font.pixelSize: 42
                color: page.standbyMuted
                style: backend.nightTime ? Text.Outline : Text.Normal
                styleColor: page.nightOutline
            }
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: backend.dateText
            font.pixelSize: 38
            color: page.standbyInk
            style: backend.nightTime ? Text.Outline : Text.Normal
            styleColor: page.nightOutline
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: backend.lunarText
            font.pixelSize: 30
            color: page.standbyMuted
            style: backend.nightTime ? Text.Outline : Text.Normal
            styleColor: page.nightOutline
        }
    }

    FrostedPanel {
        x: parent.width - width - 92
        y: 116
        width: 452
        height: 490
        radiusSize: 32
        panelColor: page.panelFillSoft

        Text {
            x: 44
            y: 48
            text: "今日待办"
            font.pixelSize: 34
            color: page.panelText
        }

        Column {
            x: 44
            y: 126
            width: parent.width - 88
            spacing: 34

            Repeater {
                model: page.todoModel

                TodoItem {
                    compact: true
                    time: model.time
                    content: model.content
                    done: model.done
                    todoIndex: index
                    todoModel: page.todoModel
                    textColor: page.panelText
                    mutedTextColor: page.panelMutedText
                }
            }
        }
    }

    FrostedPanel {
        x: 88
        y: parent.height - 126
        width: 480
        height: 78
        radiusSize: 39
        panelColor: page.panelFillSoft

        Row {
            anchors.centerIn: parent
            spacing: 18

            WaveLine {
                width: 46
                height: 34
                level: 0.42
            }

            Text {
                text: "语音唤醒：你好，小智"
                font.pixelSize: 26
                color: page.panelText
            }
        }
    }

}
