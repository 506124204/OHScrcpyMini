# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""应用管理：HAP 安装、应用列表、卸载、设备重启。"""

import os
import re

from ..core import constants as C
from ..core.logger import get_logger

LOG = get_logger("package")

_BUNDLE_PATTERNS = (
    re.compile(r"BundleName:\s*([\w.]+)"),
    re.compile(r"bundleName\"?\s*[:=]\s*\"?([\w.]+)"),
)


class PackageManager:
    def __init__(self, device_manager, sn: str):
        self.manager = device_manager
        self.sn = sn

    def install_hap(self, local_path: str):
        """返回 (成功, 描述)。优先 hdc install，失败回退 bm install。"""
        if not os.path.isfile(local_path):
            return False, f"文件不存在: {local_path}"

        remote_name = os.path.basename(local_path)
        remote_path = f"{C.DEVICE_WORK_DIR}/{remote_name}"
        self.manager.shell(self.sn, f"mkdir -p {C.DEVICE_WORK_DIR}")

        if not self.manager.push_file(self.sn, local_path, remote_path, timeout=300):
            return False, "推送 HAP 到设备失败"

        result = self.manager.shell(self.sn, f"bm install -p {remote_path}", timeout=180)
        ok = "install" in result.lower() and "fail" not in result.lower() and "error" not in result.lower()
        if ok:
            self._remove_remote(remote_path)
            return True, "安装成功"

        hdc_output = self.manager.shell(self.sn, f"hdc_std install -r {remote_path}", timeout=180)
        ok = "success" in hdc_output.lower()
        if ok:
            self._remove_remote(remote_path)
            return True, "安装成功"

        summary = (result or hdc_output).strip().splitlines()[-3:]
        return False, "安装失败: " + " / ".join(summary)

    def list_apps(self):
        output = self.manager.shell(self.sn, "bm dump -a", timeout=30)
        bundles = []
        for line in output.splitlines():
            for pattern in _BUNDLE_PATTERNS:
                match = pattern.search(line)
                if match:
                    bundles.append(match.group(1))
                    break
        if not bundles:
            for line in output.splitlines():
                text = line.strip()
                if text and re.fullmatch(r"[A-Za-z][\w.]{2,}", text) and "." in text:
                    bundles.append(text)
        return sorted(set(bundles))

    def app_version(self, bundle_name: str) -> str:
        output = self.manager.shell(self.sn, f"bm dump -n {bundle_name}", timeout=20)
        match = re.search(r"versionName\"?\s*[:=]\s*\"?([\w.]+)", output)
        return match.group(1) if match else ""

    def uninstall(self, bundle_name: str):
        output = self.manager.shell(self.sn, f"bm uninstall -n {bundle_name}", timeout=60)
        lowered = output.lower()
        if "uninstall" in lowered and ("success" in lowered or "ok" in lowered):
            return True, "卸载成功"
        if "fail" in lowered or "error" in lowered:
            summary = output.strip().splitlines()[-3:]
            return False, "卸载失败: " + " / ".join(summary)
        return bool(output.strip()) and "fail" not in lowered, output.strip() or "已执行卸载"

    def reboot(self) -> None:
        self.manager.reboot(self.sn)

    def _remove_remote(self, remote_path: str) -> None:
        self.manager.shell(self.sn, f"rm -f {remote_path}")
