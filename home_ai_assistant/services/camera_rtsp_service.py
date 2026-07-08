import os
import time
from dataclasses import dataclass
from urllib.parse import quote

os.environ.setdefault(
    "OPENCV_FFMPEG_CAPTURE_OPTIONS",
    f"rtsp_transport;{os.getenv('CAMERA_RTSP_TRANSPORT', 'tcp')}|"
    f"stimeout;{os.getenv('CAMERA_OPEN_TIMEOUT_US', '8000000')}",
)

import cv2


@dataclass
class CameraFrame:
    frame: object
    width: int
    height: int
    timestamp: float


class CameraRTSPService:
    def __init__(
        self,
        url=None,
        host=None,
        username=None,
        password=None,
        channel=None,
        rtsp_transport=None,
        open_timeout_us=None,
    ):
        self.url = url or os.getenv("CAMERA_RTSP_URL") or self._build_hikvision_url(
            host=host or os.getenv("CAMERA_HOST"),
            username=username or os.getenv("CAMERA_USER", "admin"),
            password=password or os.getenv("CAMERA_PASSWORD"),
            channel=channel or os.getenv("CAMERA_CHANNEL", "102"),
        )
        self.rtsp_transport = rtsp_transport or os.getenv("CAMERA_RTSP_TRANSPORT", "tcp")
        self.open_timeout_us = int(open_timeout_us or os.getenv("CAMERA_OPEN_TIMEOUT_US", "8000000"))
        self.cap = None

    def _build_hikvision_url(self, host, username, password, channel):
        if not host or not password:
            raise ValueError(
                "缺少摄像头配置。请设置 CAMERA_HOST、CAMERA_USER、CAMERA_PASSWORD，"
                "或直接设置 CAMERA_RTSP_URL。"
            )

        safe_user = quote(username, safe="")
        safe_password = quote(password, safe="")
        return f"rtsp://{safe_user}:{safe_password}@{host}:554/Streaming/Channels/{channel}"

    def open(self):
        if self.cap is not None:
            return

        if self.rtsp_transport:
            options = f"rtsp_transport;{self.rtsp_transport}|stimeout;{self.open_timeout_us}"
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = options

        self.cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not self.cap.isOpened():
            self.cap.release()
            self.cap = None
            raise RuntimeError(f"无法打开 RTSP 视频流：{self._safe_url()}")

    def read(self):
        self.open()
        ok, frame = self.cap.read()
        if not ok or frame is None:
            raise RuntimeError("读取摄像头画面失败，请检查 RTSP 地址、账号密码和子码流编码。")

        height, width = frame.shape[:2]
        return CameraFrame(frame=frame, width=width, height=height, timestamp=time.time())

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def _safe_url(self):
        if "@" not in self.url:
            return self.url
        prefix, suffix = self.url.split("@", 1)
        scheme = prefix.split("://", 1)[0]
        return f"{scheme}://***:***@{suffix}"

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
