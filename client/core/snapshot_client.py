# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""本地截图降级：通过 hdc 单次 shell 取帧（服务端截图不可用时使用）。"""

import base64
import io
import os
import tempfile
import threading
import time

from . import constants as C
from .decoder import decode_jpeg
from .device_manager import DeviceManager
from .logger import get_logger

LOG = get_logger("snapshot")

_BEGIN = "===MINI_BEGIN==="
_END = "===MINI_END==="


class SnapshotClient(threading.Thread):
    def __init__(self, sn: str, device_manager: DeviceManager, on_frame, interval: float = 0.05,
                 on_lost=None):
        super().__init__(daemon=True)
        self.sn = sn
        self.manager = device_manager
        self.on_frame = on_frame
        self.on_lost = on_lost
        self.interval = interval
        self._stop_event = threading.Event()
        self.frame_count = 0
        suffix = sn[-6:] if len(sn) > 6 else sn
        self._remote_path = f"{C.DEVICE_WORK_DIR}/snap_{suffix}.jpeg"

    def stop(self) -> None:
        self._stop_event.set()

    def _device_present(self) -> bool:
        """本地截图不依赖长连接，只能通过 hdc 设备列表判断是否仍在线。"""
        try:
            return any(device.sn == self.sn for device in self.manager.discover_devices())
        except Exception:
            return True  # 查询失败时不做断开判定，避免误伤

    def _capture_once(self):
        command = (f"mkdir -p {C.DEVICE_WORK_DIR}; "
                   f"snapshot_display -f {self._remote_path} -w 1280 -h 720 >/dev/null 2>&1; "
                   f"echo {_BEGIN}; base64 {self._remote_path}; echo {_END}")
        output = self.manager.shell(self.sn, command, timeout=12)
        if _BEGIN not in output or _END not in output:
            return None
        payload = output.split(_BEGIN, 1)[1].split(_END, 1)[0]
        try:
            data = base64.b64decode("".join(payload.split()))
        except Exception:
            return None
        if not data or data[:2] != b"\xff\xd8":
            return None
        return decode_jpeg(data)

    def run(self) -> None:
        last_check = time.time()
        while not self._stop_event.is_set():
            start = time.time()
            try:
                image = self._capture_once()
                if image is not None:
                    self.frame_count += 1
                    if self.on_frame:
                        self.on_frame(image)
            except Exception as exc:
                LOG.debug("截图失败: %s", exc)

            if self.on_lost is not None and time.time() - last_check >= 5:
                last_check = time.time()
                if not self._device_present():
                    LOG.warning("%s 设备已断开，停止本地截图", self.sn)
                    self.on_lost()
                    return

            elapsed = time.time() - start
            if elapsed < self.interval:
                time.sleep(self.interval - elapsed)
