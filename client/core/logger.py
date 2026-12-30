# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""OHScrcpyMini 客户端日志：同时输出到控制台与文件。"""

import logging
import os
import sys
from datetime import datetime

_LOGGER = None


def setup_logger(log_dir: str = "logs", level: int = logging.INFO) -> logging.Logger:
    global _LOGGER
    if _LOGGER is not None:
        return _LOGGER

    logger = logging.getLogger("ohscrcpymini")
    logger.setLevel(level)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s][%(name)s] %(message)s")

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    logger.addHandler(stream)

    try:
        os.makedirs(log_dir, exist_ok=True)
        path = os.path.join(log_dir, f"client_{datetime.now():%Y%m%d_%H%M%S}.log")
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError:
        pass

    _LOGGER = logger
    return logger


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(f"ohscrcpymini.{name}")
    return logger
