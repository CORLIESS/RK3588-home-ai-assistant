#ifndef VISIONIMAGEPROVIDER_H
#define VISIONIMAGEPROVIDER_H

#include <QQuickImageProvider>

class VisionCameraService;

class VisionImageProvider : public QQuickImageProvider
{
public:
    explicit VisionImageProvider(VisionCameraService *service);

    QImage requestImage(const QString &id, QSize *size, const QSize &requestedSize) override;

private:
    VisionCameraService *m_service;
};

#endif
