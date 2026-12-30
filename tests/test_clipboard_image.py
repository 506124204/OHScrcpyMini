# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""截图写系统剪贴板的测试（DIB 结构 + Windows 剪贴板回读）。"""

import ctypes
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image

from client.features.clipboard_image import copy_image_to_clipboard, image_to_dib

CF_DIB = 8


class ImageToDibTest(unittest.TestCase):
    def test_dib_header(self):
        image = Image.new("RGB", (320, 180), (10, 120, 200))
        data = image_to_dib(image)
        width = int.from_bytes(data[4:8], "little")
        height = int.from_bytes(data[8:12], "little")
        bits = int.from_bytes(data[14:16], "little")
        self.assertEqual((width, height), (320, 180))
        self.assertEqual(bits, 24)
        row_bytes = ((320 * 24 + 31) // 32) * 4
        self.assertEqual(len(data), 40 + row_bytes * 180)

    def test_rgba_converted(self):
        image = Image.new("RGBA", (8, 4), (1, 2, 3, 4))
        data = image_to_dib(image)
        self.assertEqual(int.from_bytes(data[14:16], "little"), 24)


@unittest.skipUnless(os.name == "nt", "仅 Windows 有系统剪贴板")
class ClipboardImageTest(unittest.TestCase):
    def _read_clipboard_size(self):
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.GetClipboardData.argtypes = [ctypes.c_uint]
        user32.GetClipboardData.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        if not user32.OpenClipboard(None):
            return None
        try:
            handle = user32.GetClipboardData(CF_DIB)
            if not handle:
                return None
            pointer = kernel32.GlobalLock(handle)
            header = ctypes.string_at(pointer, 40)
            kernel32.GlobalUnlock(handle)
            return (int.from_bytes(header[4:8], "little"),
                    int.from_bytes(header[8:12], "little"))
        finally:
            user32.CloseClipboard()

    def test_copy_and_read_back(self):
        image = Image.new("RGB", (160, 90), (30, 60, 90))
        self.assertTrue(copy_image_to_clipboard(image))
        self.assertEqual(self._read_clipboard_size(), (160, 90))


if __name__ == "__main__":
    unittest.main()
