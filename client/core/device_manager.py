# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""设备发现与设备级操作（hdc 封装之上）。"""

import os
import tempfile
import time
from dataclasses import dataclass

from . import constants as C
from .hdc_executor import HdcExecutor
from .logger import get_logger

LOG = get_logger("device")

# uitest uiInput keyEvent 支持的按键别名，其余直接传数字 keyCode
_KEY_NAMES = {1: "Home", 2: "Back", 18: "Power"}


@dataclass
class DeviceInfo:
    sn: str
    model: str = ""
    version: str = ""
    transport: str = ""
    status: str = ""

    @property
    def display_name(self) -> str:
        suffix = self.sn[-6:] if len(self.sn) > 6 else self.sn
        return f"{self.model or 'device'} [{suffix}]"


@dataclass
class AppInfo:
    bundle_name: str
    version: str = ""


class DeviceManager:
    def __init__(self, hdc_path: str = None):
        self.hdc_path = hdc_path
        self._screen_cache = {}

    # ---------- 发现 ----------
    def discover_devices(self) -> list:
        executor = HdcExecutor(self.hdc_path)
        result = executor.execute(["list", "targets", "-v"], need_sn=False, timeout=8)
        devices = []
        for line in result.stdout.splitlines():
            line = line.strip()
            if not line or "\t" not in line:
                continue
            parts = [p for p in line.split("\t") if p]
            if not parts:
                continue
            sn = parts[0]
            if sn.upper().startswith("COM") or sn.lower().startswith("emulator"):
                continue
            if len(parts) >= 3 and parts[1] == "UART":
                continue
            if len(parts) >= 3 and parts[2] != "Connected":
                continue
            transport = parts[1] if len(parts) >= 2 else ""
            devices.append(DeviceInfo(sn=sn, transport=transport, status="Connected"))
        for device in devices:
            device.model = self.get_property(device.sn, "const.product.model")
            device.version = self.get_property(device.sn, "const.ohos.fullname")
        return devices

    def get_property(self, sn: str, name: str) -> str:
        executor = HdcExecutor(self.hdc_path, sn=sn)
        result = executor.shell(f"param get {name}", timeout=6)
        if not result.ok:
            return ""
        return result.stdout.strip().splitlines()[0].strip() if result.stdout.strip() else ""

    def is_ready(self, sn: str) -> bool:
        return HdcExecutor(self.hdc_path, sn=sn).is_ready()

    # ---------- 端口转发 ----------
    def _drop_local_ruler(self, sn: str, local_port: int) -> None:
        executor = HdcExecutor(self.hdc_path, sn=sn)
        result = executor.execute(["fport", "ls"], timeout=6)
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[1] == f"tcp:{local_port}":
                executor.execute(["fport", "rm", parts[1], parts[2]], timeout=5)

    def setup_port_forwarding(self, sn: str, local_port: int, remote_port: int = C.DEVICE_PORT_H264) -> bool:
        executor = HdcExecutor(self.hdc_path, sn=sn)
        for attempt in range(3):
            if attempt == 0:
                self._drop_local_ruler(sn, local_port)
            result = executor.execute(["fport", f"tcp:{local_port}", f"tcp:{remote_port}"],
                                      timeout=8)
            if result.ok or "OK" in (result.stdout + result.stderr):
                return True
            LOG.debug("端口转发重试 %s/%s: %s", attempt + 1, local_port,
                      result.stdout or result.stderr)
            time.sleep(0.3)
        LOG.warning("端口转发失败 %s -> %s", local_port, remote_port)
        return False

    def remove_port_forwarding(self, sn: str, local_port: int, remote_port: int = None) -> None:
        executor = HdcExecutor(self.hdc_path, sn=sn)
        if remote_port is not None:
            result = executor.execute(["fport", "rm", f"tcp:{local_port}", f"tcp:{remote_port}"],
                                      timeout=5)
            if result.ok:
                return
        executor.execute(["fport", "rm", f"tcp:{local_port}"], timeout=5)

    # ---------- 文件 ----------
    def push_file(self, sn: str, local_path: str, remote_path: str, timeout: float = 120.0) -> bool:
        executor = HdcExecutor(self.hdc_path, sn=sn)
        result = executor.execute(["file", "send", local_path, remote_path], timeout=timeout)
        return result.ok or "FileTransfer finish" in (result.stdout + result.stderr)

    def pull_file(self, sn: str, remote_path: str, local_path: str, timeout: float = 60.0) -> bool:
        executor = HdcExecutor(self.hdc_path, sn=sn)
        result = executor.execute(["file", "recv", remote_path, local_path], timeout=timeout)
        return os.path.isfile(local_path) and os.path.getsize(local_path) > 0

    def shell(self, sn: str, command: str, timeout: float = 10.0) -> str:
        return HdcExecutor(self.hdc_path, sn=sn).shell(command, timeout=timeout).stdout

    # ---------- 输入注入 ----------
    def uinput_tap(self, sn: str, x: int, y: int) -> None:
        # OH 的点击命令是 -T -c；-d/-u 需要分两次下发，作为兜底
        result = HdcExecutor(self.hdc_path, sn=sn).shell(f"uinput -T -c {x} {y}", timeout=6)
        if not result.ok:
            self.shell(sn, f"uinput -T -d {x} {y}", timeout=6)
            self.shell(sn, f"uinput -T -u {x} {y}", timeout=6)

    def uinput_swipe(self, sn: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 200) -> None:
        self.shell(sn, f"uinput -T -m {x1} {y1} {x2} {y2} {duration_ms}", timeout=6)

    def uinput_key(self, sn: str, keycode: int) -> None:
        # OH 上 uinput -K -d/-u 组合无效，按键统一走 uitest
        name = _KEY_NAMES.get(keycode, str(keycode))
        result = HdcExecutor(self.hdc_path, sn=sn).shell(f"uitest uiInput keyEvent {name}", timeout=8)
        if result.ok and "No Error" in result.stdout:
            return
        self.shell(sn, f"uinput -K -d {keycode}", timeout=6)
        self.shell(sn, f"uinput -K -u {keycode}", timeout=6)

    def unlock(self, sn: str) -> None:
        self.shell(sn, "uinput -T -m 350 1100 350 500 200", timeout=6)

    def input_text(self, sn: str, text: str, x: int = None, y: int = None) -> bool:
        """向设备输入文本（剪贴板降级的发送通道）。

        OH 各版本支持的命令不同：5.0 只支持 `uitest uiInput inputText x y text`，
        6.1 支持 `uitest uiInput text`，`uinput -K -t` 仅在部分版本可用。
        """
        if not text:
            return False
        escaped = (text.replace("\\", "\\\\").replace('"', '\\"')
                   .replace("`", "\\`").replace("$", "\\$").replace("\n", " "))
        executor = HdcExecutor(self.hdc_path, sn=sn)
        if x is not None and y is not None:
            result = executor.shell(f'uitest uiInput inputText {x} {y} "{escaped}"', timeout=10)
            if result.ok and "Invalid" not in result.stdout:
                return True
        for command in (f'uitest uiInput text "{escaped}"', f'uinput -K -t "{escaped}"'):
            result = executor.shell(command, timeout=10)
            if result.ok and "Invalid" not in result.stdout and "unrecognized" not in result.stdout:
                return True
        return False

    # ---------- 设备控制 ----------
    def reboot(self, sn: str) -> None:
        HdcExecutor(self.hdc_path, sn=sn).shell("reboot", timeout=8)

    def wait_for_device(self, sn: str, timeout: float = 60.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.is_ready(sn):
                return True
            time.sleep(2)
        return False

    def start_service(self, sn: str, name: str = "ohscrcpy_mini") -> bool:
        result = HdcExecutor(self.hdc_path, sn=sn).shell(f"service_control start {name}", timeout=8)
        return result.ok

    def stop_service(self, sn: str, name: str = "ohscrcpy_mini") -> None:
        HdcExecutor(self.hdc_path, sn=sn).shell(f"service_control stop {name}", timeout=8)

    def service_running(self, sn: str, binary: str = "ohscrcpy_mini_server") -> bool:
        output = self.shell(sn, f"pidof {binary}", timeout=6)
        return any(ch.isdigit() for ch in output)

    # ---------- 屏幕信息 ----------
    def get_screen_size(self, sn: str, fallback=(1280, 720)) -> tuple:
        if sn in self._screen_cache:
            return self._screen_cache[sn]
        executor = HdcExecutor(self.hdc_path, sn=sn)
        remote = f"{C.DEVICE_WORK_DIR}/probe.jpeg"
        executor.shell(f"mkdir -p {C.DEVICE_WORK_DIR}; snapshot_display -f {remote} >/dev/null 2>&1", timeout=10)
        local = os.path.join(tempfile.gettempdir(), f"ohmini_probe_{sn[-6:]}.jpeg")
        if not self.pull_file(sn, remote, local):
            return fallback
        try:
            from PIL import Image

            with Image.open(local) as image:
                size = image.size
                self._screen_cache[sn] = size
                return size
        except Exception:
            return fallback
        finally:
            try:
                os.remove(local)
            except OSError:
                pass
