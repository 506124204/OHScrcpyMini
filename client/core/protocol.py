# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""协议编解码：12 字节包头、CONFIG JSON、剪贴板消息。"""

import json
import struct
import zlib
from dataclasses import dataclass, asdict, fields

from . import constants as C


@dataclass
class StreamConfig:
    width: int = 1280
    height: int = 720
    fps: int = 30
    codec: str = "h264"
    bitrate: int = 8000000
    rotation: int = 0
    mode: str = C.MODE_H264
    audio_enabled: bool = True
    audio_codec: str = "aac"
    audio_sample_rate: int = 48000
    audio_channels: int = 2
    audio_bitrate: int = 128000
    audio_source: str = "inner"
    clipboard_enabled: bool = False
    device_model: str = ""
    display_id: int = 0
    server_version: str = ""

    @classmethod
    def from_json(cls, payload: bytes) -> "StreamConfig":
        data = json.loads(payload.decode("utf-8"))
        mapping = {
            "audioEnabled": "audio_enabled",
            "audioCodec": "audio_codec",
            "audioSampleRate": "audio_sample_rate",
            "audioChannels": "audio_channels",
            "audioBitrate": "audio_bitrate",
            "audioSource": "audio_source",
            "clipboardEnabled": "clipboard_enabled",
            "deviceModel": "device_model",
            "displayId": "display_id",
            "serverVersion": "server_version",
        }
        known = {f.name for f in fields(cls)}
        kwargs = {}
        for key, value in data.items():
            target = mapping.get(key, key)
            if target in known:
                kwargs[target] = value
        return cls(**kwargs)

    def to_json(self) -> bytes:
        data = asdict(self)
        result = {
            "width": data["width"],
            "height": data["height"],
            "fps": data["fps"],
            "codec": data["codec"],
            "bitrate": data["bitrate"],
            "rotation": data["rotation"],
            "mode": data["mode"],
            "audioEnabled": data["audio_enabled"],
            "audioCodec": data["audio_codec"],
            "audioSampleRate": data["audio_sample_rate"],
            "audioChannels": data["audio_channels"],
            "audioBitrate": data["audio_bitrate"],
            "audioSource": data["audio_source"],
            "clipboardEnabled": data["clipboard_enabled"],
            "deviceModel": data["device_model"],
            "displayId": data["display_id"],
            "serverVersion": data["server_version"],
        }
        return json.dumps(result).encode("utf-8")


def pack_header(packet_type: int, flags: int = 0, seq: int = 0, length: int = 0) -> bytes:
    return struct.pack("<4sBBHI", C.MAGIC, packet_type, flags, seq & 0xFFFF, length)


def unpack_header(data: bytes):
    """返回 (magic, type, flags, seq, length)，magic 不匹配时抛 ValueError。"""
    if len(data) != C.HEADER_SIZE:
        raise ValueError("header size mismatch")
    magic, packet_type, flags, seq, length = struct.unpack("<4sBBHI", data)
    if magic != C.MAGIC:
        raise ValueError(f"bad magic: {magic!r}")
    if length > C.MAX_PAYLOAD:
        raise ValueError(f"payload too large: {length}")
    return magic, packet_type, flags, seq, length


def build_packet(packet_type: int, payload: bytes = b"", flags: int = 0, seq: int = 0) -> bytes:
    return pack_header(packet_type, flags, seq, len(payload)) + payload


def build_clipboard(dir_from_pc: int, text: str) -> bytes:
    data = text.encode("utf-8")[: C.MAX_CLIPBOARD_BYTES]
    body = struct.pack("<BI", dir_from_pc & 0xFF, crc32_bytes(data)) + data
    return build_packet(C.PKT_CLIPBOARD, body)


def parse_clipboard(payload: bytes):
    """返回 (dir, hash, text)。"""
    if len(payload) < 5:
        return 0, 0, ""
    direction = payload[0]
    hash_value = struct.unpack("<I", payload[1:5])[0]
    text = payload[5:].decode("utf-8", errors="replace")
    return direction, hash_value, text


def parse_error(payload: bytes):
    """返回 (code, message)。"""
    if len(payload) < 2:
        return 0, ""
    code = struct.unpack("<H", payload[:2])[0]
    message = payload[2:].decode("utf-8", errors="replace")
    return code, message


def split_timestamp(payload: bytes):
    """拆分 u64 pts + 数据体。"""
    if len(payload) < 8:
        return 0, b""
    pts = struct.unpack("<Q", payload[:8])[0]
    return pts, payload[8:]


def crc32_bytes(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def crc32_text(text: str) -> int:
    return crc32_bytes(text.encode("utf-8"))
