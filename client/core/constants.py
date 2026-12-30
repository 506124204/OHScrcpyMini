# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""OHScrcpyMini 客户端常量定义。"""

APP_NAME = "OHScrcpyMini"
APP_VERSION = "v1.1.0"

# 协议
MAGIC = b"HSM1"
HEADER_SIZE = 12
MAX_PAYLOAD = 8 * 1024 * 1024
MAX_CLIPBOARD_BYTES = 64 * 1024

PKT_CONFIG = 1
PKT_VIDEO = 2
PKT_JPEG = 3
PKT_HEARTBEAT = 4
PKT_ACK = 5
PKT_ERROR = 6
PKT_STATS = 7
PKT_AUDIO = 8
PKT_CLIPBOARD = 9
PKT_CLIPBOARD_ACK = 10

FLAG_KEY_FRAME = 0x01
FLAG_CONFIG_CHANGED = 0x02

# 端口
DEVICE_PORT_H264 = 27183
DEVICE_PORT_SNAPSHOT = 27184
LOCAL_PORT_BASE = 27183
LOCAL_PORT_MAX = 27190
MAX_DEVICES = 4

# 超时（秒）
CONFIG_TIMEOUT = 5.0
HEARTBEAT_INTERVAL = 1.0
SERVER_HEARTBEAT_TIMEOUT = 5.0
FRAME_TIMEOUT = 3.0
RECONNECT_RETRIES = 3
RECONNECT_INTERVAL = 1.0

# 错误码
ERR_TEXT = {
    1001: "采集无权限",
    1002: "采集启动失败",
    1003: "无可用编码器",
    1004: "等待 ACK 超时",
    1005: "心跳超时",
    1006: "内部错误",
    1007: "端口占用",
    1010: "音频采集失败",
    1011: "音频编码失败",
    1012: "剪贴板接口不可用",
    1013: "剪贴板内容过大",
    1014: "HAP 安装失败",
    1015: "应用卸载失败",
}

# 服务端退出码
EXIT_OK = 0
EXIT_ARG_ERROR = 1
EXIT_CAPTURE_PERMISSION = 2
EXIT_CAPTURE_FAILED = 3
EXIT_NO_ENCODER = 4
EXIT_PORT_IN_USE = 5
EXIT_CRASH = 6

# 设备端路径
DEVICE_WORK_DIR = "/data/local/tmp/ohscrcpy_mini"
DEVICE_SERVER_BIN = "/system/bin/ohscrcpy_mini_server"
DEVICE_INIT_CFG = "/system/etc/init/ohscrcpy_mini.cfg"
DEVICE_LOG = f"{DEVICE_WORK_DIR}/server.log"
DEVICE_SNAPSHOT_FILE = f"{DEVICE_WORK_DIR}/frame.jpeg"

# 按键
KEY_HOME = 1
KEY_BACK = 2
KEY_VOLUME_UP = 16
KEY_VOLUME_DOWN = 17
KEY_POWER = 18

# 模式
MODE_H264 = "h264"
MODE_JPEG = "jpeg"
MODE_SNAPSHOT = "snapshot"
