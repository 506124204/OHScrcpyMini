# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""多设备会话管理：连接、降级、输入与控制。"""

import json
import os
import socket
import threading
import time
from enum import Enum

from . import constants as C
from . import settings
from .audio_player import AudioPlayer
from .decoder import H264Decoder, decode_jpeg
from .device_manager import DeviceInfo, DeviceManager
from .logger import get_logger
from .protocol import StreamConfig
from .snapshot_client import SnapshotClient
from .stream_client import StreamClient
from .tcp_client import StreamError

LOG = get_logger("session")


def _port_available(port: int) -> bool:
    """检测本地端口是否可绑定（避免沿用上一个会话残留的转发端口）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


class SessionState(Enum):
    IDLE = "空闲"
    CONNECTING = "连接中"
    STREAMING = "投屏中"
    SNAPSHOT = "截图模式"
    ERROR = "异常"
    CLOSED = "已关闭"


class DeviceSession:
    def __init__(self, device: DeviceInfo, manager: DeviceManager, local_port: int,
                 on_state=None):
        self.device = device
        self.manager = manager
        self.local_port = local_port
        self.on_state = on_state
        self.hub = None

        self.state = SessionState.IDLE
        self.last_error = ""
        self.config = StreamConfig()
        self.mode = C.MODE_H264
        self.stats = {}
        self.audio_enabled = True
        self.audio_available = False
        self.clipboard_supported = True
        self.clipboard_enabled = False
        # 流畅度档位：auto 自动调节，saver/smooth 固定并发数
        self.fps_mode = settings.get("fps_mode", C.FPS_MODE_AUTO)

        self._stream = None
        self._snapshot = None
        self._forward_remote = None
        # 当前生效的截图通道画质请求（width/height/workers），供自动调节对比
        self._capture_request = {}
        self._decoder = H264Decoder()
        self.audio = AudioPlayer()
        self.recorder = None
        self._frame_lock = threading.Lock()
        self._latest_frame = None
        self._frame_seq = 0
        self._stop_event = threading.Event()
        # 画面分辨率与设备原生分辨率不一致时，输入坐标需要缩放
        self.input_size = (0, 0)
        self._scale_x = 1.0
        self._scale_y = 1.0
        # 最近一次点击的原生坐标，剪贴板文本注入需要用它定位输入框
        self.last_tap = None

        from ..features.file_transfer import FileTransfer
        from ..features.package_manager import PackageManager

        self.packages = PackageManager(manager, device.sn)
        self.files = FileTransfer(manager, device.sn)

    # ---------- 生命周期 ----------
    def start(self):
        """返回 (成功, 描述, 模式)。"""
        self._set_state(SessionState.CONNECTING)
        result = self._try_stream(C.DEVICE_PORT_H264, C.MODE_H264)
        if not result[0]:
            LOG.info("%s H.264 通道不可用(%s)，尝试截图服务", self.device.sn, result[1])
            result = self._try_stream(C.DEVICE_PORT_SNAPSHOT, C.MODE_SNAPSHOT)
        if not result[0]:
            LOG.info("%s 服务端通道均不可用(%s)，使用本地截图", self.device.sn, result[1])
            result = self._start_local_snapshot()
        if result[0]:
            self._set_state(SessionState.SNAPSHOT if self.mode == C.MODE_SNAPSHOT
                            else SessionState.STREAMING)
        else:
            self.last_error = result[1]
            self._set_state(SessionState.ERROR)
        return result

    def stop(self):
        self._stop_event.set()
        if self._stream is not None:
            self._stream.close()
            self._stream = None
        if self._snapshot is not None:
            self._snapshot.stop()
            self._snapshot = None
        self.audio.stop()
        if self.recorder is not None:
            self.recorder.stop()
        self.manager.remove_port_forwarding(self.device.sn, self.local_port, self._forward_remote)
        self._forward_remote = None
        self._set_state(SessionState.CLOSED)

    def _try_stream(self, remote_port: int, expected_mode: str):
        if self._forward_remote is not None:
            self.manager.remove_port_forwarding(self.device.sn, self.local_port, self._forward_remote)
            self._forward_remote = None
        # 截图通道按设备原生分辨率协商，由服务端并发抓帧提升流畅度
        overrides = self._snapshot_request() if remote_port == C.DEVICE_PORT_SNAPSHOT else None
        client = None
        config = None
        last_error = "端口转发失败"
        for port in self._local_port_candidates():
            if not self.manager.setup_port_forwarding(self.device.sn, port, remote_port):
                last_error = f"端口转发失败({port})"
                continue
            self.local_port = port
            self._forward_remote = remote_port
            ok, detail, client, config = self._handshake(port, remote_port, overrides)
            if ok:
                break
            last_error = detail

        if client is None or config is None:
            return False, last_error

        self._stream = client
        # 服务端可能在握手后再次下发带 configChanged 的 CONFIG（如降级为截图通道），
        # 这里以客户端收到的最新配置为准，避免被握手时的初始配置覆盖。
        self.config = client.config or config
        self.mode = self.config.mode or expected_mode
        self._capture_request = dict(overrides) if overrides else {}
        self._update_input_mapping()
        if self.audio_enabled and config.audio_enabled and config.audio_codec not in ("none", ""):
            self.audio_available = self.audio.start(
                config.audio_codec, config.audio_sample_rate, config.audio_channels)
        LOG.info("%s 连接成功: %s %dx%d", self.device.sn, self.mode, config.width, config.height)
        if overrides is not None and self.mode == C.MODE_JPEG:
            threading.Thread(target=self._auto_tune, daemon=True).start()
        return True, "ok", self.mode

    def _handshake(self, port: int, remote_port: int, overrides: dict = None):
        """在已转发的本地端口上完成握手与首帧等待。"""
        client = StreamClient(
            port,
            on_config=self._on_config,
            on_video=self._on_video,
            on_jpeg=self._on_jpeg,
            on_audio=self._on_audio,
            on_stats=self._on_stats,
            on_error=self._on_error,
            on_clipboard=self._on_clipboard,
            on_closed=self._on_closed,
        )
        try:
            ack_payload = json.dumps(overrides).encode("utf-8") if overrides else b""
            config = client.handshake(C.CONFIG_TIMEOUT, ack_payload=ack_payload)
        except (StreamError, OSError) as exc:
            LOG.info("握手失败 %s:%s (%s)", self.device.sn, remote_port, exc)
            client.close()
            self._drop_forward(remote_port)
            return False, str(exc), None, None

        client.start()
        if not self._wait_first_frame(client, C.CONFIG_TIMEOUT):
            detail = "未收到视频帧"
            if client.fatal_error is not None:
                detail = f"{client.fatal_error[0]} {client.fatal_error[1]}"
            LOG.info("%s:%s 首帧失败 (%s)", self.device.sn, remote_port, detail)
            client.close()
            self._drop_forward(remote_port)
            return False, detail, None, None
        return True, "ok", client, config

    def _drop_forward(self, remote_port: int) -> None:
        self.manager.remove_port_forwarding(self.device.sn, self.local_port, remote_port)
        self._forward_remote = None

    def _local_port_candidates(self, limit: int = 4):
        """当前端口优先，其后补充 3 个系统层面可绑定的备选端口。"""
        ports = [self.local_port]
        for port in range(C.LOCAL_PORT_BASE, C.LOCAL_PORT_MAX + 1):
            if port == self.local_port or not _port_available(port):
                continue
            ports.append(port)
            if len(ports) >= limit:
                break
        return ports

    def _wait_first_frame(self, client: StreamClient, timeout: float) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if client.first_frame_event.wait(0.2):
                return True
            if client.fatal_error is not None:
                return False
        return False

    def _start_local_snapshot(self):
        width, height = self.manager.get_screen_size(self.device.sn, (1280, 720))
        self._snapshot = SnapshotClient(self.device.sn, self.manager, self._on_snapshot_frame,
                                        on_lost=self._on_local_disconnect)
        self._snapshot.start()
        self.mode = C.MODE_SNAPSHOT
        self.config = StreamConfig(width=width, height=height, mode=C.MODE_SNAPSHOT,
                                   audio_enabled=False, audio_codec="none")
        self.input_size = (width, height)
        self._scale_x = 1.0
        self._scale_y = 1.0
        self._set_state(SessionState.SNAPSHOT)
        return True, "本地截图模式", C.MODE_SNAPSHOT

    def _on_local_disconnect(self):
        if self.state == SessionState.SNAPSHOT:
            self.last_error = "设备已断开"
            self._set_state(SessionState.ERROR)

    # ---------- 画质协商 ----------
    @staticmethod
    def _fit_capture_size(width: int, height: int,
                          max_width: int = C.MAX_CAPTURE_WIDTH,
                          max_height: int = C.MAX_CAPTURE_HEIGHT):
        """把分辨率等比缩放进上限内，并取偶数尺寸，避免画面变形。"""
        scale = min(1.0, max_width / max(1, width), max_height / max(1, height))
        return (max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2))

    def _target_capture_size(self):
        native = self.manager.get_screen_size(
            self.device.sn, (self.config.width or 1280, self.config.height or 720))
        return self._fit_capture_size(*native)

    def _fallback_capture_size(self):
        """帧率过低时的降级分辨率：保持宽高比，上限 1280x720。"""
        native = self.manager.get_screen_size(
            self.device.sn, (self.config.width or 1280, self.config.height or 720))
        return self._fit_capture_size(native[0], native[1], 1280, 720)

    def _snapshot_request(self):
        width, height = self._target_capture_size()
        workers = C.FPS_MODE_WORKERS.get(self.fps_mode, C.SNAPSHOT_DEFAULT_WORKERS)
        return {"width": width, "height": height, "workers": workers}

    def set_fps_mode(self, mode: str):
        """切换流畅度档位；截图会话会立即重启采集，其它通道忽略。"""
        if mode not in C.FPS_MODES or mode == self.fps_mode:
            return
        self.fps_mode = mode
        if self.mode == C.MODE_H264 or self._stream is None:
            return  # H.264 通道的帧率由服务端编码器决定
        width = self.config.width or 1280
        height = self.config.height or 720
        workers = C.FPS_MODE_WORKERS.get(mode, C.SNAPSHOT_DEFAULT_WORKERS)
        request = {"width": width, "height": height, "workers": workers}
        if self._stream.request_config(**request):
            self._capture_request = request
            LOG.info("%s 流畅度切换: %s（并发 %d）", self.device.sn,
                     C.FPS_MODE_LABELS.get(mode, mode), workers)

    def _auto_tune(self):
        """连接后按实测帧率自动调节截图通道的分辨率与并发数。"""
        stream = self._stream
        if stream is None:
            return
        if self.fps_mode != C.FPS_MODE_AUTO:
            return  # 用户指定了档位，不再自动改动
        target = self._target_capture_size()
        for _ in range(3):
            time.sleep(2.5)
            if self._stop_event.is_set() or self._stream is not stream:
                return
            start_seq, started = self._frame_seq, time.time()
            time.sleep(2.5)
            if self._stop_event.is_set() or self._stream is not stream:
                return
            fps = (self._frame_seq - start_seq) / max(0.5, time.time() - started)
            request = self._tune_request(fps, target)
            if request is None:
                return
            if not self._stream.request_config(**request):
                return
            self._capture_request = request
            LOG.info("%s 自动画质调整: 实测 %.1f fps -> %s", self.device.sn, fps, request)

    def _tune_request(self, fps: float, target):
        width, height = self.config.width, self.config.height
        workers = int(self._capture_request.get("workers", C.SNAPSHOT_DEFAULT_WORKERS))
        if fps < 6:
            fallback = self._fallback_capture_size()
            if width > fallback[0] or height > fallback[1]:
                return {"width": fallback[0], "height": fallback[1],
                        "workers": C.SNAPSHOT_MAX_WORKERS}
            if workers < C.SNAPSHOT_MAX_WORKERS:
                return {"width": width, "height": height, "workers": C.SNAPSHOT_MAX_WORKERS}
            return None
        if fps < 10 and workers < C.SNAPSHOT_MAX_WORKERS:
            return {"width": width, "height": height, "workers": C.SNAPSHOT_MAX_WORKERS}
        if fps > 16 and (width, height) != target:
            return {"width": target[0], "height": target[1],
                    "workers": C.SNAPSHOT_DEFAULT_WORKERS}
        return None

    # ---------- 回调 ----------
    def _on_config(self, config: StreamConfig):
        self.config = config
        if config.mode:
            self.mode = config.mode

    def _on_video(self, data: bytes, pts: int, key: bool):
        images = self._decoder.decode(data)
        for image in images:
            self._set_frame(image)

    def _on_jpeg(self, payload: bytes):
        image = decode_jpeg(payload)
        if image is not None:
            self._set_frame(image)

    def _on_snapshot_frame(self, image):
        self._set_frame(image)

    def _set_frame(self, image):
        with self._frame_lock:
            self._latest_frame = image
            self._frame_seq += 1
        if self.recorder is not None and self.recorder.active:
            self.recorder.push_image(image)

    def _on_audio(self, data: bytes, pts: int):
        if not self.audio_enabled:
            return
        if self.config.audio_codec == "pcm_s16le":
            self.audio.push(data)
            if self.recorder is not None and self.recorder.active:
                self.recorder.push_pcm(data)
        else:
            self.audio.push(data)

    def _on_stats(self, stats: dict):
        self.stats = stats

    def _on_error(self, code: int, message: str):
        self.last_error = f"{code} {message}".strip()
        if code == 1012:
            self.clipboard_supported = False
        LOG.warning("%s 服务端错误: %s", self.device.sn, self.last_error)

    def _on_clipboard(self, direction: int, hash_value: int, text: str):
        if self.on_state is not None:
            self.on_state(self, "clipboard", (direction, hash_value, text))

    def _on_closed(self):
        if self.state in (SessionState.STREAMING, SessionState.SNAPSHOT):
            self._set_state(SessionState.ERROR)
            self.last_error = self.last_error or "连接已断开"

    # ---------- 状态 ----------
    def _set_state(self, state: SessionState):
        self.state = state
        if self.on_state is not None:
            self.on_state(self, "state", state)

    # ---------- 帧 ----------
    def get_frame(self):
        with self._frame_lock:
            return self._latest_frame, self._frame_seq

    # ---------- 输入 ----------
    def _update_input_mapping(self):
        native = self.manager.get_screen_size(
            self.device.sn, (self.config.width, self.config.height))
        self.input_size = native
        self._scale_x = native[0] / max(1, self.config.width)
        self._scale_y = native[1] / max(1, self.config.height)
        LOG.info("%s 输入坐标映射: 画面 %dx%d -> 原生 %dx%d",
                 self.device.sn, self.config.width, self.config.height, native[0], native[1])

    def _to_input(self, x, y):
        if self._scale_x == 1.0 and self._scale_y == 1.0:
            return int(x), int(y)
        return int(round(x * self._scale_x)), int(round(y * self._scale_y))

    def tap(self, x: int, y: int):
        if self._grouped():
            self.hub.fanout("tap_local", x, y)
            return
        self.tap_local(x, y)

    def tap_local(self, x: int, y: int):
        input_x, input_y = self._to_input(x, y)
        self.last_tap = (input_x, input_y)
        self.manager.uinput_tap(self.device.sn, input_x, input_y)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 200):
        if self._grouped():
            self.hub.fanout("swipe_local", x1, y1, x2, y2, duration_ms)
            return
        self.swipe_local(x1, y1, x2, y2, duration_ms)

    def swipe_local(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 200):
        start_x, start_y = self._to_input(x1, y1)
        end_x, end_y = self._to_input(x2, y2)
        self.manager.uinput_swipe(self.device.sn, start_x, start_y, end_x, end_y, duration_ms)

    def key(self, keycode: int):
        if self._grouped():
            self.hub.fanout("key_local", keycode)
            return
        self.key_local(keycode)

    def key_local(self, keycode: int):
        self.manager.uinput_key(self.device.sn, keycode)

    def unlock(self):
        if self._grouped():
            self.hub.fanout("unlock_local")
            return
        self.unlock_local()

    def unlock_local(self):
        width, height = self.input_size if self.input_size[0] > 0 else (1080, 1920)
        start_x = width // 2
        self.manager.uinput_swipe(self.device.sn, start_x, int(height * 0.85),
                                  start_x, int(height * 0.30), 200)

    def type_keys(self, keycodes) -> bool:
        """批量注入按键码（PC 键盘输入用，一次 shell 调用减少开销）。"""
        codes = [str(code) for code in keycodes if code]
        if not codes:
            return False
        if self._grouped():
            self.hub.fanout("type_keys_local", codes)
            return True
        self.type_keys_local(codes)
        return True

    def type_keys_local(self, codes) -> None:
        command = "uitest uiInput keyEvent " + " ".join(str(code) for code in codes)
        self.manager.shell(self.device.sn, command, timeout=6 + len(codes))

    def _grouped(self) -> bool:
        return self.hub is not None and self.hub.group_enabled

    def type_text(self, text: str) -> bool:
        x, y = self.last_tap if self.last_tap else (None, None)
        return self.manager.input_text(self.device.sn, text, x, y)

    # ---------- 附加能力 ----------
    def save_screenshot(self, path: str) -> bool:
        image, _ = self.get_frame()
        if image is None:
            return False
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            image.save(path)
            return True
        except Exception as exc:
            LOG.error("保存截图失败: %s", exc)
            return False

    def send_clipboard(self, text: str) -> bool:
        if self._stream is not None:
            return self._stream.send_clipboard(text)
        return False

    def input_text(self, text: str) -> bool:
        """剪贴板降级：把文本注入到设备当前输入框。"""
        x, y = self.last_tap if self.last_tap else (None, None)
        return self.manager.input_text(self.device.sn, text, x, y)

    def start_recording(self, path: str) -> bool:
        from ..features.recorder import Recorder

        if self.recorder is None:
            self.recorder = Recorder()
        with_audio = self.audio_enabled and self.config.audio_codec == "pcm_s16le"
        return self.recorder.start(path, fps=min(30, self.config.fps or 15),
                                   with_audio=with_audio,
                                   audio_rate=self.config.audio_sample_rate,
                                   audio_channels=self.config.audio_channels)

    def stop_recording(self):
        if self.recorder is not None:
            self.recorder.stop()


class SessionManager:
    def __init__(self, hdc_path: str = None):
        self.manager = DeviceManager(hdc_path)
        self._sessions = {}
        self._lock = threading.Lock()
        # 群控开关：开启后点击、滑动、按键会同时下发到所有已连接设备
        self.group_enabled = False

    def discover(self):
        return self.manager.discover_devices()

    def create_session(self, device: DeviceInfo, on_state=None):
        with self._lock:
            if device.sn in self._sessions:
                return self._sessions[device.sn]
            if len(self._sessions) >= C.MAX_DEVICES:
                raise RuntimeError(f"最多同时连接 {C.MAX_DEVICES} 台设备")
            port = self._allocate_port()
            session = DeviceSession(device, self.manager, port, on_state=on_state)
            session.hub = self
            self._sessions[device.sn] = session
            return session

    def fanout(self, method: str, *args):
        """把动作下发到所有正在投屏的会话。"""
        for session in list(self._sessions.values()):
            if session.state not in (SessionState.STREAMING, SessionState.SNAPSHOT):
                continue
            try:
                getattr(session, method)(*args)
            except Exception as exc:  # 单台失败不影响其它设备
                LOG.warning("群控下发失败 %s: %s", session.device.sn, exc)

    def _allocate_port(self) -> int:
        used = {session.local_port for session in self._sessions.values()}
        for port in range(C.LOCAL_PORT_BASE, C.LOCAL_PORT_MAX + 1):
            if port in used or not _port_available(port):
                continue
            return port
        raise RuntimeError("本地端口已耗尽")

    def get(self, sn: str):
        return self._sessions.get(sn)

    def close_session(self, sn: str):
        with self._lock:
            session = self._sessions.pop(sn, None)
        if session is not None:
            session.stop()

    def close_all(self):
        for sn in list(self._sessions.keys()):
            self.close_session(sn)

    def sessions(self):
        return list(self._sessions.values())
