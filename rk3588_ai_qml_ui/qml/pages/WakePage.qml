import QtQuick 2.15
import QtQuick.Controls 2.15
import "../components"
import "../theme"

Item {
    id: page
    property color wakeInk: "#FFF7EC"
    property color wakeOutline: "#7A000000"

    function submitDevChat() {
        var text = devChatInput.text.trim()
        if (text.length === 0)
            return
        backend.sendAssistantText(text)
        devChatInput.text = ""
    }

    Image {
        anchors.fill: parent
        source: "qrc:/assets/bg_wake.png"
        fillMode: Image.PreserveAspectCrop
        smooth: true
        cache: true
    }

    Rectangle {
        anchors.fill: parent
        color: "#2FFFFFFF"
    }

    Rectangle {
        x: -160
        y: 230
        width: 430
        height: 700
        radius: 215
        color: "#2C6E5636"
        rotation: -18
    }

    Row {
        x: 56
        y: 54
        spacing: 36

        FrostedPanel {
            width: 232
            height: 72
            radiusSize: 36
            panelColor: "#42FFFFFF"

            Row {
                anchors.centerIn: parent
                spacing: 16

                WaveLine { width: 34; height: 28; level: 0.52 }

                Text {
                    text: "唤醒模式"
                    font.pixelSize: 29
                    color: page.wakeInk
                    style: Text.Outline
                    styleColor: page.wakeOutline
                }
            }
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: "●  检测到有人    |    语音唤醒"
            font.pixelSize: 26
            color: page.wakeInk
            style: Text.Outline
            styleColor: page.wakeOutline
        }
    }

    Row {
        x: parent.width - width - 66
        y: 60
        spacing: 34

        FrostedPanel {
            width: 136
            height: 54
            radiusSize: 27
            panelColor: "#38FFFFFF"

            Row {
                anchors.centerIn: parent
                spacing: 8

                AssetIcon { width: 24; height: 24; iconName: "exit" }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "退出"
                    font.pixelSize: 24
                    color: page.wakeInk
                    style: Text.Outline
                    styleColor: page.wakeOutline
                }
            }

            MouseArea {
                anchors.fill: parent
                onClicked: backend.enterStandby()
            }
        }
    }

    WaveLine {
        id: wave
        width: parent.width * 0.88
        height: 310
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: -20
        level: backend.voiceLevel
        primaryColor: "#F6EFE6"
        accentColor: "#9EDCFF"
    }

    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: wave.bottom
        anchors.topMargin: 60
        spacing: 20

        WaveLine {
            width: 48
            height: 40
            level: 0.66
            primaryColor: "#8ED7FF"
            accentColor: "#8ED7FF"
        }

        Text {
            text: backend.assistantState && backend.assistantState.length > 0
                  ? backend.assistantState
                  : (backend.listening ? "嗯嗯，我正在认真听" : "正在加载AI助手")
            font.pixelSize: 38
            color: page.wakeInk
            style: Text.Outline
            styleColor: page.wakeOutline
        }
    }

    FrostedPanel {
        x: 58
        y: parent.height - 138
        width: 660
        height: 104
        radiusSize: 30
        panelColor: "#46FFFFFF"

        Row {
            anchors.fill: parent
            anchors.leftMargin: 26
            anchors.rightMargin: 28
            anchors.topMargin: 18
            anchors.bottomMargin: 16
            spacing: 16

            Image {
                width: 48
                height: 48
                anchors.verticalCenter: parent.verticalCenter
                source: "qrc:/assets/ai_orb.png"
                fillMode: Image.PreserveAspectFit
                smooth: true
            }

            Column {
                width: parent.width - 72
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4

                Text {
                    text: backend.assistantState
                    width: parent.width
                    font.pixelSize: 25
                    color: page.wakeInk
                    style: Text.Outline
                    styleColor: page.wakeOutline
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }

                Text {
                    visible: backend.assistantEmotionText !== "--" || backend.assistantActionText.length > 0
                    text: "emotion " + backend.assistantEmotionText + "    " + backend.assistantActionText
                    width: parent.width
                    font.pixelSize: 16
                    color: "#E9F6FF"
                    style: Text.Outline
                    styleColor: page.wakeOutline
                    elide: Text.ElideRight
                }
            }
        }
    }

    FrostedPanel {
        x: parent.width - width - 78
        y: parent.height - 154
        width: 438
        height: 120
        radiusSize: 28
        panelColor: "#42FFFFFF"

        AssetIcon {
            x: 56
            y: 26
            width: 44
            height: 44
            iconName: "light"
        }

        Text {
            x: 118
            y: 24
            text: "你可以说：\n“打开客厅的灯”"
            font.pixelSize: 25
            lineHeight: 1.25
            color: page.wakeInk
            style: Text.Outline
            styleColor: page.wakeOutline
        }
    }

    FrostedPanel {
        x: parent.width - width - 78
        y: parent.height - 250
        width: 486
        height: 76
        radiusSize: 24
        panelColor: "#46FFFFFF"

        TextField {
            id: devChatInput
            x: 24
            y: 16
            width: 348
            height: 44
            placeholderText: "type a test command"
            font.pixelSize: 18
            color: "#4B4036"
            selectByMouse: true
            background: Rectangle {
                radius: 12
                color: "#EFFFFFFF"
                border.color: "#55FFFFFF"
            }
            Keys.onReturnPressed: page.submitDevChat()
            Keys.onEnterPressed: page.submitDevChat()
        }

        Button {
            x: 388
            y: 16
            width: 72
            height: 44
            text: "Send"
            font.pixelSize: 18
            onClicked: page.submitDevChat()
        }
    }
}
