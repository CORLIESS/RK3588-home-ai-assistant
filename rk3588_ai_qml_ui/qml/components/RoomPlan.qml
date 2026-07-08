import QtQuick 2.15
import "../theme"

FrostedPanel {
    id: plan
    radiusSize: 28
    panelColor: "#68FFFFFF"
    lineColor: "#52FFFFFF"
    property int livingRoomPersonCount: 0
    property int entryPersonCount: 0

    Image {
        anchors.fill: parent
        anchors.margins: 10
        source: "qrc:/assets/home_plan.png"
        fillMode: Image.PreserveAspectCrop
        smooth: true
        cache: true
    }

    Rectangle {
        anchors.fill: parent
        radius: plan.radiusSize
        color: "#18FFFFFF"
    }

    Repeater {
        model: ListModel {
            ListElement { roomId: "balcony"; label: "阳台"; showPeople: false; posX: 0.35; posY: 0.15; boxW: 118 }
            ListElement { roomId: "bedroom"; label: "卧室"; showPeople: false; posX: 0.72; posY: 0.15; boxW: 118 }
            ListElement { roomId: "study"; label: "书房"; showPeople: false; posX: 0.14; posY: 0.43; boxW: 118 }
            ListElement { roomId: "livingroom"; label: "客厅"; showPeople: true; posX: 0.50; posY: 0.53; boxW: 118 }
            ListElement { roomId: "children"; label: "儿童房"; showPeople: false; posX: 0.86; posY: 0.54; boxW: 136 }
            ListElement { roomId: "kitchen"; label: "厨房"; showPeople: false; posX: 0.18; posY: 0.84; boxW: 118 }
            ListElement { roomId: "entry"; label: "玄关"; showPeople: true; posX: 0.72; posY: 0.85; boxW: 118 }
        }

        FrostedPanel {
            width: boxW
            height: 76
            x: Math.max(12, Math.min(plan.width - width - 12, plan.width * posX - width / 2))
            y: Math.max(12, Math.min(plan.height - height - 12, plan.height * posY - height / 2))
            radiusSize: 16
            panelColor: "#DFFFFFFF"
            lineColor: "#80FFFFFF"
            enableShadow: true

            Column {
                anchors.centerIn: parent
                spacing: 5

                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: label
                    font.pixelSize: 22
                    font.weight: Font.DemiBold
                    color: AppTheme.ink
                }

                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: roomId === "livingroom"
                          ? plan.livingRoomPersonCount + " 人"
                          : plan.entryPersonCount + " 人"
                    visible: showPeople
                    font.pixelSize: 21
                    color: AppTheme.inkMuted
                }
            }
        }
    }
}
