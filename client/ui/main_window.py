# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""主窗口：设备列表、多设备标签页、工具栏与状态栏。"""

import os
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from ..core import constants as C
from ..core import settings
from ..core.logger import get_logger
from ..core.session_manager import SessionManager, SessionState
from ..features.clipboard_image import copy_image_to_clipboard
from ..features.clipboard_sync import ClipboardSync
from ..features.device_inspector import (DeviceInspector, char_to_keycode,
                                        KEY_DEL, KEY_DPAD_DOWN, KEY_DPAD_LEFT,
                                        KEY_DPAD_RIGHT, KEY_DPAD_UP, KEY_ENTER, KEY_TAB)
from ..features.perf_monitor import PerfMonitor
from .info_center import InfoCenter
from .package_dialog import PackageDialog
from .quick_panel import QuickPanel
from .status_bar import StatusBar
from .theme import config_path, theme
from .toolbar import Toolbar
from .video_canvas import VideoCanvas

LOG = get_logger("ui")

try:  # 可选依赖：支持资源管理器拖拽
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _BASE_WINDOW = TkinterDnD.Tk
    _DND_AVAILABLE = True
except Exception:  # pragma: no cover - 环境缺失时降级为按钮操作
    _BASE_WINDOW = tk.Tk
    _DND_AVAILABLE = False


class MainWindow(_BASE_WINDOW):
    def __init__(self):
        super().__init__()
        theme.load()
        theme.apply(self)
        theme.subscribe(self._on_theme_changed)
        self.title(f"{C.APP_NAME} {C.APP_VERSION}")
        self.geometry("1180x760")
        self.minsize(960, 640)

        self.sessions = SessionManager()
        self.devices = []
        self.current_sn = None
        self.tabs = {}
        self.recording_session = None
        self.fps_mode = settings.get("fps_mode", C.FPS_MODE_AUTO)
        self.inspector = DeviceInspector(self.sessions.manager)
        self.perf = PerfMonitor(self.sessions.manager.hdc_path)
        self.perf.start()
        self._key_buffer = []
        self._key_job = None
        self._info_window = None
        self._quick_window = None

        self.clipboard_sync = ClipboardSync(
            send_callback=self._send_clipboard_to_device,
            fallback_callback=self._type_text_on_device,
            get_local=self._read_clipboard,
            set_local=self._write_clipboard,
        )

        self._build_ui()
        self._build_menu()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._refresh_devices)
        self.after(500, self._status_tick)
        self.after(600, self._clipboard_tick)

    # ---------- 界面 ----------
    def _build_ui(self):
        container = ttk.Frame(self)
        container.pack(fill="both", expand=True)

        left = ttk.Frame(container, width=300)
        left.pack(side="left", fill="y", padx=(6, 0), pady=6)
        left.pack_propagate(False)

        ttk.Label(left, text="设备列表").pack(anchor="w")
        self.device_tree = ttk.Treeview(
            left, columns=("model", "version"), show="tree headings", selectmode="extended",
            height=12)
        self.device_tree.heading("#0", text="SN")
        self.device_tree.heading("model", text="型号")
        self.device_tree.heading("version", text="系统")
        self.device_tree.column("#0", width=120, anchor="w")
        self.device_tree.column("model", width=80, anchor="w")
        self.device_tree.column("version", width=90, anchor="w")
        self.device_tree.bind("<Double-1>", self._on_device_double_click)
        self.device_tree.pack(fill="both", expand=True, pady=4)

        buttons = ttk.Frame(left)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="刷新", command=self._refresh_devices).pack(side="left")
        ttk.Button(buttons, text="连接", command=self._connect_selected).pack(side="left", padx=4)
        ttk.Button(buttons, text="断开", command=self._disconnect_selected).pack(side="left")

        ttk.Label(left, text="提示: 直接点连接可连全部设备，或勾选多选指定设备，最多 4 台",
                  wraplength=280, style="Muted.TLabel").pack(anchor="w", pady=(8, 0))

        right = ttk.Frame(container)
        right.pack(side="left", fill="both", expand=True, padx=6, pady=6)

        self.toolbar = Toolbar(right, [
            ("主页", lambda: self._send_key(C.KEY_HOME)),
            ("返回", lambda: self._send_key(C.KEY_BACK)),
            ("音量+", lambda: self._send_key(C.KEY_VOLUME_UP)),
            ("音量-", lambda: self._send_key(C.KEY_VOLUME_DOWN)),
            ("电源", lambda: self._send_key(C.KEY_POWER)),
            ("解锁", self._unlock),
            ("截图", self._screenshot),
            ("录屏", self._toggle_record),
            ("剪贴板", self._toggle_clipboard),
            ("音频", self._toggle_audio),
            ("安装HAP", self._install_hap),
            ("应用", self._open_apps),
            ("推送文件", self._push_files),
            ("重启", self._reboot),
            ("信息", lambda: self._open_info("device")),
            ("面板", self._open_quick),
            ("群控", self._toggle_group),
        ])
        self.toolbar.pack(fill="x")
        self.toolbar.set_enabled(False)

        self.notebook = ttk.Notebook(right)
        self.notebook.pack(fill="both", expand=True, pady=4)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.notebook.bind("<Button-3>", self._on_tab_right_click)

        self.status = StatusBar(right)
        self.status.pack(fill="x")

        if _DND_AVAILABLE:
            try:
                self.drop_target_register(DND_FILES)
                self.dnd_bind("<<Drop>>", self._on_drop_files)
            except Exception:
                pass

    def _build_menu(self):
        menu = self._new_menu(self)
        device_menu = self._new_menu(menu)
        device_menu.add_command(label="刷新设备", command=self._refresh_devices)
        device_menu.add_command(label="连接所选", command=self._connect_selected)
        device_menu.add_command(label="断开所选", command=self._disconnect_selected)
        device_menu.add_separator()
        device_menu.add_command(label="重启设备", command=self._reboot)
        menu.add_cascade(label="设备", menu=device_menu)

        feature_menu = self._new_menu(menu)
        feature_menu.add_command(label="截图", command=self._screenshot)
        feature_menu.add_command(label="截图到剪贴板", command=self._copy_screenshot)
        feature_menu.add_command(label="开始/停止录屏", command=self._toggle_record)
        fps_menu = self._new_menu(feature_menu)
        self.fps_var = tk.StringVar(value=self.fps_mode)
        for mode, label in ((C.FPS_MODE_SAVER, "省电（约11fps）"),
                            (C.FPS_MODE_AUTO, "均衡（自动）"),
                            (C.FPS_MODE_SMOOTH, "流畅（约25fps）")):
            fps_menu.add_radiobutton(label=label, value=mode, variable=self.fps_var,
                                     command=lambda m=mode: self._set_fps_mode(m))
        feature_menu.add_cascade(label="流畅度", menu=fps_menu)
        feature_menu.add_command(label="应用管理", command=self._open_apps)
        feature_menu.add_command(label="安装 HAP", command=self._install_hap)
        feature_menu.add_command(label="推送文件", command=self._push_files)
        menu.add_cascade(label="功能", menu=feature_menu)

        info_menu = self._new_menu(menu)
        info_menu.add_command(label="设备信息", command=lambda: self._open_info("device"))
        info_menu.add_command(label="网络信息", command=lambda: self._open_info("network"))
        info_menu.add_command(label="网络诊断", command=lambda: self._open_info("diagnose"))
        info_menu.add_command(label="命令终端", command=lambda: self._open_info("terminal"))
        info_menu.add_command(label="日志查看", command=lambda: self._open_info("log"))
        info_menu.add_separator()
        info_menu.add_command(label="快捷面板", command=self._open_quick)
        info_menu.add_checkbutton(label="群控（多设备同步操作）", command=self._toggle_group)
        menu.add_cascade(label="信息与工具", menu=info_menu)

        appearance_menu = self._new_menu(menu)
        self.theme_var = tk.StringVar(value=theme.name)
        appearance_menu.add_radiobutton(label="深色", value="dark", variable=self.theme_var,
                                        command=lambda: self._set_theme("dark"))
        appearance_menu.add_radiobutton(label="浅色", value="light", variable=self.theme_var,
                                        command=lambda: self._set_theme("light"))
        appearance_menu.add_separator()
        appearance_menu.add_command(label="编辑颜色配置…", command=self._edit_theme_config)
        appearance_menu.add_command(label="重新加载主题", command=self._reload_theme)
        menu.add_cascade(label="外观", menu=appearance_menu)

        help_menu = self._new_menu(menu)
        help_menu.add_command(label="关于", command=lambda: messagebox.showinfo(
            "关于",
            f"{C.APP_NAME} {C.APP_VERSION}\nOpenHarmony 投屏与设备管理\n\n"
            f"作者：lam\n邮箱：lglin506124204@gmail.com"))
        menu.add_cascade(label="帮助", menu=help_menu)
        self.configure(menu=menu)
        # 画面获得焦点时 Ctrl+V 把 PC 剪贴板文本粘贴到设备当前输入框
        self.bind_all("<Control-v>", self._on_paste)

    def _new_menu(self, parent):
        menu = tk.Menu(parent, tearoff=False)
        theme.style_menu(menu)
        return menu

    def _set_theme(self, name: str):
        theme.set(name)
        self.theme_var.set(theme.name)

    def _on_theme_changed(self):
        # tk.Menu 不跟随 ttk 样式，切换主题后延时重建菜单套用新配色
        self.after(10, self._build_menu)

    def _edit_theme_config(self):
        theme.save()
        try:
            os.startfile(config_path())
        except OSError:
            messagebox.showwarning("主题配置", f"无法打开配置文件：\n{config_path()}")

    def _reload_theme(self):
        theme.load()
        self.theme_var.set(theme.name)
        theme.refresh()

    def _set_fps_mode(self, mode: str):
        """流畅度档位：调整截图并发数，并限制客户端渲染帧率。"""
        settings.set("fps_mode", mode)
        self.fps_mode = mode
        render_fps = C.FPS_MODE_RENDER.get(mode, 30)
        for session in self.sessions.sessions():
            session.set_fps_mode(mode)
        for _frame, canvas in self.tabs.values():
            canvas.set_fps_limit(render_fps)
        self.status.set_hint(
            f"流畅度: {C.FPS_MODE_LABELS.get(mode, mode)}"
            f"（采集 {C.FPS_MODE_WORKERS.get(mode, 3)} 路）")

    # ---------- 设备 ----------
    def _refresh_devices(self):
        def worker():
            try:
                devices = self.sessions.discover()
            except Exception as exc:
                LOG.error("刷新设备失败: %s", exc)
                devices = []
            self.after(0, lambda: self._fill_devices(devices))

        threading.Thread(target=worker, daemon=True).start()

    def _fill_devices(self, devices):
        self.devices = devices
        self.device_tree.delete(*self.device_tree.get_children())
        for device in devices:
            self.device_tree.insert("", "end", iid=device.sn, text=device.sn,
                                    values=(device.model, device.version))
        LOG.info("发现 %s 台设备: %s", len(devices),
                 ", ".join(f"{d.model}({d.version})" for d in devices) or "无")
        self.status.set_hint(f"发现 {len(devices)} 台设备")

    def _selected_devices(self):
        return [d for d in self.devices if d.sn in self.device_tree.selection()]

    def _connect_selected(self):
        selected = self._selected_devices()
        if not selected:
            # 未选择时直接连接列表中所有未连接的设备
            selected = [d for d in self.devices if self.sessions.get(d.sn) is None]
        if not selected:
            self.status.set_hint("没有可连接的设备")
            return
        if len(self.sessions.sessions()) + len(selected) > C.MAX_DEVICES:
            messagebox.showwarning("提示", f"最多同时连接 {C.MAX_DEVICES} 台设备")
            return
        for device in selected:
            self._connect_device(device)

    def _on_device_double_click(self, _event):
        """双击设备行直接连接该设备。"""
        sn = self.device_tree.focus()
        device = next((d for d in self.devices if d.sn == sn), None)
        if device is not None:
            self._connect_device(device)

    def _connect_device(self, device):
        existing = self.sessions.get(device.sn)
        if existing is not None:
            self.status.set_hint(f"{device.display_name} 已在投屏")
            return
        try:
            session = self.sessions.create_session(device, on_state=self._on_session_event)
        except RuntimeError as exc:
            messagebox.showwarning("提示", str(exc))
            return

        self.status.set_hint(f"正在连接 {device.display_name} ...")
        self._add_tab(session)

        def worker():
            ok, message, _mode = session.start()
            self.after(0, lambda: self._after_connect(session, ok, message))

        threading.Thread(target=worker, daemon=True).start()

    def _after_connect(self, session, ok, message):
        if ok:
            self.perf.watch(session.device.sn)
            self.status.set_hint(f"{session.device.display_name} 已连接 ({session.mode})")
            self._select_tab(session.device.sn)
        else:
            self.status.set_hint(f"{session.device.display_name} 连接失败: {message}")
            messagebox.showwarning("连接失败", f"{session.device.display_name}\n{message}")
        self._update_toolbar()

    def _disconnect_selected(self):
        selection = self.device_tree.selection()
        # 优先关闭当前标签页
        if self.current_sn and self.current_sn not in selection:
            selection = (self.current_sn,)
        for sn in selection:
            session = self.sessions.get(sn)
            if session is None:
                continue
            self._drop_recording(sn)
            self.sessions.close_session(sn)
            self._remove_tab(sn)
        self._update_toolbar()

    # ---------- 标签页 ----------
    def _add_tab(self, session):
        frame = ttk.Frame(self.notebook)
        canvas = VideoCanvas(frame, session)
        canvas.set_fps_limit(C.FPS_MODE_RENDER.get(self.fps_mode, 30))
        canvas.pack(fill="both", expand=True)
        canvas.bind("<Key>", self._on_canvas_key)
        self.notebook.add(frame, text=session.device.display_name)
        self.tabs[session.device.sn] = (frame, canvas)

    def _remove_tab(self, sn):
        item = self.tabs.pop(sn, None)
        if item is None:
            return
        frame, _canvas = item
        self.notebook.forget(frame)
        if self.current_sn == sn:
            self.current_sn = None

    def _select_tab(self, sn):
        item = self.tabs.get(sn)
        if item is None:
            return
        self.notebook.select(item[0])
        self.current_sn = sn

    def _on_tab_changed(self, _event=None):
        try:
            index = self.notebook.index(self.notebook.select())
        except tk.TclError:
            return
        frames = list(self.tabs.values())
        if 0 <= index < len(frames):
            for sn, (frame, _canvas) in self.tabs.items():
                if frame is frames[index][0]:
                    self.current_sn = sn
                    break
        self._update_toolbar()

    # ---------- 标签页右键菜单 ----------
    def _sn_of_tab_index(self, index: int):
        tabs = self.notebook.tabs()
        if not (0 <= index < len(tabs)):
            return None
        tab_id = tabs[index]
        for sn, (frame, _canvas) in self.tabs.items():
            if str(frame) == tab_id:
                return sn
        return None

    def _on_tab_right_click(self, event):
        try:
            index = self.notebook.index(f"@{event.x},{event.y}")
        except tk.TclError:
            return  # 点在标签栏空白处
        sn = self._sn_of_tab_index(index)
        if sn is None:
            return
        session = self.sessions.get(sn)
        if session is None:
            return
        menu = self._new_menu(self)
        menu.add_command(label=f"关闭连接 {session.device.display_name}",
                         command=lambda: self._close_session(sn))
        menu.add_command(label="打开信息中心",
                         command=lambda: self._open_info_for(sn))
        menu.add_separator()
        menu.add_command(label="复制设备 SN",
                         command=lambda: (self.clipboard_clear(),
                                          self.clipboard_append(sn),
                                          self.status.set_hint(f"已复制 SN: {sn}")))
        menu.add_command(label="关闭全部连接", command=self._close_all_sessions)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _close_session(self, sn: str):
        session = self.sessions.get(sn)
        name = session.device.display_name if session is not None else sn
        self._drop_recording(sn)
        self.sessions.close_session(sn)
        self._remove_tab(sn)
        self.perf.unwatch(sn)
        self._update_toolbar()
        self.status.set_hint(f"已关闭 {name} 的连接")

    def _close_all_sessions(self):
        for sn in list(self.tabs.keys()):
            self._drop_recording(sn)
            self.sessions.close_session(sn)
            self._remove_tab(sn)
            self.perf.unwatch(sn)
        self._update_toolbar()
        self.status.set_hint("已关闭全部连接")

    def _open_info_for(self, sn: str):
        self._select_tab(sn)
        self._open_info("device")

    def _current_session(self):
        if self.current_sn is None:
            return None
        return self.sessions.get(self.current_sn)

    def _on_session_event(self, session, kind, payload):
        if kind == "clipboard":
            direction, hash_value, text = payload
            self.after(0, lambda: self.clipboard_sync.handle_remote(direction, hash_value, text))
        elif kind == "state":
            state = payload
            if state in (SessionState.ERROR, SessionState.CLOSED):
                # 连接断开或连接失败时关闭该设备的画面
                self.after(0, lambda: self._on_session_lost(session))
        elif kind == "clipboard_unavailable":
            self.after(0, lambda: self.status.set_hint("设备剪贴板不可用，已切换为仅发送文本"))

    def _on_session_lost(self, session):
        """会话断开或连接失败：关闭对应画面，避免留下黑屏标签页。"""
        sn = session.device.sn
        if sn not in self.tabs:
            return
        name = session.device.display_name
        self._drop_recording(sn)
        self.sessions.close_session(sn)
        self._remove_tab(sn)
        self._update_toolbar()
        self.status.set_hint(f"{name} 连接已断开，画面已关闭")

    # ---------- 工具栏动作 ----------
    def _update_toolbar(self):
        session = self._current_session()
        self.toolbar.set_enabled(session is not None)
        if session is not None:
            self.status.set_device(session.device.display_name)
            self.status.set_mode(session.mode)
        else:
            self.status.set_device("未选择设备")
            self.status.set_mode("-")
            self.status.set_stats("-")

    def _send_key(self, keycode: int):
        session = self._current_session()
        if session is not None:
            session.key(keycode)

    def _unlock(self):
        session = self._current_session()
        if session is not None:
            session.unlock()

    # ---------- 信息与工具 ----------
    def _open_info(self, tab: str = "device"):
        session = self._current_session()
        if session is None:
            messagebox.showinfo("提示", "请先连接设备")
            return
        if self._info_window is not None and self._info_window.winfo_exists():
            if self._info_window.session is session:
                self._info_window.notebook.select(("device", "network", "diagnose",
                                                   "terminal", "log").index(tab))
                self._info_window.lift()
                return
            self._info_window.destroy()
        self._info_window = InfoCenter(self, session, self.inspector, start_tab=tab)

    def _open_quick(self):
        session = self._current_session()
        if session is None:
            messagebox.showinfo("提示", "请先连接设备")
            return
        if self._quick_window is not None and self._quick_window.winfo_exists():
            if self._quick_window.session is session:
                self._quick_window.lift()
                return
            self._quick_window.destroy()
        self._quick_window = QuickPanel(self, session, self.inspector,
                                        on_screenshot=self._copy_screenshot)

    def _toggle_group(self):
        self.sessions.group_enabled = not self.sessions.group_enabled
        enabled = self.sessions.group_enabled
        self.toolbar.set_text("群控", "群控:开" if enabled else "群控")
        count = len([s for s in self.sessions.sessions()
                     if s.state in (SessionState.STREAMING, SessionState.SNAPSHOT)])
        self.status.set_hint(
            f"群控已开启，点击/滑动/按键将同时下发到 {count} 台设备" if enabled else "群控已关闭")

    # ---------- PC 键盘输入 ----------
    def _on_canvas_key(self, event):
        session = self._current_session()
        if session is None:
            return "break"
        special = {"BackSpace": KEY_DEL, "Return": KEY_ENTER, "KP_Enter": KEY_ENTER,
                   "Tab": KEY_TAB, "Up": KEY_DPAD_UP, "Down": KEY_DPAD_DOWN,
                   "Left": KEY_DPAD_LEFT, "Right": KEY_DPAD_RIGHT}
        if event.keysym in special:
            self._flush_keys()
            session.key(special[event.keysym])
            return "break"
        code = char_to_keycode(event.char)
        if code is None:
            return "break"
        self._key_buffer.append(code)
        if self._key_job is not None:
            self.after_cancel(self._key_job)
        self._key_job = self.after(160, self._flush_keys)
        return "break"

    def _flush_keys(self):
        self._key_job = None
        if not self._key_buffer:
            return
        codes, self._key_buffer = self._key_buffer, []
        session = self._current_session()
        if session is not None:
            threading.Thread(target=session.type_keys, args=(codes,), daemon=True).start()

    def _screenshot(self):
        session = self._current_session()
        if session is None:
            return
        directory = os.path.join(os.getcwd(), "screenshots")
        path = os.path.join(directory, f"screenshot_{session.device.sn[-6:]}_"
                                      f"{datetime.now():%Y%m%d_%H%M%S}.png")
        image, _ = session.get_frame()
        if image is None:
            messagebox.showwarning("截图失败", "当前没有可用画面")
            return
        saved = session.save_screenshot(path)
        copied = copy_image_to_clipboard(image)
        if saved and copied:
            self.status.set_hint(f"截图已保存并复制到剪贴板: {path}")
        elif saved:
            self.status.set_hint(f"截图已保存: {path}（剪贴板写入失败）")
        elif copied:
            self.status.set_hint("截图已复制到剪贴板（文件保存失败）")
        else:
            messagebox.showwarning("截图失败", "截图与剪贴板写入均失败")

    def _copy_screenshot(self) -> str:
        """把当前画面复制到系统剪贴板；失败时退化为保存 PNG。"""
        session = self._current_session()
        if session is None:
            return "请先连接设备"
        image, _ = session.get_frame()
        if image is None:
            return "当前没有可用画面"
        if copy_image_to_clipboard(image):
            self.status.set_hint("截图已复制到系统剪贴板")
            return "截图已复制到系统剪贴板"
        directory = os.path.join(os.getcwd(), "screenshots")
        path = os.path.join(directory, f"screenshot_{session.device.sn[-6:]}_"
                                      f"{datetime.now():%Y%m%d_%H%M%S}.png")
        if session.save_screenshot(path):
            self.status.set_hint(f"剪贴板写入失败，已保存文件: {path}")
            return f"剪贴板失败，已保存: {os.path.basename(path)}"
        self.status.set_hint("剪贴板写入失败")
        return "剪贴板写入失败"

    def _toggle_record(self):
        if self.recording_session is not None:
            self._stop_recording()
            return
        session = self._current_session()
        if session is None:
            return
        directory = os.path.join(os.getcwd(), "recordings")
        path = os.path.join(directory, f"record_{session.device.sn[-6:]}_"
                                      f"{datetime.now():%Y%m%d_%H%M%S}.mp4")
        if session.start_recording(path):
            self.recording_session = session
            self._set_recording_ui(True)
            self.status.set_hint(f"● 录屏中: {path}")
        else:
            messagebox.showwarning("录屏", "无法开始录屏（缺少 PyAV？）")

    def _stop_recording(self):
        session, self.recording_session = self.recording_session, None
        if session is not None:
            session.stop_recording()
        self._set_recording_ui(False)
        self.status.set_hint("录屏已停止")

    def _set_recording_ui(self, active: bool):
        """录屏中把工具栏按钮改成红色“停止录屏”，结束后还原。"""
        self.toolbar.set_text("录屏", "停止录屏" if active else "录屏")
        self.toolbar.set_style("录屏", "Danger.TButton" if active else "TButton")

    def _drop_recording(self, sn: str):
        """会话关闭时复位录屏状态（录制器由会话自身停止）。"""
        session = self.recording_session
        if session is not None and session.device.sn == sn:
            self.recording_session = None
            self._set_recording_ui(False)

    def _toggle_clipboard(self):
        if self.clipboard_sync.enabled:
            self.clipboard_sync.stop()
            self.status.set_hint("剪贴板同步已关闭")
            return
        session = self._current_session()
        if session is None:
            return
        self.clipboard_sync.start()
        # 设备端 Pasteboard 不可用时降级为 uinput 文本输入
        self.clipboard_sync.device_supported = session.clipboard_supported
        if not session.clipboard_supported:
            self.status.set_hint("设备剪贴板不可用，改为仅发送文本（uinput）")
        else:
            self.status.set_hint("剪贴板同步已开启")

    def _toggle_audio(self):
        session = self._current_session()
        if session is None:
            return
        session.audio_enabled = not session.audio_enabled
        if session.audio_enabled:
            session.audio.start(session.config.audio_codec, session.config.audio_sample_rate,
                                session.config.audio_channels)
        else:
            session.audio.stop()
        self.status.set_hint(f"音频 {'开启' if session.audio_enabled else '关闭'}")

    def _send_clipboard_to_device(self, text: str):
        session = self._current_session()
        if session is not None:
            session.send_clipboard(text)

    def _read_clipboard(self) -> str:
        try:
            return self.clipboard_get()
        except Exception:
            return ""

    def _write_clipboard(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)

    def _clipboard_tick(self):
        if self.clipboard_sync.enabled:
            self.clipboard_sync.poll()
        self.after(500, self._clipboard_tick)

    def _on_paste(self, _event=None):
        """Ctrl+V：把 PC 剪贴板文本粘贴到设备当前输入框。"""
        focused = self.focus_get()
        if isinstance(focused, (tk.Entry, ttk.Entry, tk.Text)):
            return
        session = self._current_session()
        if session is None:
            return "break"
        text = self._read_clipboard()
        if not text:
            self.status.set_hint("剪贴板为空")
            return "break"
        if session.clipboard_supported:
            session.send_clipboard(text)
            self.status.set_hint("已发送剪贴板到设备")
        elif session.input_text(text):
            self.status.set_hint("已粘贴到设备输入框")
        else:
            self.status.set_hint("粘贴失败：请先在设备画面上点击输入框")
        return "break"

    def _type_text_on_device(self, text: str):
        session = self._current_session()
        if session is not None:
            ok = session.input_text(text)
            self.status.set_hint("已发送文本到设备" if ok else "文本发送失败：请先在设备上点击输入框")

    def _install_hap(self):
        path = filedialog.askopenfilename(title="选择 HAP", filetypes=[("HAP", "*.hap")])
        if not path:
            return
        self._install_hap_file(path)

    def _install_hap_file(self, path: str):
        session = self._current_session()
        if session is None:
            return
        self.status.set_hint(f"正在安装 {os.path.basename(path)} ...")

        def worker():
            ok, message = session.packages.install_hap(path)
            self.after(0, lambda: self._after_install(ok, message))

        threading.Thread(target=worker, daemon=True).start()

    def _after_install(self, ok, message):
        self.status.set_hint(message)
        if not ok:
            messagebox.showerror("安装失败", message)

    def _open_apps(self):
        session = self._current_session()
        if session is not None:
            PackageDialog(self, session)

    def _push_files(self):
        paths = filedialog.askopenfilenames(title="选择要推送的文件")
        for path in paths:
            self._push_file(path)

    def _push_file(self, path: str):
        session = self._current_session()
        if session is None:
            return
        if path.lower().endswith(".hap"):
            self._install_hap_file(path)
            return

        def worker():
            ok, message = session.files.push(path)
            self.after(0, lambda: self.status.set_hint(
                f"已推送: {message}" if ok else f"推送失败: {message}"))

        threading.Thread(target=worker, daemon=True).start()

    def _on_drop_files(self, event):
        paths = self.tk.splitlist(event.data)
        for path in paths:
            self._push_file(path)

    def _reboot(self):
        session = self._current_session()
        if session is None:
            return
        if not messagebox.askyesno("确认重启", f"重启 {session.device.display_name} ?"):
            return
        sn = session.device.sn
        session.packages.reboot()
        self.status.set_hint("设备重启中，等待上线 ...")

        def worker():
            ok = session.manager.wait_for_device(sn, timeout=60)
            if ok:
                session.manager.start_service(sn)
                session.manager.start_service(sn, "ohscrcpy_mini_snap")
            self.after(0, lambda: self._after_reboot(sn, ok))

        threading.Thread(target=worker, daemon=True).start()

    def _after_reboot(self, sn, ok):
        if ok:
            self.status.set_hint("设备已上线，正在恢复会话 ...")
            session = self.sessions.get(sn)
            if session is not None:
                self.sessions.close_session(sn)
                self._remove_tab(sn)
                device = next((d for d in self.devices if d.sn == sn), None)
                if device is not None:
                    self._connect_device(device)
        else:
            messagebox.showwarning("重启", "等待设备上线超时，请手动重新连接")

    # ---------- 状态刷新 ----------
    def _status_tick(self):
        session = self._current_session()
        if session is not None:
            stats = session.stats or {}
            fps = stats.get("fps", 0)
            cpu, mem = self.perf.latest(session.device.sn)
            self.status.set_stats(f"{fps} fps | CPU {cpu:.0f}% | 内存 {mem:.0f}%")
            self.status.set_mode(f"{session.mode} {session.config.width}x{session.config.height}")
        self.after(500, self._status_tick)

    def _on_close(self):
        try:
            if self.recording_session is not None:
                self._stop_recording()
            self.clipboard_sync.stop()
            self.perf.stop()
            self.sessions.close_all()
        finally:
            self.destroy()
