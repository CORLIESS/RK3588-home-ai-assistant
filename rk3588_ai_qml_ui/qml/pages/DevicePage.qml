import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtMultimedia 5.15
import "../components"
import "../theme"

Item {
    id: page
    property var todoModel
    signal deleteTodoRequested(int todoIndex)
    signal deleteTodosRequested(var todoIndexes)
    property string faceRegistryStatus: ""
    property bool todoManageMode: false
    property var selectedTodoIndexes: ({})

    ListModel {
        id: faceRegistryModel
    }

    function isTodoSelected(todoIndex) {
        return !!selectedTodoIndexes[String(todoIndex)]
    }

    function selectedTodoCount() {
        var count = 0
        for (var key in selectedTodoIndexes) {
            if (selectedTodoIndexes[key]) {
                count += 1
            }
        }
        return count
    }

    function clearTodoSelection() {
        selectedTodoIndexes = ({})
    }

    function toggleTodoSelected(todoIndex) {
        var next = {}
        for (var key in selectedTodoIndexes) {
            if (selectedTodoIndexes[key]) {
                next[key] = true
            }
        }
        var indexKey = String(todoIndex)
        if (next[indexKey]) {
            delete next[indexKey]
        } else {
            next[indexKey] = true
        }
        selectedTodoIndexes = next
    }

    function selectedTodoIndexArray() {
        var indexes = []
        for (var key in selectedTodoIndexes) {
            if (selectedTodoIndexes[key]) {
                indexes.push(parseInt(key))
            }
        }
        indexes.sort(function(a, b) { return b - a })
        return indexes
    }

    function deleteSelectedTodos() {
        var indexes = selectedTodoIndexArray()
        if (indexes.length <= 0) {
            return
        }
        if (page.todoModel) {
            for (var i = 0; i < indexes.length; ++i) {
                var idx = indexes[i]
                if (idx >= 0 && idx < page.todoModel.count) {
                    page.todoModel.remove(idx)
                }
            }
            deleteTodosRequested([])
        } else {
            deleteTodosRequested(indexes)
        }
        clearTodoSelection()
        todoManageMode = false
    }

    function faceRegistryPeopleFromJson(jsonText) {
        if (!jsonText || jsonText.length === 0) {
            return []
        }
        try {
            var data = JSON.parse(jsonText)
            if (Array.isArray(data)) {
                return data
            }
            if (data && Array.isArray(data.people)) {
                return data.people
            }
        } catch (e) {
            console.log("load face_registry.json failed:", e)
        }
        return []
    }

    function loadFaceRegistry() {
        var people = faceRegistryPeopleFromJson(backend.loadFaceRegistryJson())
        faceRegistryModel.clear()
        for (var i = 0; i < people.length; ++i) {
            var person = people[i] || {}
            faceRegistryModel.append({
                "id": person.id || "",
                "name": person.name || "未命名成员",
                "camera": person.camera || "",
                "cameraName": person.cameraName || "",
                "room": person.room || "",
                "imagePath": person.imagePath || "",
                "createdAt": Number(person.created_at || 0),
                "hasEmbedding": !!person.has_embedding
            })
        }
    }

    function faceImageSource(path) {
        if (!path || path.length === 0) {
            return ""
        }
        return path.indexOf("file://") === 0 ? path : "file://" + path
    }

    function faceTimeText(seconds) {
        if (!seconds || seconds <= 0) {
            return "未知时间"
        }
        var d = new Date(seconds * 1000)
        function pad(v) { return v < 10 ? "0" + v : "" + v }
        return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate())
                + " " + pad(d.getHours()) + ":" + pad(d.getMinutes())
    }

    function enrollFaceFromPopup() {
        var resultText = backend.enrollCurrentFace(faceNameInput.text)
        try {
            var result = JSON.parse(resultText)
            faceRegistryStatus = result.message || (result.ok ? "人脸已录入" : "录入失败")
            if (result.ok) {
                faceNameInput.text = ""
                loadFaceRegistry()
            }
        } catch (e) {
            faceRegistryStatus = "录入结果解析失败"
        }
    }

    function deleteFaceById(personId) {
        var resultText = backend.deleteFaceFromRegistry(personId)
        try {
            var result = JSON.parse(resultText)
            faceRegistryStatus = result.message || (result.ok ? "已删除" : "删除失败")
        } catch (e) {
            faceRegistryStatus = "删除结果解析失败"
        }
        loadFaceRegistry()
    }

    function numericValue(text) {
        var value = parseFloat(String(text || "").replace("%", "").replace("°C", "").replace("℃", ""))
        return isNaN(value) ? NaN : value
    }

    function temperatureDisplay() {
        var text = String(backend.weatherTemperatureText || "").trim()
        if (text.length === 0 || text === "--") {
            return "--°C"
        }
        return text.indexOf("°") >= 0 || text.indexOf("℃") >= 0 ? text : text + "°C"
    }

    function humidityDisplay() {
        var text = String(backend.humidityText || "").trim()
        if (text.length === 0 || text === "--") {
            return "--%"
        }
        return text.indexOf("%") >= 0 ? text : text + "%"
    }

    function temperatureComfort() {
        var t = numericValue(backend.weatherTemperatureText)
        if (isNaN(t)) return "同步中"
        if (t >= 32) return "炎热不适"
        if (t >= 28) return "偏热"
        if (t <= 5) return "寒冷不适"
        if (t <= 12) return "偏冷"
        return "舒适"
    }

    function humidityComfort() {
        var h = numericValue(backend.humidityText)
        if (isNaN(h)) return "同步中"
        if (h >= 80) return "潮湿不适"
        if (h >= 70) return "偏湿"
        if (h <= 30) return "干燥不适"
        if (h <= 40) return "偏干"
        return "舒适"
    }

    function familyValue() {
        return backend.totalHomePersonCount > 0 ? backend.totalHomePersonCount + "人在家" : "家中无人"
    }

    function familyState() {
        return backend.totalHomePersonCount > 0 ? "正常" : "无人"
    }

    Image {
        anchors.fill: parent
        source: "qrc:/assets/bg_device.png"
        fillMode: Image.PreserveAspectCrop
        smooth: true
        cache: true
    }

    Rectangle {
        anchors.fill: parent
        color: "#42FFF9F2"
    }

    Text {
        x: 54
        y: 56
        text: "设备管理模式"
        font.pixelSize: 30
        color: AppTheme.ink
    }

    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 28
        spacing: 24

        Text {
            text: backend.timeText
            font.pixelSize: 66
            font.weight: Font.Light
            color: "#6C5B49"
        }

        Row {
            y: 10
            spacing: 14
            Text { text: backend.meridiemText; font.pixelSize: 22; color: "#6C5B49" }
            Text { text: backend.dateText; font.pixelSize: 22; color: "#6C5B49" }
            Text { text: backend.lunarText; font.pixelSize: 20; color: "#8C7B69" }
        }
    }

    Row {
        x: parent.width - width - 72
        y: 58
        spacing: 28

        Item {
            width: 30
            height: 30
            AssetIcon { anchors.fill: parent; iconName: "wifi" }
            MouseArea {
                anchors.fill: parent
                onClicked: {
                    backend.refreshWifiName()
                    wifiOverlay.visible = true
                }
            }
        }
        AssetIcon { width: 30; height: 30; iconName: "shield" }
        Item {
            width: 30
            height: 30
            AssetIcon { anchors.fill: parent; iconName: "settings" }
            MouseArea { anchors.fill: parent; onClicked: settingsOverlay.visible = true }
        }
    }

    RowLayout {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.leftMargin: 36
        anchors.rightMargin: 36
        anchors.topMargin: 138
        anchors.bottomMargin: 72
        spacing: 28

        FrostedPanel {
            Layout.preferredWidth: 510
            Layout.fillHeight: true
            radiusSize: 32
            panelColor: "#9CFFFFFF"
            lineColor: "#80FFFFFF"

            Text {
                x: 38
                y: 42
                text: "今日待办事项"
                font.pixelSize: 31
                color: AppTheme.ink
            }

            Row {
                id: todoHeaderButtons
                anchors.right: parent.right
                anchors.rightMargin: 38
                y: 40
                height: 42
                spacing: 10

                FrostedPanel {
                    visible: page.todoManageMode && page.selectedTodoCount() > 0
                    width: 104
                    height: 42
                    radiusSize: 21
                    panelColor: "#D88F7F72"
                    enableShadow: false

                    Text {
                        anchors.centerIn: parent
                        text: "删除 " + page.selectedTodoCount()
                        font.pixelSize: 17
                        color: "#FFFFFF"
                    }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: page.deleteSelectedTodos()
                    }
                }

                FrostedPanel {
                    width: 74
                    height: 42
                    radiusSize: 21
                    panelColor: page.todoManageMode ? "#8FA6E8" : "#48F3ECE4"
                    enableShadow: false

                    Text {
                        anchors.centerIn: parent
                        text: page.todoManageMode ? "完成" : "管理"
                        font.pixelSize: 18
                        color: page.todoManageMode ? "#FFFFFF" : AppTheme.ink
                    }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            page.todoManageMode = !page.todoManageMode
                            if (!page.todoManageMode) {
                                page.clearTodoSelection()
                            }
                        }
                    }
                }

                FrostedPanel {
                    visible: !page.todoManageMode
                    width: 74
                    height: 42
                    radiusSize: 21
                    panelColor: "#48F3ECE4"
                    enableShadow: false

                    Text {
                        anchors.centerIn: parent
                        text: "+ 添加"
                        font.pixelSize: 18
                        color: AppTheme.ink
                    }

                    MouseArea {
                        anchors.fill: parent
                        enabled: false
                    }
                }
            }

            Flickable {
                id: todoFlick
                x: 26
                y: 112
                width: parent.width - 52
                height: Math.max(120, parent.height - y - 184)
                clip: true
                contentWidth: width
                contentHeight: todoColumn.height
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                    width: 8
                }

                Column {
                    id: todoColumn
                    width: todoFlick.width - 14
                    spacing: 18

                    Repeater {
                        model: page.todoModel

                        TodoItem {
                            time: model.time
                            content: model.content
                            done: model.done
                            todoIndex: index
                            todoModel: page.todoModel
                            deletable: false
                            selectable: page.todoManageMode
                            selected: !!page.selectedTodoIndexes[String(index)]
                            onDeleteRequested: function(todoIndex) {
                                page.deleteTodoRequested(todoIndex)
                            }
                            onSelectionRequested: function(todoIndex) {
                                page.toggleTodoSelected(todoIndex)
                            }
                        }
                    }
                }
            }

            FrostedPanel {
                x: 40
                y: parent.height - 150
                width: parent.width - 80
                height: 108
                radiusSize: 54
                panelColor: "#80FFFFFF"

                Row {
                    anchors.centerIn: parent
                    spacing: 20

                    Image {
                        width: 44
                        height: 44
                        source: "qrc:/assets/ai_orb.png"
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                    }

                    Text {
                        text: "可通过语音助手添加待办"
                        font.pixelSize: 24
                        color: AppTheme.ink
                    }
                }
            }
        }

        FrostedPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radiusSize: 32
            panelColor: "#9CFFFFFF"
            lineColor: "#80FFFFFF"

            Text {
                x: 44
                y: 42
                text: "家庭状态总览"
                font.pixelSize: 31
                color: AppTheme.ink
            }

            Text {
                id: cameraDetailLink
                x: parent.width - 144
                y: 48
                width: 120
                height: 32
                text: "查看详情  >"
                font.pixelSize: 19
                color: AppTheme.inkMuted

                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        backend.openCameraPreview()
                        backend.startVisionCamera()
                        cameraOverlay.visible = true
                    }
                }
            }

            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 106
                spacing: 16

                MetricCard { iconName: "home_security"; title: "家庭成员"; value: page.familyValue(); state: page.familyState(); accent: "#8FABD9" }
                MetricCard { iconName: "sun"; title: "实时温度"; value: page.temperatureDisplay(); state: page.temperatureComfort(); accent: "#5DB7E4" }
                MetricCard { iconName: "humidity"; title: "湿度"; value: page.humidityDisplay(); state: page.humidityComfort(); accent: "#6CCB86" }
                MetricCard { iconName: "speaker"; title: "音响状态"; value: backend.speakerOn ? "开启" : "关闭"; state: backend.speakerOn ? "可播报" : "静音"; accent: "#9BA1A8" }
            }

            RoomPlan {
                x: 32
                y: 248
                width: parent.width - 64
                height: 430
                livingRoomPersonCount: backend.livingRoomPersonCount
                entryPersonCount: backend.entryPersonCount
            }

            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                y: parent.height - 162
                spacing: 16

                MetricCard { width: 142; iconName: "shield"; title: "安防状态"; value: "安全"; state: "布防"; accent: AppTheme.green }
                MetricCard { width: 142; iconName: "settings"; title: "设备在线"; value: backend.controllableDeviceCount + "个设备"; state: "运行正常"; accent: AppTheme.orange }
                MetricCard { width: 142; iconName: "wifi"; title: "网络状态"; value: backend.wifiName; state: "实时同步"; accent: AppTheme.green }
                Item {
                    width: 142
                    height: 122
                    MetricCard {
                        anchors.fill: parent
                        iconName: "home_security"
                        title: "当前场景"
                        value: "居家模式"
                        state: backend.sceneMode
                        accent: "#B58E5D"
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: backend.cycleSceneMode()
                    }
                }
            }
        }

        FrostedPanel {
            Layout.preferredWidth: 590
            Layout.fillHeight: true
            radiusSize: 32
            panelColor: "#9CFFFFFF"
            lineColor: "#80FFFFFF"

            Text {
                x: 38
                y: 42
                text: "设备控制"
                font.pixelSize: 31
                color: AppTheme.ink
            }

            Column {
                x: 34
                y: 112
                width: parent.width - 68
                spacing: 16

                DeviceTile { width: parent.width; deviceId: "livingroom_light"; iconName: "light"; title: "客厅照明"; checked: backend.livingroomLightOn; iconColor: "#D6A34D" }
                DeviceTile { width: parent.width; deviceId: "curtain"; iconName: "curtain"; title: "窗帘"; checked: backend.curtainOn; iconColor: "#B7A99A" }
                DeviceTile { width: parent.width; deviceId: "fan"; iconName: "fan"; title: "风扇"; checked: backend.fanOn; iconColor: "#8AAFE6" }
                DeviceTile { width: parent.width; deviceId: "ambient_light"; iconName: "sun"; title: "氛围灯"; checked: backend.ambientLightOn; iconColor: "#C9B89C" }
                DeviceTile { width: parent.width; deviceId: "speaker"; iconName: "speaker"; title: "音响"; checked: backend.speakerOn; iconColor: "#9BA1A8" }

                FrostedPanel {
                    width: parent.width
                    height: 74
                    radiusSize: 22
                    panelColor: "#66FFFFFF"
                    lineColor: "#5EFFFFFF"
                    enableShadow: false

                    Row {
                        anchors.centerIn: parent
                        spacing: 14

                        Text {
                            text: "+"
                            font.pixelSize: 30
                            color: AppTheme.inkMuted
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: "添加设备（预留 ESP8266 MQTT 设备扩展）"
                            font.pixelSize: 19
                            color: AppTheme.inkMuted
                        }
                    }
                }
            }
        }
    }

    FrostedPanel {
        x: 58
        y: parent.height - 56
        width: 202
        height: 42
        radiusSize: 21
        panelColor: "#52FFFFFF"
        enableShadow: false

        Row {
            anchors.centerIn: parent
            spacing: 8

            AssetIcon { width: 20; height: 20; iconName: "settings" }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "系统设置"
                font.pixelSize: 18
                color: AppTheme.ink
            }
        }

        MouseArea {
            anchors.fill: parent
            onClicked: settingsOverlay.visible = true
        }
    }

    FrostedPanel {
        x: parent.width - 248
        y: parent.height - 56
        width: 190
        height: 42
        radiusSize: 21
        panelColor: "#52FFFFFF"
        enableShadow: false

        Row {
            anchors.centerIn: parent
            spacing: 8

            AssetIcon { width: 20; height: 20; iconName: "exit" }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "退出模式"
                font.pixelSize: 18
                color: AppTheme.ink
            }
        }

        MouseArea {
            anchors.fill: parent
            onClicked: backend.enterStandby()
        }
    }

    Item {
        id: wifiOverlay
        anchors.fill: parent
        visible: false
        z: 55

        Rectangle { anchors.fill: parent; color: "#80000000" }

        FrostedPanel {
            anchors.centerIn: parent
            width: 620
            height: 420
            radiusSize: 30
            panelColor: "#EAFBF8F3"
            lineColor: "#80FFFFFF"

            Text {
                x: 36
                y: 30
                text: "Wi-Fi 网络"
                font.pixelSize: 30
                color: AppTheme.ink
            }

            Text {
                x: 36
                y: 84
                width: parent.width - 72
                text: backend.wifiStatusText
                wrapMode: Text.WordWrap
                font.pixelSize: 20
                color: AppTheme.inkMuted
            }

            TextField {
                id: wifiSsidField
                x: 36
                y: 148
                width: parent.width - 72
                height: 48
                placeholderText: "Wi-Fi 名称 SSID"
                font.pixelSize: 18
                color: AppTheme.ink
                background: Rectangle { radius: 10; color: "#B8FFFFFF"; border.color: "#80FFFFFF" }
            }

            TextField {
                id: wifiPasswordField
                x: 36
                y: 216
                width: parent.width - 72
                height: 48
                placeholderText: "Wi-Fi 密码"
                echoMode: TextInput.Password
                font.pixelSize: 18
                color: AppTheme.ink
                background: Rectangle { radius: 10; color: "#B8FFFFFF"; border.color: "#80FFFFFF" }
            }

            Row {
                x: 36
                y: 300
                spacing: 14

                FrostedPanel {
                    width: 136
                    height: 46
                    radiusSize: 23
                    panelColor: "#B8FFFFFF"
                    enableShadow: false
                    Text { anchors.centerIn: parent; text: "刷新"; font.pixelSize: 18; color: AppTheme.ink }
                    MouseArea { anchors.fill: parent; onClicked: backend.refreshWifiName() }
                }

                FrostedPanel {
                    width: 160
                    height: 46
                    radiusSize: 23
                    panelColor: "#7FA6E8"
                    enableShadow: false
                    Text { anchors.centerIn: parent; text: "连接 Wi-Fi"; font.pixelSize: 18; color: "#FFFFFF" }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: backend.connectWifi(wifiSsidField.text, wifiPasswordField.text)
                    }
                }
            }

            FrostedPanel {
                x: parent.width - 92
                y: 24
                width: 56
                height: 56
                radiusSize: 28
                panelColor: "#B8FFFFFF"
                enableShadow: false
                Text { anchors.centerIn: parent; text: "×"; font.pixelSize: 30; color: AppTheme.ink }
                MouseArea { anchors.fill: parent; onClicked: wifiOverlay.visible = false }
            }
        }
    }

    Item {
        id: settingsOverlay
        anchors.fill: parent
        visible: false
        z: 54

        Rectangle { anchors.fill: parent; color: "#80000000" }

        FrostedPanel {
            anchors.centerIn: parent
            width: 760
            height: 560
            radiusSize: 30
            panelColor: "#EAFBF8F3"
            lineColor: "#80FFFFFF"

            Text {
                x: 38
                y: 32
                text: "系统设置"
                font.pixelSize: 31
                color: AppTheme.ink
            }

            Grid {
                x: 38
                y: 104
                columns: 2
                rowSpacing: 18
                columnSpacing: 18

                MetricCard { width: 326; height: 112; iconName: "wifi"; title: "网络"; value: backend.wifiName; state: "点击右上角 Wi-Fi 可连接"; accent: "#6C8FD8" }
                MetricCard { width: 326; height: 112; iconName: "home_security"; title: "场景模式"; value: backend.sceneMode; state: "自动 / 静音 / 离家 / 睡眠"; accent: "#B58E5D" }
                MetricCard { width: 326; height: 112; iconName: "camera"; title: "摄像头"; value: "客厅 / 玄关"; state: "/dev/video21 / /dev/video23"; accent: "#8FABD9" }
                MetricCard { width: 326; height: 112; iconName: "shield"; title: "人员检测"; value: page.familyValue(); state: backend.totalHomePersonCount > 0 ? "检测到有人" : "家中无人"; accent: AppTheme.green }
                MetricCard { width: 326; height: 112; iconName: "location"; title: "定位"; value: backend.locationText; state: backend.weatherConditionText; accent: "#8AAFE6" }
                MetricCard { width: 326; height: 112; iconName: "settings"; title: "设备控制"; value: backend.controllableDeviceCount + "个 MQTT 设备"; state: "ESP8266 接收预留"; accent: "#9BA1A8" }
            }

            Row {
                x: 38
                y: parent.height - 82
                spacing: 14

                FrostedPanel {
                    width: 150
                    height: 48
                    radiusSize: 24
                    panelColor: "#B8FFFFFF"
                    enableShadow: false
                    Text { anchors.centerIn: parent; text: "刷新 Wi-Fi"; font.pixelSize: 18; color: AppTheme.ink }
                    MouseArea { anchors.fill: parent; onClicked: backend.refreshWifiName() }
                }

                FrostedPanel {
                    width: 150
                    height: 48
                    radiusSize: 24
                    panelColor: "#B8FFFFFF"
                    enableShadow: false
                    Text { anchors.centerIn: parent; text: "切换场景"; font.pixelSize: 18; color: AppTheme.ink }
                    MouseArea { anchors.fill: parent; onClicked: backend.cycleSceneMode() }
                }
            }

            FrostedPanel {
                x: parent.width - 94
                y: 26
                width: 56
                height: 56
                radiusSize: 28
                panelColor: "#B8FFFFFF"
                enableShadow: false
                Text { anchors.centerIn: parent; text: "×"; font.pixelSize: 30; color: AppTheme.ink }
                MouseArea { anchors.fill: parent; onClicked: settingsOverlay.visible = false }
            }
        }
    }

    Item {
        id: cameraOverlay
        anchors.fill: parent
        visible: false
        z: 50

        Rectangle {
            anchors.fill: parent
            color: "#15110E"
        }

        FrostedPanel {
            anchors.fill: parent
            radiusSize: 0
            panelColor: "#F4FBF8F3"
            lineColor: "#00FFFFFF"

            Text {
                x: 36
                y: 28
                text: backend.cameraName
                font.pixelSize: 30
                color: AppTheme.ink
            }

            Text {
                x: 36
                y: 70
                text: backend.cameraStatusText
                font.pixelSize: 18
                color: AppTheme.inkMuted
            }

            Row {
                x: 36
                y: 104
                spacing: 12

                Repeater {
                    model: backend.cameraDevices

                    Rectangle {
                        width: Math.max(132, cameraButtonText.paintedWidth + 34)
                        height: 42
                        radius: 21
                        color: index === backend.currentCameraIndex ? "#6C8FD8" : "#B8FFFFFF"
                        border.width: 1
                        border.color: index === backend.currentCameraIndex ? "#6C8FD8" : "#80FFFFFF"

                        Text {
                            id: cameraButtonText
                            anchors.centerIn: parent
                            text: modelData.name + "  " + modelData.deviceId
                            font.pixelSize: 17
                            color: index === backend.currentCameraIndex ? "#FFFFFF" : AppTheme.ink
                        }

                        MouseArea {
                            anchors.fill: parent
                            onClicked: {
                                backend.selectCamera(index)
                                backend.startVisionCamera()
                            }
                        }
                    }
                }
            }

            Row {
                x: parent.width - 420
                y: 104
                spacing: 12

                Rectangle {
                    width: 132
                    height: 42
                    radius: 21
                    color: "#6C8FD8"
                    border.width: 1
                    border.color: "#6C8FD8"

                    Text {
                        anchors.centerIn: parent
                        text: "录入人脸"
                        font.pixelSize: 17
                        color: "#FFFFFF"
                    }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            faceRegistryStatus = ""
                            if (!backend.visionCameraRunning) {
                                backend.startVisionCamera()
                            }
                            enrollFacePopup.open()
                        }
                    }
                }

                Rectangle {
                    width: 132
                    height: 42
                    radius: 21
                    color: "#B8FFFFFF"
                    border.width: 1
                    border.color: "#80FFFFFF"

                    Text {
                        anchors.centerIn: parent
                        text: "管理人脸"
                        font.pixelSize: 17
                        color: AppTheme.ink
                    }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            faceRegistryStatus = ""
                            loadFaceRegistry()
                            manageFacePopup.open()
                        }
                    }
                }
            }

            Text {
                x: 36
                y: 150
                width: parent.width - 156
                text: "Face: " + (backend.faceDetected ? "yes" : "no")
                      + "    Emotion: " + backend.faceEmotionText
                      + "    Confidence: " + backend.faceEmotionConfidenceText
                      + "    " + backend.visionEmotionStatusText
                elide: Text.ElideRight
                font.pixelSize: 18
                color: AppTheme.inkMuted
            }

            FrostedPanel {
                x: parent.width - 96
                y: 28
                width: 58
                height: 58
                radiusSize: 29
                panelColor: "#B8FFFFFF"
                enableShadow: false

                Text {
                    anchors.centerIn: parent
                    text: "×"
                    font.pixelSize: 32
                    color: AppTheme.ink
                }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            backend.stopVisionCamera()
                            backend.closeCameraPreview()
                            cameraOverlay.visible = false
                        }
                }
            }

            Item {
                id: cameraFrameArea
                x: 36
                y: 184
                width: parent.width - 72
                height: parent.height - 224

                Rectangle {
                    id: cameraFrameBox
                    anchors.centerIn: parent
                    width: parent.width
                    height: parent.height
                    radius: 24
                    color: "#15110E"
                    clip: true

                    Image {
                        anchors.fill: parent
                        source: "image://visionCamera/frame/" + backend.cameraFrameSequence
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: false
                        cache: false
                    }

                    Column {
                        anchors.centerIn: parent
                        spacing: 18
                        visible: !backend.visionCameraRunning

                        AssetIcon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 76
                            height: 76
                            iconName: "camera"
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: "未检测到可用 USB 摄像头"
                            font.pixelSize: 30
                            color: "#FFF7EC"
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: Math.min(760, cameraFrameBox.width - 72)
                            text: "请检查 /dev/video21 和 /dev/video23 是否存在，并确认它们是实际视频采集节点。"
                            wrapMode: Text.WordWrap
                            horizontalAlignment: Text.AlignHCenter
                            font.pixelSize: 21
                            color: "#D8CFC4"
                        }
                    }
                }
            }

            Popup {
                id: enrollFacePopup
                x: (parent.width - width) / 2
                y: 210
                width: 520
                height: 330
                modal: true
                focus: true
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
                padding: 0

                onOpened: {
                    faceRegistryStatus = ""
                    faceNameInput.forceActiveFocus()
                }

                background: Rectangle {
                    radius: 28
                    color: "#F4FFFFFF"
                    border.width: 1
                    border.color: "#88FFFFFF"
                }

                contentItem: Column {
                    anchors.fill: parent
                    anchors.margins: 34
                    spacing: 22

                    Text {
                        text: "录入人脸"
                        font.pixelSize: 30
                        color: AppTheme.ink
                    }

                    Text {
                        width: parent.width
                        text: "使用当前打开的摄像头：" + backend.cameraName + "  " + backend.cameraDeviceId
                        font.pixelSize: 17
                        color: AppTheme.inkMuted
                        elide: Text.ElideRight
                    }

                    TextField {
                        id: faceNameInput
                        width: parent.width
                        height: 52
                        placeholderText: "输入姓名，例如：主人"
                        font.pixelSize: 20
                        selectByMouse: true
                    }

                    Text {
                        width: parent.width
                        text: faceRegistryStatus.length > 0 ? faceRegistryStatus : "请正对摄像头，确认画面中只有一张主要人脸。"
                        font.pixelSize: 17
                        color: faceRegistryStatus.indexOf("失败") >= 0 || faceRegistryStatus.indexOf("无法") >= 0 || faceRegistryStatus.indexOf("没有") >= 0
                               ? "#B05042" : AppTheme.inkMuted
                        wrapMode: Text.WordWrap
                    }

                    Row {
                        spacing: 14
                        anchors.right: parent.right

                        Button {
                            text: "取消"
                            onClicked: enrollFacePopup.close()
                        }

                        Button {
                            text: "确认录入"
                            onClicked: enrollFaceFromPopup()
                        }
                    }
                }
            }

            Popup {
                id: manageFacePopup
                x: (parent.width - width) / 2
                y: 120
                width: 780
                height: 760
                modal: true
                focus: true
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
                padding: 0

                onOpened: loadFaceRegistry()

                background: Rectangle {
                    radius: 28
                    color: "#F4FFFFFF"
                    border.width: 1
                    border.color: "#88FFFFFF"
                }

                contentItem: Column {
                    anchors.fill: parent
                    anchors.margins: 34
                    spacing: 18

                    Row {
                        width: parent.width
                        spacing: 20

                        Text {
                            width: parent.width - 180
                            text: "管理人脸"
                            font.pixelSize: 30
                            color: AppTheme.ink
                        }

                        Button {
                            width: 120
                            text: "刷新"
                            onClicked: loadFaceRegistry()
                        }
                    }

                    Text {
                        width: parent.width
                        text: faceRegistryModel.count > 0
                              ? "共 " + faceRegistryModel.count + " 个人脸样本。当前阶段保存图片样本，后续接入特征模型后用于识别。"
                              : "暂时没有录入的人脸。"
                        font.pixelSize: 17
                        color: AppTheme.inkMuted
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        text: faceRegistryStatus
                        visible: faceRegistryStatus.length > 0
                        font.pixelSize: 17
                        color: AppTheme.green
                        wrapMode: Text.WordWrap
                    }

                    Rectangle {
                        width: parent.width
                        height: parent.height - 150
                        radius: 22
                        color: "#88FFFFFF"
                        border.width: 1
                        border.color: "#55FFFFFF"
                        clip: true

                        ListView {
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 12
                            model: faceRegistryModel

                            delegate: Rectangle {
                                width: ListView.view.width
                                height: 116
                                radius: 20
                                color: "#DFFFFFFF"

                                Row {
                                    anchors.fill: parent
                                    anchors.margins: 14
                                    spacing: 16

                                    Rectangle {
                                        width: 88
                                        height: 88
                                        radius: 16
                                        color: "#ECE3D8"
                                        clip: true

                                        Image {
                                            anchors.fill: parent
                                            source: faceImageSource(imagePath)
                                            fillMode: Image.PreserveAspectCrop
                                            cache: false
                                        }

                                        Text {
                                            anchors.centerIn: parent
                                            visible: imagePath.length === 0
                                            text: "无图"
                                            font.pixelSize: 16
                                            color: AppTheme.inkMuted
                                        }
                                    }

                                    Column {
                                        width: parent.width - 230
                                        anchors.verticalCenter: parent.verticalCenter
                                        spacing: 6

                                        Text {
                                            width: parent.width
                                            text: name
                                            font.pixelSize: 24
                                            color: AppTheme.ink
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            width: parent.width
                                            text: (cameraName.length > 0 ? cameraName : room)
                                                  + "  " + camera
                                                  + "  " + faceTimeText(createdAt)
                                            font.pixelSize: 16
                                            color: AppTheme.inkMuted
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            width: parent.width
                                            text: hasEmbedding ? "已生成特征，可用于识别" : "仅图片样本，等待接入特征模型"
                                            font.pixelSize: 15
                                            color: hasEmbedding ? AppTheme.green : "#A88445"
                                            elide: Text.ElideRight
                                        }
                                    }

                                    Button {
                                        width: 92
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: "删除"
                                        onClicked: deleteFaceById(id)
                                    }
                                }
                            }
                        }
                    }

                    Row {
                        anchors.right: parent.right
                        spacing: 14

                        Button {
                            text: "关闭"
                            onClicked: manageFacePopup.close()
                        }
                    }
                }
            }
        }
    }
}
