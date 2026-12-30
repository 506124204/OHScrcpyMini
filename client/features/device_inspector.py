# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""设备信息与网络信息采集：只读 dump 命令 + 少量可控设置。"""

import re
import socket

from ..core.hdc_executor import HdcExecutor
from ..core.logger import get_logger

LOG = get_logger("inspect")

# OpenHarmony 按键码
KEY_DPAD_UP = 2012
KEY_DPAD_DOWN = 2013
KEY_DPAD_LEFT = 2014
KEY_DPAD_RIGHT = 2015
KEY_DPAD_CENTER = 2016
KEY_ENTER = 2054
KEY_DEL = 2055
KEY_SPACE = 2050
KEY_TAB = 2049

_LETTER_CODES = {chr(ord("a") + i): 2017 + i for i in range(26)}
_DIGIT_CODES = {str(i): 2000 + i for i in range(10)}
_PUNCT_CODES = {",": 2043, ".": 2044, "-": 2057, "=": 2058, "/": 2064, ";": 2062,
                "'": 2063, "`": 2056, "[": 2059, "]": 2060, "\\": 2061}


def char_to_keycode(char: str):
    """把 PC 键盘输入的单个字符转换成 OH 按键码（不支持时返回 None）。"""
    if not char:
        return None
    lowered = char.lower()
    if lowered in _LETTER_CODES:
        return _LETTER_CODES[lowered]
    if char in _DIGIT_CODES:
        return _DIGIT_CODES[char]
    if char == " ":
        return KEY_SPACE
    return _PUNCT_CODES.get(char)


class DeviceInspector:
    """采集设备与网络信息，并提供亮度、音量、无线连接等设置能力。"""

    def __init__(self, manager):
        self.manager = manager

    # ---------- 基础 ----------
    def _shell(self, sn: str, command: str, timeout: float = 10.0) -> str:
        return self.manager.shell(sn, command, timeout=timeout)

    def device_info(self, sn: str) -> dict:
        manager = self.manager
        info = {
            "sn": sn,
            "model": manager.get_property(sn, "const.product.model"),
            "version": manager.get_property(sn, "const.ohos.fullname"),
            "abi": manager.get_property(sn, "const.product.cpu.abilist"),
            "hardware": manager.get_property(sn, "const.product.hardwareversion"),
        }
        width, height = manager.get_screen_size(sn, (0, 0))
        info["screen"] = f"{width}x{height}" if width else "未知"
        info.update(self._memory(sn))
        info.update(self._storage(sn))
        info.update(self._battery(sn))
        info.update(self._uptime(sn))
        info.update(self._brightness(sn))
        info.update(self._volume(sn))
        return info

    def _memory(self, sn: str) -> dict:
        text = self._shell(sn, "cat /proc/meminfo")
        values = {}
        for line in text.splitlines():
            match = re.match(r"(\w+):\s+(\d+)", line)
            if match:
                values[match.group(1)] = int(match.group(2))
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", values.get("MemFree", 0))
        if not total:
            return {"memText": "未知"}
        used = total - available
        return {
            "memTotalMb": total // 1024,
            "memUsedMb": used // 1024,
            "memPercent": round(used * 100 / total, 1),
        }

    def _storage(self, sn: str) -> dict:
        text = self._shell(sn, "df -h /data")
        lines = [line for line in text.splitlines() if line.strip()]
        if len(lines) < 2:
            return {"storageText": "未知"}
        parts = lines[-1].split()
        if len(parts) < 5:
            return {"storageText": "未知"}
        return {
            "storageText": f"{parts[1]} 总 / {parts[2]} 已用 / {parts[3]} 可用 ({parts[4]})",
            "storageUsedPercent": parts[4],
        }

    def _battery(self, sn: str) -> dict:
        text = self._shell(sn, 'hidumper -s BatteryService -a "-i"')
        info = {}
        for line in text.splitlines():
            if ":" not in line:
                continue
            key, _, value = line.partition(":")
            key = key.strip().lower()
            value = value.strip()
            if key == "capacity" and value.isdigit():
                info["batteryPercent"] = int(value)
            elif key == "temperature":
                try:
                    info["batteryTemp"] = round(int(value) / 10, 1)
                except ValueError:
                    pass
            elif key == "chargingstatus":
                info["charging"] = value not in ("0", "")
            elif key == "voltage" and value.isdigit():
                info["batteryVoltage"] = f"{int(value) / 1000:.0f} mV"
        return info

    def _uptime(self, sn: str) -> dict:
        text = self._shell(sn, "cut -d' ' -f1 /proc/uptime").strip()
        try:
            seconds = int(float(text))
        except ValueError:
            return {}
        hours, remain = divmod(seconds, 3600)
        minutes = remain // 60
        return {"uptime": f"{hours} 小时 {minutes} 分"}

    def _brightness(self, sn: str) -> dict:
        text = self._shell(sn, "hidumper -s DisplayPowerManagerService")
        match = re.search(r"DeviceBrightness=(\d+)", text)
        if not match:
            return {}
        raw = int(match.group(1))
        return {"brightnessRaw": raw, "brightnessPercent": round(raw * 100 / 255)}

    def set_brightness(self, sn: str, percent: int) -> bool:
        raw = max(0, min(255, int(percent * 255 / 100)))
        text = self._shell(sn, f"power-shell display -s {raw}")
        return "Set brightness" in text or "brightness" in text.lower()

    # ---------- 音量 ----------
    def _volume(self, sn: str) -> dict:
        text = self._shell(sn, 'hidumper -s AudioPolicyService -a "-v"')
        level = None
        maximum = None
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("- MUSIC:") and level is None:
                digits = re.findall(r"\d+", stripped)
                if digits:
                    level = int(digits[0])
            elif stripped.startswith("MUSIC:") and "maxLevel" in stripped:
                match = re.search(r"maxLevel\s*=\s*(\d+)", stripped)
                if match:
                    maximum = int(match.group(1))
        if level is None or not maximum:
            return {}
        return {"volumeLevel": level, "volumeMax": maximum,
                "volumePercent": round(level * 100 / maximum)}

    def set_volume(self, sn: str, percent: int) -> bool:
        """按目标百分比调整媒体音量（靠音量键逐步逼近，OH 无直接设值接口）。"""
        current = self._volume(sn)
        if not current:
            return False
        target = max(0, min(100, int(percent)))
        want = round(target * current["volumeMax"] / 100)
        delta = want - current["volumeLevel"]
        if delta == 0:
            return True
        keycode = 16 if delta > 0 else 17
        steps = min(abs(delta), current["volumeMax"])
        command = "; ".join(f"uitest uiInput keyEvent {keycode}" for _ in range(steps))
        self._shell(sn, command, timeout=10 + steps)
        return True

    # ---------- 网络 ----------
    def network_info(self, sn: str) -> dict:
        text = self._shell(sn, "ifconfig", timeout=12)
        interfaces = []
        current = None
        for line in text.splitlines():
            header = re.match(r"^(\w+)\s+Link encap", line)
            if header:
                current = {"name": header.group(1), "ip": "", "mac": "", "rx": 0, "tx": 0}
                mac = re.search(r"HWaddr\s+([0-9a-fA-F:]+)", line)
                if mac:
                    current["mac"] = mac.group(1)
                interfaces.append(current)
                continue
            if current is None:
                continue
            ip = re.search(r"inet addr:(\d+\.\d+\.\d+\.\d+)", line)
            if ip:
                current["ip"] = ip.group(1)
            rx = re.search(r"RX packets:(\d+)", line)
            if rx:
                current["rx"] = int(rx.group(1))
            tx = re.search(r"TX packets:(\d+)", line)
            if tx:
                current["tx"] = int(tx.group(1))

        wifi = self._shell(sn, "hidumper -s WifiDevice", timeout=10)
        state = ""
        for line in wifi.splitlines():
            if "WiFi active state" in line:
                state = line.split(":", 1)[-1].strip()
            if "WiFi connection status" in line:
                state = line.split(":", 1)[-1].strip() or state
        active = [item for item in interfaces
                  if item["ip"] and not item["ip"].startswith("127.")]
        return {
            "interfaces": interfaces,
            "active": active,
            "wifiState": state or "无 Wi-Fi 硬件",
            "primaryIp": active[0]["ip"] if active else "",
            "primaryMac": active[0]["mac"] if active else "",
        }

    def ping(self, sn: str, host: str, count: int = 3) -> str:
        host = host.strip() or "127.0.0.1"
        text = self._shell(sn, f"ping -c {count} -W 1 {host}", timeout=count * 3 + 6)
        return text.strip() or "（无输出）"

    def check_port(self, host: str, port: int, timeout: float = 2.0) -> str:
        """从 PC 侧检测目标端口连通性。"""
        try:
            with socket.create_connection((host, int(port)), timeout=timeout):
                return f"{host}:{port} 可连通"
        except Exception as exc:  # 网络异常类型较多，统一回显
            return f"{host}:{port} 不可达: {exc}"

    def routes(self, sn: str) -> str:
        text = self._shell(sn, "cat /proc/net/route")
        lines = [line for line in text.splitlines() if line.strip()]
        if len(lines) <= 1:
            return "（无路由表）"
        formatted = ["接口        目的地址        网关            掩码"]
        for line in lines[1:]:
            parts = line.split()
            if len(parts) < 8:
                continue
            try:
                dest = socket.inet_ntoa(bytes.fromhex(parts[1])[::-1])
                gateway = socket.inet_ntoa(bytes.fromhex(parts[2])[::-1])
                mask = socket.inet_ntoa(bytes.fromhex(parts[7])[::-1])
            except Exception:
                continue
            formatted.append(f"{parts[0]:<10}  {dest:<14}  {gateway:<14}  {mask}")
        return "\n".join(formatted)

    def connect_wireless(self, address: str) -> str:
        """PC 侧执行 hdc tconn，让设备改走无线连接。"""
        executor = HdcExecutor(self.manager.hdc_path)
        result = executor.execute(["tconn", address], need_sn=False, timeout=15)
        output = (result.stdout or "").strip() or (result.stderr or "").strip()
        targets = executor.execute(["list", "targets"], need_sn=False, timeout=8).stdout
        return f"{output}\n当前设备列表:\n{targets.strip()}"


def format_device_info(info: dict) -> str:
    rows = [
        ("设备 SN", info.get("sn", "")),
        ("型号", info.get("model", "")),
        ("系统版本", info.get("version", "")),
        ("CPU 架构", info.get("abi", "")),
        ("硬件版本", info.get("hardware", "")),
        ("屏幕分辨率", info.get("screen", "")),
        ("内存", f"{info.get('memUsedMb', 0)} MB / {info.get('memTotalMb', 0)} MB"
                 f"（{info.get('memPercent', 0)}%）" if info.get("memTotalMb") else "未知"),
        ("存储", info.get("storageText", "未知")),
        ("电量", f"{info.get('batteryPercent', '?')}%"
                 f"（温度 {info.get('batteryTemp', '?')} 度"
                 f"，{'充电中' if info.get('charging') else '未充电'}）"
         if info.get("batteryPercent") is not None else "未知"),
        ("亮度", f"{info.get('brightnessPercent', '?')}%（{info.get('brightnessRaw', '?')}/255）"),
        ("媒体音量", f"{info.get('volumePercent', '?')}%"
                     f"（{info.get('volumeLevel', '?')}/{info.get('volumeMax', '?')}）"),
        ("开机时长", info.get("uptime", "")),
    ]
    width = max(len(name) for name, _ in rows)
    return "\n".join(f"{name.ljust(width)}  {value}" for name, value in rows)


def format_network_info(info: dict) -> str:
    lines = [f"Wi-Fi 状态: {info.get('wifiState', '')}",
             f"主用地址: {info.get('primaryIp', '无')}",
             f"主用 MAC: {info.get('primaryMac', '无')}",
             "",
             "网卡明细:"]
    for item in info.get("interfaces", []):
        lines.append(f"  {item['name']:<8} {item['ip'] or '无地址':<16} "
                     f"{item['mac']:<18} RX {item['rx']} / TX {item['tx']} 包")
    return "\n".join(lines)
