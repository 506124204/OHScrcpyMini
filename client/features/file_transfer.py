# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""文件推送：拖拽/选择文件后推送到设备临时目录。"""

import os

from ..core import constants as C
from ..core.logger import get_logger

LOG = get_logger("transfer")


class FileTransfer:
    def __init__(self, device_manager, sn: str):
        self.manager = device_manager
        self.sn = sn

    def push(self, local_path: str, remote_dir: str = C.DEVICE_WORK_DIR):
        """返回 (成功, 设备路径或错误描述)。"""
        if not os.path.isfile(local_path):
            return False, f"文件不存在: {local_path}"
        name = os.path.basename(local_path)
        remote_path = f"{remote_dir.rstrip('/')}/{name}"
        self.manager.shell(self.sn, f"mkdir -p {remote_dir}")
        if self.manager.push_file(self.sn, local_path, remote_path, timeout=600):
            return True, remote_path
        return False, "推送失败"
