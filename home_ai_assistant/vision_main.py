import os
import time

from services.camera_ffmpeg_service import CameraFFmpegService
from services.camera_rtsp_service import CameraRTSPService
from services.mqtt_service import MQTTService
from services.vision_service import VisionService


def main():
    interval = float(os.getenv("VISION_INTERVAL_SECONDS", "1.0"))
    mqtt_enabled = os.getenv("VISION_MQTT_ENABLED", "1") not in {"0", "false", "False"}
    camera_backend = os.getenv("CAMERA_BACKEND", "opencv").lower()
    mqtt = MQTTService() if mqtt_enabled else None
    vision = VisionService(mqtt_service=mqtt)
    if camera_backend == "ffmpeg":
        camera = CameraFFmpegService()
    else:
        camera = CameraRTSPService()

    print("RK3588 视觉分支 F - 海康 RTSP 摄像头匹配")
    print(f"摄像头后端：{camera_backend}")
    if mqtt_enabled:
        print("MQTT 上报：启用")
    else:
        print("MQTT 上报：关闭，仅测试摄像头读帧")
    print("按 Ctrl+C 退出")

    try:
        with camera:
            print(f"摄像头已连接：{camera._safe_url()}")
            while True:
                frame = camera.read()
                state = vision.analyze_frame(frame)
                vision.publish_state(state)
                print(
                    "视觉状态已上报："
                    f"{frame.width}x{frame.height}, "
                    f"person_detected={state['person']['person_detected']}"
                )
                time.sleep(interval)
    except KeyboardInterrupt:
        print("视觉服务已退出")
    finally:
        camera.release()


if __name__ == "__main__":
    main()
