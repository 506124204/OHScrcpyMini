# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""TCP 连接与协议包读取。"""

import socket
import struct
import threading

from . import constants as C
from .protocol import unpack_header


class StreamError(Exception):
    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.code = code


class TcpClient:
    def __init__(self, port: int, host: str = "127.0.0.1"):
        self.host = host
        self.port = port
        self._sock = None
        self._lock = threading.Lock()

    def connect(self, timeout: float = 5.0) -> None:
        sock = socket.create_connection((self.host, self.port), timeout=timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._sock = sock

    def close(self) -> None:
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    self._sock.close()
                except OSError:
                    pass
                self._sock = None

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def send(self, data: bytes) -> None:
        with self._lock:
            if self._sock is None:
                raise StreamError("连接已关闭")
            self._sock.sendall(data)

    def recv_exact(self, size: int, timeout: float = None) -> bytes:
        if self._sock is None:
            raise StreamError("连接已关闭")
        if timeout is not None:
            self._sock.settimeout(timeout)
        buffer = bytearray()
        while len(buffer) < size:
            chunk = self._sock.recv(size - len(buffer))
            if not chunk:
                raise StreamError("连接被关闭")
            buffer.extend(chunk)
        return bytes(buffer)

    def read_packet(self, timeout: float = None):
        """读取一个完整包，返回 (type, flags, payload)。"""
        header = self.recv_exact(C.HEADER_SIZE, timeout)
        try:
            _, packet_type, flags, _seq, length = unpack_header(header)
        except ValueError as exc:
            raise StreamError(f"协议错误: {exc}")
        payload = self.recv_exact(length, timeout) if length else b""
        return packet_type, flags, payload
