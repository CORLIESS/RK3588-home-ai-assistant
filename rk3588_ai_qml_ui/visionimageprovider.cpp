#include "visionimageprovider.h"
#include "visioncameraservice.h"

#include <QColor>

VisionImageProvider::VisionImageProvider(VisionCameraService *service)
    : QQuickImageProvider(QQuickImageProvider::Image),
      m_service(service)
{
}

QImage VisionImageProvider::requestImage(const QString &, QSize *size, const QSize &requestedSize)
{
    QImage image = m_service ? m_service->currentFrame() : QImage();
    if (image.isNull()) {
        image = QImage(16, 16, QImage::Format_RGB32);
        image.fill(QColor(18, 14, 12));
    }

    if (size) {
        *size = image.size();
    }

    if (requestedSize.isValid()) {
        return image.scaled(requestedSize, Qt::KeepAspectRatio, Qt::SmoothTransformation);
    }
    return image;
}
