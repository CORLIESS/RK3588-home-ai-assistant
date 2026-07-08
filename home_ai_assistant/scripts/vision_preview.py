import argparse
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import cv2

from services.camera_rtsp_service import CameraRTSPService
from services.vision_service import VisionService


def parse_args():
    parser = argparse.ArgumentParser(description="RK3588 桌面实时预览海康 RTSP 摄像头")
    parser.add_argument("--window", default="RK3588 Vision Preview", help="预览窗口名称")
    parser.add_argument("--scale", type=float, default=1.0, help="显示缩放比例")
    parser.add_argument("--interval", type=float, default=0.0, help="每帧间隔秒数")
    return parser.parse_args()


def draw_overlay(frame, state, fps):
    person = state["person"]
    pose = state["pose"]

    lines = [
        f"RTSP: {frame.shape[1]}x{frame.shape[0]}  FPS: {fps:.1f}",
        f"person_detected: {person['person_detected']}  count: {person['count']}",
        f"pose: {pose['pose']}  fall_suspected: {pose['fall_suspected']}",
        "Press ESC or q to exit",
    ]

    x, y = 16, 28
    for line in lines:
        cv2.putText(frame, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(frame, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (80, 255, 80), 2, cv2.LINE_AA)
        y += 30


def main():
    args = parse_args()
    camera = CameraRTSPService()
    vision = VisionService()
    frame_count = 0
    started_at = time.time()

    try:
        with camera:
            print(f"摄像头已连接：{camera._safe_url()}")
            while True:
                camera_frame = camera.read()
                state = vision.analyze_frame(camera_frame)
                frame = camera_frame.frame.copy()

                frame_count += 1
                elapsed = max(time.time() - started_at, 0.001)
                fps = frame_count / elapsed
                draw_overlay(frame, state, fps)

                if args.scale != 1.0:
                    frame = cv2.resize(frame, None, fx=args.scale, fy=args.scale)

                cv2.imshow(args.window, frame)
                key = cv2.waitKey(1) & 0xFF
                if key in {27, ord("q")}:
                    break

                if args.interval > 0:
                    time.sleep(args.interval)
    finally:
        camera.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
