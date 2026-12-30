# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""协议单元测试。"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from client.core import constants as C
from client.core.protocol import (
    StreamConfig,
    build_clipboard,
    build_packet,
    crc32_text,
    pack_header,
    parse_clipboard,
    parse_error,
    split_timestamp,
    unpack_header,
)


class ProtocolTest(unittest.TestCase):
    def test_header_roundtrip(self):
        header = pack_header(C.PKT_VIDEO, C.FLAG_KEY_FRAME, 7, 1024)
        self.assertEqual(len(header), C.HEADER_SIZE)
        magic, packet_type, flags, seq, length = unpack_header(header)
        self.assertEqual(magic, C.MAGIC)
        self.assertEqual(packet_type, C.PKT_VIDEO)
        self.assertEqual(flags, C.FLAG_KEY_FRAME)
        self.assertEqual(seq, 7)
        self.assertEqual(length, 1024)

    def test_bad_magic(self):
        header = b"XXXX" + pack_header(C.PKT_VIDEO)[4:]
        with self.assertRaises(ValueError):
            unpack_header(header)

    def test_payload_too_large(self):
        header = pack_header(C.PKT_VIDEO, 0, 0, C.MAX_PAYLOAD + 1)
        with self.assertRaises(ValueError):
            unpack_header(header)

    def test_config_roundtrip(self):
        config = StreamConfig(width=1920, height=1080, fps=30, mode=C.MODE_JPEG,
                              audio_enabled=False, audio_codec="none", clipboard_enabled=True)
        restored = StreamConfig.from_json(config.to_json())
        self.assertEqual(restored.width, 1920)
        self.assertEqual(restored.mode, C.MODE_JPEG)
        self.assertFalse(restored.audio_enabled)
        self.assertTrue(restored.clipboard_enabled)

    def test_config_defaults(self):
        restored = StreamConfig.from_json(b'{"width": 800, "height": 600}')
        self.assertEqual(restored.width, 800)
        self.assertEqual(restored.fps, 30)
        self.assertEqual(restored.audio_codec, "aac")

    def test_clipboard_roundtrip(self):
        text = "你好 OpenHarmony"
        packet = build_clipboard(0, text)
        _magic, packet_type, _flags, _seq, length = unpack_header(packet[: C.HEADER_SIZE])
        self.assertEqual(packet_type, C.PKT_CLIPBOARD)
        self.assertEqual(length, len(packet) - C.HEADER_SIZE)
        direction, hash_value, restored = parse_clipboard(packet[C.HEADER_SIZE:])
        self.assertEqual(direction, 0)
        self.assertEqual(hash_value, crc32_text(text))
        self.assertEqual(restored, text)

    def test_clipboard_truncate(self):
        text = "a" * (C.MAX_CLIPBOARD_BYTES + 10)
        packet = build_clipboard(0, text)
        self.assertLessEqual(len(packet) - C.HEADER_SIZE, C.MAX_CLIPBOARD_BYTES + 5)

    def test_error_packet(self):
        payload = b"\xf4\x03pasteboard unavailable"
        code, message = parse_error(payload)
        self.assertEqual(code, 1012)
        self.assertIn("pasteboard", message)

    def test_timestamp_split(self):
        payload = build_packet(C.PKT_VIDEO, b"\x01\x02\x03")[C.HEADER_SIZE:]
        pts, data = split_timestamp(b"\x00\x00\x00\x00\x00\x00\x00\x00" + b"\x01\x02\x03")
        self.assertEqual(pts, 0)
        self.assertEqual(data, b"\x01\x02\x03")
        self.assertEqual(payload, b"\x01\x02\x03")


if __name__ == "__main__":
    unittest.main()
