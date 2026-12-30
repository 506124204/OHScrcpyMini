# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""界面主题：集中管理配色，支持深色/浅色切换并保存到 theme.json。"""

import json
import os
import sys
from tkinter import ttk

THEMES = {
    "dark": {
        "bg": "#1b1d21",
        "panel": "#26282d",
        "panel_alt": "#30333a",
        "hover": "#3a3f47",
        "text": "#e8eaed",
        "muted": "#9aa0a6",
        "border": "#3c4046",
        "accent": "#4c8dff",
        "accent_text": "#ffffff",
        "danger": "#e5484d",
        "danger_hover": "#f06469",
        "input_bg": "#202226",
        "canvas": "#000000",
    },
    "light": {
        "bg": "#f3f5f8",
        "panel": "#ffffff",
        "panel_alt": "#e9edf2",
        "hover": "#dde3ea",
        "text": "#1f2328",
        "muted": "#6b7280",
        "border": "#ccd3dc",
        "accent": "#2f6fed",
        "accent_text": "#ffffff",
        "danger": "#d92d20",
        "danger_hover": "#b42318",
        "input_bg": "#ffffff",
        "canvas": "#000000",
    },
}

DEFAULT_THEME = "dark"
_FONT = ("Microsoft YaHei UI", 9)


def config_path() -> str:
    """theme.json 放在 exe 同级目录（源码运行时为工程根目录）。"""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "theme.json")


class Theme:
    def __init__(self):
        self._name = DEFAULT_THEME
        self._overrides = {}
        self._root = None
        self._style = None
        self._observers = []

    # ---------- 读取 ----------
    @property
    def name(self) -> str:
        return self._name

    def color(self, role: str) -> str:
        return self._overrides.get(role) or THEMES[self._name].get(role, "#000000")

    def load(self):
        try:
            with open(config_path(), "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if data.get("theme") in THEMES:
                self._name = data["theme"]
            colors = data.get("colors")
            if isinstance(colors, dict):
                valid = THEMES[self._name]
                self._overrides = {key: value for key, value in colors.items()
                                   if key in valid and isinstance(value, str)}
        except (OSError, ValueError):
            pass

    def save(self):
        payload = {"theme": self._name}
        if self._overrides:
            payload["colors"] = self._overrides
        try:
            with open(config_path(), "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
        except OSError:
            pass  # 只读目录下不阻塞使用

    def subscribe(self, callback):
        self._observers.append(callback)

    def set(self, name: str):
        if name not in THEMES or name == self._name:
            return
        self._name = name
        self.save()
        self.refresh()

    # ---------- 应用 ----------
    def apply(self, root):
        self._root = root
        self._style = ttk.Style(root)
        try:
            self._style.theme_use("clam")  # clam 才允许自定义按钮/树表配色
        except Exception:
            pass
        root.configure(bg=self.color("bg"))
        for pattern, role in (
            ("*Menu.background", "panel"),
            ("*Menu.foreground", "text"),
            ("*Menu.activeBackground", "accent"),
            ("*Menu.activeForeground", "accent_text"),
            ("*TCombobox*Listbox.background", "panel"),
            ("*TCombobox*Listbox.foreground", "text"),
            ("*TCombobox*Listbox.selectBackground", "accent"),
            ("*TCombobox*Listbox.selectForeground", "accent_text"),
        ):
            root.option_add(pattern, self.color(role))
        self._configure()

    def refresh(self):
        if self._style is None:
            return
        self._configure()
        if self._root is not None:
            self._root.configure(bg=self.color("bg"))
        for callback in list(self._observers):
            try:
                callback()
            except Exception:  # 主题切换不应影响主流程
                pass

    def style_menu(self, menu):
        menu.configure(bg=self.color("panel"), fg=self.color("text"),
                       activebackground=self.color("accent"),
                       activeforeground=self.color("accent_text"),
                       borderwidth=0, relief="flat")

    def style_text(self, widget):
        """统一 tk.Text / scrolledtext / Listbox 的配色。"""
        widget.configure(bg=self.color("panel"), fg=self.color("text"),
                         insertbackground=self.color("text"),
                         selectbackground=self.color("accent"),
                         selectforeground=self.color("accent_text"),
                         highlightthickness=1,
                         highlightbackground=self.color("border"),
                         highlightcolor=self.color("accent"),
                         relief="flat", borderwidth=0)

    def style_listbox(self, widget):
        widget.configure(bg=self.color("panel"), fg=self.color("text"),
                         selectbackground=self.color("accent"),
                         selectforeground=self.color("accent_text"),
                         highlightthickness=1,
                         highlightbackground=self.color("border"),
                         relief="flat", borderwidth=0)

    def _configure(self):
        style = self._style
        bg = self.color("bg")
        panel = self.color("panel")
        panel_alt = self.color("panel_alt")
        text = self.color("text")
        muted = self.color("muted")
        border = self.color("border")
        accent = self.color("accent")
        accent_text = self.color("accent_text")
        danger = self.color("danger")
        danger_hover = self.color("danger_hover")
        input_bg = self.color("input_bg")
        hover = self.color("hover")

        style.configure(".", background=bg, foreground=text, fieldbackground=input_bg,
                        bordercolor=border, troughcolor=bg, font=_FONT)
        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=text)
        style.configure("Muted.TLabel", background=bg, foreground=muted)
        style.configure("Title.TLabel", background=bg, foreground=text,
                        font=(_FONT[0], 11, "bold"))
        style.configure("TButton", background=panel_alt, foreground=text,
                        borderwidth=1, padding=(10, 5), relief="flat",
                        focusthickness=0, bordercolor=panel_alt,
                        lightcolor=panel_alt, darkcolor=panel_alt)
        style.map("TButton",
                  background=[("disabled", panel), ("pressed", border), ("active", hover)],
                  foreground=[("disabled", muted)])
        style.configure("Accent.TButton", background=accent, foreground=accent_text,
                        borderwidth=0, bordercolor=accent, lightcolor=accent,
                        darkcolor=accent)
        style.map("Accent.TButton",
                  background=[("active", hover), ("disabled", panel)],
                  foreground=[("disabled", muted)])
        style.configure("Danger.TButton", background=danger, foreground=accent_text,
                        borderwidth=0, bordercolor=danger, lightcolor=danger,
                        darkcolor=danger)
        style.map("Danger.TButton",
                  background=[("active", danger_hover), ("pressed", danger)],
                  foreground=[("disabled", muted)])
        style.configure("TEntry", fieldbackground=input_bg, foreground=text,
                        insertcolor=text, bordercolor=border, lightcolor=border,
                        darkcolor=border, padding=4)
        style.configure("TCombobox", fieldbackground=input_bg, background=panel_alt,
                        foreground=text, arrowcolor=muted, bordercolor=border, padding=3)
        style.map("TCombobox", fieldbackground=[("readonly", input_bg)],
                  foreground=[("readonly", text)])
        style.configure("TSpinbox", fieldbackground=input_bg, foreground=text,
                        arrowcolor=muted, bordercolor=border)
        style.configure("TNotebook", background=bg, borderwidth=0, tabmargins=(0, 2, 0, 0),
                        bordercolor=bg, lightcolor=bg, darkcolor=bg)
        style.configure("TNotebook.Tab", background=panel_alt, foreground=muted,
                        padding=(14, 6), borderwidth=0)
        style.map("TNotebook.Tab",
                  background=[("selected", bg)],
                  foreground=[("selected", accent)],
                  expand=[("selected", (0, 0, 0, 0))])
        style.configure("Treeview", background=panel, fieldbackground=panel,
                        foreground=text, rowheight=26, bordercolor=border,
                        lightcolor=panel, darkcolor=panel, borderwidth=1, relief="flat")
        style.map("Treeview",
                  background=[("selected", accent)],
                  foreground=[("selected", accent_text)])
        style.configure("Treeview.Heading", background=panel_alt, foreground=muted,
                        relief="flat", padding=(6, 5), borderwidth=0)
        style.map("Treeview.Heading", background=[("active", hover)])
        style.configure("TLabelframe", background=bg, bordercolor=border,
                        lightcolor=bg, darkcolor=bg)
        style.configure("TLabelframe.Label", background=bg, foreground=muted)
        style.configure("TCheckbutton", background=bg, foreground=text)
        style.map("TCheckbutton", background=[("active", bg)])
        style.configure("TRadiobutton", background=bg, foreground=text)
        style.map("TRadiobutton", background=[("active", bg)])
        style.configure("TSeparator", background=border)
        style.configure("TCanvas", background=bg)
        style.configure("TScrollbar", background=panel_alt, troughcolor=bg,
                        bordercolor=border, arrowcolor=muted, relief="flat")
        style.map("TScrollbar", background=[("active", hover)])
        style.configure("Horizontal.TScale", background=bg, troughcolor=panel_alt,
                        bordercolor=border)
        style.configure("Vertical.TScale", background=bg, troughcolor=panel_alt,
                        bordercolor=border)


theme = Theme()
