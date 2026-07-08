import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Window 2.15
import "pages"
import "components"

ApplicationWindow {
    id: root
    width: 1024
    height: 600
    visible: true
    visibility: Window.FullScreen
    flags: Qt.Window | Qt.FramelessWindowHint
    title: "RK3588 AI Home Assistant"
    color: "#F5EEE4"

    property real designWidth: 1920
    property real designHeight: 1080

    ListModel {
        id: sharedTodoModel
        ListElement { time: "07:00"; content: "打开窗帘，关闭家庭氛围灯"; done: true; reminded: false; acted: false }
        ListElement { time: "12:30"; content: "取快递"; done: false; reminded: false; acted: false }
        ListElement { time: "18:00"; content: "自动打开照明灯，关闭窗帘"; done: false; reminded: false; acted: false }
        ListElement { time: "21:30"; content: "给父母打电话"; done: false; reminded: false; acted: false }
    }

    property string reminderText: ""
    property bool todosLoaded: false

    function todoModelToJson() {
        var items = []
        for (var i = 0; i < sharedTodoModel.count; ++i) {
            var todo = sharedTodoModel.get(i)
            items.push({
                "time": todo.time,
                "content": todo.content,
                "done": !!todo.done,
                "reminded": !!todo.reminded,
                "acted": !!todo.acted
            })
        }
        return JSON.stringify(items)
    }

    function saveTodoModel() {
        if (!todosLoaded) {
            return
        }
        backend.saveTodosJson(todoModelToJson())
    }

    function loadTodoModelFromJson(jsonText) {
        if (!jsonText || jsonText.length === 0) {
            todosLoaded = true
            saveTodoModel()
            return
        }
        try {
            var items = JSON.parse(jsonText)
            if (!items || !Array.isArray(items)) {
                todosLoaded = true
                saveTodoModel()
                return
            }
            sharedTodoModel.clear()
            for (var i = 0; i < items.length; ++i) {
                var item = items[i]
                sharedTodoModel.append({
                    "time": item.time || "08:00",
                    "content": item.content || "",
                    "done": !!item.done,
                    "reminded": !!item.reminded,
                    "acted": !!item.acted
                })
            }
        } catch (e) {
            console.log("load todos.json failed:", e)
        }
        todosLoaded = true
        saveTodoModel()
    }

    Component.onCompleted: {
        loadTodoModelFromJson(backend.loadTodosJson())
    }

    function todoTimeToMinutes(value) {
        if (!value || value.length < 4) {
            return -1
        }
        var parts = value.split(":")
        if (parts.length !== 2) {
            return -1
        }
        var hour = parseInt(parts[0])
        var minute = parseInt(parts[1])
        if (isNaN(hour) || isNaN(minute)) {
            return -1
        }
        return hour * 60 + minute
    }

    function todoMatches(todo, targetTime, targetContent) {
        var timeOk = !targetTime || targetTime.length === 0 || todo.time === targetTime
        var contentOk = !targetContent || targetContent.length === 0
                || todo.content.indexOf(targetContent) >= 0
                || targetContent.indexOf(todo.content) >= 0
        return timeOk && contentOk
    }

    function findTodoIndex(targetTime, targetContent) {
        for (var i = 0; i < sharedTodoModel.count; ++i) {
            var todo = sharedTodoModel.get(i)
            if (todoMatches(todo, targetTime, targetContent)) {
                return i
            }
        }
        return -1
    }

    function appendTodoIfMissing(time, content) {
        if (!time || !content) {
            return
        }
        if (findTodoIndex(time, content) >= 0) {
            return
        }
        sharedTodoModel.append({
            "time": time,
            "content": content,
            "done": false,
            "reminded": false,
            "acted": false
        })
        saveTodoModel()
    }

    function todoContainsAny(content, words) {
        for (var i = 0; i < words.length; ++i) {
            if (content.indexOf(words[i]) >= 0) {
                return true
            }
        }
        return false
    }

    function executeTodoDeviceActions(content) {
        if (!content || content.length === 0) {
            return false
        }
        var handled = false

        function hasActionForDevice(verbs, names) {
            for (var i = 0; i < verbs.length; ++i) {
                for (var j = 0; j < names.length; ++j) {
                    if (content.indexOf(verbs[i] + names[j]) >= 0
                            || content.indexOf(names[j] + verbs[i]) >= 0) {
                        return true
                    }
                }
            }
            return false
        }

        function publishDeviceAction(deviceId, action, value) {
            var topics = {
                "livingroom_light": "home/livingroom/light/set",
                "curtain": "home/curtain/set",
                "fan": "home/fan/set",
                "ambient_light": "home/ambient/light/set",
                "speaker": "home/speaker/set"
            }
            var topic = topics[deviceId] || ""
            if (topic.length === 0) {
                return
            }
            backend.publishMqttJson(topic, JSON.stringify({
                "device": deviceId,
                "action": action,
                "cmd": action,
                "value": value,
                "source": "qt_todo",
                "ts": new Date().toISOString()
            }))
        }

        function extractBrightness() {
            var patterns = [
                /亮度(?:调到|调成|设置为|设置成|设成)?(\d{1,3})/,
                /(\d{1,3})(?:%|％)?(?:的)?亮度/,
                /(?:调到|调成|设置为|设置成|设成)(\d{1,3})/
            ]
            for (var i = 0; i < patterns.length; ++i) {
                var match = content.match(patterns[i])
                if (match && match.length > 1) {
                    var value = parseInt(match[1])
                    if (!isNaN(value)) {
                        return Math.max(0, Math.min(value, 100))
                    }
                }
            }
            return -1
        }

        function applyIfMentioned(deviceId, names) {
            if (hasActionForDevice(["打开", "开启", "拉开", "开"], names)) {
                backend.toggleDevice(deviceId, true)
                handled = true
            }
            if (hasActionForDevice(["关闭", "关掉", "拉上", "合上"], names)) {
                backend.toggleDevice(deviceId, false)
                handled = true
            }
        }

        var brightness = extractBrightness()
        if (brightness >= 0 && todoContainsAny(content, ["客厅灯", "照明灯", "台灯", "灯"])
                && !todoContainsAny(content, ["氛围灯", "气氛灯", "灯带"])) {
            backend.toggleDevice("livingroom_light", true)
            publishDeviceAction("livingroom_light", "set_brightness", brightness)
            handled = true
        }

        if (todoContainsAny(content, ["氛围灯", "气氛灯", "灯带"])) {
            if (todoContainsAny(content, ["安静", "静音", "柔和", "舒缓"])) {
                backend.toggleDevice("ambient_light", true)
                publishDeviceAction("ambient_light", "set_mode", "quiet")
                handled = true
            } else if (todoContainsAny(content, ["动感", "律动", "音乐", "节奏"])) {
                backend.toggleDevice("ambient_light", true)
                publishDeviceAction("ambient_light", "set_mode", "dynamic")
                handled = true
            } else if (todoContainsAny(content, ["酷炫", "炫彩", "彩虹", "闪烁"])) {
                backend.toggleDevice("ambient_light", true)
                publishDeviceAction("ambient_light", "set_mode", "cool")
                handled = true
            }
        }

        applyIfMentioned("curtain", ["窗帘"])
        applyIfMentioned("livingroom_light", ["客厅灯", "照明灯", "台灯", "灯"])
        applyIfMentioned("fan", ["风扇"])
        applyIfMentioned("ambient_light", ["氛围灯", "气氛灯", "灯带"])
        applyIfMentioned("speaker", ["音响", "音箱"])
        return handled
    }

    Timer {
        interval: 5000
        running: true
        repeat: true
        onTriggered: saveTodoModel()
    }

    Timer {
        interval: 5000
        running: true
        repeat: true
        triggeredOnStart: true

        onTriggered: {
            var nowMinutes = root.todoTimeToMinutes(backend.timeText)
            for (var i = 0; i < sharedTodoModel.count; ++i) {
                var todo = sharedTodoModel.get(i)
                var todoMinutes = root.todoTimeToMinutes(todo.time)
                var minutesUntil = todoMinutes - nowMinutes
                if (minutesUntil < 0) {
                    minutesUntil += 24 * 60
                }
                if (minutesUntil > 10 && (todo.reminded || todo.acted)) {
                    sharedTodoModel.setProperty(i, "reminded", false)
                    sharedTodoModel.setProperty(i, "acted", false)
                    saveTodoModel()
                }
                if (nowMinutes >= 0 && todoMinutes >= 0
                        && minutesUntil > 0 && minutesUntil <= 5
                        && !todo.done && !todo.reminded) {
                    sharedTodoModel.setProperty(i, "reminded", true)
                    backend.remindTodo(todo.time, todo.content)
                    root.reminderText = todo.time + "  " + todo.content
                    reminderHideTimer.restart()
                    saveTodoModel()
                }
                if (nowMinutes >= 0 && todoMinutes >= 0
                        && minutesUntil === 0
                        && !todo.done && !todo.acted) {
                    sharedTodoModel.setProperty(i, "acted", true)
                    executeTodoDeviceActions(todo.content)
                    saveTodoModel()
                }
            }
        }
    }

    Timer {
        id: reminderHideTimer
        interval: 8000
        onTriggered: root.reminderText = ""
    }

    Connections {
        target: backend

        function onTodoCreated(time, content) {
            root.appendTodoIfMissing(time, content)
        }

        function onTodoDeleted(targetTime, targetContent) {
            var index = root.findTodoIndex(targetTime, targetContent)
            if (index >= 0) {
                sharedTodoModel.remove(index)
                root.saveTodoModel()
            }
        }

        function onTodoUpdated(targetTime, targetContent, time, content) {
            var index = root.findTodoIndex(targetTime, targetContent)
            if (index >= 0) {
                sharedTodoModel.setProperty(index, "time", time)
                sharedTodoModel.setProperty(index, "content", content)
                sharedTodoModel.setProperty(index, "done", false)
                sharedTodoModel.setProperty(index, "reminded", false)
                sharedTodoModel.setProperty(index, "acted", false)
                root.saveTodoModel()
            } else {
                root.appendTodoIfMissing(time, content)
            }
        }

        function onReminderRequested(time, content) {
            root.reminderText = time + "  " + content
            reminderHideTimer.restart()
        }
    }

    Item {
        id: designRoot
        width: root.designWidth
        height: root.designHeight
        transformOrigin: Item.TopLeft
        scale: 1
        transform: Scale {
            xScale: root.width / root.designWidth
            yScale: root.height / root.designHeight
        }

        Rectangle {
            anchors.fill: parent
            color: "#F5EEE4"
        }

        StandbyPage {
            anchors.fill: parent
            todoModel: sharedTodoModel
            opacity: backend.mode === "standby" ? 1 : 0
            enabled: opacity > 0.5
            z: backend.mode === "standby" ? 3 : 0
            onTouchedForDevice: backend.enterDevice()

            Behavior on opacity {
                NumberAnimation { duration: 420; easing.type: Easing.OutCubic }
            }
        }

        WakePage {
            anchors.fill: parent
            opacity: backend.mode === "wake" ? 1 : 0
            enabled: opacity > 0.5
            z: backend.mode === "wake" ? 3 : 0

            Behavior on opacity {
                NumberAnimation { duration: 420; easing.type: Easing.OutCubic }
            }
        }

        DevicePage {
            anchors.fill: parent
            todoModel: sharedTodoModel
            opacity: backend.mode === "device" ? 1 : 0
            enabled: opacity > 0.5
            z: backend.mode === "device" ? 3 : 0
            onDeleteTodoRequested: function(todoIndex) {
                if (todoIndex >= 0 && todoIndex < sharedTodoModel.count) {
                    sharedTodoModel.remove(todoIndex)
                }
                root.saveTodoModel()
            }
            onDeleteTodosRequested: function(todoIndexes) {
                if (todoIndexes && todoIndexes.length > 0) {
                    var indexes = []
                    for (var i = 0; i < todoIndexes.length; ++i) {
                        indexes.push(Number(todoIndexes[i]))
                    }
                    indexes.sort(function(a, b) { return b - a })
                    for (var j = 0; j < indexes.length; ++j) {
                        var idx = indexes[j]
                        if (idx >= 0 && idx < sharedTodoModel.count) {
                            sharedTodoModel.remove(idx)
                        }
                    }
                }
                root.saveTodoModel()
            }

            Behavior on opacity {
                NumberAnimation { duration: 420; easing.type: Easing.OutCubic }
            }
        }

        FrostedPanel {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 72
            width: 540
            height: 76
            radiusSize: 38
            panelColor: "#E8FFFFFF"
            visible: root.reminderText.length > 0
            z: 20

            Text {
                anchors.centerIn: parent
                text: "待办提醒  " + root.reminderText
                font.pixelSize: 25
                color: "#4F4438"
                elide: Text.ElideRight
                width: parent.width - 64
                horizontalAlignment: Text.AlignHCenter
            }
        }
    }

    Shortcut {
        sequence: "1"
        onActivated: backend.enterStandby()
    }

    Shortcut {
        sequence: "2"
        onActivated: backend.wakeVoiceAssistant()
    }

    Shortcut {
        sequence: "3"
        onActivated: backend.enterDevice()
    }
}
