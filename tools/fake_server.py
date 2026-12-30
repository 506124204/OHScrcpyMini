# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""假服务端：不依赖设备，用于客户端联调与自动化测试。

用法: python tools/fake_server.py [--port 27183] [--mode jpeg|h264] [--fps 8]
"""

import argparse
import io
import os
import socket
import struct
import sys
import time

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from client.core import constants as C
from client.core.protocol import StreamConfig, build_packet


def make_frame(counter: int, width: int, height: int) -> bytes:
    image = Image.new("RGB", (width, height), (20, 24, 32))
    draw = ImageDraw.Draw(image)
    draw.rectangle([40, 40, 200, 120], fill=(0, 160, 255))
    draw.text((60, 70), f"OHScrcpyMini #{counter}", fill=(255, 255, 255))
    draw.text((60, 150), time.strftime("%H:%M:%S"), fill=(200, 200, 200))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=27183)
    parser.add_argument("--mode", default="jpeg", choices=["jpeg", "h264"])
    parser.add_argument("--fps", type=int, default=8)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    args = parser.parse_args()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", args.port))
    server.listen(1)
    print(f"fake server 监听 127.0.0.1:{args.port} mode={args.mode}")

    while True:
        connection, _address = server.accept()
        connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        print("客户端已连接")
        try:
            config = StreamConfig(width=args.width, height=args.height, mode=args.mode,
                                  audio_enabled=False, audio_codec="none")
            connection.sendall(build_packet(C.PKT_CONFIG, config.to_json()))
            header = b""
            while len(header) < C.HEADER_SIZE:
                chunk = connection.recv(C.HEADER_SIZE - len(header))
                if not chunk:
                    raise ConnectionError("closed")
                header += chunk
            packet_type = header[4]
            length = struct.unpack("<I", header[8:12])[0]
            if length:
                connection.recv(length)
            if packet_type != C.PKT_ACK:
                print("未收到 ACK，断开")
                connection.close()
                continue

            counter = 0
            interval = 1.0 / max(1, args.fps)
            start = time.time()
            while True:
                if args.mode == "jpeg":
                    payload = make_frame(counter, args.width, args.height)
                    connection.sendall(build_packet(C.PKT_JPEG, payload))
                else:
                    # 无编码器环境下发送空关键帧，仅用于链路验证
                    body = struct.pack("<Q", int((time.time() - start) * 1_000_000)) + b"\x00\x00\x00\x01\x65"
                    connection.sendall(build_packet(C.PKT_VIDEO, body, flags=C.FLAG_KEY_FRAME))
                counter += 1
                if counter % args.fps == 0:
                    stats = f'{{"fps":{args.fps}}}'.encode()
                    connection.sendall(build_packet(C.PKT_STATS, stats))
                time.sleep(interval)
        except (ConnectionError, OSError) as exc:
            print(f"连接结束: {exc}")
        finally:
            try:
                connection.close()
            except OSError:
                pass


if __name__ == "__main__":
    main()
