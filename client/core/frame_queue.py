# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""有界帧队列：丢旧保新。"""

import threading


class FrameQueue:
    def __init__(self, maxsize: int = 3):
        self.maxsize = maxsize
        self._items = []
        self._lock = threading.Lock()

    def put(self, item) -> None:
        with self._lock:
            if len(self._items) >= self.maxsize:
                self._items.pop(0)
            self._items.append(item)

    def get_latest(self):
        with self._lock:
            if not self._items:
                return None
            latest = self._items[-1]
            self._items.clear()
            return latest

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)
