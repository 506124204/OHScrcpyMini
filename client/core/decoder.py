# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""视频解码：PyAV H.264 与 Pillow JPEG。"""

import io

from PIL import Image

from .logger import get_logger

LOG = get_logger("decoder")


class H264Decoder:
    """基于 PyAV 的 H.264 解码器，连续失败时自动重建。"""

    def __init__(self):
        self._context = None
        self._failures = 0

    def _create(self):
        import av

        context = av.CodecContext.create("h264", "r")
        context.thread_type = "AUTO"
        return context

    def reset(self) -> None:
        self._context = None

    def decode(self, data: bytes):
        if self._context is None:
            try:
                self._context = self._create()
            except Exception as exc:
                LOG.error("创建 H.264 解码器失败: %s", exc)
                return []

        try:
            import av

            packet = av.Packet(data)
            frames = self._context.decode(packet)
        except Exception as exc:
            self._failures += 1
            LOG.debug("解码失败(%s): %s", self._failures, exc)
            if self._failures >= 3:
                self._failures = 0
                self.reset()
            return []

        self._failures = 0
        images = []
        for frame in frames:
            try:
                images.append(frame.to_image())
            except Exception:
                continue
        return images


def decode_jpeg(data: bytes):
    try:
        with Image.open(io.BytesIO(data)) as image:
            return image.convert("RGB")
    except Exception as exc:
        LOG.debug("JPEG 解码失败: %s", exc)
        return None
