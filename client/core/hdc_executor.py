# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""hdc 命令封装：统一超时、设备选择与错误识别。"""

import os
import subprocess
import sys
from dataclasses import dataclass

from .logger import get_logger

LOG = get_logger("hdc")

_CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_ERROR_MARKERS = ("[Fail]", "[F]", "error:", "Error opening file", "Command not found")


@dataclass
class HdcResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        if self.returncode != 0:
            return False
        text = self.stdout + self.stderr
        return not any(marker in text for marker in _ERROR_MARKERS)


def default_hdc_path() -> str:
    base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates = [
        os.path.join(base, "tools", "hdc", "hdc.exe"),
        os.path.join(base, "tools", "hdc", "Windows", "x64", "hdc.exe"),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return "hdc"


class HdcExecutor:
    def __init__(self, hdc_path: str = None, sn: str = None, timeout: float = 10.0):
        self.hdc_path = hdc_path or default_hdc_path()
        self.sn = sn
        self.timeout = timeout

    def execute(self, args, need_sn: bool = True, timeout: float = None) -> HdcResult:
        command = [self.hdc_path]
        if need_sn and self.sn:
            command += ["-t", self.sn]
        command += list(args)
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                timeout=timeout or self.timeout,
                creationflags=_CREATE_NO_WINDOW,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            return HdcResult(completed.returncode, completed.stdout or "", completed.stderr or "")
        except subprocess.TimeoutExpired:
            LOG.warning("hdc 命令超时: %s", " ".join(command))
            return HdcResult(-1, "", "timeout")
        except OSError as exc:
            LOG.error("hdc 命令失败: %s (%s)", " ".join(command), exc)
            return HdcResult(-1, "", str(exc))

    def shell(self, command: str, timeout: float = None) -> HdcResult:
        return self.execute(["shell", command], timeout=timeout)

    def check_file_exists(self, remote_path: str) -> bool:
        result = self.shell(f"ls -l {remote_path}")
        if not result.ok:
            return False
        return "No such file" not in result.stdout and remote_path in result.stdout

    def is_ready(self, timeout: float = 3.0) -> bool:
        result = self.shell("echo ready", timeout=timeout)
        return result.ok and "ready" in result.stdout
