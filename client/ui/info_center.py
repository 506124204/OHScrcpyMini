# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""信息中心：设备信息、网络信息、网络诊断、命令终端与日志查看。"""

import os
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, scrolledtext, ttk

from ..core.logger import get_logger
from ..features.device_inspector import format_device_info, format_network_info
from .theme import theme

LOG = get_logger("infocenter")

TABS = ("device", "network", "diagnose", "terminal", "log")

QUICK_COMMANDS = [
    ("系统服务", "hidumper -ls"),
    ("进程列表", "ps -ef"),
    ("磁盘占用", "df -h"),
    ("已装应用", "bm dump -a"),
    ("电池信息", 'hidumper -s BatteryService -a "-i"'),
    ("音频音量", 'hidumper -s AudioPolicyService -a "-v"'),
]


class InfoCenter(tk.Toplevel):
    """单个对话框承载五类信息，减少窗口数量。"""

    def __init__(self, master, session, inspector, start_tab: str = "device"):
        super().__init__(master)
        self.configure(bg=theme.color("bg"))
        self.session = session
        self.inspector = inspector
        self.title(f"信息中心 - {session.device.display_name}")
        self.geometry("820x620")
        self.minsize(720, 520)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self._build_device_tab()
        self._build_network_tab()
        self._build_diagnose_tab()
        self._build_terminal_tab()
        self._build_log_tab()

        index = TABS.index(start_tab) if start_tab in TABS else 0
        self.notebook.select(index)
        self.after(100, self._refresh_current)

    # ---------- 工具 ----------
    def _run_async(self, worker, callback):
        def runner():
            try:
                result = worker()
            except Exception as exc:  # 采集失败统一回显，不打断界面
                LOG.debug("信息采集失败: %s", exc)
                result = f"采集失败: {exc}"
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
            pass  # 窗口已关闭，忽略迟到的回调

    @staticmethod
    def _make_text(parent) -> scrolledtext.ScrolledText:
        text = scrolledtext.ScrolledText(parent, wrap="word", height=10)
        theme.style_text(text)
        text.pack(fill="both", expand=True)
        return text

    @staticmethod
    def _write(text_widget, content: str):
        text_widget.configure(state="normal")
        text_widget.delete("1.0", "end")
        text_widget.insert("1.0", content)
        text_widget.configure(state="disabled")

    # ---------- 设备信息 ----------
    def _build_device_tab(self):
        frame = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(frame, text="设备信息")
        bar = ttk.Frame(frame)
        bar.pack(fill="x")
        ttk.Button(bar, text="刷新", command=self._load_device).pack(side="left")
        ttk.Label(bar, text="数据来自设备 dump 命令", style="Muted.TLabel").pack(
            side="left", padx=8)
        self.device_text = self._make_text(frame)

    def _load_device(self):
        self._write(self.device_text, "读取中 ...")
        self._run_async(lambda: format_device_info(self.inspector.device_info(self.session.device.sn)),
                        lambda text: self._write(self.device_text, text))

    # ---------- 网络信息 ----------
    def _build_network_tab(self):
        frame = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(frame, text="网络信息")
        bar = ttk.Frame(frame)
        bar.pack(fill="x")
        ttk.Button(bar, text="刷新", command=self._load_network).pack(side="left")
        ttk.Button(bar, text="复制地址", command=self._copy_primary_ip).pack(side="left", padx=6)
        self.network_text = self._make_text(frame)

        wireless = ttk.LabelFrame(frame, text="无线连接（hdc tconn）", padding=8)
        wireless.pack(fill="x", pady=(8, 0))
        ttk.Label(wireless, text="地址 IP:端口").pack(side="left")
        self.address_var = tk.StringVar()
        ttk.Entry(wireless, textvariable=self.address_var, width=24).pack(side="left", padx=6)
        ttk.Button(wireless, text="连接", command=self._connect_wireless).pack(side="left")
        self.wireless_hint = ttk.Label(frame, text="", style="Muted.TLabel")
        self.wireless_hint.pack(anchor="w", pady=(4, 0))

    def _load_network(self):
        self._write(self.network_text, "读取中 ...")

        def done(info):
            self._write(self.network_text, format_network_info(info))
            ip = info.get("primaryIp")
            if ip and not self.address_var.get():
                self.address_var.set(ip)

        self._run_async(lambda: self.inspector.network_info(self.session.device.sn), done)

    def _copy_primary_ip(self):
        content = self.network_text.get("1.0", "end").splitlines()
        for line in content:
            if line.startswith("主用地址:"):
                self.clipboard_clear()
                self.clipboard_append(line.split(":", 1)[1].strip())
                self.wireless_hint.configure(text="主用地址已复制到剪贴板")
                return

    def _connect_wireless(self):
        address = self.address_var.get().strip()
        if not address:
            self.wireless_hint.configure(text="请填写 IP:端口，例如 192.168.1.20:5555")
            return
        self.wireless_hint.configure(text=f"正在连接 {address} ...")
        self._run_async(lambda: self.inspector.connect_wireless(address),
                        lambda text: self.wireless_hint.configure(text=text.replace("\n", "  ")))

    # ---------- 网络诊断 ----------
    def _build_diagnose_tab(self):
        frame = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(frame, text="网络诊断")
        row = ttk.Frame(frame)
        row.pack(fill="x")
        ttk.Label(row, text="Ping 目标").pack(side="left")
        self.ping_var = tk.StringVar(value="127.0.0.1")
        ttk.Entry(row, textvariable=self.ping_var, width=22).pack(side="left", padx=6)
        ttk.Button(row, text="Ping", command=self._do_ping).pack(side="left")

        row2 = ttk.Frame(frame)
        row2.pack(fill="x", pady=6)
        ttk.Label(row2, text="端口检测").pack(side="left")
        self.port_host_var = tk.StringVar(value="127.0.0.1")
        ttk.Entry(row2, textvariable=self.port_host_var, width=18).pack(side="left", padx=6)
        self.port_var = tk.StringVar(value="27183")
        ttk.Entry(row2, textvariable=self.port_var, width=8).pack(side="left")
        ttk.Button(row2, text="检测", command=self._do_port).pack(side="left", padx=6)
        ttk.Button(row2, text="路由表", command=self._do_routes).pack(side="left")

        self.diagnose_text = self._make_text(frame)

    def _do_ping(self):
        host = self.ping_var.get().strip()
        self._write(self.diagnose_text, f"Ping {host} ...")
        self._run_async(lambda: self.inspector.ping(self.session.device.sn, host),
                        lambda text: self._write(self.diagnose_text, text))

    def _do_port(self):
        host = self.port_host_var.get().strip()
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            self._write(self.diagnose_text, "端口必须是数字")
            return
        self._run_async(lambda: self.inspector.check_port(host, port),
                        lambda text: self._write(self.diagnose_text, text))

    def _do_routes(self):
        self._run_async(lambda: self.inspector.routes(self.session.device.sn),
                        lambda text: self._write(self.diagnose_text, text))

    # ---------- 命令终端 ----------
    def _build_terminal_tab(self):
        frame = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(frame, text="命令终端")
        row = ttk.Frame(frame)
        row.pack(fill="x")
        ttk.Label(row, text="shell 命令").pack(side="left")
        self.command_var = tk.StringVar()
        entry = ttk.Entry(row, textvariable=self.command_var)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        entry.bind("<Return>", lambda _e: self._run_command())
        ttk.Button(row, text="执行", command=self._run_command).pack(side="left")
        ttk.Button(row, text="清空", command=lambda: self._write(self.terminal_text, "")).pack(
            side="left", padx=6)

        quick = ttk.Frame(frame)
        quick.pack(fill="x", pady=6)
        for name, command in QUICK_COMMANDS:
            ttk.Button(quick, text=name,
                       command=lambda c=command: self._run_command(c)).pack(side="left", padx=2)

        self.terminal_text = self._make_text(frame)

    def _run_command(self, command: str = None):
        command = (command or self.command_var.get()).strip()
        if not command:
            return
        self._write(self.terminal_text, f"$ {command}\n执行中 ...")

        def done(output):
            self._write(self.terminal_text, f"$ {command}\n{output}")

        self._run_async(lambda: self.session.manager.shell(self.session.device.sn,
                                                           command, timeout=20) or "（无输出）",
                        done)

    # ---------- 日志 ----------
    def _build_log_tab(self):
        frame = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(frame, text="日志")
        row = ttk.Frame(frame)
        row.pack(fill="x")
        ttk.Label(row, text="级别").pack(side="left")
        self.level_var = tk.StringVar(value="INFO")
        ttk.Combobox(row, textvariable=self.level_var, width=8, state="readonly",
                     values=("DEBUG", "INFO", "WARN", "ERROR", "FATAL")).pack(side="left", padx=6)
        ttk.Label(row, text="关键字").pack(side="left")
        self.keyword_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.keyword_var, width=14).pack(side="left", padx=6)
        ttk.Label(row, text="条数").pack(side="left")
        self.tail_var = tk.StringVar(value="200")
        ttk.Entry(row, textvariable=self.tail_var, width=6).pack(side="left", padx=6)
        ttk.Button(row, text="拉取", command=self._load_log).pack(side="left")
        ttk.Button(row, text="导出", command=self._export_log).pack(side="left", padx=6)

        self.log_text = self._make_text(frame)
        self.log_hint = ttk.Label(frame, text="", style="Muted.TLabel")
        self.log_hint.pack(anchor="w", pady=(4, 0))

    def _log_command(self) -> str:
        level = self.level_var.get().strip() or "INFO"
        tail = self.tail_var.get().strip() or "200"
        command = f"hilog -x -L {level} -z {tail}"
        keyword = self.keyword_var.get().strip()
        if keyword:
            command += f' -e "{keyword}"'
        return command

    def _load_log(self):
        command = self._log_command()
        self._write(self.log_text, f"$ {command}\n读取中 ...")
        self._run_async(lambda: self.session.manager.shell(self.session.device.sn,
                                                           command, timeout=25) or "（无日志）",
                        lambda text: self._write(self.log_text, text))

    def _export_log(self):
        content = self.log_text.get("1.0", "end").strip()
        if not content:
            return
        default = (f"hilog_{self.session.device.sn[-6:]}_"
                   f"{datetime.now():%Y%m%d_%H%M%S}.log")
        path = filedialog.asksaveasfilename(defaultextension=".log", initialfile=default,
                                            filetypes=[("日志文件", "*.log"), ("全部", "*.*")])
        if not path:
            return
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content)
            self.log_hint.configure(text=f"日志已导出: {path}")
        except OSError as exc:
            self.log_hint.configure(text=f"导出失败: {exc}")

    # ---------- 刷新 ----------
    def _refresh_current(self):
        index = self.notebook.index(self.notebook.select())
        if index == 0:
            self._load_device()
        elif index == 1:
            self._load_network()
