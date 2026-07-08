import os
import select
import subprocess
import time
from dataclasses import dataclass
from urllib.parse import quote


@dataclass
class CameraFrame:
    frame: bytes
    width: int
    height: int
    timestamp: float


class CameraFFmpegService:
    def __init__(
        self,
        url=None,
        host=None,
        username=None,
        password=None,
        channel=None,
        width=None,
        height=None,
        fps=None,
    ):
        self.url = url or os.getenv("CAMERA_RTSP_URL") or self._build_hikvision_url(
            host=host or os.getenv("CAMERA_HOST"),
            username=username or os.getenv("CAMERA_USER", "admin"),
            password=password or os.getenv("CAMERA_PASSWORD"),
            channel=channel or os.getenv("CAMERA_CHANNEL", "102"),
        )
        self.width = int(width or os.getenv("CAMERA_FRAME_WIDTH", "704"))
        self.height = int(height or os.getenv("CAMERA_FRAME_HEIGHT", "576"))
        self.fps = int(fps or os.getenv("CAMERA_FRAME_FPS", "10"))
        self.read_timeout = float(os.getenv("CAMERA_READ_TIMEOUT_SECONDS", "15"))
        self.process = None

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
        if self.process is not None:
            return

        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            os.getenv("CAMERA_FFMPEG_LOGLEVEL", "warning"),
            "-rtsp_transport",
            "tcp",
            "-fflags",
            "nobuffer",
            "-flags",
            "low_delay",
            "-analyzeduration",
            "1000000",
            "-probesize",
            "32768",
            "-i",
            self.url,
            "-an",
            "-vf",
            f"scale={self.width}:{self.height},fps={self.fps}",
            "-pix_fmt",
            "bgr24",
            "-f",
            "rawvideo",
            "-",
        ]
        self.process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def read(self):
        self.open()
        frame_size = self.width * self.height * 3
        chunks = []
        total = 0
        deadline = time.time() + self.read_timeout
        while total < frame_size:
            remaining = deadline - time.time()
            if remaining <= 0:
                stderr = self._read_stderr()
                raise RuntimeError(
                    "FFmpeg 读取首帧超时。"
                    f"已读取 {total}/{frame_size} 字节。"
                    f"FFmpeg 输出：{stderr}"
                )

            ready, _, _ = select.select([self.process.stdout], [], [], remaining)
            if not ready:
                continue

            chunk = self.process.stdout.read(frame_size - total)
            if not chunk:
                stderr = self._read_stderr()
                raise RuntimeError(f"FFmpeg 管道关闭，输出：{stderr}")

            chunks.append(chunk)
            total += len(chunk)

        data = b"".join(chunks)
        if len(data) != frame_size:
            stderr = self._read_stderr()
            raise RuntimeError(f"FFmpeg 读取摄像头画面失败：{stderr.strip()}")

        return CameraFrame(
            frame=data,
            width=self.width,
            height=self.height,
            timestamp=time.time(),
        )

    def release(self):
        if self.process is None:
            return

        self.process.terminate()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.process = None

    def _safe_url(self):
        if "@" not in self.url:
            return self.url
        prefix, suffix = self.url.split("@", 1)
        scheme = prefix.split("://", 1)[0]
        return f"{scheme}://***:***@{suffix}"

    def _read_stderr(self):
        if self.process is None or self.process.stderr is None:
            return ""

        ready, _, _ = select.select([self.process.stderr], [], [], 0)
        if not ready:
            return ""

        return self.process.stderr.read().decode(errors="replace").strip()

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
