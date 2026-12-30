# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""OHScrcpyMini 客户端入口。"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from client.core.logger import setup_logger  # noqa: E402
from client.ui.main_window import MainWindow  # noqa: E402


def main():
    setup_logger(os.path.join(ROOT, "logs"))
    app = MainWindow()
    app.mainloop()


if __name__ == "__main__":
    main()
