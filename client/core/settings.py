# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""客户端设置：读写 exe 同目录 settings.json。"""

import json
import os
import sys

from . import constants as C

DEFAULTS = {
    "fps_mode": C.FPS_MODE_AUTO,
}


def config_path() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "settings.json")


def load() -> dict:
    values = dict(DEFAULTS)
    try:
        with open(config_path(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return values
    if data.get("fps_mode") in C.FPS_MODES:
        values["fps_mode"] = data["fps_mode"]
    return values


def get(key: str, default=None):
    return load().get(key, default)


def set(key: str, value):
    values = load()
    values[key] = value
    try:
        with open(config_path(), "w", encoding="utf-8") as handle:
            json.dump(values, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass  # 只读目录下不阻塞使用
