# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""剪贴板同步：PC 与设备双向（设备不支持时降级为仅发送）。

说明：tkinter 的剪贴板接口只能在主线程调用，因此本类不再自行起线程，
由 UI 层以固定间隔调用 poll()。
"""

from ..core import constants as C
from ..core.logger import get_logger
from ..core.protocol import crc32_text

LOG = get_logger("clipboard")


class ClipboardSync:
    def __init__(self, send_callback, fallback_callback=None,
                 get_local=None, set_local=None):
        self.send_callback = send_callback            # 发送 CLIPBOARD 包
        self.fallback_callback = fallback_callback    # 设备不支持时注入文本
        self.get_local = get_local                    # 读取本地剪贴板（主线程）
        self.set_local = set_local                    # 写入本地剪贴板（主线程）
        self.enabled = False
        self.device_supported = True
        self._last_hash = 0
        self._last_text = ""
        self.sent_count = 0
        self.received_count = 0

    def start(self) -> None:
        if self.enabled:
            return
        self.enabled = True
        self._last_text = self._read_local()
        self._last_hash = crc32_text(self._last_text) if self._last_text else 0

    def stop(self) -> None:
        self.enabled = False

    def mark_unavailable(self) -> None:
        self.device_supported = False

    def poll(self) -> None:
        """由 UI 主线程定时调用：检测本地剪贴板变化并下发。"""
        if not self.enabled or self.get_local is None:
            return
        text = self.get_local()
        if not text or text == self._last_text:
            return
        data = text.encode("utf-8")
        if len(data) > C.MAX_CLIPBOARD_BYTES:
            text = data[: C.MAX_CLIPBOARD_BYTES].decode("utf-8", errors="ignore")
        self._last_text = text
        self._last_hash = crc32_text(text)
        if self.device_supported:
            self.send_callback(text)
        elif self.fallback_callback is not None:
            self.fallback_callback(text)
        self.sent_count += 1

    def handle_remote(self, direction: int, hash_value: int, text: str) -> None:
        """设备 → PC：写入本地剪贴板，并记录 hash 防止回环。"""
        if direction != 1 or not text:
            return
        if hash_value == self._last_hash:
            return
        self._last_hash = hash_value
        self._last_text = text
        self.received_count += 1
        if self.set_local is not None:
            try:
                self.set_local(text)
            except Exception as exc:
                LOG.debug("写入本地剪贴板失败: %s", exc)

    def _read_local(self) -> str:
        if self.get_local is None:
            return ""
        try:
            return self.get_local() or ""
        except Exception:
            return ""
