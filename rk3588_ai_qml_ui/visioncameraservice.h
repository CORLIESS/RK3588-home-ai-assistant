#ifndef VISIONCAMERASERVICE_H
#define VISIONCAMERASERVICE_H

#include <QObject>
#include <QImage>
#include <QMetaType>
#include <QMutex>
#include <QPointF>
#include <QRect>
#include <QTimer>
#include <QVector>

class VisionCameraService : public QObject
{
    Q_OBJECT
public:
    struct Result {
        bool faceDetected = false;
        int faceCount = 0;
        QString emotion = QStringLiteral("unknown");
        double confidence = 0.0;
        QString backend = QStringLiteral("disabled");
        QRect faceBox;
        QVector<QPointF> faceLandmarks;
        QVector<float> faceEmbedding;
        bool poseDetected = false;
        QRect poseBox;
        QVector<QPointF> poseKeypoints;
        QString poseState = QStringLiteral("normal");
        bool fallSuspected = false;
        bool fallConfirmed = false;
        double fallConfidence = 0.0;
        double fallStillSeconds = 0.0;
    };

    explicit VisionCameraService(QObject *parent = nullptr);
    ~VisionCameraService();

    QImage currentFrame() const;
    QImage currentRawFrame() const;
    int frameSequence() const;
    bool running() const;
    QString statusText() const;
    Result lastResult() const;

public slots:
    void start(const QString &deviceId);
    void stop();

signals:
    void frameChanged();
    void statusChanged();
    void resultChanged(const VisionCameraService::Result &result);

private slots:
    void grabFrame();

private:
    void setStatus(const QString &status);
    void publishResultIfChanged(const Result &result);

    mutable QMutex m_mutex;
    QImage m_frame;
    QImage m_rawFrame;
    int m_frameSequence;
    bool m_running;
    QString m_statusText;
    QString m_deviceId;
    Result m_lastResult;
    QTimer m_grabTimer;
    int m_inferTick;

    class Impl;
    Impl *m_impl;
};

Q_DECLARE_METATYPE(VisionCameraService::Result)

#endif
