#ifndef BACKENDBRIDGE_H
#define BACKENDBRIDGE_H

#include <QObject>
#include <QTimer>
#include <QTime>
#include <QDateTime>
#include <QNetworkAccessManager>
#include <QProcess>
#include <QJsonObject>
#include <QVariantList>

#include "visioncameraservice.h"

class BackendBridge : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString mode READ mode NOTIFY modeChanged)
    Q_PROPERTY(QString timeText READ timeText NOTIFY clockChanged)
    Q_PROPERTY(QString meridiemText READ meridiemText NOTIFY clockChanged)
    Q_PROPERTY(QString dateText READ dateText NOTIFY clockChanged)
    Q_PROPERTY(QString lunarText READ lunarText NOTIFY clockChanged)
    Q_PROPERTY(bool nightTime READ nightTime NOTIFY clockChanged)
    Q_PROPERTY(bool listening READ listening NOTIFY listeningChanged)
    Q_PROPERTY(qreal voiceLevel READ voiceLevel NOTIFY voiceLevelChanged)
    Q_PROPERTY(bool personDetected READ personDetected NOTIFY personDetectedChanged)
    Q_PROPERTY(QString assistantState READ assistantState NOTIFY assistantStateChanged)
    Q_PROPERTY(QString assistantReplyText READ assistantReplyText NOTIFY assistantResultChanged)
    Q_PROPERTY(QString assistantEmotionText READ assistantEmotionText NOTIFY assistantResultChanged)
    Q_PROPERTY(QString assistantActionText READ assistantActionText NOTIFY assistantResultChanged)
    Q_PROPERTY(QString locationText READ locationText NOTIFY locationTextChanged)
    Q_PROPERTY(QString weatherTemperatureText READ weatherTemperatureText NOTIFY weatherChanged)
    Q_PROPERTY(QString weatherConditionText READ weatherConditionText NOTIFY weatherChanged)
    Q_PROPERTY(QString humidityText READ humidityText NOTIFY weatherChanged)
    Q_PROPERTY(QString weatherIconName READ weatherIconName NOTIFY weatherChanged)
    Q_PROPERTY(QString cameraStatusText READ cameraStatusText NOTIFY cameraStatusChanged)
    Q_PROPERTY(QString cameraDeviceId READ cameraDeviceId NOTIFY cameraDeviceChanged)
    Q_PROPERTY(QString cameraName READ cameraName NOTIFY cameraDeviceChanged)
    Q_PROPERTY(int currentCameraIndex READ currentCameraIndex NOTIFY cameraDeviceChanged)
    Q_PROPERTY(QVariantList cameraDevices READ cameraDevices NOTIFY cameraDevicesChanged)
    Q_PROPERTY(qreal cameraAspectRatio READ cameraAspectRatio CONSTANT)
    Q_PROPERTY(int livingRoomPersonCount READ livingRoomPersonCount NOTIFY roomPersonCountsChanged)
    Q_PROPERTY(int entryPersonCount READ entryPersonCount NOTIFY roomPersonCountsChanged)
    Q_PROPERTY(int totalHomePersonCount READ totalHomePersonCount NOTIFY roomPersonCountsChanged)
    Q_PROPERTY(QString wifiName READ wifiName NOTIFY wifiChanged)
    Q_PROPERTY(QString wifiStatusText READ wifiStatusText NOTIFY wifiChanged)
    Q_PROPERTY(QString sceneMode READ sceneMode NOTIFY sceneModeChanged)
    Q_PROPERTY(bool livingroomLightOn READ livingroomLightOn NOTIFY deviceStatesChanged)
    Q_PROPERTY(bool curtainOn READ curtainOn NOTIFY deviceStatesChanged)
    Q_PROPERTY(bool fanOn READ fanOn NOTIFY deviceStatesChanged)
    Q_PROPERTY(bool ambientLightOn READ ambientLightOn NOTIFY deviceStatesChanged)
    Q_PROPERTY(bool speakerOn READ speakerOn NOTIFY deviceStatesChanged)
    Q_PROPERTY(int controllableDeviceCount READ controllableDeviceCount CONSTANT)
    Q_PROPERTY(bool faceDetected READ faceDetected NOTIFY visionEmotionChanged)
    Q_PROPERTY(QString faceEmotionText READ faceEmotionText NOTIFY visionEmotionChanged)
    Q_PROPERTY(QString faceEmotionConfidenceText READ faceEmotionConfidenceText NOTIFY visionEmotionChanged)
    Q_PROPERTY(QString visionEmotionStatusText READ visionEmotionStatusText NOTIFY visionEmotionChanged)
    Q_PROPERTY(int cameraFrameSequence READ cameraFrameSequence NOTIFY cameraFrameChanged)
    Q_PROPERTY(bool visionCameraRunning READ visionCameraRunning NOTIFY visionCameraChanged)
    Q_PROPERTY(QString visionCameraStatusText READ visionCameraStatusText NOTIFY visionCameraChanged)

public:
    explicit BackendBridge(QObject *parent = nullptr);
    VisionCameraService *visionCameraService();

    QString mode() const;
    QString timeText() const;
    QString meridiemText() const;
    QString dateText() const;
    QString lunarText() const;
    bool nightTime() const;
    bool listening() const;
    qreal voiceLevel() const;
    bool personDetected() const;
    QString assistantState() const;
    QString assistantReplyText() const;
    QString assistantEmotionText() const;
    QString assistantActionText() const;
    QString locationText() const;
    QString weatherTemperatureText() const;
    QString weatherConditionText() const;
    QString humidityText() const;
    QString weatherIconName() const;
    QString cameraStatusText() const;
    QString cameraDeviceId() const;
    QString cameraName() const;
    int currentCameraIndex() const;
    QVariantList cameraDevices() const;
    qreal cameraAspectRatio() const;
    int livingRoomPersonCount() const;
    int entryPersonCount() const;
    int totalHomePersonCount() const;
    QString wifiName() const;
    QString wifiStatusText() const;
    QString sceneMode() const;
    bool livingroomLightOn() const;
    bool curtainOn() const;
    bool fanOn() const;
    bool ambientLightOn() const;
    bool speakerOn() const;
    int controllableDeviceCount() const;
    bool faceDetected() const;
    QString faceEmotionText() const;
    QString faceEmotionConfidenceText() const;
    QString visionEmotionStatusText() const;
    int cameraFrameSequence() const;
    bool visionCameraRunning() const;
    QString visionCameraStatusText() const;

    Q_INVOKABLE void setMode(const QString &mode);
    Q_INVOKABLE void enterStandby();
    Q_INVOKABLE void enterWake();
    Q_INVOKABLE void enterDevice();
    Q_INVOKABLE void wakeVoiceAssistant();
    Q_INVOKABLE void startVoiceAddTodo();
    Q_INVOKABLE void sendAssistantText(const QString &text);
    Q_INVOKABLE void createTodo(const QString &time, const QString &content);
    Q_INVOKABLE void toggleDevice(const QString &deviceId, bool checked);
    Q_INVOKABLE void simulatePersonDetected();
    Q_INVOKABLE void refreshLocation();
    Q_INVOKABLE bool publishMqttJson(const QString &topic, const QString &jsonPayload);
    Q_INVOKABLE void openCameraPreview();
    Q_INVOKABLE void closeCameraPreview();
    Q_INVOKABLE void startVisionCamera();
    Q_INVOKABLE void stopVisionCamera();
    Q_INVOKABLE void selectCamera(int index);
    Q_INVOKABLE void updateRoomPersonCount(const QString &roomId, int count);
    Q_INVOKABLE void refreshWifiName();
    Q_INVOKABLE bool connectWifi(const QString &ssid, const QString &password);
    Q_INVOKABLE void setSceneMode(const QString &sceneMode);
    Q_INVOKABLE void cycleSceneMode();
    Q_INVOKABLE void remindTodo(const QString &time, const QString &content);
    Q_INVOKABLE QString loadTodosJson() const;
    Q_INVOKABLE void saveTodosJson(const QString &jsonText) const;
    Q_INVOKABLE QString loadFaceRegistryJson() const;
    Q_INVOKABLE void saveFaceRegistryJson(const QString &jsonText) const;
    Q_INVOKABLE QString enrollCurrentFace(const QString &name);
    Q_INVOKABLE QString deleteFaceFromRegistry(const QString &personId);

signals:
    void modeChanged();
    void clockChanged();
    void listeningChanged();
    void voiceLevelChanged();
    void personDetectedChanged();
    void assistantStateChanged();
    void assistantResultChanged();
    void locationTextChanged();
    void weatherChanged();
    void cameraStatusChanged();
    void deviceCommandRequested(const QString &deviceId, bool checked);
    void mqttMessageRequested(const QString &topic, const QString &jsonPayload);
    void cameraPreviewRequested();
    void cameraDeviceChanged();
    void cameraDevicesChanged();
    void cameraFrameChanged();
    void visionCameraChanged();
    void roomPersonCountsChanged();
    void wifiChanged();
    void sceneModeChanged();
    void deviceStatesChanged();
    void visionEmotionChanged();
    void reminderRequested(const QString &time, const QString &content);
    void todoCreated(const QString &time, const QString &content);
    void todoDeleted(const QString &targetTime, const QString &targetContent);
    void todoUpdated(const QString &targetTime, const QString &targetContent, const QString &time, const QString &content);
    void faceRegistryChanged();

private slots:
    void updateClock();
    void updateVoiceLevel();
    void readVisionEmotionSubscriber();
    void readMqttStateSubscriber();
    void scanRoomVision();
    void pollAssistantEvents();
    void checkPresenceCare();

private:
    QString m_mode;
    QString m_timeText;
    QString m_meridiemText;
    QString m_dateText;
    QString m_lunarText;
    bool m_nightTime;
    bool m_listening;
    bool m_assistantWakeRequestInFlight;
    qreal m_voiceLevel;
    bool m_personDetected;
    QString m_assistantState;
    QString m_assistantReplyText;
    QString m_assistantEmotionText;
    QString m_assistantActionText;
    QString m_locationText;
    QString m_weatherTemperatureText;
    QString m_weatherConditionText;
    QString m_humidityText;
    QString m_weatherIconName;
    QString m_cameraStatusText;
    QString m_cameraDeviceId;
    QString m_cameraName;
    int m_currentCameraIndex;
    QVariantList m_cameraDevices;
    qreal m_cameraAspectRatio;
    int m_livingRoomPersonCount;
    int m_entryPersonCount;
    QString m_wifiName;
    QString m_wifiStatusText;
    QString m_sceneMode;
    bool m_livingroomLightOn;
    bool m_curtainOn;
    bool m_fanOn;
    bool m_ambientLightOn;
    bool m_speakerOn;
    bool m_faceDetected;
    QString m_faceEmotionText;
    QString m_faceEmotionConfidenceText;
    QString m_visionEmotionStatusText;
    QTimer m_clockTimer;
    QTimer m_voiceTimer;
    QTimer m_weatherTimer;
    QTimer m_assistantEventTimer;
    QTimer m_roomVisionTimer;
    QTimer m_presenceCareTimer;
    QProcess m_visionEmotionSubscriber;
    QProcess m_mqttStateSubscriber;
    VisionCameraService m_visionCamera;
    QNetworkAccessManager m_network;
    int m_waveTick;
    int m_roomVisionIndex;
    bool m_cameraPreviewActive;
    QString m_activeVisionRoomId;
    qint64 m_lastAssistantEventId;
    QDateTime m_livingRoomPresenceSince;
    QDateTime m_entryPresenceSince;
    QDateTime m_lastPresenceCareAt;
    bool m_livingRoomPresencePrompted;
    bool m_entryPresencePrompted;
    bool m_unknownFaceDetected;
    QString m_lastFaceIdentity;
    bool m_stableFaceValid;
    bool m_stableFaceKnown;
    QString m_stableFaceIdentity;
    QString m_stableFaceName;
    double m_stableFaceScore;
    qint64 m_stableFaceLastSeenMs;
    bool m_pendingFaceKnown;
    QString m_pendingFaceIdentity;
    QString m_pendingFaceName;
    int m_pendingFaceFrames;

    void refreshWeather(double latitude, double longitude);
    bool refreshWeatherAmap();
    void refreshWeatherChinaFallback(const QString &reason);
    QString weatherDescription(int code) const;
    QString weatherIconNameForCode(int code) const;
    QString mqttHost() const;
    QString mqttPort() const;
    QString readCurrentWifiName() const;
    void loadCameraDevices();
    void setActiveCamera(int index, bool emitSignals);
    void startVisionEmotionSubscriber();
    void startMqttStateSubscriber();
    void handleVisionEmotionLine(const QByteArray &line);
    void handleMqttStateLine(const QByteArray &line);
    void handleVisionResult(const VisionCameraService::Result &result);
    QJsonObject matchFaceEmbedding(const QVector<float> &embedding) const;
    QJsonObject stabilizeFaceIdentity(const QJsonObject &identityResult,
                                      bool faceDetected,
                                      bool hasEmbedding,
                                      int candidateCount);
    QString roomIdForCameraIndex(int index) const;
    QString deviceIdForCameraIndex(int index) const;
    QUrl assistantApiUrl(const QString &path) const;
    QJsonObject currentWeatherPayload() const;
    void postAssistantApi(const QString &path, const QJsonObject &payload, const QString &pendingText);
    void postAssistantContext(const QString &path, const QJsonObject &payload);
    QString summarizeAssistantActions(const QJsonObject &result) const;
    QString jsonStoragePath(const QString &fileName) const;
    QString loadJsonText(const QString &fileName) const;
    void saveJsonText(const QString &fileName, const QString &jsonText) const;
    void applyDeviceActions(const QJsonObject &result);
    void applyTodoActions(const QJsonObject &result);
    void updateDeviceStateFromAction(const QJsonObject &action);
    void maybeTriggerPresenceCare(const QString &roomId, int count, QDateTime &since, bool &prompted);
};

#endif
