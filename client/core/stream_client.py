# Copyright 2026 lam <lglin506124204@gmail.com>
# SPDX-License-Identifier: Apache-2.0

"""视频流客户端：握手、收包、心跳与分发。"""

import json
import socket
import threading
import time

from . import constants as C
from .logger import get_logger
from .protocol import (
    StreamConfig,
    build_packet,
    build_clipboard,
    parse_clipboard,
    parse_error,
    split_timestamp,
)
from .tcp_client import StreamError, TcpClient

LOG = get_logger("stream")


class StreamClient(threading.Thread):
    def __init__(self, local_port: int,
                 on_config=None, on_video=None, on_jpeg=None, on_audio=None,
                 on_stats=None, on_error=None, on_clipboard=None, on_closed=None):
        super().__init__(daemon=True)
        self.local_port = local_port
        self.on_config = on_config
        self.on_video = on_video
        self.on_jpeg = on_jpeg
        self.on_audio = on_audio
        self.on_stats = on_stats
        self.on_error = on_error
        self.on_clipboard = on_clipboard
        self.on_closed = on_closed
        self.config: StreamConfig = None
        self.first_frame_event = threading.Event()
        self.fatal_error = None
        self.frame_count = 0
        self._client = TcpClient(local_port)
        self._stop_event = threading.Event()

    # ---------- 握手 ----------
    def handshake(self, timeout: float = C.CONFIG_TIMEOUT, ack_payload: bytes = b"") -> StreamConfig:
        self._client.connect(timeout)
        deadline = time.time() + timeout
        while time.time() < deadline:
            remaining = max(0.2, deadline - time.time())
            packet_type, _flags, payload = self._client.read_packet(remaining)
            if packet_type == C.PKT_CONFIG:
                self.config = StreamConfig.from_json(payload)
                self._client.send(build_packet(C.PKT_ACK, ack_payload))
                LOG.info("握手成功: %s %dx%d", self.config.mode, self.config.width, self.config.height)
                return self.config
            if packet_type == C.PKT_ERROR:
                code, message = parse_error(payload)
                raise StreamError(message or "服务端错误", code)
        raise StreamError("等待 CONFIG 超时", 1004)

    def close(self) -> None:
        self._stop_event.set()
        self._client.close()

    # ---------- 线程 ----------
    def run(self) -> None:
        last_rx = time.time()
        last_beat = 0.0
        while not self._stop_event.is_set():
            now = time.time()
            if now - last_beat >= C.HEARTBEAT_INTERVAL:
                try:
                    self._client.send(build_packet(C.PKT_HEARTBEAT))
                    last_beat = now
                except (StreamError, OSError):
                    break
            try:
                packet_type, flags, payload = self._client.read_packet(timeout=1.0)
            except socket.timeout:
                if time.time() - last_rx > C.SERVER_HEARTBEAT_TIMEOUT:
                    self._emit_error(1005, "服务端心跳超时")
                    break
                continue
            except (StreamError, OSError) as exc:
                if not self._stop_event.is_set():
                    LOG.info("连接结束: %s", exc)
                break

            last_rx = time.time()
            try:
                self._dispatch(packet_type, flags, payload)
            except Exception as exc:  # 回调异常不应终止收流
                LOG.exception("处理包失败: %s", exc)

        self._client.close()
        if self.on_closed:
            self.on_closed()

    def _dispatch(self, packet_type: int, flags: int, payload: bytes) -> None:
        if packet_type == C.PKT_VIDEO:
            pts, data = split_timestamp(payload)
            self.frame_count += 1
            if self.on_video:
                self.on_video(data, pts, bool(flags & C.FLAG_KEY_FRAME))
            self.first_frame_event.set()
        elif packet_type == C.PKT_JPEG:
            self.frame_count += 1
            if self.on_jpeg:
                self.on_jpeg(payload)
            self.first_frame_event.set()
        elif packet_type == C.PKT_AUDIO:
            pts, data = split_timestamp(payload)
            if self.on_audio:
                self.on_audio(data, pts)
        elif packet_type == C.PKT_STATS:
            try:
                stats = json.loads(payload.decode("utf-8"))
            except ValueError:
                return
            if self.on_stats:
                self.on_stats(stats)
        elif packet_type == C.PKT_ERROR:
            code, message = parse_error(payload)
            self._emit_error(code, message)
        elif packet_type == C.PKT_CONFIG and flags & C.FLAG_CONFIG_CHANGED:
            self.config = StreamConfig.from_json(payload)
            if self.on_config:
                self.on_config(self.config)
        elif packet_type == C.PKT_CLIPBOARD:
            direction, hash_value, text = parse_clipboard(payload)
            if self.on_clipboard:
                self.on_clipboard(direction, hash_value, text)

    def _emit_error(self, code: int, message: str) -> None:
        LOG.warning("服务端错误 %s: %s", code, message)
        if code in (1001, 1002, 1003, 1004, 1005, 1006):
            self.fatal_error = (code, message)
        if self.on_error:
            self.on_error(code, message)

    # ---------- 发送 ----------
    def send_clipboard(self, text: str) -> bool:
        try:
            self._client.send(build_clipboard(0, text))
            return True
        except (StreamError, OSError):
            return False

    def request_config(self, **params) -> bool:
        """请求服务端调整采集参数（截图通道支持 width/height/workers）。"""
        try:
            payload = json.dumps(params).encode("utf-8")
            self._client.send(build_packet(C.PKT_CONFIG, payload))
            return True
        except (StreamError, OSError):
            return False
