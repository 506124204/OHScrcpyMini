# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""状态栏：设备、模式、帧率、提示信息与作者信息。"""

import tkinter as tk
from tkinter import ttk

AUTHOR = "作者: Guanglin Liu (lam)  506124204@qq.com"


class StatusBar(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, padding=(6, 2))
        self.device_var = tk.StringVar(value="未选择设备")
        self.mode_var = tk.StringVar(value="-")
        self.stats_var = tk.StringVar(value="-")
        self.hint_var = tk.StringVar(value="就绪")

        ttk.Label(self, textvariable=self.device_var).grid(row=0, column=0, sticky="w")
        ttk.Separator(self, orient="vertical").grid(row=0, column=1, sticky="ns", padx=8)
        ttk.Label(self, textvariable=self.mode_var).grid(row=0, column=2, sticky="w")
        ttk.Separator(self, orient="vertical").grid(row=0, column=3, sticky="ns", padx=8)
        ttk.Label(self, textvariable=self.stats_var).grid(row=0, column=4, sticky="w")
        ttk.Separator(self, orient="vertical").grid(row=0, column=5, sticky="ns", padx=8)
        ttk.Label(self, textvariable=self.hint_var, foreground="#555555").grid(
            row=0, column=6, sticky="w")
        self.columnconfigure(6, weight=1)
        ttk.Separator(self, orient="vertical").grid(row=0, column=7, sticky="ns", padx=8)
        ttk.Label(self, text=AUTHOR, foreground="#888888").grid(row=0, column=8, sticky="e")

    def set_device(self, text: str):
        self.device_var.set(text)

    def set_mode(self, text: str):
        self.mode_var.set(f"模式: {text}")

    def set_stats(self, text: str):
        self.stats_var.set(text)

    def set_hint(self, text: str):
        self.hint_var.set(text)
