# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""应用管理对话框：应用列表与卸载。"""

import threading
import tkinter as tk
from tkinter import messagebox, ttk

from ..core.logger import get_logger
from .theme import theme

LOG = get_logger("ui.package")


class PackageDialog(tk.Toplevel):
    def __init__(self, master, session):
        super().__init__(master)
        self.configure(bg=theme.color("bg"))
        self.session = session
        self.title(f"应用管理 - {session.device.display_name}")
        self.geometry("460x520")
        self.transient(master)

        self.bundle_var = tk.StringVar(value="未选择")
        frame = ttk.Frame(self, padding=8)
        frame.pack(fill="both", expand=True)

        self.listbox = tk.Listbox(frame, exportselection=False)
        theme.style_listbox(self.listbox)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        info = ttk.Label(frame, textvariable=self.bundle_var)
        info.pack(fill="x", pady=4)

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="刷新", command=self.refresh).pack(side="left")
        ttk.Button(buttons, text="卸载", command=self.uninstall).pack(side="left", padx=6)

        self.refresh()

    def _on_select(self, _event=None):
        selection = self.listbox.curselection()
        if selection:
            self.bundle_var.set(self.listbox.get(selection[0]))

    def refresh(self):
        self.listbox.delete(0, tk.END)
        self.bundle_var.set("加载中...")

        def worker():
            bundles = self.session.packages.list_apps()
            self.after(0, lambda: self._fill(bundles))

        threading.Thread(target=worker, daemon=True).start()

    def _fill(self, bundles):
        self.listbox.delete(0, tk.END)
        for bundle in bundles:
            self.listbox.insert(tk.END, bundle)
        self.bundle_var.set(f"共 {len(bundles)} 个应用")

    def uninstall(self):
        selection = self.listbox.curselection()
        if not selection:
            messagebox.showinfo("提示", "请先选择应用", parent=self)
            return
        bundle = self.listbox.get(selection[0])
        if not messagebox.askyesno("确认", f"卸载 {bundle} ?", parent=self):
            return

        def worker():
            ok, message = self.session.packages.uninstall(bundle)
            self.after(0, lambda: self._after_uninstall(ok, message, bundle))

        threading.Thread(target=worker, daemon=True).start()

    def _after_uninstall(self, ok, message, bundle):
        messagebox.showinfo("结果", message, parent=self)
        if ok:
            self.refresh()
