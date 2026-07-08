QT += quick qml network multimedia svg
CONFIG += c++11

TARGET = rk3588_ai_qml_ui
TEMPLATE = app
DESTDIR = $$OUT_PWD/bin

SOURCES += \
    main.cpp \
    backendbridge.cpp \
    visioncameraservice.cpp \
    visionimageprovider.cpp

HEADERS += \
    backendbridge.h \
    visioncameraservice.h \
    visionimageprovider.h

RESOURCES += \
    qml.qrc

DEFINES += QT_DEPRECATED_WARNINGS

rknn_vision {
    DEFINES += RKNN_VISION

    RKNN_API_PATH = $$(RKNN_API_PATH)
    isEmpty(RKNN_API_PATH) {
        RKNN_API_PATH = $$PWD/../../yolov8pose_rknn_Cplusplus-main/runtime/RK3588/Linux/librknn_api
    }
    !exists($$RKNN_API_PATH/include/rknn_api.h) {
        exists(/home/elf/rknn_runtime/librknn_api/librknn_api/include/rknn_api.h) {
            RKNN_API_PATH = /home/elf/rknn_runtime/librknn_api/librknn_api
        }
    }
    INCLUDEPATH += $$RKNN_API_PATH/include

    RKNN_RT_LIB = $$RKNN_API_PATH/aarch64/librknnrt.so
    !exists($$RKNN_RT_LIB) {
        RKNN_RT_LIB = $$RKNN_API_PATH/lib64/librknnrt.so
    }
    !exists($$RKNN_RT_LIB) {
        RKNN_RT_LIB = $$RKNN_API_PATH/librknnrt.so
    }
    !exists($$RKNN_RT_LIB) {
        RKNN_RT_LIB = /usr/lib/librknnrt.so
    }
    exists($$RKNN_RT_LIB) {
        message(Using RKNN runtime: $$RKNN_RT_LIB)
        LIBS += $$RKNN_RT_LIB
    } else {
        error(Cannot find librknnrt.so. Set RKNN_API_PATH to the directory containing include/rknn_api.h and aarch64/librknnrt.so)
    }

    CONFIG += link_pkgconfig
    PKGCONFIG += opencv4
}
