# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""剪贴板同步单元测试（用内存剪贴板替代 tkinter，避免依赖 GUI）。"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from client.core import constants as C
from client.features.clipboard_sync import ClipboardSync


class FakeClipboard:
    def __init__(self):
        self.text = ""

    def get(self):
        return self.text

    def set(self, text):
        self.text = text


class ClipboardSyncTest(unittest.TestCase):
    def setUp(self):
        self.clipboard = FakeClipboard()
        self.sent = []
        self.fallback = []
        self.sync = ClipboardSync(self.sent.append, self.fallback.append,
                                  self.clipboard.get, self.clipboard.set)
        self.sync.start()

    def test_pc_to_device_packet(self):
        self.clipboard.text = "hello-device"
        self.sync.poll()
        self.assertEqual(self.sent, ["hello-device"])
        self.assertEqual(self.fallback, [])

    def test_duplicate_suppressed(self):
        self.clipboard.text = "same"
        self.sync.poll()
        self.sync.poll()
        self.assertEqual(len(self.sent), 1)

    def test_fallback_when_unavailable(self):
        self.sync.mark_unavailable()
        self.clipboard.text = "typed-text"
        self.sync.poll()
        self.assertEqual(self.sent, [])
        self.assertEqual(self.fallback, ["typed-text"])

    def test_device_to_pc(self):
        self.sync.handle_remote(1, 999, "from-device")
        self.assertEqual(self.clipboard.text, "from-device")
        self.assertEqual(self.sync.received_count, 1)

    def test_loop_suppressed(self):
        self.sync.handle_remote(1, 999, "from-device")
        self.sync.poll()
        self.assertEqual(self.sent, [])

    def test_direction_filter(self):
        self.sync.handle_remote(0, 111, "should-be-ignored")
        self.assertEqual(self.clipboard.text, "")
        self.assertEqual(self.sync.received_count, 0)

    def test_truncate_large_text(self):
        self.clipboard.text = "x" * (C.MAX_CLIPBOARD_BYTES + 100)
        self.sync.poll()
        self.assertEqual(len(self.sent[-1].encode("utf-8")), C.MAX_CLIPBOARD_BYTES)

    def test_disabled_no_send(self):
        self.sync.stop()
        self.clipboard.text = "ignored"
        self.sync.poll()
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
