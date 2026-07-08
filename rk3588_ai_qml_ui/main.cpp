#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlContext>

#include "backendbridge.h"
#include "visionimageprovider.h"

int main(int argc, char *argv[])
{
    QCoreApplication::setAttribute(Qt::AA_EnableHighDpiScaling);
    QCoreApplication::setOrganizationName(QStringLiteral("RK3588SmartHome"));
    QCoreApplication::setApplicationName(QStringLiteral("rk3588_ai_qml_ui"));

    QGuiApplication app(argc, argv);

    BackendBridge backend;

    QQmlApplicationEngine engine;
    engine.rootContext()->setContextProperty("backend", &backend);
    engine.addImageProvider(QStringLiteral("visionCamera"), new VisionImageProvider(backend.visionCameraService()));
    engine.load(QUrl(QStringLiteral("qrc:/qml/Main.qml")));

    if (engine.rootObjects().isEmpty()) {
        return -1;
    }

    return app.exec();
}
