# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""录屏：把渲染帧重新编码为 MP4（H.264），可选 PCM 音频轨。"""

import os
import queue
import threading
import time

from ..core.logger import get_logger

LOG = get_logger("recorder")


class Recorder:
    def __init__(self):
        self.active = False
        self.path = ""
        self._queue = queue.Queue(maxsize=8)
        self._thread = None
        self._stop_event = threading.Event()
        self._start_time = 0.0
        self._audio_pcm = []
        self._audio_rate = 48000
        self._audio_channels = 2
        self._with_audio = False

    def start(self, path: str, fps: int = 15, with_audio: bool = False,
              audio_rate: int = 48000, audio_channels: int = 2) -> bool:
        if self.active:
            return False
        try:
            import av  # noqa: F401
        except ImportError:
            LOG.error("缺少 PyAV，无法录屏")
            return False

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.path = path
        self._fps = max(5, min(30, fps))
        self._with_audio = with_audio
        self._audio_rate = audio_rate
        self._audio_channels = audio_channels
        self._audio_pcm = []
        self._stop_event.clear()
        self._start_time = time.time()
        self.active = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def push_image(self, image) -> None:
        if not self.active or image is None:
            return
        try:
            self._queue.put_nowait(image)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(image)
            except queue.Empty:
                pass

    def push_pcm(self, data: bytes) -> None:
        if not self.active or not self._with_audio:
            return
        self._audio_pcm.append(data)
        if len(self._audio_pcm) > 200:
            self._audio_pcm.pop(0)

    def stop(self) -> None:
        if not self.active:
            return
        self.active = False
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self._thread = None

    @property
    def duration(self) -> float:
        return time.time() - self._start_time if self.active else 0.0

    @property
    def size_bytes(self) -> int:
        try:
            return os.path.getsize(self.path)
        except OSError:
            return 0

    def _run(self) -> None:
        try:
            import av
        except ImportError:
            return

        container = av.open(self.path, mode="w")
        video_stream = None
        audio_stream = None
        try:
            width = height = 0
            while video_stream is None and not self._stop_event.is_set():
                try:
                    image = self._queue.get(timeout=1.0)
                except queue.Empty:
                    continue
                width, height = image.size
                video_stream = container.add_stream("libx264", rate=self._fps)
                video_stream.width = width
                video_stream.height = height
                video_stream.pix_fmt = "yuv420p"
                video_stream.bit_rate = 4_000_000
                self._encode_image(container, video_stream, image)

            if self._with_audio and video_stream is not None:
                audio_stream = container.add_stream("aac", rate=self._audio_rate)
                audio_stream.layout = "stereo" if self._audio_channels == 2 else "mono"

            while not self._stop_event.is_set() or not self._queue.empty():
                try:
                    image = self._queue.get(timeout=0.2)
                except queue.Empty:
                    image = None
                if image is not None:
                    self._encode_image(container, video_stream, image)
                self._flush_audio(container, audio_stream)
        finally:
            try:
                if video_stream is not None:
                    for packet in video_stream.encode():
                        container.mux(packet)
                if audio_stream is not None:
                    for packet in audio_stream.encode():
                        container.mux(packet)
            finally:
                container.close()
                LOG.info("录屏结束: %s (%d 字节)", self.path, self.size_bytes)

    def _encode_image(self, container, stream, image) -> None:
        import av

        if stream is None:
            return
        try:
            frame = av.VideoFrame.from_image(image.convert("RGB"))
            frame = frame.reformat(format="yuv420p")
            for packet in stream.encode(frame):
                container.mux(packet)
        except Exception as exc:
            LOG.debug("视频编码失败: %s", exc)

    def _flush_audio(self, container, stream) -> None:
        if stream is None or not self._audio_pcm:
            return
        import av
        import numpy as np

        chunks = self._audio_pcm
        self._audio_pcm = []
        data = b"".join(chunks)
        try:
            samples = np.frombuffer(data, dtype=np.int16).reshape(-1, self._audio_channels)
            frame = av.AudioFrame.from_ndarray(
                samples.reshape(1, -1), format="s16", layout="stereo")
            frame.sample_rate = self._audio_rate
            for packet in stream.encode(frame):
                container.mux(packet)
        except Exception as exc:
            LOG.debug("音频编码失败: %s", exc)
