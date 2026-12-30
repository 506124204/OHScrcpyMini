# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""快捷面板：音量与亮度滑条、常亮、通知栏等一键操作。"""

import threading
import tkinter as tk
from tkinter import ttk

from ..core import constants as C
from ..core.logger import get_logger
from .theme import theme

LOG = get_logger("quick")


class QuickPanel(tk.Toplevel):
    def __init__(self, master, session, inspector, on_screenshot=None):
        super().__init__(master)
        self.configure(bg=theme.color("bg"))
        self.session = session
        self.inspector = inspector
        self.on_screenshot = on_screenshot
        self.title(f"快捷面板 - {session.device.display_name}")
        self.geometry("420x360")
        self.resizable(False, False)

        self.volume_var = tk.IntVar(value=50)
        self.brightness_var = tk.IntVar(value=50)
        self.keep_on_var = tk.BooleanVar(value=False)

        self._build()
        self.after(150, self._load_values)

    def _build(self):
        pad = {"padx": 12, "pady": 6}
        box = ttk.LabelFrame(self, text="音量（媒体）", padding=8)
        box.pack(fill="x", **pad)
        ttk.Scale(box, from_=0, to=100, orient="horizontal",
                  variable=self.volume_var,
                  command=lambda _v: self.volume_label.configure(
                      text=f"{self.volume_var.get()}%")).pack(side="left", fill="x", expand=True)
        self.volume_label = ttk.Label(box, text="50%", width=6)
        self.volume_label.pack(side="left")
        ttk.Button(box, text="应用", command=self._apply_volume).pack(side="left", padx=6)

        box2 = ttk.LabelFrame(self, text="亮度", padding=8)
        box2.pack(fill="x", **pad)
        ttk.Scale(box2, from_=0, to=100, orient="horizontal",
                  variable=self.brightness_var,
                  command=lambda _v: self.brightness_label.configure(
                      text=f"{self.brightness_var.get()}%")).pack(side="left", fill="x", expand=True)
        self.brightness_label = ttk.Label(box2, text="50%", width=6)
        self.brightness_label.pack(side="left")
        ttk.Button(box2, text="应用", command=self._apply_brightness).pack(side="left", padx=6)

        box3 = ttk.LabelFrame(self, text="一键操作", padding=8)
        box3.pack(fill="both", expand=True, **pad)
        actions = [
            ("通知栏", self._notification),
            ("锁屏", lambda: self.session.key(C.KEY_POWER)),
            ("唤醒", self._wakeup),
            ("主页", lambda: self.session.key(C.KEY_HOME)),
            ("返回", lambda: self.session.key(C.KEY_BACK)),
            ("解锁", self.session.unlock),
            ("截图→剪贴板", self._screenshot),
        ]
        for index, (text, callback) in enumerate(actions):
            ttk.Button(box3, text=text, width=12, command=callback).grid(
                row=index // 3, column=index % 3, padx=4, pady=4, sticky="ew")
        ttk.Checkbutton(box3, text="保持常亮（避免自动息屏）", variable=self.keep_on_var,
                        command=self._toggle_keep_on).grid(row=3, column=0, columnspan=3,
                                                           sticky="w", padx=4, pady=(8, 0))
        self.hint = ttk.Label(self, text="", style="Muted.TLabel")
        self.hint.pack(anchor="w", padx=12)

    # ---------- 数据 ----------
    def _load_values(self):
        def worker():
            device = self.inspector.device_info(self.session.device.sn)
            return device

        def done(info):
            if info.get("volumePercent") is not None:
                self.volume_var.set(int(info["volumePercent"]))
                self.volume_label.configure(text=f"{info['volumePercent']}%")
            if info.get("brightnessPercent") is not None:
                self.brightness_var.set(int(info["brightnessPercent"]))
                self.brightness_label.configure(
                    text=f"{info['brightnessPercent']}%")

        self._async(worker, done)

    def _async(self, worker, callback):
        def runner():
            result = worker()
            try:
                if not self.winfo_exists():
                    return
                self.after(0, lambda: self._safe_call(callback, result))
            except tk.TclError:
                pass

        threading.Thread(target=runner, daemon=True).start()

    @staticmethod
    def _safe_call(callback, result):
        try:
            callback(result)
        except tk.TclError:
            pass  # 面板已关闭，忽略迟到的回调

    def _apply_volume(self):
        percent = int(self.volume_var.get())
        sn = self.session.device.sn
        self._async(lambda: self.inspector.set_volume(sn, percent),
                    lambda ok: self.hint.configure(
                        text=f"音量已设为 {percent}%" if ok else "音量设置失败"))

    def _apply_brightness(self):
        percent = int(self.brightness_var.get())
        sn = self.session.device.sn
        self._async(lambda: self.inspector.set_brightness(sn, percent),
                    lambda ok: self.hint.configure(
                        text=f"亮度已设为 {percent}%" if ok else "亮度设置失败"))

    def _toggle_keep_on(self):
        sn = self.session.device.sn
        enable = self.keep_on_var.get()
        command = "power-shell timeout -o 1800000" if enable else "power-shell timeout -r"
        self._async(lambda: self.session.manager.shell(sn, command),
                    lambda _out: self.hint.configure(
                        text="已开启常亮（30 分钟）" if enable else "已恢复自动息屏"))

    def _wakeup(self):
        sn = self.session.device.sn
        self._async(lambda: self.session.manager.shell(sn, "power-shell wakeup"),
                    lambda _out: self.hint.configure(text="已唤醒设备"))

    def _notification(self):
        width, height = self.session.input_size if self.session.input_size[0] else (1080, 1920)
        x = width // 2
        self.session.manager.uinput_swipe(self.session.device.sn, x, 1, x, int(height * 0.6), 200)
        self.hint.configure(text="已下拉通知栏")

    def _screenshot(self):
        if self.on_screenshot is None:
            return
        message = self.on_screenshot()
        self.hint.configure(text=message or "截图已处理")
