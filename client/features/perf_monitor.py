# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""实时性能监控：定时采样设备 CPU / 内存占用，供曲线展示。"""

import re
import threading
import time
from collections import deque

from ..core.hdc_executor import HdcExecutor
from ..core.logger import get_logger

LOG = get_logger("perf")

HISTORY = 60


class _DeviceSampler:
    def __init__(self, sn: str, hdc_path: str):
        self.sn = sn
        self.hdc_path = hdc_path
        self.cpu = deque(maxlen=HISTORY)
        self.mem = deque(maxlen=HISTORY)
        self.last_cpu = (0, 0)  # (busy, total)

    def _shell(self, command: str) -> str:
        return HdcExecutor(self.hdc_path, sn=self.sn).shell(command, timeout=8).stdout

    def sample(self):
        stat = self._shell("head -1 /proc/stat")
        match = re.match(r"cpu\s+(.*)", stat.strip())
        if match:
            values = [int(v) for v in match.group(1).split()[:8] if v.isdigit()]
            if len(values) >= 4:
                idle = values[3] + (values[4] if len(values) > 4 else 0)
                total = sum(values)
                busy = total - idle
                last_busy, last_total = self.last_cpu
                if last_total and total > last_total:
                    percent = (busy - last_busy) * 100.0 / (total - last_total)
                    self.cpu.append(max(0.0, min(100.0, percent)))
                self.last_cpu = (busy, total)
        meminfo = self._shell("cat /proc/meminfo")
        values = {}
        for line in meminfo.splitlines():
            item = re.match(r"(\w+):\s+(\d+)", line)
            if item:
                values[item.group(1)] = int(item.group(2))
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", values.get("MemFree", 0))
        if total:
            self.mem.append((total - available) * 100.0 / total)


class PerfMonitor:
    """按固定间隔采集所有受关注设备的性能数据。"""

    def __init__(self, hdc_path: str = None, interval: float = 1.0):
        self.hdc_path = hdc_path
        self.interval = interval
        self._samples = {}
        self._lock = threading.Lock()
        self._thread = None
        self._stop = threading.Event()

    def watch(self, sn: str):
        with self._lock:
            if sn not in self._samples:
                self._samples[sn] = _DeviceSampler(sn, self.hdc_path)

    def unwatch(self, sn: str):
        with self._lock:
            self._samples.pop(sn, None)

    def start(self):
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread = None

    def _loop(self):
        while not self._stop.is_set():
            with self._lock:
                samplers = list(self._samples.values())
            for sampler in samplers:
                try:
                    sampler.sample()
                except Exception as exc:
                    LOG.debug("性能采样失败 %s: %s", sampler.sn, exc)
            time.sleep(self.interval)

    def series(self, sn: str):
        with self._lock:
            sampler = self._samples.get(sn)
            if sampler is None:
                return [], []
            return list(sampler.cpu), list(sampler.mem)

    def latest(self, sn: str):
        cpu, mem = self.series(sn)
        return (cpu[-1] if cpu else 0.0, mem[-1] if mem else 0.0)
