# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""工具栏：常用按键与功能入口（按窗口宽度自动换行，避免按钮被裁切）。"""

import tkinter as tk
from tkinter import ttk


class Toolbar(ttk.Frame):
    def __init__(self, master, actions):
        super().__init__(master, padding=(4, 4))
        self.buttons = {}
        self._actions = list(actions)
        self._columns = 0
        for text, callback in self._actions:
            button = ttk.Button(self, text=text, command=callback, takefocus=False)
            self.buttons[text] = button
        self._reflow(len(self._actions) or 1)
        self.bind("<Configure>", self._on_resize)

    # ---------- 布局 ----------
    def _on_resize(self, event):
        columns = self._fit_columns(event.width)
        if columns != self._columns:
            self._reflow(columns)

    def _fit_columns(self, width: int) -> int:
        """按可用宽度计算每行能放下的按钮数。"""
        if width <= 1:
            return len(self._actions) or 1
        total = 0
        columns = 0
        for text, _callback in self._actions:
            need = self.buttons[text].winfo_reqwidth() + 4
            if total + need > width and columns:
                break
            total += need
            columns += 1
        return max(1, columns)

    def _reflow(self, columns: int):
        self._columns = columns
        for index, (text, _callback) in enumerate(self._actions):
            self.buttons[text].grid(row=index // columns, column=index % columns,
                                    padx=2, pady=2, sticky="ew")
        for column in range(columns):
            self.columnconfigure(column, weight=1)

    # ---------- 对外接口 ----------
    def set_enabled(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        for button in self.buttons.values():
            button.configure(state=state)

    def set_text(self, key: str, text: str):
        if key in self.buttons:
            self.buttons[key].configure(text=text)

    def set_style(self, key: str, style: str):
        """切换按钮样式，例如录屏时改成红色危险样式。"""
        if key in self.buttons:
            self.buttons[key].configure(style=style)
