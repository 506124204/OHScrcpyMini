# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""投屏画布：等比缩放渲染，鼠标映射为设备触摸。"""

import time
import tkinter as tk

from PIL import Image, ImageTk

from ..core.logger import get_logger

LOG = get_logger("canvas")


def compute_render_rect(canvas_size, image_size):
    """返回 (offset_x, offset_y, width, height)，等比缩放并居中。"""
    canvas_width, canvas_height = canvas_size
    image_width, image_height = image_size
    if canvas_width <= 0 or canvas_height <= 0 or image_width <= 0 or image_height <= 0:
        return 0, 0, 0, 0
    scale = min(canvas_width / image_width, canvas_height / image_height)
    width = max(1, int(image_width * scale))
    height = max(1, int(image_height * scale))
    return (canvas_width - width) // 2, (canvas_height - height) // 2, width, height


def map_point_to_device(x, y, rect, device_size):
    """把画布坐标映射为设备坐标，超出画面区域返回 None。"""
    offset_x, offset_y, width, height = rect
    if width <= 0 or height <= 0:
        return None
    if not (offset_x <= x <= offset_x + width and offset_y <= y <= offset_y + height):
        return None
    device_width, device_height = device_size
    device_x = int((x - offset_x) * device_width / width)
    device_y = int((y - offset_y) * device_height / height)
    return (max(0, min(device_width, device_x)), max(0, min(device_height, device_y)))


class VideoCanvas(tk.Canvas):
    SWIPE_INTERVAL = 0.06

    def __init__(self, master, session=None, **kwargs):
        super().__init__(master, bg="black", highlightthickness=0, **kwargs)
        self.session = session
        self._photo = None
        self._image_item = None
        self._rect = (0, 0, 0, 0)
        self._last_seq = -1
        self._press_point = None
        self._last_swipe = None
        self._last_swipe_time = 0.0
        self._device_size = (1280, 720)
        self._tick_interval = 33
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._tick()

    def set_session(self, session):
        self.session = session
        self._last_seq = -1
        self._photo = None
        if self._image_item is not None:
            self.delete(self._image_item)
            self._image_item = None

    def set_fps_limit(self, fps: int):
        """限制画面刷新频率（省电档用），最低 1fps。"""
        self._tick_interval = max(1, int(1000 / max(1, fps)))

    def _tick(self):
        if self.session is not None:
            image, seq = self.session.get_frame()
            if image is not None and seq != self._last_seq:
                self._last_seq = seq
                self._device_size = image.size
                self._render(image)
        self.after(self._tick_interval, self._tick)

    def _redraw(self):
        if self._photo is not None:
            self._render_raw(self._photo_image)

    def _render(self, image: Image.Image):
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        image_width, image_height = image.size
        offset_x, offset_y, target_width, target_height = compute_render_rect(
            (width, height), image.size)
        target = (target_width, target_height)
        self._rect = (offset_x, offset_y, target[0], target[1])

        resized = image if target == (image_width, image_height) else image.resize(
            target, Image.Resampling.BILINEAR)
        self._photo_image = resized
        self._photo = ImageTk.PhotoImage(resized)
        if self._image_item is None:
            self._image_item = self.create_image(offset_x, offset_y, anchor="nw", image=self._photo)
        else:
            self.coords(self._image_item, offset_x, offset_y)
            self.itemconfigure(self._image_item, image=self._photo)

    def _render_raw(self, image: Image.Image):
        self._render(image)

    # ---------- 坐标映射 ----------
    def _to_device(self, x: int, y: int):
        return map_point_to_device(x, y, self._rect, self._device_size)

    def _on_press(self, event):
        if self.session is None:
            return
        self.focus_set()  # 让画布接收键盘输入
        point = self._to_device(event.x, event.y)
        self._press_point = point
        self._last_swipe = point
        self._last_swipe_time = 0.0

    def _on_drag(self, event):
        if self.session is None or self._last_swipe is None:
            return
        point = self._to_device(event.x, event.y)
        if point is None:
            return
        now = time.time()
        if now - self._last_swipe_time < self.SWIPE_INTERVAL:
            return
        self._last_swipe_time = now
        start_x, start_y = self._last_swipe
        self.session.swipe(start_x, start_y, point[0], point[1], 80)
        self._last_swipe = point

    def _on_release(self, event):
        if self.session is None:
            return
        point = self._to_device(event.x, event.y)
        release_point = point or self._last_swipe
        if self._press_point is not None and release_point is not None:
            moved = abs(release_point[0] - self._press_point[0]) + \
                    abs(release_point[1] - self._press_point[1])
            if moved <= 8:
                self.session.tap(*self._press_point)
        self._press_point = None
        self._last_swipe = None
