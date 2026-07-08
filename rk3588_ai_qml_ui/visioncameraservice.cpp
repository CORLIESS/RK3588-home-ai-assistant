#include "visioncameraservice.h"

#include <QDateTime>
#include <QDebug>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QMutexLocker>
#include <QStringList>
#include <QtMath>

#ifdef RKNN_VISION
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <numeric>
#include <vector>

#include <opencv2/opencv.hpp>
#include "rknn_api.h"
#endif

namespace {
const int kScrfdInputSize = 640;
const int kClsInputSize = 224;
const int kArcFaceInputSize = 112;
const int kPoseInputSize = 640;
const int kPoseKeypointCount = 17;
const int kPoseChannelCount = 56;
const float kFaceNmsThreshold = 0.4f;
const float kPi = 3.14159265358979323846f;

QString modelPathFromEnv(const char *name, const QString &fallback)
{
    const QString configured = QString::fromLocal8Bit(qgetenv(name)).trimmed();
    return configured.isEmpty() ? fallback : configured;
}

QString mapEmotionToProject(const QString &label)
{
    if (label == QStringLiteral("happy")) {
        return QStringLiteral("happy");
    }
    if (label == QStringLiteral("sad")) {
        return QStringLiteral("sad");
    }
    if (label == QStringLiteral("angry")) {
        return QStringLiteral("angry");
    }
    if (label == QStringLiteral("fear") || label == QStringLiteral("disgust") || label == QStringLiteral("surprise")) {
        return QStringLiteral("anxious");
    }
    return QStringLiteral("calm");
}

float envFloat(const char *name, float fallback)
{
    const QString text = QString::fromLocal8Bit(qgetenv(name)).trimmed();
    bool ok = false;
    const float value = text.toFloat(&ok);
    return ok ? value : fallback;
}

bool envFlag(const char *name, bool fallback = false)
{
    const QString text = QString::fromLocal8Bit(qgetenv(name)).trimmed().toLower();
    if (text.isEmpty()) {
        return fallback;
    }
    return text == QStringLiteral("1")
            || text == QStringLiteral("true")
            || text == QStringLiteral("yes")
            || text == QStringLiteral("on");
}
}

#ifdef RKNN_VISION
namespace {
struct FaceBox {
    float x1 = 0;
    float y1 = 0;
    float x2 = 0;
    float y2 = 0;
    float score = 0;
    bool hasLandmarks = false;
    std::array<cv::Point2f, 5> landmarks;
};

struct PoseLetterbox {
    float scale = 1.0f;
    float padX = 0.0f;
    float padY = 0.0f;
};

struct PoseDetection {
    cv::Rect2f box;
    float score = 0.0f;
    std::array<cv::Point2f, kPoseKeypointCount> keypoints;
    std::array<float, kPoseKeypointCount> keypointScores;
};

float sigmoid(float value)
{
    return 1.0f / (1.0f + std::exp(-value));
}

bool rknnLogPoseEnabled()
{
    return envFlag("RKNN_LOG_POSE", false);
}

bool rknnLogLandmarksEnabled()
{
    const QString enabled = QString::fromLocal8Bit(qgetenv("RKNN_LOG_LANDMARKS")).trimmed().toLower();
    return enabled == QStringLiteral("1")
            || enabled == QStringLiteral("true")
            || enabled == QStringLiteral("yes");
}

bool rknnLogFaceRecognitionEnabled()
{
    const QString enabled = QString::fromLocal8Bit(qgetenv("RKNN_LOG_FACE_RECOGNITION")).trimmed().toLower();
    return enabled == QStringLiteral("1")
            || enabled == QStringLiteral("true")
            || enabled == QStringLiteral("yes");
}

float iou(const FaceBox &a, const FaceBox &b)
{
    const float xx1 = std::max(a.x1, b.x1);
    const float yy1 = std::max(a.y1, b.y1);
    const float xx2 = std::min(a.x2, b.x2);
    const float yy2 = std::min(a.y2, b.y2);
    const float w = std::max(0.0f, xx2 - xx1 + 1.0f);
    const float h = std::max(0.0f, yy2 - yy1 + 1.0f);
    const float inter = w * h;
    const float areaA = std::max(0.0f, a.x2 - a.x1 + 1.0f) * std::max(0.0f, a.y2 - a.y1 + 1.0f);
    const float areaB = std::max(0.0f, b.x2 - b.x1 + 1.0f) * std::max(0.0f, b.y2 - b.y1 + 1.0f);
    return inter / std::max(areaA + areaB - inter, 1e-6f);
}

std::vector<FaceBox> nms(std::vector<FaceBox> boxes, float threshold)
{
    std::sort(boxes.begin(), boxes.end(), [](const FaceBox &a, const FaceBox &b) {
        return a.score > b.score;
    });

    std::vector<FaceBox> keep;
    std::vector<bool> removed(boxes.size(), false);
    for (size_t i = 0; i < boxes.size(); ++i) {
        if (removed[i]) {
            continue;
        }
        keep.push_back(boxes[i]);
        for (size_t j = i + 1; j < boxes.size(); ++j) {
            if (!removed[j] && iou(boxes[i], boxes[j]) > threshold) {
                removed[j] = true;
            }
        }
    }
    return keep;
}

float poseIou(const PoseDetection &a, const PoseDetection &b)
{
    const float xx1 = std::max(a.box.x, b.box.x);
    const float yy1 = std::max(a.box.y, b.box.y);
    const float xx2 = std::min(a.box.x + a.box.width, b.box.x + b.box.width);
    const float yy2 = std::min(a.box.y + a.box.height, b.box.y + b.box.height);
    const float w = std::max(0.0f, xx2 - xx1);
    const float h = std::max(0.0f, yy2 - yy1);
    const float inter = w * h;
    const float areaA = std::max(0.0f, a.box.width) * std::max(0.0f, a.box.height);
    const float areaB = std::max(0.0f, b.box.width) * std::max(0.0f, b.box.height);
    return inter / std::max(areaA + areaB - inter, 1e-6f);
}

std::vector<PoseDetection> poseNms(std::vector<PoseDetection> boxes, float threshold)
{
    std::sort(boxes.begin(), boxes.end(), [](const PoseDetection &a, const PoseDetection &b) {
        return a.score > b.score;
    });

    std::vector<PoseDetection> keep;
    std::vector<bool> removed(boxes.size(), false);
    for (size_t i = 0; i < boxes.size(); ++i) {
        if (removed[i]) {
            continue;
        }
        keep.push_back(boxes[i]);
        for (size_t j = i + 1; j < boxes.size(); ++j) {
            if (!removed[j] && poseIou(boxes[i], boxes[j]) > threshold) {
                removed[j] = true;
            }
        }
    }
    return keep;
}

std::vector<float> softmax(const float *data, int count)
{
    std::vector<float> out(count);
    float maxValue = data[0];
    for (int i = 1; i < count; ++i) {
        maxValue = std::max(maxValue, data[i]);
    }
    float sum = 0.0f;
    for (int i = 0; i < count; ++i) {
        out[i] = std::exp(data[i] - maxValue);
        sum += out[i];
    }
    for (float &value : out) {
        value /= std::max(sum, 1e-6f);
    }
    return out;
}

QString tensorDimsToString(const rknn_tensor_attr &attr)
{
    QStringList dims;
    for (uint32_t i = 0; i < attr.n_dims; ++i) {
        dims << QString::number(attr.dims[i]);
    }
    return dims.join(QStringLiteral("x"));
}

void logTensorAttr(const QString &modelPath, const QString &kind, const rknn_tensor_attr &attr)
{
    qInfo().noquote()
            << "[RKNN][tensor]"
            << "model=" << modelPath
            << kind + QStringLiteral("[%1]").arg(attr.index)
            << "name=" << QString::fromUtf8(attr.name)
            << "dims=" << tensorDimsToString(attr)
            << "n_dims=" << attr.n_dims
            << "n_elems=" << attr.n_elems
            << "size=" << attr.size
            << "fmt=" << static_cast<int>(attr.fmt)
            << "type=" << static_cast<int>(attr.type)
            << "qnt=" << static_cast<int>(attr.qnt_type)
            << "zp=" << attr.zp
            << "scale=" << attr.scale;
}

class RknnModel {
public:
    ~RknnModel() { release(); }

    bool load(const QString &path)
    {
        release();
        QFile file(path);
        if (!file.open(QIODevice::ReadOnly)) {
            qWarning() << "open rknn model failed" << path << file.errorString();
            return false;
        }
        m_modelData = file.readAll();
        if (m_modelData.isEmpty()) {
            qWarning() << "empty rknn model" << path;
            return false;
        }

        const int ret = rknn_init(&m_ctx,
                                  m_modelData.data(),
                                  static_cast<uint32_t>(m_modelData.size()),
                                  0,
                                  nullptr);
        if (ret != RKNN_SUCC) {
            qWarning() << "rknn_init failed" << path << ret;
            m_ctx = 0;
            return false;
        }

        rknn_input_output_num ioNum;
        if (rknn_query(m_ctx, RKNN_QUERY_IN_OUT_NUM, &ioNum, sizeof(ioNum)) != RKNN_SUCC) {
            qWarning() << "rknn query io num failed" << path;
            release();
            return false;
        }
        m_inputCount = ioNum.n_input;
        m_outputCount = ioNum.n_output;
        cacheInputAttrs(path);
        qInfo().noquote()
                << "[RKNN] loaded model"
                << "path=" << path
                << "inputs=" << m_inputCount
                << "outputs=" << m_outputCount
                << "bytes=" << m_modelData.size();
        dumpTensorAttrs(path);
        return true;
    }

    bool valid() const { return m_ctx != 0; }

    rknn_tensor_attr inputAttr(uint32_t index = 0) const
    {
        if (index >= m_inputAttrs.size()) {
            rknn_tensor_attr empty;
            memset(&empty, 0, sizeof(empty));
            return empty;
        }
        return m_inputAttrs[index];
    }

    std::vector<std::vector<float>> inferUInt8(const cv::Mat &input)
    {
        std::vector<std::vector<float>> result;
        if (!valid()) {
            return result;
        }

        rknn_input in;
        memset(&in, 0, sizeof(in));
        in.index = 0;
        in.type = RKNN_TENSOR_UINT8;
        in.fmt = RKNN_TENSOR_NHWC;
        in.size = static_cast<uint32_t>(input.total() * input.elemSize());
        in.buf = const_cast<uchar *>(input.data);

        if (rknn_inputs_set(m_ctx, 1, &in) != RKNN_SUCC) {
            qWarning() << "rknn_inputs_set failed";
            return result;
        }
        if (rknn_run(m_ctx, nullptr) != RKNN_SUCC) {
            qWarning() << "rknn_run failed";
            return result;
        }

        std::vector<rknn_output> outputs(m_outputCount);
        memset(outputs.data(), 0, sizeof(rknn_output) * outputs.size());
        for (uint32_t i = 0; i < m_outputCount; ++i) {
            outputs[i].index = i;
            outputs[i].want_float = 1;
        }

        if (rknn_outputs_get(m_ctx, m_outputCount, outputs.data(), nullptr) != RKNN_SUCC) {
            qWarning() << "rknn_outputs_get failed";
            return result;
        }

        result.reserve(m_outputCount);
        for (uint32_t i = 0; i < m_outputCount; ++i) {
            const int count = outputs[i].size / sizeof(float);
            const float *data = static_cast<const float *>(outputs[i].buf);
            result.emplace_back(data, data + count);
        }
        rknn_outputs_release(m_ctx, m_outputCount, outputs.data());
        return result;
    }

    std::vector<std::vector<float>> inferFloat32(const std::vector<float> &input, rknn_tensor_format fmt)
    {
        std::vector<std::vector<float>> result;
        if (!valid() || input.empty()) {
            return result;
        }

        rknn_input in;
        memset(&in, 0, sizeof(in));
        in.index = 0;
        in.type = RKNN_TENSOR_FLOAT32;
        in.fmt = fmt;
        in.size = static_cast<uint32_t>(input.size() * sizeof(float));
        in.buf = const_cast<float *>(input.data());

        if (rknn_inputs_set(m_ctx, 1, &in) != RKNN_SUCC) {
            qWarning() << "rknn_inputs_set float failed";
            return result;
        }
        if (rknn_run(m_ctx, nullptr) != RKNN_SUCC) {
            qWarning() << "rknn_run float failed";
            return result;
        }

        std::vector<rknn_output> outputs(m_outputCount);
        memset(outputs.data(), 0, sizeof(rknn_output) * outputs.size());
        for (uint32_t i = 0; i < m_outputCount; ++i) {
            outputs[i].index = i;
            outputs[i].want_float = 1;
        }

        if (rknn_outputs_get(m_ctx, m_outputCount, outputs.data(), nullptr) != RKNN_SUCC) {
            qWarning() << "rknn_outputs_get float failed";
            return result;
        }

        result.reserve(m_outputCount);
        for (uint32_t i = 0; i < m_outputCount; ++i) {
            const int count = outputs[i].size / sizeof(float);
            const float *data = static_cast<const float *>(outputs[i].buf);
            result.emplace_back(data, data + count);
        }
        rknn_outputs_release(m_ctx, m_outputCount, outputs.data());
        return result;
    }

    void release()
    {
        if (m_ctx) {
            rknn_destroy(m_ctx);
            m_ctx = 0;
        }
        m_inputCount = 0;
        m_outputCount = 0;
        m_modelData.clear();
        m_inputAttrs.clear();
    }

private:
    void cacheInputAttrs(const QString &path)
    {
        m_inputAttrs.clear();
        m_inputAttrs.resize(m_inputCount);
        for (uint32_t i = 0; i < m_inputCount; ++i) {
            rknn_tensor_attr attr;
            memset(&attr, 0, sizeof(attr));
            attr.index = i;
            const int ret = rknn_query(m_ctx, RKNN_QUERY_INPUT_ATTR, &attr, sizeof(attr));
            if (ret == RKNN_SUCC) {
                m_inputAttrs[i] = attr;
            } else {
                qWarning().noquote()
                        << "[RKNN][tensor] cache input attr failed"
                        << "model=" << path
                        << "index=" << i
                        << "ret=" << ret;
            }
        }
    }

    void dumpTensorAttrs(const QString &path) const
    {
        const QString enabled = QString::fromLocal8Bit(qgetenv("RKNN_LOG_TENSOR_ATTRS")).trimmed();
        if (enabled == QStringLiteral("0") || enabled.toLower() == QStringLiteral("false")) {
            return;
        }

        for (uint32_t i = 0; i < m_inputCount; ++i) {
            rknn_tensor_attr attr;
            memset(&attr, 0, sizeof(attr));
            attr.index = i;
            const int ret = rknn_query(m_ctx, RKNN_QUERY_INPUT_ATTR, &attr, sizeof(attr));
            if (ret == RKNN_SUCC) {
                logTensorAttr(path, QStringLiteral("input"), attr);
            } else {
                qWarning().noquote()
                        << "[RKNN][tensor] query input attr failed"
                        << "model=" << path
                        << "index=" << i
                        << "ret=" << ret;
            }
        }

        for (uint32_t i = 0; i < m_outputCount; ++i) {
            rknn_tensor_attr attr;
            memset(&attr, 0, sizeof(attr));
            attr.index = i;
            const int ret = rknn_query(m_ctx, RKNN_QUERY_OUTPUT_ATTR, &attr, sizeof(attr));
            if (ret == RKNN_SUCC) {
                logTensorAttr(path, QStringLiteral("output"), attr);
            } else {
                qWarning().noquote()
                        << "[RKNN][tensor] query output attr failed"
                        << "model=" << path
                        << "index=" << i
                        << "ret=" << ret;
            }
        }
    }

    rknn_context m_ctx = 0;
    uint32_t m_inputCount = 0;
    uint32_t m_outputCount = 0;
    QByteArray m_modelData;
    std::vector<rknn_tensor_attr> m_inputAttrs;
};
}
#endif

class VisionCameraService::Impl
{
public:
#ifdef RKNN_VISION
    cv::VideoCapture cap;
    RknnModel faceModel;
    RknnModel clsModel;
    RknnModel recModel;
    RknnModel poseModel;
    float faceConfidence = 0.5f;
    int inferEvery = 5;
    QString fallState = QStringLiteral("normal");
    qint64 suspiciousSinceMs = 0;
    qint64 fallenSinceMs = 0;
    qint64 lastPoseMs = 0;
    float lastBodyCenterY = 0.0f;
    float lastHeadY = 0.0f;
    bool hasLastPose = false;

    bool loadModels()
    {
        if (faceModel.valid() && clsModel.valid() && poseModel.valid()) {
            return true;
        }

        const QString faceModelPath = modelPathFromEnv(
            "RKNN_FACE_MODEL",
            QStringLiteral("/home/elf/rknn/scrfd_500m_640_int8.rknn"));
        const QString clsModelPath = modelPathFromEnv(
            "RKNN_EXPRESSION_MODEL",
            QStringLiteral("/home/elf/rknn/yolov8s_cls_224_int8.rknn"));
        const QString recModelPath = modelPathFromEnv(
            "RKNN_FACE_RECOGNITION_MODEL",
            QStringLiteral("/home/elf/rknn/w600k_mbf_fp.rknn"));
        const QString poseModelPath = modelPathFromEnv(
            "RKNN_POSE_MODEL",
            QStringLiteral("/home/elf/rknn/yolov8n-pose-fp16.rknn"));
        const QString recDisabled = QString::fromLocal8Bit(qgetenv("RKNN_DISABLE_FACE_RECOGNITION")).trimmed().toLower();
        const bool poseDisabled = envFlag("RKNN_DISABLE_POSE", false);

        faceConfidence = QString::fromLocal8Bit(qgetenv("RKNN_FACE_CONF")).toFloat();
        if (faceConfidence <= 0.0f) {
            faceConfidence = 0.5f;
        }

        bool ok = faceModel.valid() || faceModel.load(faceModelPath);
        ok = (clsModel.valid() || clsModel.load(clsModelPath)) && ok;
        if (recDisabled == QStringLiteral("1") || recDisabled == QStringLiteral("true")) {
            qInfo().noquote()
                    << "[RKNN][face_recognition] disabled by RKNN_DISABLE_FACE_RECOGNITION";
        } else if (!recModel.valid() && QFileInfo::exists(recModelPath)) {
            if (!recModel.load(recModelPath)) {
                qWarning().noquote()
                        << "[RKNN][face_recognition] load failed, identity recognition disabled"
                        << "path=" << recModelPath;
            }
        } else {
            qInfo().noquote()
                    << "[RKNN][face_recognition] model not found, identity recognition disabled"
                    << "path=" << recModelPath;
        }

        if (poseDisabled) {
            qInfo().noquote() << "[RKNN][pose] disabled by RKNN_DISABLE_POSE";
        } else if (!poseModel.valid() && QFileInfo::exists(poseModelPath)) {
            if (!poseModel.load(poseModelPath)) {
                qWarning().noquote()
                        << "[RKNN][pose] load failed, pose/fall detection disabled"
                        << "path=" << poseModelPath;
            }
        } else if (!poseModel.valid()) {
            qInfo().noquote()
                    << "[RKNN][pose] model not found, pose/fall detection disabled"
                    << "path=" << poseModelPath;
        }
        return ok;
    }

    bool openCamera(const QString &device)
    {
        if (cap.isOpened()) {
            cap.release();
        }
        const std::string source = device.toStdString();
        cap.open(source, cv::CAP_V4L2);
        if (!cap.isOpened()) {
            cap.open(source);
        }
        if (!cap.isOpened()) {
            return false;
        }
        cap.set(cv::CAP_PROP_FRAME_WIDTH, 640);
        cap.set(cv::CAP_PROP_FRAME_HEIGHT, 480);
        cap.set(cv::CAP_PROP_BUFFERSIZE, 1);
        return true;
    }

    static cv::Mat letterboxScrfd(const cv::Mat &frame, float *scale)
    {
        const int w = frame.cols;
        const int h = frame.rows;
        *scale = std::min(kScrfdInputSize / static_cast<float>(w), kScrfdInputSize / static_cast<float>(h));
        const int newW = static_cast<int>(w * (*scale));
        const int newH = static_cast<int>(h * (*scale));
        cv::Mat resized;
        cv::resize(frame, resized, cv::Size(newW, newH));
        cv::Mat canvas(kScrfdInputSize, kScrfdInputSize, CV_8UC3, cv::Scalar(0, 0, 0));
        resized.copyTo(canvas(cv::Rect(0, 0, newW, newH)));
        cv::cvtColor(canvas, canvas, cv::COLOR_BGR2RGB);
        return canvas;
    }

    static void generateAnchors(int featH, int featW, int stride, std::vector<cv::Point2f> *points)
    {
        points->clear();
        points->reserve(featH * featW * 2);
        for (int y = 0; y < featH; ++y) {
            for (int x = 0; x < featW; ++x) {
                const cv::Point2f point(x * stride, y * stride);
                points->push_back(point);
                points->push_back(point);
            }
        }
    }

    static cv::Mat alignArcFaceInput(const cv::Mat &frame, const std::array<cv::Point2f, 5> &landmarks)
    {
        std::vector<cv::Point2f> src;
        src.reserve(5);
        for (const cv::Point2f &point : landmarks) {
            src.push_back(point);
        }

        static const std::vector<cv::Point2f> dst = {
            cv::Point2f(38.2946f, 51.6963f),
            cv::Point2f(73.5318f, 51.5014f),
            cv::Point2f(56.0252f, 71.7366f),
            cv::Point2f(41.5493f, 92.3655f),
            cv::Point2f(70.7299f, 92.2041f)
        };

        cv::Mat transform = cv::estimateAffinePartial2D(src, dst);
        if (transform.empty()) {
            return cv::Mat();
        }

        cv::Mat aligned;
        cv::warpAffine(frame,
                       aligned,
                       transform,
                       cv::Size(kArcFaceInputSize, kArcFaceInputSize),
                       cv::INTER_LINEAR,
                       cv::BORDER_CONSTANT,
                       cv::Scalar(0, 0, 0));
        return aligned;
    }

    static std::vector<float> arcFaceBlobFloat32(const cv::Mat &alignedBgr, rknn_tensor_format fmt)
    {
        if (alignedBgr.empty()) {
            return {};
        }

        cv::Mat resized;
        if (alignedBgr.cols != kArcFaceInputSize || alignedBgr.rows != kArcFaceInputSize) {
            cv::resize(alignedBgr, resized, cv::Size(kArcFaceInputSize, kArcFaceInputSize));
        } else {
            resized = alignedBgr;
        }

        cv::Mat rgb;
        cv::cvtColor(resized, rgb, cv::COLOR_BGR2RGB);
        rgb.convertTo(rgb, CV_32FC3, 1.0 / 127.5, -1.0);

        std::vector<float> blob(3 * kArcFaceInputSize * kArcFaceInputSize);
        if (fmt == RKNN_TENSOR_NHWC) {
            int index = 0;
            for (int y = 0; y < kArcFaceInputSize; ++y) {
                for (int x = 0; x < kArcFaceInputSize; ++x) {
                    const cv::Vec3f pixel = rgb.at<cv::Vec3f>(y, x);
                    blob[index++] = pixel[0];
                    blob[index++] = pixel[1];
                    blob[index++] = pixel[2];
                }
            }
        } else {
            for (int y = 0; y < kArcFaceInputSize; ++y) {
                for (int x = 0; x < kArcFaceInputSize; ++x) {
                    const cv::Vec3f pixel = rgb.at<cv::Vec3f>(y, x);
                    const int offset = y * kArcFaceInputSize + x;
                    blob[offset] = pixel[0];
                    blob[kArcFaceInputSize * kArcFaceInputSize + offset] = pixel[1];
                    blob[2 * kArcFaceInputSize * kArcFaceInputSize + offset] = pixel[2];
                }
            }
        }
        return blob;
    }

    QVector<float> extractFaceEmbedding(const cv::Mat &frame, const FaceBox &face)
    {
        QVector<float> embedding;
        if (!recModel.valid() || !face.hasLandmarks) {
            return embedding;
        }

        QElapsedTimer timer;
        timer.start();
        const rknn_tensor_attr attr = recModel.inputAttr(0);
        const rknn_tensor_format inputFmt = attr.fmt == RKNN_TENSOR_NHWC
                ? RKNN_TENSOR_NHWC
                : RKNN_TENSOR_NCHW;
        const cv::Mat aligned = alignArcFaceInput(frame, face.landmarks);
        const std::vector<float> blob = arcFaceBlobFloat32(aligned, inputFmt);
        if (attr.n_elems > 0 && blob.size() != attr.n_elems) {
            qWarning().noquote()
                    << "[RKNN][face_recognition]"
                    << "skip inference because input element count mismatch"
                    << "blob_elems=" << blob.size()
                    << "model_elems=" << attr.n_elems
                    << "fmt=" << static_cast<int>(inputFmt);
            return embedding;
        }
        const auto outputs = recModel.inferFloat32(blob, inputFmt);
        if (outputs.empty() || outputs[0].empty()) {
            if (rknnLogFaceRecognitionEnabled()) {
                qInfo().noquote()
                        << "[RKNN][face_recognition]"
                        << "ok=false"
                        << "reason=empty_output"
                        << "elapsed_ms=" << timer.elapsed();
            }
            return embedding;
        }

        const std::vector<float> &raw = outputs[0];
        double norm = 0.0;
        for (float value : raw) {
            norm += static_cast<double>(value) * static_cast<double>(value);
        }
        norm = std::sqrt(norm);
        if (norm <= 1e-9) {
            return embedding;
        }

        embedding.reserve(static_cast<int>(raw.size()));
        for (float value : raw) {
            embedding.append(static_cast<float>(value / norm));
        }
        if (rknnLogFaceRecognitionEnabled()) {
            qInfo().noquote()
                    << "[RKNN][face_recognition]"
                    << "ok=true"
                    << "embedding_size=" << embedding.size()
                    << "elapsed_ms=" << timer.elapsed();
        }
        return embedding;
    }

    std::vector<FaceBox> decodeFaces(const std::vector<std::vector<float>> &outputs, float scale, int frameW, int frameH)
    {
        std::vector<FaceBox> boxes;
        if (outputs.size() < 6) {
            return boxes;
        }

        const int strides[3] = {8, 16, 32};
        for (int idx = 0; idx < 3; ++idx) {
            const std::vector<float> &scores = outputs[idx];
            const std::vector<float> &bbox = outputs[idx + 3];
            const std::vector<float> *landmarks = nullptr;
            if (outputs.size() >= 9 && outputs[idx + 6].size() >= 10) {
                landmarks = &outputs[idx + 6];
            }
            const int stride = strides[idx];
            const int featH = kScrfdInputSize / stride;
            const int featW = kScrfdInputSize / stride;
            std::vector<cv::Point2f> points;
            generateAnchors(featH, featW, stride, &points);

            int count = std::min<int>(points.size(), std::min<int>(scores.size(), bbox.size() / 4));
            if (landmarks != nullptr) {
                count = std::min<int>(count, landmarks->size() / 10);
            }
            for (int i = 0; i < count; ++i) {
                const float score = scores[i];
                if (score < faceConfidence) {
                    continue;
                }
                const cv::Point2f &p = points[i];
                FaceBox box;
                box.x1 = (p.x - bbox[i * 4 + 0] * stride) / scale;
                box.y1 = (p.y - bbox[i * 4 + 1] * stride) / scale;
                box.x2 = (p.x + bbox[i * 4 + 2] * stride) / scale;
                box.y2 = (p.y + bbox[i * 4 + 3] * stride) / scale;
                box.score = score;

                box.x1 = std::max(0.0f, std::min(box.x1, static_cast<float>(frameW - 1)));
                box.y1 = std::max(0.0f, std::min(box.y1, static_cast<float>(frameH - 1)));
                box.x2 = std::max(0.0f, std::min(box.x2, static_cast<float>(frameW - 1)));
                box.y2 = std::max(0.0f, std::min(box.y2, static_cast<float>(frameH - 1)));
                if (landmarks != nullptr) {
                    box.hasLandmarks = true;
                    for (int j = 0; j < 5; ++j) {
                        float lx = (p.x + (*landmarks)[i * 10 + j * 2] * stride) / scale;
                        float ly = (p.y + (*landmarks)[i * 10 + j * 2 + 1] * stride) / scale;
                        lx = std::max(0.0f, std::min(lx, static_cast<float>(frameW - 1)));
                        ly = std::max(0.0f, std::min(ly, static_cast<float>(frameH - 1)));
                        box.landmarks[j] = cv::Point2f(lx, ly);
                    }
                }
                if (box.x2 > box.x1 && box.y2 > box.y1) {
                    boxes.push_back(box);
                }
            }
        }
        return nms(boxes, kFaceNmsThreshold);
    }

    static FaceBox largestFace(const std::vector<FaceBox> &boxes)
    {
        return *std::max_element(boxes.begin(), boxes.end(), [](const FaceBox &a, const FaceBox &b) {
            return (a.x2 - a.x1) * (a.y2 - a.y1) < (b.x2 - b.x1) * (b.y2 - b.y1);
        });
    }

    static cv::Mat letterboxPose(const cv::Mat &frame, PoseLetterbox *info)
    {
        const int w = frame.cols;
        const int h = frame.rows;
        const float scale = std::min(kPoseInputSize / static_cast<float>(w),
                                     kPoseInputSize / static_cast<float>(h));
        const int newW = static_cast<int>(std::round(w * scale));
        const int newH = static_cast<int>(std::round(h * scale));
        const float padX = (kPoseInputSize - newW) / 2.0f;
        const float padY = (kPoseInputSize - newH) / 2.0f;

        cv::Mat resized;
        cv::resize(frame, resized, cv::Size(newW, newH));
        cv::Mat canvas(kPoseInputSize, kPoseInputSize, CV_8UC3, cv::Scalar(114, 114, 114));
        resized.copyTo(canvas(cv::Rect(static_cast<int>(std::round(padX)),
                                       static_cast<int>(std::round(padY)),
                                       newW,
                                       newH)));
        cv::cvtColor(canvas, canvas, cv::COLOR_BGR2RGB);
        if (info) {
            info->scale = scale;
            info->padX = padX;
            info->padY = padY;
        }
        return canvas;
    }

    static std::vector<float> poseBlobFloat32(const cv::Mat &rgb, rknn_tensor_format fmt)
    {
        cv::Mat normalized;
        rgb.convertTo(normalized, CV_32FC3, 1.0 / 255.0);
        std::vector<float> blob(3 * kPoseInputSize * kPoseInputSize);
        if (fmt == RKNN_TENSOR_NHWC) {
            int index = 0;
            for (int y = 0; y < kPoseInputSize; ++y) {
                for (int x = 0; x < kPoseInputSize; ++x) {
                    const cv::Vec3f pixel = normalized.at<cv::Vec3f>(y, x);
                    blob[index++] = pixel[0];
                    blob[index++] = pixel[1];
                    blob[index++] = pixel[2];
                }
            }
        } else {
            for (int y = 0; y < kPoseInputSize; ++y) {
                for (int x = 0; x < kPoseInputSize; ++x) {
                    const cv::Vec3f pixel = normalized.at<cv::Vec3f>(y, x);
                    const int offset = y * kPoseInputSize + x;
                    blob[offset] = pixel[0];
                    blob[kPoseInputSize * kPoseInputSize + offset] = pixel[1];
                    blob[2 * kPoseInputSize * kPoseInputSize + offset] = pixel[2];
                }
            }
        }
        return blob;
    }

    static std::vector<PoseDetection> decodePoseLayout(const std::vector<float> &output,
                                                       bool channelFirst,
                                                       const PoseLetterbox &info,
                                                       int frameW,
                                                       int frameH,
                                                       float confThreshold,
                                                       float nmsThreshold)
    {
        std::vector<PoseDetection> detections;
        if (output.empty() || output.size() % kPoseChannelCount != 0) {
            return detections;
        }
        const int count = static_cast<int>(output.size() / kPoseChannelCount);
        auto at = [&](int index, int channel) -> float {
            if (channelFirst) {
                return output[channel * count + index];
            }
            return output[index * kPoseChannelCount + channel];
        };

        detections.reserve(32);
        for (int i = 0; i < count; ++i) {
            float score = at(i, 4);
            if (score < 0.0f || score > 1.0f) {
                score = sigmoid(score);
            }
            if (score < confThreshold) {
                continue;
            }

            const float cx = at(i, 0);
            const float cy = at(i, 1);
            const float bw = at(i, 2);
            const float bh = at(i, 3);
            float x1 = (cx - bw * 0.5f - info.padX) / info.scale;
            float y1 = (cy - bh * 0.5f - info.padY) / info.scale;
            float x2 = (cx + bw * 0.5f - info.padX) / info.scale;
            float y2 = (cy + bh * 0.5f - info.padY) / info.scale;
            x1 = std::max(0.0f, std::min(x1, static_cast<float>(frameW - 1)));
            y1 = std::max(0.0f, std::min(y1, static_cast<float>(frameH - 1)));
            x2 = std::max(0.0f, std::min(x2, static_cast<float>(frameW - 1)));
            y2 = std::max(0.0f, std::min(y2, static_cast<float>(frameH - 1)));
            if (x2 <= x1 || y2 <= y1) {
                continue;
            }

            PoseDetection det;
            det.box = cv::Rect2f(x1, y1, x2 - x1, y2 - y1);
            det.score = score;
            for (int k = 0; k < kPoseKeypointCount; ++k) {
                const int base = 5 + k * 3;
                float px = (at(i, base) - info.padX) / info.scale;
                float py = (at(i, base + 1) - info.padY) / info.scale;
                float ps = at(i, base + 2);
                if (ps < 0.0f || ps > 1.0f) {
                    ps = sigmoid(ps);
                }
                px = std::max(0.0f, std::min(px, static_cast<float>(frameW - 1)));
                py = std::max(0.0f, std::min(py, static_cast<float>(frameH - 1)));
                det.keypoints[k] = cv::Point2f(px, py);
                det.keypointScores[k] = ps;
            }
            detections.push_back(det);
        }
        return poseNms(detections, nmsThreshold);
    }

    static std::vector<PoseDetection> decodePoseOutputs(const std::vector<std::vector<float>> &outputs,
                                                        const PoseLetterbox &info,
                                                        int frameW,
                                                        int frameH)
    {
        const float confThreshold = envFloat("RKNN_POSE_CONF", 0.35f);
        const float nmsThreshold = envFloat("RKNN_POSE_NMS", 0.45f);
        std::vector<PoseDetection> best;
        float bestScore = -1.0f;

        for (const std::vector<float> &output : outputs) {
            if (output.size() < kPoseChannelCount || output.size() % kPoseChannelCount != 0) {
                continue;
            }
            const std::vector<PoseDetection> chw = decodePoseLayout(
                        output, true, info, frameW, frameH, confThreshold, nmsThreshold);
            const std::vector<PoseDetection> hwc = decodePoseLayout(
                        output, false, info, frameW, frameH, confThreshold, nmsThreshold);

            auto evaluate = [](const std::vector<PoseDetection> &items) -> float {
                if (items.empty()) {
                    return -1.0f;
                }
                float score = 0.0f;
                for (const PoseDetection &item : items) {
                    score = std::max(score, item.score);
                }
                return score + static_cast<float>(items.size()) * 0.01f;
            };

            const float chwScore = evaluate(chw);
            if (chwScore > bestScore) {
                bestScore = chwScore;
                best = chw;
            }
            const float hwcScore = evaluate(hwc);
            if (hwcScore > bestScore) {
                bestScore = hwcScore;
                best = hwc;
            }
        }

        return best;
    }

    static PoseDetection largestPose(const std::vector<PoseDetection> &detections)
    {
        return *std::max_element(detections.begin(), detections.end(),
                                 [](const PoseDetection &a, const PoseDetection &b) {
            return a.box.area() < b.box.area();
        });
    }

    static bool averagePoint(const PoseDetection &det, int a, int b, cv::Point2f *out, float threshold = 0.30f)
    {
        bool hasA = det.keypointScores[a] >= threshold;
        bool hasB = det.keypointScores[b] >= threshold;
        if (hasA && hasB) {
            *out = cv::Point2f((det.keypoints[a].x + det.keypoints[b].x) * 0.5f,
                               (det.keypoints[a].y + det.keypoints[b].y) * 0.5f);
            return true;
        }
        if (hasA) {
            *out = det.keypoints[a];
            return true;
        }
        if (hasB) {
            *out = det.keypoints[b];
            return true;
        }
        return false;
    }

    static float confidenceForFall(float bboxRatio,
                                   float torsoAngle,
                                   bool hasTorso,
                                   float bodyDropSpeed,
                                   float headDropSpeed,
                                   float stillSeconds)
    {
        float score = 0.18f;
        score += std::min(0.24f, std::max(0.0f, (bboxRatio - 0.9f) / 0.8f) * 0.24f);
        if (hasTorso) {
            score += std::min(0.22f, std::max(0.0f, (55.0f - torsoAngle) / 55.0f) * 0.22f);
        }
        score += std::min(0.18f, std::max(bodyDropSpeed, headDropSpeed) * 0.30f);
        score += std::min(0.18f, stillSeconds / 8.0f);
        return std::max(0.0f, std::min(score, 0.98f));
    }

    void updateFallState(Result *result, const PoseDetection &det, int frameH)
    {
        const qint64 nowMs = QDateTime::currentMSecsSinceEpoch();
        const float bboxRatio = det.box.width / std::max(det.box.height, 1.0f);

        cv::Point2f shoulderCenter;
        cv::Point2f hipCenter;
        const bool hasShoulders = averagePoint(det, 5, 6, &shoulderCenter);
        const bool hasHips = averagePoint(det, 11, 12, &hipCenter);
        const bool hasTorso = hasShoulders && hasHips;
        float torsoAngle = 90.0f;
        if (hasTorso) {
            const float dx = std::abs(hipCenter.x - shoulderCenter.x);
            const float dy = std::abs(hipCenter.y - shoulderCenter.y);
            torsoAngle = std::atan2(dy, dx + 1e-6f) * 180.0f / kPi;
        }

        float bodyCenterY = (det.box.y + det.box.height * 0.5f) / std::max(frameH, 1);
        float headY = det.box.y / std::max(frameH, 1);
        if (det.keypointScores[0] >= 0.30f) {
            headY = det.keypoints[0].y / std::max(frameH, 1);
        }

        float bodyDropSpeed = 0.0f;
        float headDropSpeed = 0.0f;
        if (hasLastPose && lastPoseMs > 0 && nowMs > lastPoseMs) {
            const float dt = std::max(0.001f, (nowMs - lastPoseMs) / 1000.0f);
            bodyDropSpeed = (bodyCenterY - lastBodyCenterY) / dt;
            headDropSpeed = (headY - lastHeadY) / dt;
        }

        const float fallBboxRatio = envFloat("FALL_BBOX_RATIO", 1.18f);
        const float fallTorsoAngle = envFloat("FALL_TORSO_ANGLE", 35.0f);
        const float uprightTorsoAngle = envFloat("FALL_UPRIGHT_TORSO_ANGLE", 58.0f);
        const float dropSpeed = envFloat("FALL_DROP_SPEED", 0.22f);
        const float suspiciousHold = envFloat("FALL_SUSPICIOUS_HOLD", 0.8f);
        const float fallenHold = envFloat("FALL_FALLEN_HOLD", 2.2f);

        const bool rapidDrop = bodyDropSpeed >= dropSpeed || headDropSpeed >= dropSpeed;
        const bool horizontalBody = bboxRatio >= fallBboxRatio || (hasTorso && torsoAngle <= fallTorsoAngle);
        const bool abnormal = horizontalBody || (rapidDrop && bodyCenterY > 0.45f);
        const bool recovered = bboxRatio < 0.90f && (!hasTorso || torsoAngle >= uprightTorsoAngle);

        if (fallState == QStringLiteral("fallen")) {
            if (recovered) {
                fallState = QStringLiteral("recovered");
                suspiciousSinceMs = 0;
                fallenSinceMs = 0;
            }
        } else if (abnormal) {
            if (fallState != QStringLiteral("suspicious")) {
                fallState = QStringLiteral("suspicious");
                suspiciousSinceMs = nowMs;
            } else if (suspiciousSinceMs > 0
                       && (nowMs - suspiciousSinceMs) / 1000.0f >= suspiciousHold) {
                fallState = QStringLiteral("fallen");
                fallenSinceMs = nowMs;
            }
        } else if (recovered || fallState == QStringLiteral("recovered")) {
            fallState = QStringLiteral("normal");
            suspiciousSinceMs = 0;
            fallenSinceMs = 0;
        } else if (fallState == QStringLiteral("suspicious")
                   && suspiciousSinceMs > 0
                   && (nowMs - suspiciousSinceMs) / 1000.0f > suspiciousHold + 1.5f) {
            fallState = QStringLiteral("normal");
            suspiciousSinceMs = 0;
        }

        float stillSeconds = 0.0f;
        if (fallState == QStringLiteral("fallen") && fallenSinceMs > 0) {
            stillSeconds = (nowMs - fallenSinceMs) / 1000.0f;
        } else if (fallState == QStringLiteral("suspicious") && suspiciousSinceMs > 0) {
            stillSeconds = (nowMs - suspiciousSinceMs) / 1000.0f;
        }

        result->poseState = fallState;
        result->fallSuspected = fallState == QStringLiteral("suspicious")
                || fallState == QStringLiteral("fallen");
        result->fallStillSeconds = stillSeconds;
        result->fallConfirmed = fallState == QStringLiteral("fallen") && stillSeconds >= fallenHold;
        result->fallConfidence = confidenceForFall(
                    bboxRatio, torsoAngle, hasTorso, bodyDropSpeed, headDropSpeed, stillSeconds);

        if (rknnLogPoseEnabled()) {
            qInfo().noquote()
                    << "[RKNN][pose]"
                    << "state=" << result->poseState
                    << "fall_confirmed=" << result->fallConfirmed
                    << "bbox_ratio=" << bboxRatio
                    << "torso_angle=" << torsoAngle
                    << "body_drop=" << bodyDropSpeed
                    << "head_drop=" << headDropSpeed
                    << "still_s=" << stillSeconds
                    << "conf=" << result->fallConfidence;
        }

        lastPoseMs = nowMs;
        lastBodyCenterY = bodyCenterY;
        lastHeadY = headY;
        hasLastPose = true;
    }

    void inferPose(const cv::Mat &frame, Result *result)
    {
        if (!poseModel.valid() || result == nullptr) {
            return;
        }

        PoseLetterbox info;
        const cv::Mat inputRgb = letterboxPose(frame, &info);
        const rknn_tensor_attr attr = poseModel.inputAttr(0);
        std::vector<std::vector<float>> outputs;
        if (attr.type == RKNN_TENSOR_UINT8 && attr.fmt == RKNN_TENSOR_NHWC) {
            outputs = poseModel.inferUInt8(inputRgb);
        } else {
            const rknn_tensor_format inputFmt = attr.fmt == RKNN_TENSOR_NHWC
                    ? RKNN_TENSOR_NHWC
                    : RKNN_TENSOR_NCHW;
            const std::vector<float> blob = poseBlobFloat32(inputRgb, inputFmt);
            if (attr.n_elems > 0 && blob.size() != attr.n_elems) {
                qWarning().noquote()
                        << "[RKNN][pose] skip inference because input element count mismatch"
                        << "blob_elems=" << blob.size()
                        << "model_elems=" << attr.n_elems
                        << "fmt=" << static_cast<int>(inputFmt);
                return;
            }
            outputs = poseModel.inferFloat32(blob, inputFmt);
        }

        const std::vector<PoseDetection> detections = decodePoseOutputs(
                    outputs, info, frame.cols, frame.rows);
        if (detections.empty()) {
            result->poseDetected = false;
            if (fallState != QStringLiteral("normal")) {
                fallState = QStringLiteral("normal");
                suspiciousSinceMs = 0;
                fallenSinceMs = 0;
            }
            hasLastPose = false;
            return;
        }

        const PoseDetection main = largestPose(detections);
        result->poseDetected = true;
        result->poseBox = QRect(QPoint(static_cast<int>(main.box.x), static_cast<int>(main.box.y)),
                                QSize(static_cast<int>(main.box.width), static_cast<int>(main.box.height)));
        result->poseKeypoints.clear();
        result->poseKeypoints.reserve(kPoseKeypointCount);
        for (int i = 0; i < kPoseKeypointCount; ++i) {
            if (main.keypointScores[i] >= 0.25f) {
                result->poseKeypoints.append(QPointF(main.keypoints[i].x, main.keypoints[i].y));
            } else {
                result->poseKeypoints.append(QPointF(-1, -1));
            }
        }
        updateFallState(result, main, frame.rows);
    }

    Result infer(const cv::Mat &frame)
    {
        Result result;
        result.backend = QStringLiteral("rknn_cpp");
        inferPose(frame, &result);
        if (!faceModel.valid() || !clsModel.valid()) {
            result.backend = result.poseDetected
                    ? QStringLiteral("rknn_cpp_pose")
                    : QStringLiteral("rknn_not_loaded");
            return result;
        }

        float scale = 1.0f;
        cv::Mat faceInput = letterboxScrfd(frame, &scale);
        const auto faceOutputs = faceModel.inferUInt8(faceInput);
        std::vector<FaceBox> boxes = decodeFaces(faceOutputs, scale, frame.cols, frame.rows);
        result.faceCount = static_cast<int>(boxes.size());
        if (boxes.empty()) {
            return result;
        }

        const FaceBox main = largestFace(boxes);
        result.faceDetected = true;
        result.faceBox = QRect(QPoint(static_cast<int>(main.x1), static_cast<int>(main.y1)),
                               QPoint(static_cast<int>(main.x2), static_cast<int>(main.y2)));
        if (main.hasLandmarks) {
            result.faceLandmarks.reserve(5);
            QStringList landmarkLog;
            for (const cv::Point2f &point : main.landmarks) {
                result.faceLandmarks.append(QPointF(point.x, point.y));
                landmarkLog << QStringLiteral("(%1,%2)")
                        .arg(QString::number(point.x, 'f', 1),
                             QString::number(point.y, 'f', 1));
            }
            if (rknnLogLandmarksEnabled()) {
                qInfo().noquote() << "[RKNN][face] landmarks=" << landmarkLog.join(QStringLiteral(" "));
            }
        }
        result.faceEmbedding = extractFaceEmbedding(frame, main);
        if (!result.faceEmbedding.isEmpty()) {
            result.backend = result.poseDetected
                    ? QStringLiteral("rknn_cpp+arcface+pose")
                    : QStringLiteral("rknn_cpp+arcface");
        } else if (result.poseDetected) {
            result.backend = QStringLiteral("rknn_cpp+pose");
        }

        const float bw = main.x2 - main.x1;
        const float bh = main.y2 - main.y1;
        const int padX = static_cast<int>(bw * 0.18f);
        const int padY = static_cast<int>(bh * 0.18f);
        const int x1 = std::max(0, static_cast<int>(main.x1) - padX);
        const int y1 = std::max(0, static_cast<int>(main.y1) - padY);
        const int x2 = std::min(frame.cols - 1, static_cast<int>(main.x2) + padX);
        const int y2 = std::min(frame.rows - 1, static_cast<int>(main.y2) + padY);
        if (x2 <= x1 || y2 <= y1) {
            return result;
        }

        cv::Mat roi = frame(cv::Rect(x1, y1, x2 - x1, y2 - y1)).clone();
        cv::resize(roi, roi, cv::Size(kClsInputSize, kClsInputSize));
        cv::cvtColor(roi, roi, cv::COLOR_BGR2RGB);
        const auto clsOutputs = clsModel.inferUInt8(roi);
        if (clsOutputs.empty() || clsOutputs[0].empty()) {
            return result;
        }

        std::vector<float> probs;
        const std::vector<float> &raw = clsOutputs[0];
        const float sum = std::accumulate(raw.begin(), raw.end(), 0.0f);
        const auto minmax = std::minmax_element(raw.begin(), raw.end());
        if (std::abs(sum - 1.0f) < 1e-3f && *minmax.first >= 0.0f) {
            probs = raw;
        } else {
            probs = softmax(raw.data(), static_cast<int>(raw.size()));
        }

        static const QStringList labels = {
            QStringLiteral("angry"), QStringLiteral("disgust"), QStringLiteral("fear"),
            QStringLiteral("happy"), QStringLiteral("neutral"), QStringLiteral("sad"),
            QStringLiteral("surprise")
        };
        const int cls = static_cast<int>(std::distance(probs.begin(), std::max_element(probs.begin(), probs.end())));
        const QString rawLabel = labels.value(cls, QStringLiteral("unknown"));
        result.emotion = rawLabel == QStringLiteral("unknown") ? rawLabel : mapEmotionToProject(rawLabel);
        result.confidence = cls >= 0 && cls < static_cast<int>(probs.size()) ? probs[cls] : 0.0;
        return result;
    }
#endif
};

VisionCameraService::VisionCameraService(QObject *parent)
    : QObject(parent),
      m_frameSequence(0),
      m_running(false),
      m_statusText(QStringLiteral("vision camera idle")),
      m_inferTick(0),
      m_impl(new Impl)
{
    qRegisterMetaType<VisionCameraService::Result>("VisionCameraService::Result");
    connect(&m_grabTimer, &QTimer::timeout, this, &VisionCameraService::grabFrame);
}

VisionCameraService::~VisionCameraService()
{
    stop();
    delete m_impl;
}

QImage VisionCameraService::currentFrame() const
{
    QMutexLocker locker(&m_mutex);
    return m_frame.copy();
}

QImage VisionCameraService::currentRawFrame() const
{
    QMutexLocker locker(&m_mutex);
    return m_rawFrame.copy();
}

int VisionCameraService::frameSequence() const
{
    QMutexLocker locker(&m_mutex);
    return m_frameSequence;
}

bool VisionCameraService::running() const { return m_running; }
QString VisionCameraService::statusText() const { return m_statusText; }
VisionCameraService::Result VisionCameraService::lastResult() const
{
    QMutexLocker locker(&m_mutex);
    return m_lastResult;
}

void VisionCameraService::start(const QString &deviceId)
{
    stop();
    m_deviceId = deviceId;
    m_inferTick = 0;

#ifdef RKNN_VISION
    if (!m_impl->loadModels()) {
        setStatus(QStringLiteral("RKNN model load failed"));
    }
    if (!m_impl->openCamera(deviceId)) {
        setStatus(QStringLiteral("failed to open %1").arg(deviceId));
        return;
    }
    m_running = true;
    setStatus(QStringLiteral("%1 C++ RKNN preview").arg(deviceId));
    m_grabTimer.start(33);
#else
    m_running = false;
    setStatus(QStringLiteral("rknn_vision not enabled at build time"));
#endif
}

void VisionCameraService::stop()
{
    m_grabTimer.stop();
#ifdef RKNN_VISION
    if (m_impl->cap.isOpened()) {
        m_impl->cap.release();
    }
#endif
    if (m_running) {
        m_running = false;
        setStatus(QStringLiteral("vision camera stopped"));
    }
}

void VisionCameraService::grabFrame()
{
#ifdef RKNN_VISION
    cv::Mat frame;
    if (!m_impl->cap.read(frame) || frame.empty()) {
        setStatus(QStringLiteral("failed to read %1").arg(m_deviceId));
        return;
    }

    cv::Mat rawRgb;
    cv::cvtColor(frame, rawRgb, cv::COLOR_BGR2RGB);
    QImage rawImage(rawRgb.data,
                    rawRgb.cols,
                    rawRgb.rows,
                    static_cast<int>(rawRgb.step),
                    QImage::Format_RGB888);

    ++m_inferTick;
    int inferEvery = QString::fromLocal8Bit(qgetenv("RKNN_INFER_EVERY")).toInt();
    if (inferEvery <= 0) {
        inferEvery = 5;
    }
    if (m_inferTick % inferEvery == 0) {
        publishResultIfChanged(m_impl->infer(frame));
    }

    if (m_lastResult.faceDetected && !m_lastResult.faceBox.isNull()) {
        const QRect box = m_lastResult.faceBox;
        cv::rectangle(frame,
                      cv::Rect(box.x(), box.y(), box.width(), box.height()),
                      cv::Scalar(0, 255, 0),
                      2);
        const std::string label = QStringLiteral("%1 %2%")
                .arg(m_lastResult.emotion)
                .arg(qRound(m_lastResult.confidence * 100.0))
                .toStdString();
        cv::putText(frame, label, cv::Point(box.x(), std::max(24, box.y() - 8)),
                    cv::FONT_HERSHEY_SIMPLEX, 0.7, cv::Scalar(0, 255, 0), 2);
        for (const QPointF &point : m_lastResult.faceLandmarks) {
            cv::circle(frame,
                       cv::Point(qRound(point.x()), qRound(point.y())),
                       3,
                       cv::Scalar(0, 0, 255),
                       -1);
        }
    }

    if (m_lastResult.poseDetected && !m_lastResult.poseBox.isNull()) {
        const QRect box = m_lastResult.poseBox;
        const cv::Scalar poseColor = m_lastResult.fallConfirmed
                ? cv::Scalar(0, 0, 255)
                : (m_lastResult.fallSuspected ? cv::Scalar(0, 165, 255) : cv::Scalar(255, 180, 0));
        cv::rectangle(frame,
                      cv::Rect(box.x(), box.y(), box.width(), box.height()),
                      poseColor,
                      2);

        const std::string poseLabel = QStringLiteral("pose:%1 fall:%2%")
                .arg(m_lastResult.poseState)
                .arg(qRound(m_lastResult.fallConfidence * 100.0))
                .toStdString();
        cv::putText(frame,
                    poseLabel,
                    cv::Point(box.x(), std::max(24, box.y() - 8)),
                    cv::FONT_HERSHEY_SIMPLEX,
                    0.6,
                    poseColor,
                    2);

        static const int skeleton[][2] = {
            {5, 6}, {5, 7}, {7, 9}, {6, 8}, {8, 10},
            {5, 11}, {6, 12}, {11, 12}, {11, 13}, {13, 15},
            {12, 14}, {14, 16}, {0, 1}, {0, 2}, {1, 3}, {2, 4}
        };
        auto validPoint = [](const QPointF &point) {
            return point.x() >= 0.0 && point.y() >= 0.0;
        };
        for (const auto &pair : skeleton) {
            if (pair[0] >= m_lastResult.poseKeypoints.size()
                    || pair[1] >= m_lastResult.poseKeypoints.size()) {
                continue;
            }
            const QPointF a = m_lastResult.poseKeypoints.at(pair[0]);
            const QPointF b = m_lastResult.poseKeypoints.at(pair[1]);
            if (!validPoint(a) || !validPoint(b)) {
                continue;
            }
            cv::line(frame,
                     cv::Point(qRound(a.x()), qRound(a.y())),
                     cv::Point(qRound(b.x()), qRound(b.y())),
                     poseColor,
                     2);
        }
        for (const QPointF &point : m_lastResult.poseKeypoints) {
            if (!validPoint(point)) {
                continue;
            }
            cv::circle(frame,
                       cv::Point(qRound(point.x()), qRound(point.y())),
                       3,
                       cv::Scalar(255, 0, 255),
                       -1);
        }
    }

    cv::cvtColor(frame, frame, cv::COLOR_BGR2RGB);
    QImage image(frame.data, frame.cols, frame.rows, static_cast<int>(frame.step), QImage::Format_RGB888);
    {
        QMutexLocker locker(&m_mutex);
        m_rawFrame = rawImage.copy();
        m_frame = image.copy();
        ++m_frameSequence;
    }
    emit frameChanged();
#endif
}

void VisionCameraService::setStatus(const QString &status)
{
    if (m_statusText == status) {
        return;
    }
    m_statusText = status;
    emit statusChanged();
}

void VisionCameraService::publishResultIfChanged(const Result &result)
{
    {
        QMutexLocker locker(&m_mutex);
        m_lastResult = result;
    }
    emit resultChanged(result);
}
