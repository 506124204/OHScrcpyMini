# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""把图片写入 Windows 系统剪贴板（CF_DIB），供截图直接粘贴使用。"""

import io
import os

from ..core.logger import get_logger

LOG = get_logger("clipboard_image")

CF_DIB = 8
GMEM_MOVEABLE = 0x0002


def image_to_dib(image) -> bytes:
    """PIL 图片转 CF_DIB 数据（BMP 去掉 14 字节文件头）。"""
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "BMP")
    data = buffer.getvalue()
    return data[14:]


def copy_image_to_clipboard(image) -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.OpenClipboard.restype = wintypes.BOOL
        user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        user32.SetClipboardData.restype = wintypes.HANDLE
        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]

        data = image_to_dib(image)
        if not user32.OpenClipboard(None):
            LOG.warning("打开剪贴板失败")
            return False
        try:
            user32.EmptyClipboard()
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not handle:
                return False
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                kernel32.GlobalFree(handle)
                return False
            ctypes.memmove(pointer, data, len(data))
            kernel32.GlobalUnlock(handle)
            if not user32.SetClipboardData(CF_DIB, handle):
                kernel32.GlobalFree(handle)
                return False
            return True  # 内存所有权已移交系统，不能再次释放
        finally:
            user32.CloseClipboard()
    except Exception as exc:  # 非 Windows 或权限受限时静默降级
        LOG.warning("写入剪贴板失败: %s", exc)
        return False
