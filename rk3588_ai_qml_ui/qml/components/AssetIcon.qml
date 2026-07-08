import QtQuick 2.15

Image {
    id: icon
    width: 32
    height: 32

    property string iconName: ""

    source: icon.iconName.length > 0
            ? "qrc:/assets/icons/" + icon.iconName + (icon.iconName === "rain" ? ".svg" : ".png")
            : ""
    fillMode: Image.PreserveAspectFit
    smooth: true
    cache: true
}
