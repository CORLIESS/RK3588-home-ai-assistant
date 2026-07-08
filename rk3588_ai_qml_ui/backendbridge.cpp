#include "backendbridge.h"

#include <QDate>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonParseError>
#include <QJsonValue>
#include <QIODevice>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QProcess>
#include <QStandardPaths>
#include <QSslError>
#include <QSslSocket>
#include <QTime>
#include <QTimer>
#include <QDebug>
#include <QUuid>
#include <QVariantMap>
#include <QUrl>
#include <QUrlQuery>
#include <QtMath>
#include <QtGlobal>

#include <cmath>

namespace {
qreal readCameraAspectRatio()
{
    QString value = QString::fromLocal8Bit(qgetenv("USB_CAMERA_ASPECT_RATIO")).trimmed();
    if (value.isEmpty()) {
        return 4.0 / 3.0;
    }

    value.replace(QStringLiteral("："), QStringLiteral(":"));
    const QStringList parts = value.split(QStringLiteral(":"), Qt::SkipEmptyParts);
    if (parts.size() == 2) {
        bool widthOk = false;
        bool heightOk = false;
        const qreal width = parts.at(0).toDouble(&widthOk);
        const qreal height = parts.at(1).toDouble(&heightOk);
        if (widthOk && heightOk && width > 0 && height > 0) {
            return width / height;
        }
    }

    bool ratioOk = false;
    const qreal ratio = value.toDouble(&ratioOk);
    return ratioOk && ratio > 0 ? ratio : 4.0 / 3.0;
}

QString readDemoTimeOverrideText()
{
    QString filePath = QString::fromLocal8Bit(qgetenv("QT_DEMO_TIME_FILE")).trimmed();
    if (filePath.isEmpty()) {
        filePath = QStringLiteral("/tmp/rk3588_demo_time");
    }

    QFile file(filePath);
    if (file.exists() && file.open(QIODevice::ReadOnly | QIODevice::Text)) {
        const QString text = QString::fromUtf8(file.readAll()).trimmed();
        if (!text.isEmpty()) {
            return text;
        }
    }

    const QString datetimeText = QString::fromLocal8Bit(qgetenv("QT_DEMO_DATETIME")).trimmed();
    if (!datetimeText.isEmpty()) {
        return datetimeText;
    }
    return QString::fromLocal8Bit(qgetenv("QT_DEMO_TIME")).trimmed();
}

QDateTime demoDateTimeOverride(const QDateTime &realNow)
{
    const QString text = readDemoTimeOverrideText().trimmed();
    const QString lower = text.toLower();
    if (text.isEmpty()
            || lower == QStringLiteral("real")
            || lower == QStringLiteral("auto")
            || lower == QStringLiteral("off")
            || lower == QStringLiteral("clear")) {
        return realNow;
    }

    const QStringList dateTimeFormats = {
        QStringLiteral("yyyy-MM-dd HH:mm:ss"),
        QStringLiteral("yyyy/M/d HH:mm:ss"),
        QStringLiteral("yyyy-MM-dd HH:mm"),
        QStringLiteral("yyyy/M/d HH:mm"),
        QStringLiteral("yyyyMMddHHmmss"),
        QStringLiteral("yyyyMMddHHmm")
    };
    QDateTime parsed = QDateTime::fromString(text, Qt::ISODate);
    if (parsed.isValid()) {
        return parsed;
    }
    for (const QString &format : dateTimeFormats) {
        parsed = QDateTime::fromString(text, format);
        if (parsed.isValid()) {
            return parsed;
        }
    }

    const QString timeText = text.trimmed().replace(QStringLiteral("："), QStringLiteral(":"));
    const QStringList timeFormats = {
        QStringLiteral("H:mm"),
        QStringLiteral("HH:mm"),
        QStringLiteral("H:mm:ss"),
        QStringLiteral("HH:mm:ss"),
        QStringLiteral("HHmm")
    };
    for (const QString &format : timeFormats) {
        const QTime time = QTime::fromString(timeText, format);
        if (time.isValid()) {
            return QDateTime(realNow.date(), time);
        }
    }

    bool hourOk = false;
    const int hour = timeText.toInt(&hourOk);
    if (hourOk && hour >= 0 && hour <= 23) {
        return QDateTime(realNow.date(), QTime(hour, 0));
    }
    return realNow;
}

QString deviceTopic(const QString &deviceId)
{
    if (deviceId == QStringLiteral("livingroom_light")) {
        return QStringLiteral("home/livingroom/light/set");
    }
    if (deviceId == QStringLiteral("curtain")) {
        return QStringLiteral("home/curtain/set");
    }
    if (deviceId == QStringLiteral("fan")) {
        return QStringLiteral("home/fan/set");
    }
    if (deviceId == QStringLiteral("ambient_light")) {
        return QStringLiteral("home/ambient/light/set");
    }
    if (deviceId == QStringLiteral("speaker")) {
        return QStringLiteral("home/speaker/set");
    }
    return QString();
}

QString deviceIdFromTopic(const QString &topic)
{
    if (topic == QStringLiteral("home/livingroom/light/set")
            || topic == QStringLiteral("home/livingroom/light/state")) {
        return QStringLiteral("livingroom_light");
    }
    if (topic == QStringLiteral("home/curtain/set")
            || topic == QStringLiteral("home/curtain/state")) {
        return QStringLiteral("curtain");
    }
    if (topic == QStringLiteral("home/fan/set")
            || topic == QStringLiteral("home/fan/state")) {
        return QStringLiteral("fan");
    }
    if (topic == QStringLiteral("home/ambient/light/set")
            || topic == QStringLiteral("home/ambient/light/state")) {
        return QStringLiteral("ambient_light");
    }
    if (topic == QStringLiteral("home/speaker/set")
            || topic == QStringLiteral("home/speaker/state")) {
        return QStringLiteral("speaker");
    }
    return QString();
}

bool jsonValueToBool(const QJsonValue &value, bool fallback = false)
{
    if (value.isBool()) {
        return value.toBool();
    }
    if (value.isDouble()) {
        return !qFuzzyIsNull(value.toDouble());
    }
    const QString text = value.toString().trimmed().toLower();
    if (text == QStringLiteral("on")
            || text == QStringLiteral("open")
            || text == QStringLiteral("true")
            || text == QStringLiteral("1")
            || text == QString::fromUtf8("\xe5\xbc\x80\xe5\x90\xaf")
            || text == QString::fromUtf8("\xe6\x89\x93\xe5\xbc\x80")
            || text == QStringLiteral("开启")
            || text == QStringLiteral("打开")) {
        return true;
    }
    if (text == QStringLiteral("off")
            || text == QStringLiteral("close")
            || text == QStringLiteral("closed")
            || text == QStringLiteral("false")
            || text == QStringLiteral("0")
            || text == QString::fromUtf8("\xe5\x85\xb3\xe9\x97\xad")
            || text == QString::fromUtf8("\xe5\x85\xb3")
            || text == QStringLiteral("关闭")
            || text == QStringLiteral("关")) {
        return false;
    }
    return fallback;
}

QJsonObject deviceActionFromMqttPayload(const QString &topic, const QJsonObject &payload)
{
    QString device = payload.value(QStringLiteral("device")).toString();
    if (device.isEmpty()) {
        device = payload.value(QStringLiteral("id")).toString();
    }
    if (device.isEmpty()) {
        device = deviceIdFromTopic(topic);
    }
    if (device.isEmpty()) {
        return {};
    }

    QString command = payload.value(QStringLiteral("action")).toString();
    if (command.isEmpty()) {
        command = payload.value(QStringLiteral("cmd")).toString();
    }
    if (command.isEmpty()) {
        bool on = false;
        bool hasPowerValue = false;
        const QStringList keys {
            QStringLiteral("on"),
            QStringLiteral("power"),
            QStringLiteral("enabled"),
            QStringLiteral("state"),
            QStringLiteral("value")
        };
        for (const QString &key : keys) {
            if (payload.contains(key)) {
                on = jsonValueToBool(payload.value(key));
                hasPowerValue = true;
                break;
            }
        }
        if (hasPowerValue) {
            command = on ? QStringLiteral("turn_on") : QStringLiteral("turn_off");
        }
    }

    if (command.isEmpty()) {
        return {};
    }

    return QJsonObject {
        { QStringLiteral("device"), device },
        { QStringLiteral("action"), command },
        { QStringLiteral("cmd"), command },
        { QStringLiteral("value"), payload.value(QStringLiteral("value")) }
    };
}

QJsonArray floatVectorToJson(const QVector<float> &values)
{
    QJsonArray array;
    for (float value : values) {
        array.append(value);
    }
    return array;
}

QVector<float> jsonArrayToFloatVector(const QJsonArray &array)
{
    QVector<float> values;
    values.reserve(array.size());
    for (const QJsonValue &value : array) {
        if (!value.isDouble()) {
            return {};
        }
        values.append(static_cast<float>(value.toDouble()));
    }
    return values;
}

double cosineSimilarity(const QVector<float> &left, const QVector<float> &right)
{
    if (left.isEmpty() || right.isEmpty() || left.size() != right.size()) {
        return -1.0;
    }
    double dot = 0.0;
    double leftNorm = 0.0;
    double rightNorm = 0.0;
    for (int i = 0; i < left.size(); ++i) {
        const double a = left.at(i);
        const double b = right.at(i);
        dot += a * b;
        leftNorm += a * a;
        rightNorm += b * b;
    }
    if (leftNorm <= 1e-12 || rightNorm <= 1e-12) {
        return -1.0;
    }
    return dot / (std::sqrt(leftNorm) * std::sqrt(rightNorm));
}

bool faceMatchLogEnabled()
{
    const QString enabled = QString::fromLocal8Bit(qgetenv("FACE_MATCH_LOG")).trimmed().toLower();
    return enabled == QStringLiteral("1")
            || enabled == QStringLiteral("true")
            || enabled == QStringLiteral("yes");
}

int envPositiveInt(const char *name, int fallback)
{
    const QString value = QString::fromLocal8Bit(qgetenv(name)).trimmed();
    bool ok = false;
    const int parsed = value.toInt(&ok);
    return ok && parsed > 0 ? parsed : fallback;
}

QString weatherIconNameForConditionText(const QString &condition)
{
    if (condition.contains(QStringLiteral("雨"))) {
        return QStringLiteral("rain");
    }
    if (condition.contains(QStringLiteral("晴"))) {
        return QStringLiteral("sun");
    }
    return QStringLiteral("cloudy");
}

}

BackendBridge::BackendBridge(QObject *parent)
    : QObject(parent),
      m_mode(QStringLiteral("standby")),
      m_nightTime(false),
      m_listening(false),
      m_assistantWakeRequestInFlight(false),
      m_voiceLevel(0.35),
      m_personDetected(false),
      m_assistantState(QStringLiteral("待机中")),
      m_locationText(QStringLiteral("定位中...")),
      m_weatherTemperatureText(QStringLiteral("--")),
      m_weatherConditionText(QStringLiteral("天气同步中")),
      m_humidityText(QStringLiteral("--%")),
      m_weatherIconName(QStringLiteral("cloudy")),
      m_cameraStatusText(QStringLiteral("摄像头接口待接入")),
      m_currentCameraIndex(0),
      m_cameraAspectRatio(readCameraAspectRatio()),
      m_livingRoomPersonCount(0),
      m_entryPersonCount(0),
      m_wifiName(QStringLiteral("未连接")),
      m_wifiStatusText(QStringLiteral("点击刷新当前 Wi-Fi")),
      m_sceneMode(QStringLiteral("自动")),
      m_livingroomLightOn(false),
      m_curtainOn(false),
      m_fanOn(false),
      m_ambientLightOn(false),
      m_speakerOn(false),
      m_faceDetected(false),
      m_faceEmotionText(QStringLiteral("unknown")),
      m_faceEmotionConfidenceText(QStringLiteral("--")),
      m_visionEmotionStatusText(QStringLiteral("waiting for vision service")),
      m_waveTick(0),
      m_roomVisionIndex(0),
      m_cameraPreviewActive(false),
      m_lastAssistantEventId(0),
      m_livingRoomPresencePrompted(false),
      m_entryPresencePrompted(false),
      m_unknownFaceDetected(false),
      m_stableFaceValid(false),
      m_stableFaceKnown(false),
      m_stableFaceScore(-1.0),
      m_stableFaceLastSeenMs(0),
      m_pendingFaceKnown(false),
      m_pendingFaceFrames(0)
{
    m_assistantReplyText = QStringLiteral("");
    m_assistantEmotionText = QStringLiteral("--");
    m_assistantActionText = QStringLiteral("");

    loadCameraDevices();
    setActiveCamera(0, false);

    connect(&m_clockTimer, &QTimer::timeout, this, &BackendBridge::updateClock);
    m_clockTimer.start(1000);
    updateClock();

    connect(&m_voiceTimer, &QTimer::timeout, this, &BackendBridge::updateVoiceLevel);
    m_voiceTimer.start(50);

    connect(&m_weatherTimer, &QTimer::timeout, this, &BackendBridge::refreshLocation);
    m_weatherTimer.start(30 * 60 * 1000);
    refreshLocation();

    connect(&m_assistantEventTimer, &QTimer::timeout, this, &BackendBridge::pollAssistantEvents);
    m_assistantEventTimer.start(300);

    refreshWifiName();
    connect(&m_visionEmotionSubscriber, &QProcess::readyReadStandardOutput,
            this, &BackendBridge::readVisionEmotionSubscriber);
    startVisionEmotionSubscriber();

    connect(&m_mqttStateSubscriber, &QProcess::readyReadStandardOutput,
            this, &BackendBridge::readMqttStateSubscriber);
    startMqttStateSubscriber();

    connect(&m_visionCamera, &VisionCameraService::frameChanged,
            this, &BackendBridge::cameraFrameChanged);
    connect(&m_visionCamera, &VisionCameraService::statusChanged,
            this, &BackendBridge::visionCameraChanged);
    connect(&m_visionCamera, &VisionCameraService::resultChanged,
            this, &BackendBridge::handleVisionResult);

    connect(&m_roomVisionTimer, &QTimer::timeout, this, &BackendBridge::scanRoomVision);
    m_roomVisionTimer.start(6000);
    QTimer::singleShot(1200, this, &BackendBridge::scanRoomVision);

    connect(&m_presenceCareTimer, &QTimer::timeout, this, &BackendBridge::checkPresenceCare);
    m_presenceCareTimer.start(10000);
}

QString BackendBridge::mode() const { return m_mode; }
VisionCameraService *BackendBridge::visionCameraService() { return &m_visionCamera; }
QString BackendBridge::timeText() const { return m_timeText; }
QString BackendBridge::meridiemText() const { return m_meridiemText; }
QString BackendBridge::dateText() const { return m_dateText; }
QString BackendBridge::lunarText() const { return m_lunarText; }
bool BackendBridge::nightTime() const { return m_nightTime; }
bool BackendBridge::listening() const { return m_listening; }
qreal BackendBridge::voiceLevel() const { return m_voiceLevel; }
bool BackendBridge::personDetected() const { return m_personDetected; }
QString BackendBridge::assistantState() const { return m_assistantState; }
QString BackendBridge::assistantReplyText() const { return m_assistantReplyText; }
QString BackendBridge::assistantEmotionText() const { return m_assistantEmotionText; }
QString BackendBridge::assistantActionText() const { return m_assistantActionText; }
QString BackendBridge::locationText() const { return m_locationText; }
QString BackendBridge::weatherTemperatureText() const { return m_weatherTemperatureText; }
QString BackendBridge::weatherConditionText() const { return m_weatherConditionText; }
QString BackendBridge::humidityText() const { return m_humidityText; }
QString BackendBridge::weatherIconName() const { return m_weatherIconName; }
QString BackendBridge::cameraStatusText() const { return m_cameraStatusText; }
QString BackendBridge::cameraDeviceId() const { return m_cameraDeviceId; }
QString BackendBridge::cameraName() const { return m_cameraName; }
int BackendBridge::currentCameraIndex() const { return m_currentCameraIndex; }
QVariantList BackendBridge::cameraDevices() const { return m_cameraDevices; }
qreal BackendBridge::cameraAspectRatio() const { return m_cameraAspectRatio; }
int BackendBridge::livingRoomPersonCount() const { return m_livingRoomPersonCount; }
int BackendBridge::entryPersonCount() const { return m_entryPersonCount; }
int BackendBridge::totalHomePersonCount() const { return m_livingRoomPersonCount + m_entryPersonCount; }
QString BackendBridge::wifiName() const { return m_wifiName; }
QString BackendBridge::wifiStatusText() const { return m_wifiStatusText; }
QString BackendBridge::sceneMode() const { return m_sceneMode; }
bool BackendBridge::livingroomLightOn() const { return m_livingroomLightOn; }
bool BackendBridge::curtainOn() const { return m_curtainOn; }
bool BackendBridge::fanOn() const { return m_fanOn; }
bool BackendBridge::ambientLightOn() const { return m_ambientLightOn; }
bool BackendBridge::speakerOn() const { return m_speakerOn; }
int BackendBridge::controllableDeviceCount() const { return 5; }
bool BackendBridge::faceDetected() const { return m_faceDetected; }
QString BackendBridge::faceEmotionText() const { return m_faceEmotionText; }
QString BackendBridge::faceEmotionConfidenceText() const { return m_faceEmotionConfidenceText; }
QString BackendBridge::visionEmotionStatusText() const { return m_visionEmotionStatusText; }
int BackendBridge::cameraFrameSequence() const { return m_visionCamera.frameSequence(); }
bool BackendBridge::visionCameraRunning() const { return m_visionCamera.running(); }
QString BackendBridge::visionCameraStatusText() const { return m_visionCamera.statusText(); }

void BackendBridge::setMode(const QString &mode)
{
    if (mode != QStringLiteral("standby")
            && mode != QStringLiteral("wake")
            && mode != QStringLiteral("device")) {
        return;
    }

    if (m_mode == mode) {
        return;
    }

    m_mode = mode;
    emit modeChanged();

    if (m_mode == QStringLiteral("wake")) {
        m_listening = true;
        m_personDetected = true;
        m_assistantState = QStringLiteral("唤醒 AI 助手中...");
    } else if (m_mode == QStringLiteral("device")) {
        m_listening = false;
        m_assistantState = QStringLiteral("设备管理模式");
    } else {
        m_listening = false;
        m_personDetected = false;
        m_assistantState = QStringLiteral("待机中");
    }

    emit listeningChanged();
    emit personDetectedChanged();
    emit assistantStateChanged();
}

void BackendBridge::enterStandby() { setMode(QStringLiteral("standby")); }
void BackendBridge::enterWake() { setMode(QStringLiteral("wake")); }
void BackendBridge::enterDevice() { setMode(QStringLiteral("device")); }
void BackendBridge::wakeVoiceAssistant()
{
    if (m_assistantWakeRequestInFlight) {
        qInfo().noquote() << "[assistant_event] ignored duplicate wake while /api/wake is in flight";
        return;
    }
    m_assistantWakeRequestInFlight = true;
    enterWake();

    const QJsonObject payload {
        { QStringLiteral("source"), QStringLiteral("qt_ui") },
        { QStringLiteral("message"), QStringLiteral("我在，你说。") },
        { QStringLiteral("listen"), true },
        { QStringLiteral("speak"), true },
        { QStringLiteral("weather"), currentWeatherPayload() }
    };
    postAssistantApi(QStringLiteral("/api/wake"), payload, QStringLiteral("正在加载AI助手"));
}

void BackendBridge::startVoiceAddTodo()
{
    if (m_assistantWakeRequestInFlight) {
        qInfo().noquote() << "[assistant_event] ignored duplicate todo wake while /api/wake is in flight";
        return;
    }
    m_assistantWakeRequestInFlight = true;
    setMode(QStringLiteral("wake"));
    m_assistantState = QStringLiteral("正在加载AI助手");
    emit assistantStateChanged();

    const QJsonObject payload {
        { QStringLiteral("source"), QStringLiteral("qt_ui") },
        { QStringLiteral("mode"), QStringLiteral("todo") },
        { QStringLiteral("message"), QStringLiteral("我在，请说出要添加的待办事项。") },
        { QStringLiteral("listen"), true },
        { QStringLiteral("speak"), true },
        { QStringLiteral("weather"), currentWeatherPayload() }
    };
    postAssistantApi(QStringLiteral("/api/wake"), payload, QStringLiteral("正在加载AI助手"));
}

void BackendBridge::sendAssistantText(const QString &text)
{
    const QString trimmedText = text.trimmed();
    if (trimmedText.isEmpty()) {
        return;
    }

    setMode(QStringLiteral("wake"));
    const QJsonObject payload {
        { QStringLiteral("source"), QStringLiteral("qt_ui") },
        { QStringLiteral("text"), trimmedText },
        { QStringLiteral("speak"), true },
        { QStringLiteral("weather"), currentWeatherPayload() }
    };
    postAssistantApi(QStringLiteral("/api/chat"), payload, QStringLiteral("AI thinking..."));
}

void BackendBridge::createTodo(const QString &time, const QString &content)
{
    if (time.trimmed().isEmpty() || content.trimmed().isEmpty()) {
        return;
    }

    const QJsonObject payload {
        { QStringLiteral("time"), time },
        { QStringLiteral("content"), content },
        { QStringLiteral("done"), false },
        { QStringLiteral("type"), QStringLiteral("todo_create") }
    };

    publishMqttJson(QStringLiteral("home/ai/todo/create"),
                    QString::fromUtf8(QJsonDocument(payload).toJson(QJsonDocument::Compact)));
    emit todoCreated(time, content);
}

void BackendBridge::toggleDevice(const QString &deviceId, bool checked)
{
    const QString topic = deviceTopic(deviceId);
    if (topic.isEmpty()) {
        return;
    }

    bool changed = false;
    if (deviceId == QStringLiteral("livingroom_light") && m_livingroomLightOn != checked) {
        m_livingroomLightOn = checked;
        changed = true;
    } else if (deviceId == QStringLiteral("curtain") && m_curtainOn != checked) {
        m_curtainOn = checked;
        changed = true;
    } else if (deviceId == QStringLiteral("fan") && m_fanOn != checked) {
        m_fanOn = checked;
        changed = true;
    } else if (deviceId == QStringLiteral("ambient_light") && m_ambientLightOn != checked) {
        m_ambientLightOn = checked;
        changed = true;
    } else if (deviceId == QStringLiteral("speaker") && m_speakerOn != checked) {
        m_speakerOn = checked;
        changed = true;
    }

    const QString command = checked ? QStringLiteral("turn_on") : QStringLiteral("turn_off");
    const QJsonObject payload {
        { QStringLiteral("device"), deviceId },
        { QStringLiteral("cmd"), command },
        { QStringLiteral("value"), checked },
        { QStringLiteral("source"), QStringLiteral("qt_ui") },
        { QStringLiteral("ts"), QDateTime::currentDateTime().toString(Qt::ISODate) }
    };

    publishMqttJson(topic, QString::fromUtf8(QJsonDocument(payload).toJson(QJsonDocument::Compact)));
    if (changed) {
        emit deviceStatesChanged();
    }
    emit deviceCommandRequested(deviceId, checked);
}

void BackendBridge::simulatePersonDetected()
{
    setMode(QStringLiteral("wake"));
}

bool BackendBridge::publishMqttJson(const QString &topic, const QString &jsonPayload)
{
    if (topic.trimmed().isEmpty() || jsonPayload.trimmed().isEmpty()) {
        return false;
    }

    emit mqttMessageRequested(topic, jsonPayload);

    const QString program = QString::fromLocal8Bit(qgetenv("MQTT_PUBLISH_COMMAND")).trimmed();
    if (!program.isEmpty()) {
        return QProcess::startDetached(program, QStringList() << topic << jsonPayload);
    }

    QStringList args;
    args << QStringLiteral("-h") << mqttHost()
         << QStringLiteral("-p") << mqttPort()
         << QStringLiteral("-t") << topic
         << QStringLiteral("-m") << jsonPayload;

    const QString username = QString::fromLocal8Bit(qgetenv("MQTT_USERNAME")).trimmed();
    const QString password = QString::fromLocal8Bit(qgetenv("MQTT_PASSWORD")).trimmed();
    if (!username.isEmpty()) {
        args << QStringLiteral("-u") << username;
    }
    if (!password.isEmpty()) {
        args << QStringLiteral("-P") << password;
    }

    return QProcess::startDetached(QStringLiteral("mosquitto_pub"), args);
}

void BackendBridge::openCameraPreview()
{
    emit cameraPreviewRequested();
    m_cameraStatusText = QStringLiteral("%1 实时预览中（%2）").arg(m_cameraName, m_cameraDeviceId);
    emit cameraStatusChanged();
}

void BackendBridge::closeCameraPreview()
{
    m_cameraStatusText = QStringLiteral("USB 摄像头预览已关闭");
    emit cameraStatusChanged();
}

void BackendBridge::selectCamera(int index)
{
    setActiveCamera(index, true);
}

void BackendBridge::startVisionCamera()
{
    m_cameraPreviewActive = true;
    m_activeVisionRoomId = roomIdForCameraIndex(m_currentCameraIndex);
    m_visionCamera.start(m_cameraDeviceId);
    emit visionCameraChanged();
}

void BackendBridge::stopVisionCamera()
{
    m_cameraPreviewActive = false;
    m_visionCamera.stop();
    emit visionCameraChanged();
    QTimer::singleShot(800, this, &BackendBridge::scanRoomVision);
}

void BackendBridge::updateRoomPersonCount(const QString &roomId, int count)
{
    const int normalizedCount = qMax(0, count);
    const QString normalizedRoomId = roomId.trimmed().toLower();
    bool changed = false;

    if (normalizedRoomId == QStringLiteral("livingroom")
            || normalizedRoomId == QStringLiteral("living_room")
            || normalizedRoomId == QStringLiteral("客厅")) {
        if (normalizedCount > 0 && !m_livingRoomPresenceSince.isValid()) {
            m_livingRoomPresenceSince = QDateTime::currentDateTime();
        } else if (normalizedCount <= 0) {
            m_livingRoomPresenceSince = QDateTime();
            m_livingRoomPresencePrompted = false;
        }
        if (m_livingRoomPersonCount != normalizedCount) {
            m_livingRoomPersonCount = normalizedCount;
            changed = true;
        }
    } else if (normalizedRoomId == QStringLiteral("entry")
               || normalizedRoomId == QStringLiteral("hallway")
               || normalizedRoomId == QStringLiteral("玄关")) {
        if (normalizedCount > 0 && !m_entryPresenceSince.isValid()) {
            m_entryPresenceSince = QDateTime::currentDateTime();
        } else if (normalizedCount <= 0) {
            m_entryPresenceSince = QDateTime();
            m_entryPresencePrompted = false;
        }
        if (m_entryPersonCount != normalizedCount) {
            m_entryPersonCount = normalizedCount;
            changed = true;
        }
    }

    if (changed) {
        emit roomPersonCountsChanged();
    }
}

void BackendBridge::checkPresenceCare()
{
    const bool presenceLog = QString::fromLocal8Bit(qgetenv("PROACTIVE_PRESENCE_LOG")).trimmed() == QStringLiteral("1");
    const QString enabled = QString::fromLocal8Bit(qgetenv("PROACTIVE_PRESENCE_ENABLED")).trimmed();
    if (enabled == QStringLiteral("0") || enabled.toLower() == QStringLiteral("false")) {
        if (presenceLog) {
            qInfo() << "[proactive_presence] disabled by PROACTIVE_PRESENCE_ENABLED";
        }
        return;
    }
    if (m_assistantWakeRequestInFlight || m_mode == QStringLiteral("wake")) {
        if (presenceLog) {
            qInfo() << "[proactive_presence] skipped by busy state"
                    << "wakeInFlight=" << m_assistantWakeRequestInFlight
                    << "mode=" << m_mode
                    << "livingroomCount=" << m_livingRoomPersonCount
                    << "entryCount=" << m_entryPersonCount;
        }
        return;
    }
    maybeTriggerPresenceCare(
        QStringLiteral("livingroom"),
        m_livingRoomPersonCount,
        m_livingRoomPresenceSince,
        m_livingRoomPresencePrompted
    );
    maybeTriggerPresenceCare(
        QStringLiteral("entry"),
        m_entryPersonCount,
        m_entryPresenceSince,
        m_entryPresencePrompted
    );
}

void BackendBridge::maybeTriggerPresenceCare(
        const QString &roomId,
        int count,
        QDateTime &since,
        bool &prompted)
{
    if (count <= 0 || !since.isValid() || prompted) {
        return;
    }

    const int thresholdSeconds = QString::fromLocal8Bit(qgetenv("PROACTIVE_PRESENCE_SECONDS")).trimmed().isEmpty()
            ? 10
            : QString::fromLocal8Bit(qgetenv("PROACTIVE_PRESENCE_SECONDS")).toInt();
    const int cooldownSeconds = QString::fromLocal8Bit(qgetenv("PROACTIVE_PRESENCE_COOLDOWN_SECONDS")).trimmed().isEmpty()
            ? 120
            : QString::fromLocal8Bit(qgetenv("PROACTIVE_PRESENCE_COOLDOWN_SECONDS")).toInt();
    const bool presenceLog = QString::fromLocal8Bit(qgetenv("PROACTIVE_PRESENCE_LOG")).trimmed() == QStringLiteral("1");

    const QDateTime now = QDateTime::currentDateTime();
    const qint64 stayedSeconds = since.secsTo(now);
    if (presenceLog) {
        qInfo() << "[proactive_presence]"
                << "room=" << roomId
                << "count=" << count
                << "stayed_s=" << stayedSeconds
                << "threshold_s=" << thresholdSeconds
                << "cooldown_s=" << cooldownSeconds
                << "prompted=" << prompted
                << "mode=" << m_mode
                << "unknown=" << m_unknownFaceDetected
                << "stableValid=" << m_stableFaceValid
                << "stableKnown=" << m_stableFaceKnown
                << "stableName=" << m_stableFaceName
                << "emotion=" << m_faceEmotionText;
    }
    if (stayedSeconds < thresholdSeconds) {
        return;
    }
    if (m_lastPresenceCareAt.isValid() && m_lastPresenceCareAt.secsTo(now) < cooldownSeconds) {
        if (presenceLog) {
            qInfo() << "[proactive_presence] skipped by cooldown"
                    << "remaining_s=" << (cooldownSeconds - m_lastPresenceCareAt.secsTo(now));
        }
        return;
    }

    const QString roomName = roomId == QStringLiteral("entry")
            ? QStringLiteral("玄关")
            : QStringLiteral("客厅");
    const QString normalizedEmotion = m_faceEmotionText.trimmed().toLower();
    const bool stableKnownFace = m_stableFaceValid && m_stableFaceKnown;
    const bool stableUnknownFace = m_stableFaceValid && !m_stableFaceKnown && m_unknownFaceDetected;
    const QString memberName = (stableKnownFace && !m_stableFaceName.trimmed().isEmpty())
            ? m_stableFaceName.trimmed()
            : QStringLiteral("你");
    const bool emotionCareEnabled = QString::fromLocal8Bit(qgetenv("PROACTIVE_EMOTION_CARE_ENABLED")).trimmed() != QStringLiteral("0");
    const bool needsEmotionCare = emotionCareEnabled
            && stableKnownFace
            && (normalizedEmotion == QStringLiteral("sad")
                || normalizedEmotion == QStringLiteral("anxious")
                || normalizedEmotion == QStringLiteral("tired")
                || normalizedEmotion == QStringLiteral("angry"));
    QString careReply;
    if (stableUnknownFace) {
        careReply = QStringLiteral("你好，我是家里的智能助手。请问你是户主的朋友吗？有什么需要帮助的吗？");
    } else if (needsEmotionCare) {
        QString emotionText = normalizedEmotion;
        if (normalizedEmotion == QStringLiteral("sad")) {
            emotionText = QStringLiteral("难过");
        } else if (normalizedEmotion == QStringLiteral("anxious")) {
            emotionText = QStringLiteral("焦虑");
        } else if (normalizedEmotion == QStringLiteral("tired")) {
            emotionText = QStringLiteral("疲惫");
        } else if (normalizedEmotion == QStringLiteral("angry")) {
            emotionText = QStringLiteral("生气");
        }
        careReply = QStringLiteral("%1，我注意到你看起来有点%2。要不要和我说说发生了什么？")
                .arg(memberName, emotionText);
    } else if (stableKnownFace) {
        careReply = QStringLiteral("%1，在%2待了一会儿了，有什么需要我帮忙的吗？")
                .arg(memberName, roomName);
    } else {
        careReply = QStringLiteral("你好呀，在%1待了一会儿了，有什么需要我帮忙的吗？").arg(roomName);
    }

    prompted = true;
    m_lastPresenceCareAt = now;
    setMode(QStringLiteral("wake"));
    const QJsonObject payload {
        { QStringLiteral("source"), QStringLiteral("proactive_presence") },
        { QStringLiteral("reply"), careReply },
        { QStringLiteral("speak"), true },
        { QStringLiteral("emotion"), QStringLiteral("calm") },
        { QStringLiteral("confidence"), 1.0 },
        { QStringLiteral("weather"), currentWeatherPayload() }
    };
    postAssistantApi(QStringLiteral("/api/proactive"), payload, QStringLiteral("正在加载AI助手"));
}

void BackendBridge::refreshWifiName()
{
    const QString nextName = readCurrentWifiName();
    m_wifiName = nextName.isEmpty() ? QStringLiteral("未连接") : nextName;
    m_wifiStatusText = nextName.isEmpty()
            ? QStringLiteral("未检测到当前 Wi-Fi，可检查 NetworkManager")
            : QStringLiteral("当前连接：%1").arg(nextName);
    emit wifiChanged();
}

bool BackendBridge::connectWifi(const QString &ssid, const QString &password)
{
    const QString trimmedSsid = ssid.trimmed();
    if (trimmedSsid.isEmpty()) {
        m_wifiStatusText = QStringLiteral("请输入 Wi-Fi 名称");
        emit wifiChanged();
        return false;
    }

    QStringList args;
    args << QStringLiteral("dev") << QStringLiteral("wifi")
         << QStringLiteral("connect") << trimmedSsid;
    if (!password.isEmpty()) {
        args << QStringLiteral("password") << password;
    }

    QProcess process;
    process.start(QStringLiteral("nmcli"), args);
    const bool finished = process.waitForFinished(15000);
    const bool ok = finished && process.exitStatus() == QProcess::NormalExit && process.exitCode() == 0;

    if (ok) {
        refreshWifiName();
        m_wifiStatusText = QStringLiteral("已连接：%1").arg(m_wifiName);
    } else {
        const QString errorText = QString::fromLocal8Bit(process.readAllStandardError()).trimmed();
        m_wifiStatusText = errorText.isEmpty()
                ? QStringLiteral("连接失败，请确认 nmcli、SSID 和密码")
                : errorText;
    }

    emit wifiChanged();
    return ok;
}

void BackendBridge::setSceneMode(const QString &sceneMode)
{
    const QString nextMode = sceneMode.trimmed();
    if (nextMode.isEmpty() || nextMode == m_sceneMode) {
        return;
    }

    m_sceneMode = nextMode;
    const QJsonObject payload {
        { QStringLiteral("type"), QStringLiteral("scene_mode") },
        { QStringLiteral("mode"), m_sceneMode }
    };
    publishMqttJson(QStringLiteral("home/scene/mode"),
                    QString::fromUtf8(QJsonDocument(payload).toJson(QJsonDocument::Compact)));
    emit sceneModeChanged();
}

void BackendBridge::cycleSceneMode()
{
    static const QStringList modes = {
        QStringLiteral("自动"),
        QStringLiteral("静音"),
        QStringLiteral("离家"),
        QStringLiteral("睡眠")
    };

    const int currentIndex = modes.indexOf(m_sceneMode);
    setSceneMode(modes.value((currentIndex + 1) % modes.size(), modes.first()));
}

void BackendBridge::remindTodo(const QString &time, const QString &content)
{
    const QJsonObject payload {
        { QStringLiteral("time"), time },
        { QStringLiteral("content"), content },
        { QStringLiteral("type"), QStringLiteral("todo_reminder") }
    };

    publishMqttJson(QStringLiteral("home/ai/todo/reminder"),
                    QString::fromUtf8(QJsonDocument(payload).toJson(QJsonDocument::Compact)));
    postAssistantContext(QStringLiteral("/api/remind_todo"), QJsonObject {
        { QStringLiteral("time"), time },
        { QStringLiteral("content"), content },
        { QStringLiteral("speak"), true }
    });
    emit reminderRequested(time, content);
}

QString BackendBridge::loadTodosJson() const
{
    return loadJsonText(QStringLiteral("todos.json"));
}

void BackendBridge::saveTodosJson(const QString &jsonText) const
{
    saveJsonText(QStringLiteral("todos.json"), jsonText);
}

QString BackendBridge::loadFaceRegistryJson() const
{
    return loadJsonText(QStringLiteral("face_registry.json"));
}

void BackendBridge::saveFaceRegistryJson(const QString &jsonText) const
{
    saveJsonText(QStringLiteral("face_registry.json"), jsonText);
}

QString BackendBridge::enrollCurrentFace(const QString &name)
{
    auto response = [](bool ok, const QString &message, const QJsonObject &extra = QJsonObject()) {
        QJsonObject obj = extra;
        obj.insert(QStringLiteral("ok"), ok);
        obj.insert(QStringLiteral("message"), message);
        return QString::fromUtf8(QJsonDocument(obj).toJson(QJsonDocument::Compact));
    };

    if (!m_visionCamera.running()) {
        return response(false, QStringLiteral("摄像头没有开启，请先打开预览。"));
    }

    const VisionCameraService::Result result = m_visionCamera.lastResult();
    if (!result.faceDetected || result.faceBox.isNull()) {
        return response(false, QStringLiteral("当前画面没有检测到可录入的人脸。"));
    }

    QImage frame = m_visionCamera.currentRawFrame();
    if (frame.isNull()) {
        frame = m_visionCamera.currentFrame();
    }
    if (frame.isNull()) {
        return response(false, QStringLiteral("当前摄像头画面为空，无法录入。"));
    }

    QRect faceRect = result.faceBox.normalized().intersected(frame.rect());
    if (faceRect.width() < 20 || faceRect.height() < 20) {
        return response(false, QStringLiteral("人脸框过小或无效，请靠近摄像头后重试。"));
    }

    const int marginX = qRound(faceRect.width() * 0.18);
    const int marginY = qRound(faceRect.height() * 0.22);
    faceRect.adjust(-marginX, -marginY, marginX, marginY);
    faceRect = faceRect.intersected(frame.rect());

    const QString registryPath = jsonStoragePath(QStringLiteral("face_registry.json"));
    QDir registryDir(QFileInfo(registryPath).absolutePath());
    registryDir.mkpath(QStringLiteral("faces"));

    QString personId = QUuid::createUuid().toString();
    personId.remove(QStringLiteral("{"));
    personId.remove(QStringLiteral("}"));
    personId.remove(QStringLiteral("-"));
    personId = personId.left(12);
    const QString imagePath = registryDir.filePath(QStringLiteral("faces/%1.png").arg(personId));
    const QImage faceImage = frame.copy(faceRect);
    if (!faceImage.save(imagePath, "PNG")) {
        return response(false, QStringLiteral("人脸图片保存失败。"));
    }

    QJsonParseError parseError;
    const QJsonDocument loaded = QJsonDocument::fromJson(loadFaceRegistryJson().toUtf8(), &parseError);
    QJsonObject registry;
    if (parseError.error == QJsonParseError::NoError && loaded.isObject()) {
        registry = loaded.object();
    } else if (parseError.error == QJsonParseError::NoError && loaded.isArray()) {
        registry.insert(QStringLiteral("people"), loaded.array());
    }

    QJsonArray people = registry.value(QStringLiteral("people")).toArray();
    const QString trimmedName = name.trimmed().isEmpty()
            ? QStringLiteral("未命名成员")
            : name.trimmed();

    QJsonArray landmarkArray;
    for (const QPointF &point : result.faceLandmarks) {
        landmarkArray.append(QJsonObject {
            { QStringLiteral("x"), point.x() },
            { QStringLiteral("y"), point.y() }
        });
    }
    const QJsonArray embeddingArray = floatVectorToJson(result.faceEmbedding);
    const bool hasEmbedding = !embeddingArray.isEmpty();

    const qint64 now = QDateTime::currentSecsSinceEpoch();
    QJsonObject person {
        { QStringLiteral("id"), personId },
        { QStringLiteral("name"), trimmedName },
        { QStringLiteral("imagePath"), imagePath },
        { QStringLiteral("camera"), m_cameraDeviceId },
        { QStringLiteral("cameraName"), m_cameraName },
        { QStringLiteral("room"), roomIdForCameraIndex(m_currentCameraIndex) },
        { QStringLiteral("source"), QStringLiteral("qt_camera_capture") },
        { QStringLiteral("emotion"), result.emotion },
        { QStringLiteral("confidence"), result.confidence },
        { QStringLiteral("created_at"), now },
        { QStringLiteral("updated_at"), now },
        { QStringLiteral("has_embedding"), hasEmbedding },
        { QStringLiteral("embedding_size"), embeddingArray.size() },
        { QStringLiteral("embedding"), embeddingArray },
        { QStringLiteral("faceBox"), QJsonObject {
              { QStringLiteral("x"), faceRect.x() },
              { QStringLiteral("y"), faceRect.y() },
              { QStringLiteral("width"), faceRect.width() },
              { QStringLiteral("height"), faceRect.height() }
          } },
        { QStringLiteral("landmarks"), landmarkArray }
    };

    people.append(person);
    registry.insert(QStringLiteral("people"), people);
    saveFaceRegistryJson(QString::fromUtf8(QJsonDocument(registry).toJson(QJsonDocument::Compact)));
    emit faceRegistryChanged();

    qInfo().noquote()
            << "[face_registry] enrolled"
            << "id=" << personId
            << "name=" << trimmedName
            << "camera=" << m_cameraDeviceId
            << "image=" << imagePath;

    const QString message = hasEmbedding
            ? QStringLiteral("人脸已录入，并已生成识别特征。")
            : QStringLiteral("人脸图片已录入，但识别模型未启用，暂未生成特征。");
    return response(true, message, QJsonObject {
        { QStringLiteral("person"), person },
        { QStringLiteral("count"), people.size() }
    });
}

QString BackendBridge::deleteFaceFromRegistry(const QString &personId)
{
    auto response = [](bool ok, const QString &message, const QJsonObject &extra = QJsonObject()) {
        QJsonObject obj = extra;
        obj.insert(QStringLiteral("ok"), ok);
        obj.insert(QStringLiteral("message"), message);
        return QString::fromUtf8(QJsonDocument(obj).toJson(QJsonDocument::Compact));
    };

    const QString targetId = personId.trimmed();
    if (targetId.isEmpty()) {
        return response(false, QStringLiteral("缺少要删除的人脸 ID。"));
    }

    QJsonParseError parseError;
    const QJsonDocument loaded = QJsonDocument::fromJson(loadFaceRegistryJson().toUtf8(), &parseError);
    QJsonObject registry;
    if (parseError.error == QJsonParseError::NoError && loaded.isObject()) {
        registry = loaded.object();
    } else if (parseError.error == QJsonParseError::NoError && loaded.isArray()) {
        registry.insert(QStringLiteral("people"), loaded.array());
    } else {
        return response(false, QStringLiteral("人脸库为空或格式错误。"));
    }

    const QJsonArray people = registry.value(QStringLiteral("people")).toArray();
    QJsonArray kept;
    bool removed = false;
    QString imagePath;
    for (const QJsonValue &value : people) {
        const QJsonObject person = value.toObject();
        if (person.value(QStringLiteral("id")).toString() == targetId) {
            removed = true;
            imagePath = person.value(QStringLiteral("imagePath")).toString();
            continue;
        }
        kept.append(person);
    }

    if (!removed) {
        return response(false, QStringLiteral("没有找到对应的人脸记录。"));
    }

    registry.insert(QStringLiteral("people"), kept);
    saveFaceRegistryJson(QString::fromUtf8(QJsonDocument(registry).toJson(QJsonDocument::Compact)));
    if (!imagePath.isEmpty()) {
        QFile::remove(imagePath);
    }
    emit faceRegistryChanged();

    qInfo().noquote() << "[face_registry] deleted" << "id=" << targetId;
    return response(true, QStringLiteral("人脸记录已删除。"), QJsonObject {
        { QStringLiteral("count"), kept.size() }
    });
}

QString BackendBridge::jsonStoragePath(const QString &fileName) const
{
    QString overridePath;
    if (fileName == QStringLiteral("todos.json")) {
        overridePath = QString::fromLocal8Bit(qgetenv("TODOS_JSON_PATH")).trimmed();
    } else if (fileName == QStringLiteral("face_registry.json")) {
        overridePath = QString::fromLocal8Bit(qgetenv("FACE_REGISTRY_JSON_PATH")).trimmed();
    }
    if (!overridePath.isEmpty()) {
        return overridePath;
    }

    if (fileName == QStringLiteral("face_registry.json")) {
        const QString assistantDir = QDir(QDir::homePath()).filePath(QStringLiteral("home_ai_assistant"));
        if (QFileInfo::exists(assistantDir)) {
            return QDir(assistantDir).filePath(QStringLiteral("data/face_registry.json"));
        }
    }

    QString dir = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation);
    if (dir.isEmpty()) {
        dir = QDir::homePath() + QStringLiteral("/.rk3588_ai_qml_ui");
    }
    QDir().mkpath(dir);
    return QDir(dir).filePath(fileName);
}

QString BackendBridge::loadJsonText(const QString &fileName) const
{
    QFile file(jsonStoragePath(fileName));
    if (!file.exists() || !file.open(QIODevice::ReadOnly | QIODevice::Text)) {
        return QString();
    }
    return QString::fromUtf8(file.readAll());
}

void BackendBridge::saveJsonText(const QString &fileName, const QString &jsonText) const
{
    const QJsonDocument doc = QJsonDocument::fromJson(jsonText.toUtf8());
    if (doc.isNull()) {
        qWarning().noquote() << "[storage] skip invalid json" << fileName;
        return;
    }

    const QString path = jsonStoragePath(fileName);
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile file(path);
    if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate | QIODevice::Text)) {
        qWarning().noquote() << "[storage] failed to write" << path << file.errorString();
        return;
    }
    file.write(doc.toJson(QJsonDocument::Compact));
    file.write("\n");
}

QJsonObject BackendBridge::matchFaceEmbedding(const QVector<float> &embedding) const
{
    const QString thresholdText = QString::fromLocal8Bit(qgetenv("FACE_MATCH_THRESHOLD")).trimmed();
    const double threshold = thresholdText.isEmpty() ? 0.4 : thresholdText.toDouble();

    QJsonObject result {
        { QStringLiteral("known"), false },
        { QStringLiteral("identity"), QStringLiteral("unknown") },
        { QStringLiteral("name"), QStringLiteral("陌生人") },
        { QStringLiteral("score"), -1.0 },
        { QStringLiteral("threshold"), threshold },
        { QStringLiteral("candidate_count"), 0 }
    };

    if (embedding.isEmpty()) {
        result.insert(QStringLiteral("reason"), QStringLiteral("missing_embedding"));
        return result;
    }

    QJsonParseError parseError;
    const QJsonDocument loaded = QJsonDocument::fromJson(loadFaceRegistryJson().toUtf8(), &parseError);
    QJsonArray people;
    if (parseError.error == QJsonParseError::NoError && loaded.isObject()) {
        people = loaded.object().value(QStringLiteral("people")).toArray();
    } else if (parseError.error == QJsonParseError::NoError && loaded.isArray()) {
        people = loaded.array();
    }

    int candidateCount = 0;
    QString bestId;
    QString bestName;
    double bestScore = -1.0;

    for (const QJsonValue &value : people) {
        const QJsonObject person = value.toObject();
        const QVector<float> stored = jsonArrayToFloatVector(person.value(QStringLiteral("embedding")).toArray());
        if (stored.isEmpty()) {
            continue;
        }
        ++candidateCount;
        const double score = cosineSimilarity(embedding, stored);
        if (score > bestScore) {
            bestScore = score;
            bestId = person.value(QStringLiteral("id")).toString();
            bestName = person.value(QStringLiteral("name")).toString();
        }
    }

    result.insert(QStringLiteral("candidate_count"), candidateCount);
    result.insert(QStringLiteral("score"), bestScore);
    if (candidateCount <= 0) {
        result.insert(QStringLiteral("reason"), QStringLiteral("empty_face_registry"));
        return result;
    }

    const bool known = bestScore >= threshold;
    result.insert(QStringLiteral("known"), known);
    result.insert(QStringLiteral("identity"), known ? bestId : QStringLiteral("unknown"));
    result.insert(QStringLiteral("name"), known ? bestName : QStringLiteral("陌生人"));
    if (!known) {
        result.insert(QStringLiteral("best_candidate_id"), bestId);
        result.insert(QStringLiteral("best_candidate_name"), bestName);
    }
    if (faceMatchLogEnabled()) {
        qInfo().noquote()
                << "[face_match]"
                << "known=" << known
                << "identity=" << result.value(QStringLiteral("identity")).toString()
                << "name=" << result.value(QStringLiteral("name")).toString()
                << "score=" << QString::number(bestScore, 'f', 4)
                << "threshold=" << QString::number(threshold, 'f', 4)
                << "candidates=" << candidateCount;
    }
    return result;
}

QJsonObject BackendBridge::stabilizeFaceIdentity(const QJsonObject &identityResult,
                                                 bool faceDetected,
                                                 bool hasEmbedding,
                                                 int candidateCount)
{
    const int knownFramesRequired = envPositiveInt("FACE_STABLE_KNOWN_FRAMES", 2);
    const int unknownFramesRequired = envPositiveInt("FACE_STABLE_UNKNOWN_FRAMES", 5);
    const qint64 holdMs = envPositiveInt("FACE_STABLE_HOLD_MS", 1500);
    const qint64 nowMs = QDateTime::currentMSecsSinceEpoch();

    QJsonObject result = identityResult;
    result.insert(QStringLiteral("stable_ready"), false);
    result.insert(QStringLiteral("stable_held"), false);
    result.insert(QStringLiteral("pending_frames"), 0);
    result.insert(QStringLiteral("known_frames_required"), knownFramesRequired);
    result.insert(QStringLiteral("unknown_frames_required"), unknownFramesRequired);

    auto applyStable = [&](bool held) {
        result.insert(QStringLiteral("stable_ready"), true);
        result.insert(QStringLiteral("stable_held"), held);
        result.insert(QStringLiteral("known"), m_stableFaceKnown);
        result.insert(QStringLiteral("identity"), m_stableFaceKnown ? m_stableFaceIdentity : QStringLiteral("unknown"));
        result.insert(QStringLiteral("name"), m_stableFaceKnown ? m_stableFaceName : QStringLiteral("陌生人"));
        result.insert(QStringLiteral("score"), m_stableFaceScore);
        return result;
    };

    const bool canReuseStable = m_stableFaceValid && (nowMs - m_stableFaceLastSeenMs <= holdMs);

    if (!faceDetected || !hasEmbedding || candidateCount <= 0) {
        m_pendingFaceFrames = 0;
        m_pendingFaceIdentity.clear();
        m_pendingFaceName.clear();
        if (canReuseStable) {
            return applyStable(true);
        }
        m_stableFaceValid = false;
        m_stableFaceKnown = false;
        m_stableFaceIdentity.clear();
        m_stableFaceName.clear();
        m_stableFaceScore = -1.0;
        return result;
    }

    const bool rawKnown = identityResult.value(QStringLiteral("known")).toBool(false);
    const QString rawIdentity = rawKnown
            ? identityResult.value(QStringLiteral("identity")).toString()
            : QStringLiteral("unknown");
    const QString rawName = rawKnown
            ? identityResult.value(QStringLiteral("name")).toString()
            : QStringLiteral("陌生人");
    const double rawScore = identityResult.value(QStringLiteral("score")).toDouble(-1.0);

    const bool samePending = m_pendingFaceFrames > 0
            && m_pendingFaceKnown == rawKnown
            && m_pendingFaceIdentity == rawIdentity;
    if (samePending) {
        ++m_pendingFaceFrames;
    } else {
        m_pendingFaceKnown = rawKnown;
        m_pendingFaceIdentity = rawIdentity;
        m_pendingFaceName = rawName;
        m_pendingFaceFrames = 1;
    }

    const int requiredFrames = rawKnown ? knownFramesRequired : unknownFramesRequired;
    result.insert(QStringLiteral("pending_frames"), m_pendingFaceFrames);
    result.insert(QStringLiteral("raw_known"), rawKnown);
    result.insert(QStringLiteral("raw_identity"), rawIdentity);
    result.insert(QStringLiteral("raw_name"), rawName);
    result.insert(QStringLiteral("raw_score"), rawScore);

    if (m_pendingFaceFrames >= requiredFrames) {
        m_stableFaceValid = true;
        m_stableFaceKnown = rawKnown;
        m_stableFaceIdentity = rawIdentity;
        m_stableFaceName = rawName;
        m_stableFaceScore = rawScore;
        m_stableFaceLastSeenMs = nowMs;
        return applyStable(false);
    }

    if (canReuseStable) {
        return applyStable(true);
    }

    result.insert(QStringLiteral("known"), false);
    result.insert(QStringLiteral("identity"), QStringLiteral("unknown"));
    result.insert(QStringLiteral("name"), QStringLiteral("识别中"));
    return result;
}

void BackendBridge::loadCameraDevices()
{
    m_cameraDevices.clear();

    const auto addCamera = [this](const QString &device, const QString &name) {
        QVariantMap camera;
        camera.insert(QStringLiteral("deviceId"), device);
        camera.insert(QStringLiteral("name"), name);
        m_cameraDevices.append(camera);
    };

    addCamera(QStringLiteral("/dev/video21"), QStringLiteral("客厅"));
    addCamera(QStringLiteral("/dev/video23"), QStringLiteral("玄关"));
}

void BackendBridge::setActiveCamera(int index, bool emitSignals)
{
    if (index < 0 || index >= m_cameraDevices.size()) {
        return;
    }

    const QVariantMap camera = m_cameraDevices.at(index).toMap();
    const QString nextDeviceId = camera.value(QStringLiteral("deviceId")).toString();
    const QString nextName = camera.value(QStringLiteral("name")).toString();

    if (m_currentCameraIndex == index && m_cameraDeviceId == nextDeviceId && m_cameraName == nextName) {
        return;
    }

    m_currentCameraIndex = index;
    m_cameraDeviceId = nextDeviceId;
    m_cameraName = nextName;
    m_cameraStatusText = QStringLiteral("%1 实时预览中（%2）").arg(m_cameraName, m_cameraDeviceId);

    if (emitSignals) {
        emit cameraDeviceChanged();
        emit cameraStatusChanged();
    }
}

void BackendBridge::startVisionEmotionSubscriber()
{
    if (m_visionEmotionSubscriber.state() != QProcess::NotRunning) {
        return;
    }

    QStringList args;
    args << QStringLiteral("-h") << mqttHost()
         << QStringLiteral("-p") << mqttPort()
         << QStringLiteral("-t") << QStringLiteral("home/vision/emotion/state");

    const QString username = QString::fromLocal8Bit(qgetenv("MQTT_USERNAME")).trimmed();
    const QString password = QString::fromLocal8Bit(qgetenv("MQTT_PASSWORD")).trimmed();
    if (!username.isEmpty()) {
        args << QStringLiteral("-u") << username;
    }
    if (!password.isEmpty()) {
        args << QStringLiteral("-P") << password;
    }

    m_visionEmotionStatusText = QStringLiteral("subscribing home/vision/emotion/state");
    emit visionEmotionChanged();
    m_visionEmotionSubscriber.start(QStringLiteral("mosquitto_sub"), args);
}

void BackendBridge::startMqttStateSubscriber()
{
    if (m_mqttStateSubscriber.state() != QProcess::NotRunning) {
        return;
    }

    QStringList args;
    args << QStringLiteral("-h") << mqttHost()
         << QStringLiteral("-p") << mqttPort()
         << QStringLiteral("-v")
         << QStringLiteral("-t") << QStringLiteral("home/livingroom/light/set")
         << QStringLiteral("-t") << QStringLiteral("home/livingroom/light/state")
         << QStringLiteral("-t") << QStringLiteral("home/curtain/set")
         << QStringLiteral("-t") << QStringLiteral("home/curtain/state")
         << QStringLiteral("-t") << QStringLiteral("home/fan/set")
         << QStringLiteral("-t") << QStringLiteral("home/fan/state")
         << QStringLiteral("-t") << QStringLiteral("home/ambient/light/set")
         << QStringLiteral("-t") << QStringLiteral("home/ambient/light/state")
         << QStringLiteral("-t") << QStringLiteral("home/speaker/set")
         << QStringLiteral("-t") << QStringLiteral("home/speaker/state")
         << QStringLiteral("-t") << QStringLiteral("home/assistant/snapshot");

    const QString username = QString::fromLocal8Bit(qgetenv("MQTT_USERNAME")).trimmed();
    const QString password = QString::fromLocal8Bit(qgetenv("MQTT_PASSWORD")).trimmed();
    if (!username.isEmpty()) {
        args << QStringLiteral("-u") << username;
    }
    if (!password.isEmpty()) {
        args << QStringLiteral("-P") << password;
    }

    qInfo().noquote()
            << "[mqtt_state] subscribing device state/set topics and home/assistant/snapshot";
    m_mqttStateSubscriber.start(QStringLiteral("mosquitto_sub"), args);
}

void BackendBridge::readVisionEmotionSubscriber()
{
    while (m_visionEmotionSubscriber.canReadLine()) {
        handleVisionEmotionLine(m_visionEmotionSubscriber.readLine().trimmed());
    }
}

void BackendBridge::readMqttStateSubscriber()
{
    while (m_mqttStateSubscriber.canReadLine()) {
        handleMqttStateLine(m_mqttStateSubscriber.readLine().trimmed());
    }
}

void BackendBridge::handleVisionEmotionLine(const QByteArray &line)
{
    if (line.trimmed().isEmpty()) {
        return;
    }

    const QJsonDocument doc = QJsonDocument::fromJson(line);
    if (!doc.isObject()) {
        return;
    }

    const QJsonObject obj = doc.object();
    const bool nextFaceDetected = obj.value(QStringLiteral("face_detected")).toBool(false);
    const QString nextEmotion = obj.value(QStringLiteral("emotion")).toString(QStringLiteral("unknown"));
    const double confidence = obj.value(QStringLiteral("confidence")).toDouble(0.0);
    const QString backend = obj.value(QStringLiteral("backend")).toString(QStringLiteral("none"));
    const QString identity = obj.value(QStringLiteral("identity")).toString(obj.value(QStringLiteral("person_id")).toString());
    const bool known = obj.contains(QStringLiteral("known"))
            ? obj.value(QStringLiteral("known")).toBool(true)
            : !(identity == QStringLiteral("unknown") || identity == QStringLiteral("stranger"));
    const bool identityStable = obj.contains(QStringLiteral("identity_stable"))
            ? obj.value(QStringLiteral("identity_stable")).toBool(false)
            : true;

    m_faceDetected = nextFaceDetected;
    m_lastFaceIdentity = identityStable ? identity : QStringLiteral("pending");
    m_unknownFaceDetected = (m_stableFaceValid && m_stableFaceKnown)
            ? false
            : (nextFaceDetected && identityStable && !known);
    m_faceEmotionText = nextEmotion;
    m_faceEmotionConfidenceText = confidence > 0.0
            ? QStringLiteral("%1%").arg(qRound(confidence * 100.0))
            : QStringLiteral("--");
    m_visionEmotionStatusText = QStringLiteral("%1 via %2").arg(nextFaceDetected ? nextEmotion : QStringLiteral("no face"), backend);
    emit visionEmotionChanged();
}

void BackendBridge::handleMqttStateLine(const QByteArray &line)
{
    if (line.trimmed().isEmpty()) {
        return;
    }

    const int separator = line.indexOf(' ');
    if (separator <= 0) {
        return;
    }

    const QString topic = QString::fromUtf8(line.left(separator)).trimmed();
    const QByteArray payloadBytes = line.mid(separator + 1).trimmed();
    const QJsonDocument doc = QJsonDocument::fromJson(payloadBytes);
    if (!doc.isObject()) {
        return;
    }

    const QJsonObject payload = doc.object();
    if (topic == QStringLiteral("home/assistant/snapshot")) {
        const QJsonArray devices = payload.value(QStringLiteral("devices")).toArray();
        for (const QJsonValue &value : devices) {
            const QJsonObject action = deviceActionFromMqttPayload(QString(), value.toObject());
            if (!action.isEmpty()) {
                updateDeviceStateFromAction(action);
            }
        }
        return;
    }

    const QJsonObject action = deviceActionFromMqttPayload(topic, payload);
    if (!action.isEmpty()) {
        updateDeviceStateFromAction(action);
    }
}

void BackendBridge::handleVisionResult(const VisionCameraService::Result &result)
{
    m_faceDetected = result.faceDetected;
    QJsonObject identityResult = matchFaceEmbedding(result.faceEmbedding);
    const bool hasEmbedding = !result.faceEmbedding.isEmpty();
    const int candidateCount = identityResult.value(QStringLiteral("candidate_count")).toInt(0);
    QJsonObject stableIdentityResult = stabilizeFaceIdentity(identityResult,
                                                             result.faceDetected,
                                                             hasEmbedding,
                                                             candidateCount);
    const bool stableReady = stableIdentityResult.value(QStringLiteral("stable_ready")).toBool(false);
    const bool known = result.faceDetected
            && hasEmbedding
            && stableReady
            && stableIdentityResult.value(QStringLiteral("known")).toBool(false);
    const QString identity = known
            ? stableIdentityResult.value(QStringLiteral("identity")).toString()
            : QStringLiteral("unknown");
    const QString identityName = stableReady
            ? stableIdentityResult.value(QStringLiteral("name")).toString(known ? QString() : QStringLiteral("陌生人"))
            : stableIdentityResult.value(QStringLiteral("name")).toString(QStringLiteral("识别中"));
    const double matchScore = stableIdentityResult.value(QStringLiteral("score")).toDouble(-1.0);
    const double rawMatchScore = identityResult.value(QStringLiteral("score")).toDouble(-1.0);

    if (!result.faceDetected) {
        m_unknownFaceDetected = false;
        m_lastFaceIdentity.clear();
    } else if (hasEmbedding && candidateCount > 0) {
        m_unknownFaceDetected = stableReady && !known;
        m_lastFaceIdentity = stableReady ? identity : QStringLiteral("pending");
    } else {
        m_unknownFaceDetected = false;
        m_lastFaceIdentity.clear();
    }

    m_faceEmotionText = result.emotion;
    m_faceEmotionConfidenceText = result.confidence > 0.0
            ? QStringLiteral("%1%").arg(qRound(result.confidence * 100.0))
            : QStringLiteral("--");
    QString identityStatus;
    if (result.faceDetected && hasEmbedding && candidateCount > 0) {
        if (!stableReady) {
            identityStatus = QStringLiteral(" checking %1/%2")
                    .arg(stableIdentityResult.value(QStringLiteral("pending_frames")).toInt(0))
                    .arg(identityResult.value(QStringLiteral("known")).toBool(false)
                         ? stableIdentityResult.value(QStringLiteral("known_frames_required")).toInt(2)
                         : stableIdentityResult.value(QStringLiteral("unknown_frames_required")).toInt(5));
        } else {
            identityStatus = known
                    ? QStringLiteral(" known:%1 %2%").arg(identityName).arg(qRound(matchScore * 100.0))
                    : QStringLiteral(" stranger %1%").arg(qRound(matchScore * 100.0));
            if (stableIdentityResult.value(QStringLiteral("stable_held")).toBool(false)) {
                identityStatus.append(QStringLiteral(" held"));
            }
        }
    } else if (result.faceDetected && !hasEmbedding) {
        identityStatus = QStringLiteral(" no embedding");
    }
    m_visionEmotionStatusText = QStringLiteral("%1 via %2%3")
            .arg(result.faceDetected ? result.emotion : QStringLiteral("no face"),
                 result.backend,
                 identityStatus);
    emit visionEmotionChanged();

    const QString roomId = m_activeVisionRoomId.isEmpty()
            ? roomIdForCameraIndex(m_currentCameraIndex)
            : m_activeVisionRoomId;
    const bool personDetected = result.faceDetected || result.poseDetected;
    const int personCount = qMax(result.faceCount, result.poseDetected ? 1 : 0);
    updateRoomPersonCount(roomId, personCount);

    QJsonArray landmarks;
    for (const QPointF &point : result.faceLandmarks) {
        landmarks.append(QJsonObject {
            { QStringLiteral("x"), point.x() },
            { QStringLiteral("y"), point.y() }
        });
    }

    const QJsonObject payload {
        { QStringLiteral("face_detected"), result.faceDetected },
        { QStringLiteral("face_count"), result.faceCount },
        { QStringLiteral("emotion"), result.emotion },
        { QStringLiteral("confidence"), result.confidence },
        { QStringLiteral("has_landmarks"), !landmarks.isEmpty() },
        { QStringLiteral("landmarks"), landmarks },
        { QStringLiteral("has_embedding"), hasEmbedding },
        { QStringLiteral("identity_stable"), stableReady },
        { QStringLiteral("identity_stable_held"), stableIdentityResult.value(QStringLiteral("stable_held")).toBool(false) },
        { QStringLiteral("identity_pending_frames"), stableIdentityResult.value(QStringLiteral("pending_frames")).toInt(0) },
        { QStringLiteral("raw_known"), identityResult.value(QStringLiteral("known")).toBool(false) },
        { QStringLiteral("raw_identity"), identityResult.value(QStringLiteral("identity")).toString(QStringLiteral("unknown")) },
        { QStringLiteral("raw_name"), identityResult.value(QStringLiteral("name")).toString(QStringLiteral("陌生人")) },
        { QStringLiteral("raw_match_score"), rawMatchScore },
        { QStringLiteral("known"), known },
        { QStringLiteral("identity"), identity },
        { QStringLiteral("name"), identityName },
        { QStringLiteral("match_score"), matchScore },
        { QStringLiteral("match_threshold"), identityResult.value(QStringLiteral("threshold")).toDouble(0.4) },
        { QStringLiteral("match_candidate_count"), candidateCount },
        { QStringLiteral("camera"), m_cameraDeviceId },
        { QStringLiteral("room"), roomId },
        { QStringLiteral("backend"), result.backend },
        { QStringLiteral("timestamp"), QDateTime::currentSecsSinceEpoch() }
    };
    publishMqttJson(QStringLiteral("home/vision/emotion/state"),
                    QString::fromUtf8(QJsonDocument(payload).toJson(QJsonDocument::Compact)));

    const QJsonObject personPayload {
        { QStringLiteral("person_detected"), personDetected },
        { QStringLiteral("detected"), personDetected },
        { QStringLiteral("count"), personCount },
        { QStringLiteral("person_count"), personCount },
        { QStringLiteral("confidence"), result.confidence },
        { QStringLiteral("known"), known },
        { QStringLiteral("stranger"), result.faceDetected && stableReady && !known },
        { QStringLiteral("identity"), identity },
        { QStringLiteral("name"), identityName },
        { QStringLiteral("camera"), m_cameraDeviceId },
        { QStringLiteral("room"), roomId },
        { QStringLiteral("backend"), result.backend },
        { QStringLiteral("source"), QStringLiteral("qt_rknn_vision") },
        { QStringLiteral("timestamp"), QDateTime::currentSecsSinceEpoch() }
    };
    publishMqttJson(QStringLiteral("home/vision/person/state"),
                    QString::fromUtf8(QJsonDocument(personPayload).toJson(QJsonDocument::Compact)));

    QJsonArray poseKeypoints;
    for (int i = 0; i < result.poseKeypoints.size(); ++i) {
        const QPointF point = result.poseKeypoints.at(i);
        const bool valid = point.x() >= 0.0 && point.y() >= 0.0;
        QJsonObject item {
            { QStringLiteral("index"), i },
            { QStringLiteral("valid"), valid }
        };
        if (valid) {
            item.insert(QStringLiteral("x"), point.x());
            item.insert(QStringLiteral("y"), point.y());
        }
        poseKeypoints.append(item);
    }

    const QJsonObject poseBox {
        { QStringLiteral("x"), result.poseBox.x() },
        { QStringLiteral("y"), result.poseBox.y() },
        { QStringLiteral("width"), result.poseBox.width() },
        { QStringLiteral("height"), result.poseBox.height() }
    };
    const QJsonObject posePayload {
        { QStringLiteral("pose_detected"), result.poseDetected },
        { QStringLiteral("person_detected"), personDetected },
        { QStringLiteral("person_count"), personCount },
        { QStringLiteral("pose"), result.poseState },
        { QStringLiteral("state"), result.poseState },
        { QStringLiteral("fall_suspected"), result.fallSuspected },
        { QStringLiteral("fall_confirmed"), result.fallConfirmed },
        { QStringLiteral("confidence"), result.fallConfidence },
        { QStringLiteral("still_seconds"), result.fallStillSeconds },
        { QStringLiteral("bbox"), poseBox },
        { QStringLiteral("keypoints"), poseKeypoints },
        { QStringLiteral("camera"), m_cameraDeviceId },
        { QStringLiteral("room"), roomId },
        { QStringLiteral("backend"), result.backend },
        { QStringLiteral("source"), QStringLiteral("qt_rknn_vision") },
        { QStringLiteral("timestamp"), QDateTime::currentSecsSinceEpoch() }
    };
    publishMqttJson(QStringLiteral("home/vision/pose/state"),
                    QString::fromUtf8(QJsonDocument(posePayload).toJson(QJsonDocument::Compact)));
}

QString BackendBridge::roomIdForCameraIndex(int index) const
{
    return index == 0 ? QStringLiteral("livingroom") : QStringLiteral("entry");
}

QString BackendBridge::deviceIdForCameraIndex(int index) const
{
    if (index < 0 || index >= m_cameraDevices.size()) {
        return QString();
    }
    return m_cameraDevices.at(index).toMap().value(QStringLiteral("deviceId")).toString();
}

void BackendBridge::scanRoomVision()
{
    if (m_cameraPreviewActive || m_cameraDevices.isEmpty()) {
        return;
    }

    const int index = m_roomVisionIndex % m_cameraDevices.size();
    const QString deviceId = deviceIdForCameraIndex(index);
    if (deviceId.isEmpty()) {
        return;
    }

    m_activeVisionRoomId = roomIdForCameraIndex(index);
    m_visionCamera.start(deviceId);
    emit visionCameraChanged();
    m_roomVisionIndex = (m_roomVisionIndex + 1) % m_cameraDevices.size();
}

QUrl BackendBridge::assistantApiUrl(const QString &path) const
{
    QString baseUrl = QString::fromLocal8Bit(qgetenv("ASSISTANT_API_URL")).trimmed();
    if (baseUrl.isEmpty()) {
        baseUrl = QStringLiteral("http://127.0.0.1:8765");
    }
    while (baseUrl.endsWith(QStringLiteral("/"))) {
        baseUrl.chop(1);
    }

    QString normalizedPath = path.trimmed();
    if (!normalizedPath.startsWith(QStringLiteral("/"))) {
        normalizedPath.prepend(QStringLiteral("/"));
    }
    return QUrl(baseUrl + normalizedPath);
}

QJsonObject BackendBridge::currentWeatherPayload() const
{
    const QString temperature = m_weatherTemperatureText.trimmed();
    const QString humidity = m_humidityText.trimmed();
    const QString condition = m_weatherConditionText.trimmed();
    const bool hasWeather =
            (!temperature.isEmpty() && temperature != QStringLiteral("--"))
            || (!humidity.isEmpty() && humidity != QStringLiteral("--%"))
            || (!condition.isEmpty()
                && condition != QStringLiteral("天气同步中")
                && condition != QStringLiteral("天气同步失败"));
    if (!hasWeather) {
        return QJsonObject {};
    }

    return QJsonObject {
        { QStringLiteral("location"), m_locationText },
        { QStringLiteral("temperature"), temperature },
        { QStringLiteral("condition"), condition },
        { QStringLiteral("humidity"), humidity },
        { QStringLiteral("icon"), m_weatherIconName },
        { QStringLiteral("source"), QStringLiteral("qt_ui") }
    };
}

void BackendBridge::postAssistantApi(const QString &path, const QJsonObject &payload, const QString &pendingText)
{
    if (!pendingText.isEmpty()) {
        m_assistantState = pendingText;
        emit assistantStateChanged();
    }

    QNetworkRequest request(assistantApiUrl(path));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));

    QNetworkReply *reply = m_network.post(
        request,
        QJsonDocument(payload).toJson(QJsonDocument::Compact)
    );

    connect(reply, &QNetworkReply::finished, this, [this, reply, path, payload, pendingText]() {
        if (path == QStringLiteral("/api/wake")) {
            m_assistantWakeRequestInFlight = false;
        }
        const QByteArray body = reply->readAll();
        if (reply->error() != QNetworkReply::NoError) {
            const int httpStatus = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
            if (path == QStringLiteral("/api/speak") && httpStatus == 404) {
                const QString replyText = payload.value(QStringLiteral("reply")).toString().trimmed();
                if (!replyText.isEmpty()) {
                    qWarning().noquote()
                            << "[assistant_api] /api/speak not available, fallback to /api/chat";
                    QJsonObject fallbackPayload {
                        { QStringLiteral("source"), QStringLiteral("proactive_presence_fallback") },
                        {
                            QStringLiteral("text"),
                            QStringLiteral("请只回复并播报下面这句话，不要解释，不要加前缀：") + replyText
                        },
                        { QStringLiteral("speak"), payload.value(QStringLiteral("speak")).toBool(true) },
                        { QStringLiteral("weather"), currentWeatherPayload() }
                    };
                    reply->deleteLater();
                    postAssistantApi(QStringLiteral("/api/chat"), fallbackPayload, pendingText);
                    return;
                }
            }
            m_assistantState = QStringLiteral("AI 后端连接失败：%1").arg(reply->errorString());
            emit assistantStateChanged();
            reply->deleteLater();
            return;
        }

        const QJsonDocument doc = QJsonDocument::fromJson(body);
        const QJsonObject obj = doc.object();
        if (!obj.value(QStringLiteral("ok")).toBool(false)) {
            const QString errorText = obj.value(QStringLiteral("error")).toString(QStringLiteral("unknown error"));
            m_assistantState = QStringLiteral("AI 后端返回失败：%1").arg(errorText);
            emit assistantStateChanged();
            reply->deleteLater();
            return;
        }

        QString nextState = obj.value(QStringLiteral("reply")).toString();
        const QJsonObject result = obj.value(QStringLiteral("result")).toObject();
        if (!result.isEmpty()) {
            if (nextState.isEmpty()) {
                nextState = result.value(QStringLiteral("reply")).toString();
            }
            m_assistantReplyText = nextState;
            m_assistantEmotionText = result.value(QStringLiteral("emotion")).toString(QStringLiteral("--"));
            const double confidence = result.value(QStringLiteral("confidence")).toDouble(-1.0);
            if (confidence >= 0.0) {
                m_assistantEmotionText += QStringLiteral(" / %1%").arg(qRound(confidence * 100.0));
            }
            applyDeviceActions(result);
            m_assistantActionText = summarizeAssistantActions(result);
            applyTodoActions(result);
            emit assistantResultChanged();
        }
        if (nextState.isEmpty()) {
            nextState = QStringLiteral("AI 助手已就绪");
        }

        m_assistantState = nextState;
        emit assistantStateChanged();
        const int autoStandbyMs = QString::fromLocal8Bit(qgetenv("QT_WAKE_AUTO_STANDBY_MS")).trimmed().isEmpty()
                ? 1200
                : QString::fromLocal8Bit(qgetenv("QT_WAKE_AUTO_STANDBY_MS")).toInt();
        if (autoStandbyMs >= 0 && m_mode == QStringLiteral("wake")) {
            QTimer::singleShot(autoStandbyMs, this, [this]() {
                if (m_mode == QStringLiteral("wake")) {
                    enterStandby();
                }
            });
        }
        reply->deleteLater();
    });
}

void BackendBridge::applyTodoActions(const QJsonObject &result)
{
    const QJsonArray todoActions = result.value(QStringLiteral("todo_actions")).toArray();
    for (const QJsonValue &value : todoActions) {
        const QJsonObject action = value.toObject();
        const QString operation = action.value(QStringLiteral("operation")).toString();
        if (operation == QStringLiteral("create")) {
            const QString time = action.value(QStringLiteral("time")).toString();
            const QString content = action.value(QStringLiteral("content")).toString();
            createTodo(time, content);
        } else if (operation == QStringLiteral("delete")) {
            const QString targetTime = action.value(QStringLiteral("target_time")).toString();
            const QString targetContent = action.value(QStringLiteral("target_content")).toString();
            const QJsonObject payload {
                { QStringLiteral("target_time"), targetTime },
                { QStringLiteral("target_content"), targetContent },
                { QStringLiteral("type"), QStringLiteral("todo_delete") }
            };
            publishMqttJson(QStringLiteral("home/ai/todo/delete"),
                            QString::fromUtf8(QJsonDocument(payload).toJson(QJsonDocument::Compact)));
            emit todoDeleted(targetTime, targetContent);
        } else if (operation == QStringLiteral("update")) {
            const QString targetTime = action.value(QStringLiteral("target_time")).toString();
            const QString targetContent = action.value(QStringLiteral("target_content")).toString();
            const QString time = action.value(QStringLiteral("time")).toString();
            const QString content = action.value(QStringLiteral("content")).toString();
            const QJsonObject payload {
                { QStringLiteral("target_time"), targetTime },
                { QStringLiteral("target_content"), targetContent },
                { QStringLiteral("time"), time },
                { QStringLiteral("content"), content },
                { QStringLiteral("type"), QStringLiteral("todo_update") }
            };
            publishMqttJson(QStringLiteral("home/ai/todo/update"),
                            QString::fromUtf8(QJsonDocument(payload).toJson(QJsonDocument::Compact)));
            emit todoUpdated(targetTime, targetContent, time, content);
        }
    }
}

void BackendBridge::applyDeviceActions(const QJsonObject &result)
{
    const QJsonArray actions = result.value(QStringLiteral("actions")).toArray();
    for (const QJsonValue &value : actions) {
        updateDeviceStateFromAction(value.toObject());
    }
}

void BackendBridge::updateDeviceStateFromAction(const QJsonObject &action)
{
    const QString device = action.value(QStringLiteral("device")).toString();
    QString command = action.value(QStringLiteral("action")).toString();
    if (command.isEmpty()) {
        command = action.value(QStringLiteral("cmd")).toString();
    }

    bool nextOn = true;
    bool known = true;
    if (command == QStringLiteral("turn_off")) {
        nextOn = false;
    } else if (command == QStringLiteral("turn_on")
               || command == QStringLiteral("set_brightness")
               || command == QStringLiteral("set_color_temp")
               || command == QStringLiteral("set_mode")) {
        nextOn = true;
    } else {
        known = false;
    }
    if (!known) {
        return;
    }

    bool changed = false;
    if (device == QStringLiteral("livingroom_light") && m_livingroomLightOn != nextOn) {
        m_livingroomLightOn = nextOn;
        changed = true;
    } else if (device == QStringLiteral("curtain") && m_curtainOn != nextOn) {
        m_curtainOn = nextOn;
        changed = true;
    } else if (device == QStringLiteral("fan") && m_fanOn != nextOn) {
        m_fanOn = nextOn;
        changed = true;
    } else if (device == QStringLiteral("ambient_light") && m_ambientLightOn != nextOn) {
        m_ambientLightOn = nextOn;
        changed = true;
    } else if (device == QStringLiteral("speaker") && m_speakerOn != nextOn) {
        m_speakerOn = nextOn;
        changed = true;
    }

    if (changed) {
        emit deviceStatesChanged();
    }
}

QString BackendBridge::summarizeAssistantActions(const QJsonObject &result) const
{
    const QJsonArray actions = result.value(QStringLiteral("actions")).toArray();
    if (actions.isEmpty()) {
        return QStringLiteral("no device action");
    }

    QStringList parts;
    for (const QJsonValue &value : actions) {
        const QJsonObject action = value.toObject();
        const QString device = action.value(QStringLiteral("device")).toString(QStringLiteral("unknown"));
        QString command = action.value(QStringLiteral("action")).toString();
        if (command.isEmpty()) {
            command = action.value(QStringLiteral("cmd")).toString(QStringLiteral("unknown"));
        }
        parts << QStringLiteral("%1:%2").arg(device, command);
    }
    return parts.join(QStringLiteral("  "));
}

void BackendBridge::refreshLocation()
{
    bool latitudeOk = false;
    bool longitudeOk = false;
    const double configuredLatitude = QString::fromLocal8Bit(qgetenv("SMART_HOME_LAT")).toDouble(&latitudeOk);
    const double configuredLongitude = QString::fromLocal8Bit(qgetenv("SMART_HOME_LON")).toDouble(&longitudeOk);
    const QString configuredLocation = QString::fromLocal8Bit(qgetenv("SMART_HOME_LOCATION")).trimmed();
    qInfo().noquote()
            << "[weather] refreshLocation start"
            << "SMART_HOME_LAT=" << QString::fromLocal8Bit(qgetenv("SMART_HOME_LAT"))
            << "SMART_HOME_LON=" << QString::fromLocal8Bit(qgetenv("SMART_HOME_LON"))
            << "SMART_HOME_LOCATION=" << configuredLocation;

    if (latitudeOk && longitudeOk
            && configuredLatitude >= -90.0 && configuredLatitude <= 90.0
            && configuredLongitude >= -180.0 && configuredLongitude <= 180.0) {
        const QString nextLocation = configuredLocation.isEmpty()
                ? QStringLiteral("当前位置")
                : configuredLocation;
        qInfo().noquote()
                << "[weather] using configured location"
                << "lat=" << configuredLatitude
                << "lon=" << configuredLongitude
                << "location=" << nextLocation;

        if (m_locationText != nextLocation) {
            m_locationText = nextLocation;
            emit locationTextChanged();
        }

        refreshWeather(configuredLatitude, configuredLongitude);
        return;
    }

    const QUrl url(QStringLiteral("http://ip-api.com/json/?lang=zh-CN&fields=status,message,regionName,city,lat,lon"));
    qInfo().noquote() << "[weather] requesting location from ip-api url=" << url.toString();
    QNetworkReply *reply = m_network.get(QNetworkRequest(url));

    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        QString nextLocation = QStringLiteral("定位失败");

        if (reply->error() == QNetworkReply::NoError) {
            const QByteArray body = reply->readAll();
            qInfo().noquote()
                    << "[weather] ip-api reply ok"
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt()
                    << "bytes=" << body.size()
                    << "body=" << QString::fromUtf8(body.left(300));
            QJsonParseError parseError;
            const QJsonDocument doc = QJsonDocument::fromJson(body, &parseError);
            if (parseError.error != QJsonParseError::NoError) {
                qWarning().noquote()
                        << "[weather] ip-api json parse failed"
                        << parseError.errorString();
            }
            const QJsonObject obj = doc.object();
            qInfo().noquote()
                    << "[weather] ip-api status="
                    << obj.value(QStringLiteral("status")).toString()
                    << "message="
                    << obj.value(QStringLiteral("message")).toString();

            if (obj.value(QStringLiteral("status")).toString() == QStringLiteral("success")) {
                const QString region = obj.value(QStringLiteral("regionName")).toString();
                const QString city = obj.value(QStringLiteral("city")).toString();
                const double latitude = obj.value(QStringLiteral("lat")).toDouble(999.0);
                const double longitude = obj.value(QStringLiteral("lon")).toDouble(999.0);
                qInfo().noquote()
                        << "[weather] ip-api parsed"
                        << "region=" << region
                        << "city=" << city
                        << "lat=" << latitude
                        << "lon=" << longitude;

                if (!region.isEmpty() && !city.isEmpty() && region != city) {
                    nextLocation = QStringLiteral("%1 · %2").arg(region, city);
                } else if (!city.isEmpty()) {
                    nextLocation = city;
                } else if (!region.isEmpty()) {
                    nextLocation = region;
                }

                if (latitude <= 90.0 && longitude <= 180.0) {
                    qInfo().noquote()
                            << "[weather] calling refreshWeather from ip-api"
                            << "lat=" << latitude
                            << "lon=" << longitude;
                    refreshWeather(latitude, longitude);
                } else {
                    qWarning().noquote()
                            << "[weather] ip-api coordinates invalid"
                            << "lat=" << latitude
                            << "lon=" << longitude;
                }
            }
        } else {
            qWarning().noquote()
                    << "[weather] ip-api request failed"
                    << "error=" << reply->error()
                    << "errorString=" << reply->errorString()
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        }

        if (m_locationText != nextLocation) {
            m_locationText = nextLocation;
            emit locationTextChanged();
        }
        qInfo().noquote() << "[weather] location result=" << m_locationText;

        reply->deleteLater();
    });
}

void BackendBridge::refreshWeather(double latitude, double longitude)
{
    if (refreshWeatherAmap()) {
        return;
    }

    QUrl url(QStringLiteral("https://api.open-meteo.com/v1/forecast"));
    QUrlQuery query;
    query.addQueryItem(QStringLiteral("latitude"), QString::number(latitude, 'f', 4));
    query.addQueryItem(QStringLiteral("longitude"), QString::number(longitude, 'f', 4));
    query.addQueryItem(QStringLiteral("current"), QStringLiteral("temperature_2m,relative_humidity_2m,weather_code"));
    query.addQueryItem(QStringLiteral("timezone"), QStringLiteral("auto"));
    query.addQueryItem(QStringLiteral("forecast_days"), QStringLiteral("1"));
    url.setQuery(query);

    qInfo().noquote()
            << "[weather] requesting open-meteo"
            << "lat=" << latitude
            << "lon=" << longitude
            << "url=" << url.toString()
            << "sslSupported=" << QSslSocket::supportsSsl()
            << "sslBuild=" << QSslSocket::sslLibraryBuildVersionString()
            << "sslRuntime=" << QSslSocket::sslLibraryVersionString();
    QNetworkReply *reply = m_network.get(QNetworkRequest(url));
    QTimer::singleShot(8000, reply, [reply]() {
        if (reply->isRunning()) {
            qWarning().noquote()
                    << "[weather] open-meteo timeout, aborting request";
            reply->abort();
        }
    });
    connect(reply, &QNetworkReply::sslErrors, this, [](const QList<QSslError> &errors) {
        for (const QSslError &error : errors) {
            qWarning().noquote()
                    << "[weather] open-meteo ssl error"
                    << error.errorString();
        }
    });

    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        if (reply->error() == QNetworkReply::NoError) {
            const QByteArray body = reply->readAll();
            qInfo().noquote()
                    << "[weather] open-meteo reply ok"
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt()
                    << "bytes=" << body.size()
                    << "body=" << QString::fromUtf8(body.left(400));
            QJsonParseError parseError;
            const QJsonDocument doc = QJsonDocument::fromJson(body, &parseError);
            if (parseError.error != QJsonParseError::NoError) {
                qWarning().noquote()
                        << "[weather] open-meteo json parse failed"
                        << parseError.errorString();
            }
            const QJsonObject current = doc.object().value(QStringLiteral("current")).toObject();

            if (!current.isEmpty()) {
                const int temperature = qRound(current.value(QStringLiteral("temperature_2m")).toDouble());
                const int humidity = qRound(current.value(QStringLiteral("relative_humidity_2m")).toDouble());
                const int weatherCode = current.value(QStringLiteral("weather_code")).toInt();

                m_weatherTemperatureText = QString::number(temperature);
                m_humidityText = QStringLiteral("%1%").arg(humidity);
                m_weatherConditionText = weatherDescription(weatherCode);
                m_weatherIconName = weatherIconNameForCode(weatherCode);
                emit weatherChanged();
                qInfo().noquote()
                        << "[weather] ui updated"
                        << "location=" << m_locationText
                        << "temperature=" << m_weatherTemperatureText
                        << "humidity=" << m_humidityText
                        << "condition=" << m_weatherConditionText
                        << "weatherCode=" << weatherCode
                        << "icon=" << m_weatherIconName;

                const QJsonObject payload {
                    { QStringLiteral("location"), m_locationText },
                    { QStringLiteral("temperature"), m_weatherTemperatureText },
                    { QStringLiteral("condition"), m_weatherConditionText },
                    { QStringLiteral("humidity"), m_humidityText },
                    { QStringLiteral("icon"), m_weatherIconName },
                    { QStringLiteral("source"), QStringLiteral("qt_ui") }
                };
                postAssistantContext(QStringLiteral("/api/context/weather"), payload);
            } else {
                qWarning().noquote()
                        << "[weather] open-meteo current field missing or empty";
                refreshWeatherChinaFallback(QStringLiteral("open-meteo current missing"));
            }
        } else {
            qWarning().noquote()
                    << "[weather] open-meteo request failed"
                    << "error=" << reply->error()
                    << "errorString=" << reply->errorString()
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
            refreshWeatherChinaFallback(reply->errorString());
        }

        reply->deleteLater();
    });
}

bool BackendBridge::refreshWeatherAmap()
{
    const QString apiKey = QString::fromLocal8Bit(qgetenv("AMAP_WEATHER_KEY")).trimmed();
    if (apiKey.isEmpty()) {
        qWarning().noquote()
                << "[weather] AMAP_WEATHER_KEY empty, fallback to open-meteo";
        return false;
    }

    const QString city = QString::fromLocal8Bit(qgetenv("AMAP_WEATHER_CITY")).trimmed().isEmpty()
            ? QStringLiteral("140100")
            : QString::fromLocal8Bit(qgetenv("AMAP_WEATHER_CITY")).trimmed();
    const QString extensions = QString::fromLocal8Bit(qgetenv("AMAP_WEATHER_EXTENSIONS")).trimmed().isEmpty()
            ? QStringLiteral("all")
            : QString::fromLocal8Bit(qgetenv("AMAP_WEATHER_EXTENSIONS")).trimmed();

    QUrl url(QStringLiteral("https://restapi.amap.com/v3/weather/weatherInfo"));
    QUrlQuery query;
    query.addQueryItem(QStringLiteral("key"), apiKey);
    query.addQueryItem(QStringLiteral("city"), city);
    query.addQueryItem(QStringLiteral("extensions"), extensions);
    query.addQueryItem(QStringLiteral("output"), QStringLiteral("JSON"));
    url.setQuery(query);

    qInfo().noquote()
            << "[weather] requesting amap"
            << "city=" << city
            << "extensions=" << extensions
            << "url=" << QString(url.toString()).replace(apiKey, QStringLiteral("***"));

    QNetworkReply *reply = m_network.get(QNetworkRequest(url));
    QTimer::singleShot(8000, reply, [reply]() {
        if (reply->isRunning()) {
            qWarning().noquote()
                    << "[weather] amap timeout, aborting request";
            reply->abort();
        }
    });
    connect(reply, &QNetworkReply::sslErrors, this, [](const QList<QSslError> &errors) {
        for (const QSslError &error : errors) {
            qWarning().noquote()
                    << "[weather] amap ssl error"
                    << error.errorString();
        }
    });

    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        if (reply->error() == QNetworkReply::NoError) {
            const QByteArray body = reply->readAll();
            qInfo().noquote()
                    << "[weather] amap reply ok"
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt()
                    << "bytes=" << body.size()
                    << "body=" << QString::fromUtf8(body.left(600));

            QJsonParseError parseError;
            const QJsonDocument doc = QJsonDocument::fromJson(body, &parseError);
            if (parseError.error != QJsonParseError::NoError) {
                qWarning().noquote()
                        << "[weather] amap json parse failed"
                        << parseError.errorString();
            }

            const QJsonObject obj = doc.object();
            if (obj.value(QStringLiteral("status")).toString() != QStringLiteral("1")) {
                qWarning().noquote()
                        << "[weather] amap api failed"
                        << "info=" << obj.value(QStringLiteral("info")).toString()
                        << "infocode=" << obj.value(QStringLiteral("infocode")).toString();
                refreshWeatherChinaFallback(QStringLiteral("amap api failed"));
                reply->deleteLater();
                return;
            }

            QString location;
            QString temperature;
            QString humidity;
            QString condition;
            QString reportTime;

            const QJsonArray lives = obj.value(QStringLiteral("lives")).toArray();
            if (!lives.isEmpty()) {
                const QJsonObject live = lives.first().toObject();
                const QString province = live.value(QStringLiteral("province")).toString().trimmed();
                const QString city = live.value(QStringLiteral("city")).toString().trimmed();
                location = (!province.isEmpty() && !city.isEmpty() && province != city)
                        ? QStringLiteral("%1 · %2").arg(province, city)
                        : (city.isEmpty() ? province : city);
                temperature = live.value(QStringLiteral("temperature")).toString().trimmed();
                humidity = live.value(QStringLiteral("humidity")).toString().trimmed();
                condition = live.value(QStringLiteral("weather")).toString().trimmed();
                reportTime = live.value(QStringLiteral("reporttime")).toString().trimmed();
            }

            if (temperature.isEmpty()) {
                const QJsonArray forecasts = obj.value(QStringLiteral("forecasts")).toArray();
                if (!forecasts.isEmpty()) {
                    const QJsonObject forecast = forecasts.first().toObject();
                    const QString province = forecast.value(QStringLiteral("province")).toString().trimmed();
                    const QString city = forecast.value(QStringLiteral("city")).toString().trimmed();
                    location = (!province.isEmpty() && !city.isEmpty() && province != city)
                            ? QStringLiteral("%1 · %2").arg(province, city)
                            : (city.isEmpty() ? province : city);
                    reportTime = forecast.value(QStringLiteral("reporttime")).toString().trimmed();

                    const QJsonArray casts = forecast.value(QStringLiteral("casts")).toArray();
                    if (!casts.isEmpty()) {
                        const QJsonObject today = casts.first().toObject();
                        temperature = today.value(QStringLiteral("daytemp")).toString().trimmed();
                        condition = today.value(QStringLiteral("dayweather")).toString().trimmed();
                    }
                }
            }

            if (temperature.isEmpty()) {
                qWarning().noquote()
                        << "[weather] amap missing temperature";
                refreshWeatherChinaFallback(QStringLiteral("amap missing temperature"));
                reply->deleteLater();
                return;
            }

            if (!location.isEmpty() && m_locationText != location) {
                m_locationText = location;
                emit locationTextChanged();
            }
            m_weatherTemperatureText = temperature;
            m_humidityText = humidity.isEmpty() ? QStringLiteral("--%") : QStringLiteral("%1%").arg(humidity);
            m_weatherConditionText = condition.isEmpty() ? QStringLiteral("天气已更新") : condition;
            m_weatherIconName = weatherIconNameForConditionText(m_weatherConditionText);
            emit weatherChanged();

            qInfo().noquote()
                    << "[weather] ui updated from amap"
                    << "location=" << m_locationText
                    << "temperature=" << m_weatherTemperatureText
                    << "humidity=" << m_humidityText
                    << "condition=" << m_weatherConditionText
                    << "reportTime=" << reportTime
                    << "icon=" << m_weatherIconName;

            const QJsonObject payload {
                { QStringLiteral("location"), m_locationText },
                { QStringLiteral("temperature"), m_weatherTemperatureText },
                { QStringLiteral("condition"), m_weatherConditionText },
                { QStringLiteral("humidity"), m_humidityText },
                { QStringLiteral("icon"), m_weatherIconName },
                { QStringLiteral("report_time"), reportTime },
                { QStringLiteral("source"), QStringLiteral("qt_ui_amap") }
            };
            postAssistantContext(QStringLiteral("/api/context/weather"), payload);
        } else {
            qWarning().noquote()
                    << "[weather] amap request failed"
                    << "error=" << reply->error()
                    << "errorString=" << reply->errorString()
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
            refreshWeatherChinaFallback(reply->errorString());
        }

        reply->deleteLater();
    });
    return true;
}

void BackendBridge::refreshWeatherChinaFallback(const QString &reason)
{
    const QString cityCode = QString::fromLocal8Bit(qgetenv("WEATHER_CITY_CODE")).trimmed().isEmpty()
            ? QStringLiteral("101100101")
            : QString::fromLocal8Bit(qgetenv("WEATHER_CITY_CODE")).trimmed();
    const QUrl url(QStringLiteral("http://t.weather.itboy.net/api/weather/city/%1").arg(cityCode));
    qInfo().noquote()
            << "[weather] requesting china fallback"
            << "reason=" << reason
            << "cityCode=" << cityCode
            << "url=" << url.toString();

    QNetworkReply *reply = m_network.get(QNetworkRequest(url));
    QTimer::singleShot(8000, reply, [reply]() {
        if (reply->isRunning()) {
            qWarning().noquote()
                    << "[weather] china fallback timeout, aborting request";
            reply->abort();
        }
    });

    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        if (reply->error() == QNetworkReply::NoError) {
            const QByteArray body = reply->readAll();
            qInfo().noquote()
                    << "[weather] china fallback reply ok"
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt()
                    << "bytes=" << body.size()
                    << "body=" << QString::fromUtf8(body.left(500));

            QJsonParseError parseError;
            const QJsonDocument doc = QJsonDocument::fromJson(body, &parseError);
            if (parseError.error != QJsonParseError::NoError) {
                qWarning().noquote()
                        << "[weather] china fallback json parse failed"
                        << parseError.errorString();
            }

            const QJsonObject obj = doc.object();
            const QJsonObject data = obj.value(QStringLiteral("data")).toObject();
            const QJsonObject cityInfo = obj.value(QStringLiteral("cityInfo")).toObject();
            const QJsonArray forecast = data.value(QStringLiteral("forecast")).toArray();
            const QJsonObject today = forecast.isEmpty() ? QJsonObject{} : forecast.first().toObject();

            const QString temperature = data.value(QStringLiteral("wendu")).toString().trimmed();
            const QString humidity = data.value(QStringLiteral("shidu")).toString().trimmed();
            QString condition = today.value(QStringLiteral("type")).toString().trimmed();
            if (condition.isEmpty()) {
                condition = data.value(QStringLiteral("quality")).toString().trimmed();
            }

            if (!temperature.isEmpty()) {
                QString nextLocation = cityInfo.value(QStringLiteral("parent")).toString().trimmed();
                const QString city = cityInfo.value(QStringLiteral("city")).toString().trimmed();
                if (!nextLocation.isEmpty() && !city.isEmpty() && nextLocation != city) {
                    nextLocation = QStringLiteral("%1 · %2").arg(nextLocation, city);
                } else if (!city.isEmpty()) {
                    nextLocation = city;
                }
                if (!nextLocation.isEmpty() && m_locationText != nextLocation) {
                    m_locationText = nextLocation;
                    emit locationTextChanged();
                }

                m_weatherTemperatureText = temperature;
                m_humidityText = humidity.isEmpty() ? QStringLiteral("--%") : humidity;
                m_weatherConditionText = condition.isEmpty() ? QStringLiteral("天气已更新") : condition;
                m_weatherIconName = weatherIconNameForConditionText(m_weatherConditionText);
                emit weatherChanged();

                qInfo().noquote()
                        << "[weather] ui updated from china fallback"
                        << "location=" << m_locationText
                        << "temperature=" << m_weatherTemperatureText
                        << "humidity=" << m_humidityText
                        << "condition=" << m_weatherConditionText
                        << "icon=" << m_weatherIconName;

                const QJsonObject payload {
                    { QStringLiteral("location"), m_locationText },
                    { QStringLiteral("temperature"), m_weatherTemperatureText },
                    { QStringLiteral("condition"), m_weatherConditionText },
                    { QStringLiteral("humidity"), m_humidityText },
                    { QStringLiteral("icon"), m_weatherIconName },
                    { QStringLiteral("source"), QStringLiteral("qt_ui_china_fallback") }
                };
                postAssistantContext(QStringLiteral("/api/context/weather"), payload);
            } else {
                qWarning().noquote()
                        << "[weather] china fallback missing temperature";
                m_weatherConditionText = QStringLiteral("天气同步失败");
                emit weatherChanged();
            }
        } else {
            qWarning().noquote()
                    << "[weather] china fallback request failed"
                    << "error=" << reply->error()
                    << "errorString=" << reply->errorString()
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
            m_weatherConditionText = QStringLiteral("天气同步失败");
            emit weatherChanged();
        }

        reply->deleteLater();
    });
}

void BackendBridge::postAssistantContext(const QString &path, const QJsonObject &payload)
{
    QNetworkRequest request(assistantApiUrl(path));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    const QByteArray requestBody = QJsonDocument(payload).toJson(QJsonDocument::Compact);
    qInfo().noquote()
            << "[assistant_context] posting"
            << "path=" << path
            << "url=" << request.url().toString()
            << "body=" << QString::fromUtf8(requestBody);

    QNetworkReply *reply = m_network.post(
        request,
        requestBody
    );

    connect(reply, &QNetworkReply::finished, this, [reply]() {
        const QByteArray body = reply->readAll();
        if (reply->error() == QNetworkReply::NoError) {
            qInfo().noquote()
                    << "[assistant_context] post ok"
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt()
                    << "body=" << QString::fromUtf8(body.left(300));
        } else {
            qWarning().noquote()
                    << "[assistant_context] post failed"
                    << "error=" << reply->error()
                    << "errorString=" << reply->errorString()
                    << "httpStatus=" << reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt()
                    << "body=" << QString::fromUtf8(body.left(300));
        }
        reply->deleteLater();
    });
}

void BackendBridge::pollAssistantEvents()
{
    QUrl url = assistantApiUrl(QStringLiteral("/api/ui/events"));
    QUrlQuery query;
    query.addQueryItem(QStringLiteral("after_id"), QString::number(m_lastAssistantEventId));
    url.setQuery(query);

    QNetworkReply *reply = m_network.get(QNetworkRequest(url));
    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        const QByteArray body = reply->readAll();
        if (reply->error() != QNetworkReply::NoError) {
            reply->deleteLater();
            return;
        }

        const QJsonDocument doc = QJsonDocument::fromJson(body);
        const QJsonArray events = doc.object().value(QStringLiteral("events")).toArray();
        for (const QJsonValue &value : events) {
            const QJsonObject event = value.toObject();
            const qint64 eventId = static_cast<qint64>(event.value(QStringLiteral("id")).toDouble());
            if (eventId > m_lastAssistantEventId) {
                m_lastAssistantEventId = eventId;
            }
            const QString type = event.value(QStringLiteral("type")).toString();
            if (type == QStringLiteral("wake")) {
                qInfo().noquote()
                        << "[assistant_event] wake event received"
                        << "id=" << eventId;
                wakeVoiceAssistant();
            } else if (type == QStringLiteral("assistant_state")) {
                const QJsonObject payload = event.value(QStringLiteral("payload")).toObject();
                const QString state = payload.value(QStringLiteral("state")).toString();
                if (!state.isEmpty()) {
                    m_assistantState = state;
                    emit assistantStateChanged();
                }
                if (payload.value(QStringLiteral("mode")).toString() == QStringLiteral("wake")) {
                    setMode(QStringLiteral("wake"));
                }
            }
        }
        reply->deleteLater();
    });
}

QString BackendBridge::weatherDescription(int code) const
{
    if (code == 0) {
        return QStringLiteral("晴");
    }
    if (code == 1 || code == 2) {
        return QStringLiteral("多云");
    }
    if (code == 3) {
        return QStringLiteral("阴");
    }
    if (code == 45 || code == 48) {
        return QStringLiteral("有雾");
    }
    if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) {
        return QStringLiteral("有雨");
    }
    if ((code >= 71 && code <= 77) || (code >= 85 && code <= 86)) {
        return QStringLiteral("有雪");
    }
    if (code >= 95 && code <= 99) {
        return QStringLiteral("雷雨");
    }
    return QStringLiteral("多云");
}

QString BackendBridge::weatherIconNameForCode(int code) const
{
    if (code == 0) {
        return QStringLiteral("sun");
    }
    if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82) || (code >= 95 && code <= 99)) {
        return QStringLiteral("rain");
    }
    return QStringLiteral("cloudy");
}

QString BackendBridge::mqttHost() const
{
    const QString host = QString::fromLocal8Bit(qgetenv("MQTT_HOST")).trimmed();
    return host.isEmpty() ? QStringLiteral("47.106.204.187") : host;
}

QString BackendBridge::mqttPort() const
{
    const QString port = QString::fromLocal8Bit(qgetenv("MQTT_PORT")).trimmed();
    return port.isEmpty() ? QStringLiteral("1883") : port;
}

QString BackendBridge::readCurrentWifiName() const
{
    QProcess nmcli;
    nmcli.start(QStringLiteral("nmcli"),
                QStringList() << QStringLiteral("-t")
                              << QStringLiteral("-f")
                              << QStringLiteral("active,ssid")
                              << QStringLiteral("dev")
                              << QStringLiteral("wifi"));
    if (nmcli.waitForFinished(3000)
            && nmcli.exitStatus() == QProcess::NormalExit
            && nmcli.exitCode() == 0) {
        const QString output = QString::fromLocal8Bit(nmcli.readAllStandardOutput());
        const QStringList lines = output.split(QStringLiteral("\n"), Qt::SkipEmptyParts);
        for (const QString &line : lines) {
            if (line.startsWith(QStringLiteral("yes:"))) {
                return line.mid(4).trimmed();
            }
        }
    }

    QProcess iwgetid;
    iwgetid.start(QStringLiteral("iwgetid"), QStringList() << QStringLiteral("-r"));
    if (iwgetid.waitForFinished(3000)
            && iwgetid.exitStatus() == QProcess::NormalExit
            && iwgetid.exitCode() == 0) {
        return QString::fromLocal8Bit(iwgetid.readAllStandardOutput()).trimmed();
    }

    return QString();
}

void BackendBridge::updateClock()
{
    const QDateTime now = demoDateTimeOverride(QDateTime::currentDateTime());
    m_timeText = now.time().toString(QStringLiteral("hh:mm"));
    m_meridiemText = now.time().hour() < 12 ? QStringLiteral("AM") : QStringLiteral("PM");
    m_nightTime = now.time().hour() >= 19 || now.time().hour() < 7;

    static const QStringList weekNames = {
        QStringLiteral("星期一"), QStringLiteral("星期二"), QStringLiteral("星期三"),
        QStringLiteral("星期四"), QStringLiteral("星期五"), QStringLiteral("星期六"),
        QStringLiteral("星期日")
    };

    const int weekIndex = now.date().dayOfWeek() - 1;
    m_dateText = QStringLiteral("%1年%2月%3日  %4")
            .arg(now.date().year())
            .arg(now.date().month())
            .arg(now.date().day())
            .arg(weekNames.value(weekIndex));
    m_lunarText = QStringLiteral("农历五月初九");
    emit clockChanged();
}

void BackendBridge::updateVoiceLevel()
{
    ++m_waveTick;
    const qreal base = m_listening ? 0.58 : 0.28;
    const qreal a = qSin(m_waveTick * 0.19) * 0.22;
    const qreal b = qSin(m_waveTick * 0.047 + 1.4) * 0.13;
    m_voiceLevel = qBound<qreal>(0.12, base + a + b, 0.96);
    emit voiceLevelChanged();
}
