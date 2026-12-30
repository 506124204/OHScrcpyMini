# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""音频播放：AAC（PyAV 解码）或 PCM 直通，sounddevice 输出。"""

import threading
from collections import deque

from .logger import get_logger

LOG = get_logger("audio")


class AudioPlayer:
    def __init__(self, sample_rate: int = 48000, channels: int = 2):
        self.sample_rate = sample_rate
        self.channels = channels
        self.enabled = False
        self._stream = None
        self._codec = None
        self._resampler = None
        self._lock = threading.Lock()
        self._queue = deque(maxlen=25)

    def start(self, codec: str = "aac", sample_rate: int = None, channels: int = None) -> bool:
        self.sample_rate = sample_rate or self.sample_rate
        self.channels = channels or self.channels
        try:
            import sounddevice as sd

            self._stream = sd.RawOutputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="int16",
                blocksize=0,
            )
            self._stream.start()
        except Exception as exc:
            LOG.warning("音频输出不可用: %s", exc)
            self._stream = None
            self.enabled = False
            return False

        self._queue.clear()
        if codec.startswith("aac"):
            try:
                import av

                self._codec = av.CodecContext.create("aac", "r")
                self._resampler = av.AudioResampler(format="s16", layout="stereo",
                                                    rate=self.sample_rate)
            except Exception as exc:
                LOG.warning("AAC 解码器不可用: %s", exc)
                self._codec = None
        else:
            self._codec = None

        self.enabled = True
        return True

    def push(self, data: bytes) -> None:
        if not self.enabled or self._stream is None:
            return
        if self._codec is None:
            self._write(data)
            return

        try:
            import av

            frames = self._codec.decode(av.Packet(data))
        except Exception:
            return
        for frame in frames:
            resampled = self._resampler.resample(frame)
            for item in resampled:
                try:
                    self._write(item.to_ndarray().tobytes())
                except Exception:
                    continue

    def _write(self, data: bytes) -> None:
        if not data:
            return
        try:
            self._stream.write(data)
        except Exception as exc:
            LOG.debug("音频写入失败: %s", exc)

    def stop(self) -> None:
        self.enabled = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self._codec = None
        self._resampler = None
