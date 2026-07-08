import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import cv2

from services.mqtt_service import MQTTService
from services.vision_service import VisionService


@dataclass
class CameraFrame:
    frame: object
    width: int
    height: int
    timestamp: float


def parse_args():
    parser = argparse.ArgumentParser(description="RK3588 USB camera preview and vision test")
    parser.add_argument("--device", default=None, help="USB camera device, for example /dev/video21")
    parser.add_argument("--index", type=int, default=None, help="USB camera index, for example 0")
    parser.add_argument("--width", type=int, default=640, help="capture width")
    parser.add_argument("--height", type=int, default=480, help="capture height")
    parser.add_argument("--fps", type=int, default=30, help="capture fps")
    parser.add_argument("--window", default="RK3588 USB Camera Preview", help="preview window title")
    parser.add_argument("--scale", type=float, default=1.0, help="display scale")
    parser.add_argument("--snapshot-dir", default=None, help="write latest.jpg continuously")
    parser.add_argument("--snapshot-overlay", action="store_true", help="draw overlay text into latest.jpg")
    parser.add_argument("--no-window", action="store_true", help="do not open OpenCV window")
    parser.add_argument("--jpeg-quality", type=int, default=82, help="latest.jpg jpeg quality")
    parser.add_argument("--mqtt", action="store_true", help="publish vision state to MQTT")
    parser.add_argument("--infer-every-n", type=int, default=5, help="run vision inference every N frames")
    parser.add_argument("--publish-interval", type=float, default=1.0, help="minimum MQTT publish interval seconds")
    parser.add_argument("--log-interval", type=float, default=2.0, help="minimum console log interval seconds")
    return parser.parse_args()


def draw_overlay(frame, state, fps, source):
    person = state["person"]
    pose = state["pose"]
    emotion = state.get("emotion", {})

    lines = [
        f"USB Camera: {source}  {frame.shape[1]}x{frame.shape[0]}  FPS: {fps:.1f}",
        f"person_detected: {person['person_detected']}  count: {person['count']}",
        "face: "
        f"{emotion.get('face_detected', False)}  "
        f"emotion: {emotion.get('emotion', 'unknown')}  "
        f"conf: {emotion.get('confidence', 0.0):.2f}  "
        f"backend: {emotion.get('backend', 'none')}",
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
    source = args.device if args.device else (args.index if args.index is not None else 0)
    cap = cv2.VideoCapture(source, cv2.CAP_V4L2)

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_FPS, args.fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    if not cap.isOpened():
        raise RuntimeError(f"Failed to open USB camera: {source}")

    mqtt = MQTTService() if args.mqtt else None
    vision = VisionService(mqtt_service=mqtt, source="usb_camera")
    frame_count = 0
    started_at = time.time()
    last_state = None
    last_publish_at = 0.0
    last_log_at = 0.0
    snapshot_path = None
    snapshot_tmp_path = None

    if args.snapshot_dir:
        snapshot_dir = Path(args.snapshot_dir)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = snapshot_dir / "latest.jpg"
        snapshot_tmp_path = snapshot_dir / "latest.tmp.jpg"

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                raise RuntimeError("Failed to read USB camera frame. Please check /dev/video*.")

            camera_frame = CameraFrame(
                frame=frame,
                width=frame.shape[1],
                height=frame.shape[0],
                timestamp=time.time(),
            )
            frame_count += 1
            should_infer = last_state is None or frame_count % max(args.infer_every_n, 1) == 0
            if should_infer:
                last_state = vision.analyze_frame(camera_frame)

            state = last_state
            now = time.time()
            if args.mqtt and now - last_publish_at >= max(args.publish_interval, 0.1):
                vision.publish_state(state)
                last_publish_at = now

            if now - last_log_at >= max(args.log_interval, 0.2):
                emotion = state.get("emotion", {})
                print(
                    "vision "
                    f"fps={frame_count / max(now - started_at, 0.001):.1f} "
                    f"face={emotion.get('face_detected', False)} "
                    f"emotion={emotion.get('emotion', 'unknown')} "
                    f"conf={emotion.get('confidence', 0.0):.2f} "
                    f"backend={emotion.get('backend', 'none')}",
                    flush=True,
                )
                last_log_at = now

            elapsed = max(time.time() - started_at, 0.001)
            display = None
            if not args.no_window or snapshot_path is not None:
                display = frame.copy()
                if not args.no_window or args.snapshot_overlay:
                    draw_overlay(display, state, frame_count / elapsed, source)
                if args.scale != 1.0:
                    display = cv2.resize(display, None, fx=args.scale, fy=args.scale)

            if snapshot_path is not None and snapshot_tmp_path is not None:
                ok = cv2.imwrite(
                    str(snapshot_tmp_path),
                    display,
                    [int(cv2.IMWRITE_JPEG_QUALITY), args.jpeg_quality],
                )
                if ok:
                    snapshot_tmp_path.replace(snapshot_path)

            if not args.no_window:
                cv2.imshow(args.window, display)
                key = cv2.waitKey(1) & 0xFF
                if key in {27, ord("q")}:
                    break
            else:
                time.sleep(max(1.0 / max(args.fps, 1), 0.01))
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
