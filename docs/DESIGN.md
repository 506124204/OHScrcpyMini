# OHScrcpyMini 设计文档

版本：v1.1（正式版）  
日期：2026-12-30  
状态：已定稿  
工程目录：`F:\lgl\Other\harmony\tools\OpenHarmony_Scrcpy\OHScrcpyMini`

> 名称说明：工程名、目录名与产物名统一使用 `OHScrcpyMini`，仅含 ASCII 字母，不含空格及特殊字符。

### 版本历史

| 版本 | 日期 | 变更说明 |
|---|---|---|
| v0.1 | 2026-12-30 | 设计初稿 |
| v1.0 | 2026-12-30 | 正式版：确定工程名，补充 JSON 字段、错误码、接口清单与验收用例 |
| v1.1 | 2026-12-30 | 新增：首次部署自动重启、PC 端安装/卸载 HAP、设备重启、音频转发、多设备同时投屏、剪贴板同步 |
| v1.2 | 2026-12-30 | 追加“附录 F 实现与验证记录”，按真机实测结论澄清采集通道与部署细节（设计范围不变） |

---

## 目录

1. 项目概述
2. 需求
3. 总体架构
4. 兼容性与部署
5. 通信协议
6. 设备端设计
7. PC 客户端设计
8. 工程结构
9. 构建与打包
10. 性能预算
11. 安全与隐私
12. 测试计划
13. 里程碑
14. 风险与对策
15. 决策记录
附录 A：CONFIG JSON 字段定义
附录 B：错误码
附录 C：接口清单
附录 D：验收用例
附录 E：文件、端口与临时资源

---

## 1. 项目概述

OHScrcpyMini 是一个面向 OpenHarmony 设备的轻量投屏与设备管理工具，目标是用尽量少的依赖实现：

- 多设备同时实时镜像（优先 H.264 硬编码，无编码器时自动降级截图模式）
- 音视频同步转发
- PC 端鼠标/键盘映射为设备触摸与按键
- HAP 拖拽安装、应用卸载、设备重启
- 双向剪贴板同步（文本）
- 截图、录屏、文件推送
- 兼容 OpenHarmony 5.x 与 6.x（aarch64）

与现有 OpenHarmony_Scrcpy v2.3 的区别：

| 维度 | v2.3 | OHScrcpyMini |
|---|---|---|
| 设备端依赖 | 内部 `DisplayManager`/`sptr`/`libdm`，需整机源码编译 | 纯 NDK，独立交叉编译 |
| 编码 | 手工创建 VideoEncoder + Surface | 优先使用 AVScreenCapture 内置编码（ES 模式） |
| 无编码器设备 | 启动失败 | 自动切换截图模式 |
| 音频 | 不支持 | AAC 转发 + 音画同步 |
| 多设备 | 单设备 | 最多 4 台同时投屏 |
| 应用管理 | 无 | HAP 安装、应用卸载、设备重启 |
| 剪贴板 | 无 | 文本双向同步 |
| 部署 | 写入 /system + init 服务 | 首次部署自动重启加载 init 服务 |

---

## 2. 需求

### 2.1 功能需求

| 编号 | 功能 | 优先级 |
|---|---|---|
| F1 | 设备发现与连接（支持多设备） | P0 |
| F2 | 实时画面（H.264 或截图降级） | P0 |
| F3 | 鼠标点击/拖动映射为设备触摸 | P0 |
| F4 | Home/返回/音量/电源/解锁按键 | P0 |
| F5 | 分辨率、码率、帧率选择 | P1 |
| F6 | 截图保存（PNG/JPEG） | P1 |
| F7 | 录屏保存（MP4，含音频轨） | P1 |
| F8 | 文件拖拽推送到设备 | P1 |
| F9 | 断线自动重连、服务端异常自动拉起 | P1 |
| F10 | 运行状态与性能指标显示 | P2 |
| F11 | 全屏显示、等比缩放、黑边处理 | P2 |
| F12 | 首次部署自动重启设备并加载 init 服务 | P0 |
| F13 | 拖拽 HAP 安装、应用列表与卸载 | P0 |
| F14 | 设备重启（手动） | P0 |
| F15 | 音频转发（内录/麦克风可选） | P0 |
| F16 | 多设备同时投屏（最多 4 台） | P0 |
| F17 | 剪贴板双向同步（文本） | P1 |

### 2.2 非功能需求

| 项目 | 指标 |
|---|---|
| 默认分辨率 | 设备原生，最大 1920×1080 |
| 默认帧率 | 30 fps（H.264 模式）；截图模式以实际抓取速度为准 |
| 默认码率 | 1080p 8 Mbps / 720p 4 Mbps，VBR，关键帧间隔 2 s |
| 音频 | AAC-LC，48 kHz，双声道，128 kbps |
| 音画同步 | 偏差 ≤ 100 ms |
| 端到端延迟 | 视频 < 100 ms，音频 < 150 ms（USB 连接） |
| 截图模式帧率 | 目标 ≥ 3 fps |
| 多设备 | 最多 4 台同时连接；每台独立分辨率与码率 |
| 长时间运行 | 连续 2 小时无内存增长、无句柄泄漏 |
| 断线恢复 | 3 秒内自动重连，最多重试 3 次 |
| 重启恢复 | 设备重启后 30 秒内自动重连 |
| 依赖 | 设备端仅 NDK；PC 端 Python 3.10+，tkinter，PyAV，Pillow，sounddevice |

### 2.3 本期不包含

- macOS / Linux 客户端（架构预留，首版只交付 Windows）
- 无线投屏（Wi-Fi / 局域网直连）
- 剪贴板图片与富文本（首版仅纯文本）
- 游戏手柄与多点触控手势

---

## 3. 总体架构

```
┌──────────────────────────── PC 客户端 (Python) ────────────────────────────┐
│  UI 层 (tkinter)                                                           │
│    MainWindow / DeviceTabs / VideoCanvas / Toolbar / StatusBar              │
│  ───────────────────────────────────────────────────────────────────────   │
│  会话层                                                                     │
│    SessionManager      多设备会话创建、切换、回收                            │
│    DeviceSession       单设备上下文（hdc、端口、链路、解码、音频、录制）       │
│    ConnectionManager   状态机、模式选择、重连                                │
│  ───────────────────────────────────────────────────────────────────────   │
│  功能层                                                                     │
│    PackageManager      HAP 安装、应用列表、卸载、设备重启                     │
│    ClipboardSync       剪贴板监听、去重、双向同步                             │
│    Recorder            截图 / 录屏（视频 + 音频）                            │
│    FileTransfer        文件推送                                              │
│    InputController     鼠标/按键 → hdc uinput                                │
│  ───────────────────────────────────────────────────────────────────────   │
│  媒体与协议层                                                               │
│    ProtocolCodec       包头编解码、配置 JSON、音频/剪贴板消息                 │
│    VideoDecoder        PyAV H.264 / Pillow JPEG                             │
│    AudioPlayer         AAC 解码 + sounddevice 播放 + 抖动缓冲                 │
│    FrameQueue          有界队列，丢旧保新                                     │
│  ───────────────────────────────────────────────────────────────────────   │
│  传输层                                                                     │
│    HdcExecutor         hdc 命令封装、设备选择、健康检查                       │
│    TcpStreamClient     TCP 收帧、心跳、音视频分流                             │
└────────────────────────────────────────────────────────────────────────────┘
                    │ hdc fport（每台设备独立本地端口）
┌──────────────────────────── 设备端 (C++17/NDK) ─────────────────────────────┐
│  ServerCore          TCP 监听、单客户端、握手                                 │
│  CapturePipeline     AVScreenCapture（视频 ES + 音频 AAC）                    │
│  AudioPipeline       音频采集、时间戳、分包                                   │
│  ClipboardBridge     Pasteboard 原生接口（dlopen，可选）                       │
│  Sender              有界帧队列、音视频优先级、丢弃策略                        │
│  Watchdog            采集异常检测、进程退出码                                  │
│  Logger              文件 + stderr                                            │
└────────────────────────────────────────────────────────────────────────────┘
```

### 3.1 视频数据流

```
设备屏幕 → AVScreenCapture（ES 模式，硬编码）
  → H.264 Annex-B → 有界队列 → TCP → 客户端 → PyAV 解码 → Canvas
```

### 3.2 音频数据流

```
设备内录/麦克风 → AVScreenCapture 音频采集（AAC）
  → AUDIO 包 → TCP → 客户端 → PyAV 解码 → sounddevice → 扬声器
```

### 3.3 控制与设备管理数据流

```
鼠标/键盘 → 坐标映射 → hdc shell uinput → 设备
HAP/卸载/重启 → hdc install / bm uninstall / reboot → 设备
剪贴板 ⇄ CLIPBOARD 包（设备端 PasteboardBridge，可选）
```

### 3.4 多设备模型

- 每台设备一个 `DeviceSession`，互相隔离：独立 hdc 目标、本地转发端口、TCP 连接、解码器、音频播放器、录制器。
- UI 使用标签页展示，每页对应一个会话；支持“独立窗口”模式。
- 全局限制：最多 4 台并发，超过时禁用新连接并提示。
- 设备端监听端口统一为 `27183`，PC 端按设备分配不同的本地端口（27183–27190）。

---

## 4. 兼容性与部署

### 4.1 实测基线

| 能力 | OH 5.0.0.71（GRGBanking DT-7000I30） | OH 6.1.0.31（ohos） |
|---|---|---|
| H.264 硬件编码器 | 无（codec_caps 仅 MPEG4，OMX 库缺失） | 有（握手返回 1280x720@30） |
| AVScreenCapture ES 模式 | 返回 `OPERATE_NOT_PERMIT`（root shell） | 采集启动后连接被重置，待 M2 专项验证 |
| 音频采集 | 待验证 | 待验证 |
| snapshot_display | 可用，约 3 fps | 可用 |
| uinput 注入 | 可用 | 可用 |
| init 服务 | 可安装，需重启 | 可安装，需重启 |

### 4.2 模式选择决策树

```
连接设备
  ├─ 是否存在可用 H.264 编码器？ ── 否 → 截图模式
  └─ 是
      ├─ 服务端启动并握手 ── 失败 → 截图模式
      └─ 成功
          ├─ 5 秒内收到视频帧？ ── 否 → 关闭服务端 → 截图模式
          └─ 是 → H.264 模式
音频：在 H.264 模式下独立开启；音频失败不影响视频。
```

模式切换只允许在连接建立阶段发生，运行中不自动降级，避免画面突变；运行中连续 3 秒无数据则走断线重连流程。

### 4.3 首次部署流程（含强制重启）

需求要求首次部署强制重启设备，以加载 init 服务权限。流程固定为：

1. 校验设备 root 与 `/system` 可写（`hdc target mount`）。
2. 推送 `ohscrcpy_mini_server` 到 `/system/bin/`，`chmod 755`。
3. 推送 `ohscrcpy_mini.cfg` 到 `/system/etc/init/`。
4. 推送配套的 `module.json` 与权限声明（如设备要求）。
5. **立即执行重启**（`hdc shell reboot`），不弹出可取消的确认框；UI 显示“首次部署：正在重启设备”。
6. 等待设备重新上线（`hdc list targets` 轮询，最长 60 秒）。
7. 通过 `service_control start ohscrcpy_mini` 确认服务已运行；未运行则再次重启一次。
8. 进入正常连接流程。

调试开关：`--no-reboot` 仅供开发调试，跳过重启并改用 `hdc shell` 直接运行服务端，权限不足时自动截图降级。

### 4.4 init 服务配置要点

- 服务名：`ohscrcpy_mini`
- 可执行文件：`/system/bin/ohscrcpy_mini_server`
- uid：`media`
- 权限：`ohos.permission.CAPTURE_SCREEN`、`ohos.permission.MICROPHONE`
- SELinux：`u:r:media_service:s0`
- 参数：`-p 27183`
- 崩溃重启：由 init 的 `restart` 策略或客户端 watchdog 负责

---

## 5. 通信协议

### 5.1 传输

- 设备端监听 `127.0.0.1:27183`（仅本机）。
- PC 端按设备分配本地端口：`hdc fport tcp:<local> tcp:27183`。
- TCP 开启 `TCP_NODELAY`；音视频共用一条连接，通过包类型分流。
- 单设备单客户端；新连接替换旧连接前需先关闭旧连接。

### 5.2 包头

固定 12 字节，小端：

| 偏移 | 长度 | 字段 | 说明 |
|---|---|---|---|
| 0 | 4 | magic | `HSM1` |
| 4 | 1 | type | 包类型 |
| 5 | 1 | flags | bit0=关键帧，bit1=配置变更，其余保留 |
| 6 | 2 | seq | 包序号，循环 |
| 8 | 4 | length | payload 字节数 |
| 12 | N | payload | 负载 |

### 5.3 包类型

| 值 | 名称 | 方向 | payload |
|---|---|---|---|
| 1 | CONFIG | S→C | UTF-8 JSON（含音视频参数） |
| 2 | VIDEO | S→C | `u64 pts_us` + H.264 Annex-B |
| 3 | JPEG | S→C | 完整 JPEG（预留） |
| 4 | HEARTBEAT | C→S | 空 |
| 5 | ACK | C→S | 空 |
| 6 | ERROR | S→C | `u16 code` + UTF-8 消息 |
| 7 | STATS | S→C | JSON（1 秒 1 次） |
| 8 | AUDIO | S→C | `u64 pts_us` + AAC 帧 |
| 9 | CLIPBOARD | 双向 | `u8 dir` + `u32 hash` + UTF-8 文本 |
| 10 | CLIPBOARD_ACK | 双向 | `u32 hash` |

### 5.4 握手

```
S→C  CONFIG {video..., audio..., mode}
C→S  ACK
S→C  VIDEO / AUDIO / STATS ...
```

- 客户端 5 秒未收到 CONFIG 视为握手失败。
- 服务端 10 秒未收到 ACK 关闭连接。
- `mode` 取值为 `h264` 或 `jpeg`；截图模式由客户端本地实现，不使用本协议。

### 5.5 心跳与超时

| 事件 | 超时 |
|---|---|
| 客户端发送心跳间隔 | 1 s |
| 服务端无数据断开 | 5 s |
| 客户端无视频帧判定异常 | 3 s |
| 音频抖动缓冲 | 80–150 ms（自适应） |
| 断线重连次数 | 3 次，间隔 1 s |

### 5.6 H.264 码流归一化

- 若前 4 字节为 `00 00 00 01` 或 `00 00 01`：视为 Annex-B，直接发送。
- 否则按 4 字节大端长度前缀拆分 NAL，重新插入起始码后发送。
- SPS/PPS 允许随关键帧携带；客户端从首个关键帧提取并初始化解码器。

### 5.7 音频格式与同步

- 编码：AAC-LC，48 kHz，双声道，128 kbps。
- 每帧带 `pts_us`，与视频使用同一时钟源（设备单调时钟）。
- 客户端以视频帧 PTS 为主时钟；音频按 PTS 排入抖动缓冲。
- 音频落后视频 > 200 ms：丢弃旧音频帧追赶；领先 > 200 ms：插入静音或短时拉伸。
- 音频采集失败时发送 `ERROR(1010)`，客户端关闭音频并继续视频。

### 5.8 剪贴板协议

- 文本内容 UTF-8，最大 64 KB。
- `hash` 使用 CRC32，用于去重与防回环。
- 设备端 500 ms 轮询一次系统剪贴板；变化时推送。
- 客户端监听本地剪贴板；变化时推送；收到后先校验 hash，相同则忽略。
- 设备端 Pasteboard 接口不可用时发送 `ERROR(1012)`，客户端切换为“仅发送文本到设备”模式。

### 5.9 背压

- 发送队列：视频 3 帧，音频 30 帧（约 0.5 秒）。
- 队列满时：视频丢非关键帧；音频丢最旧帧。
- 音视频总带宽超过 1.2 倍目标码率时，优先降低视频码率。

---

## 6. 设备端设计

### 6.1 安装位置与产物

```
/system/bin/ohscrcpy_mini_server          可执行文件（aarch64，静态 libc++）
/system/etc/init/ohscrcpy_mini.cfg        init 服务配置
/data/local/tmp/ohscrcpy_mini/
├─ server.log                             运行日志（超过 2 MB 轮转）
└─ version.txt                            构建版本与时间
```

### 6.2 启动参数

```
ohscrcpy_mini_server [options]
  -p, --port <port>        监听端口，默认 27183
  -r, --resolution <WxH>   采集分辨率，默认设备原生
  -f, --fps <n>            帧率，默认 30
  -b, --bitrate <bps>      视频码率，默认 8000000
  -a, --audio <on|off>     音频总开关，默认 on
  -s, --audio-source <inner|mic|both>  音频源，默认 inner
  -m, --mode <h264|probe>  默认 probe
  -l, --log <path>         日志路径
  -h, --help
```

### 6.3 视频采集

1. `OH_AVScreenCapture_Create`。
2. 配置：
   - `captureMode = OH_CAPTURE_HOME_SCREEN`
   - `dataType = OH_ORIGINAL_STREAM`
   - `videoSource = OH_VIDEO_SOURCE_SURFACE_ES`
   - 宽高、帧率、码率来自参数
3. 注册回调：`onError`、`onVideoBufferAvailable(capture, isReady)`。
4. `StartScreenCapture` 返回非 0：
   - `2`（OPERATE_NOT_PERMIT）：退出码 2，客户端降级截图。
   - 其他：退出码 3。
5. 回调中 `AcquireVideoBuffer` 取帧，拷贝后立即 `ReleaseVideoBuffer`。

### 6.4 音频采集

1. 在 `OH_AVScreenCaptureConfig` 中配置 `audioInfo`：
   - `audioCapInfo.innerCaptureInfo`：内录，48 kHz，双声道
   - `audioCapInfo.microphoneCaptureInfo`：按参数启用
   - `audioEncInfo.audioCodec = AACLC`，`audioBitrate = 128000`
2. 回调 `onAudioBufferAvailable(capture, isReady, sourceType)`。
3. `AcquireAudioBuffer` 取 PCM/AAC 数据，拷贝后 `ReleaseAudioBuffer`。
4. 音频失败不得影响视频：捕获错误后发送 `ERROR(1010)` 并继续推视频。
5. 内录与麦克风同时开启时，仅转发选定的音源，避免混音复杂度。

### 6.5 剪贴板桥接

- 通过 `dlopen("libpasteboard_client.z.so")` 动态加载，避免构建期硬依赖。
- 主要符号：`GetPasteData`、`SetPasteData`、`SubscribePasteData`（按设备实际导出符号适配）。
- 500 ms 轮询；文本长度上限 64 KB。
- 任何一步失败都发送 `ERROR(1012)` 并关闭剪贴板功能，不影响投屏。
- 不记录剪贴板内容到日志。

### 6.6 编码能力探测

```
OH_AVCodec_GetCapabilityByCategory("video/avc", true, HARDWARE)
OH_AVCodec_GetCapabilityByCategory("video/avc", true, SOFTWARE)
```

两者都为空时退出码 4（`no_encoder`），客户端进入截图模式。

### 6.7 线程模型

| 线程 | 职责 |
|---|---|
| main | 参数解析、能力探测、启动 TCP、等待退出信号 |
| accept | 接受客户端，握手超时控制 |
| sender | 从队列取包写 socket，统一封装视频/音频/剪贴板 |
| video callback | 采集回调，只做拷贝与入队 |
| audio callback | 音频回调，只做拷贝与入队 |
| clipboard | 500 ms 轮询 Pasteboard |
| watchdog | 每 2 秒检查采集与队列状态 |

### 6.8 生命周期

```
启动 → 能力探测 → 监听端口 → 客户端连接 → CONFIG → ACK
 → 启动视频/音频采集 → 推流
 → 断开/超时 → 停止采集 → 回到监听
```

### 6.9 退出码

| 退出码 | 含义 | 客户端动作 |
|---|---|---|
| 0 | 正常退出 | 正常断开 |
| 1 | 参数错误 | 提示配置错误 |
| 2 | 屏幕采集无权限 | 切换截图模式 |
| 3 | 采集启动失败 | 切换截图模式 |
| 4 | 无可用编码器 | 切换截图模式 |
| 5 | 端口占用 | 换端口重试 |
| 6 | 运行时崩溃 | 重连 1 次后降级 |

---

## 7. PC 客户端设计

### 7.1 模块

```
client/
├─ main.py
├─ core/
│  ├─ constants.py
│  ├─ logger.py
│  ├─ hdc_executor.py
│  ├─ device_manager.py
│  ├─ protocol.py
│  ├─ tcp_client.py
│  ├─ decoder.py
│  ├─ stream_client.py
│  ├─ snapshot_client.py
│  ├─ audio_player.py
│  ├─ frame_queue.py
│  └─ session_manager.py
├─ ui/
│  ├─ main_window.py
│  ├─ device_tabs.py
│  ├─ video_canvas.py
│  ├─ toolbar.py
│  ├─ package_dialog.py
│  └─ status_bar.py
├─ features/
│  ├─ package_manager.py
│  ├─ clipboard_sync.py
│  ├─ recorder.py
│  └─ file_transfer.py
└─ resources/
```

### 7.2 多设备会话

- `SessionManager` 维护 `dict[sn, DeviceSession]`，最多 4 项。
- 每个 `DeviceSession` 独立持有：
  - `HdcExecutor`（绑定 `-t sn`）
  - 本地转发端口
  - `StreamClient` / `SnapshotClient`
  - `VideoDecoder`、`AudioPlayer`、`Recorder`
  - 独立统计信息
- 设备列表支持多选；连接后生成标签页；关闭标签页只回收该会话，不影响其他设备。
- 端口分配：从 27183 起顺序取空闲端口，回收后释放。

### 7.3 状态机（单会话）

```
IDLE
 → DEPLOYING（首次安装 + 自动重启 + 等待上线）
 → HANDSHAKING（TCP + CONFIG/ACK）
 → STREAMING（H.264 + 音频）
 → SNAPSHOT（截图降级）
 → RECONNECTING（断线重试）
 → IDLE
```

### 7.4 渲染

- Canvas 按设备宽高比等比缩放，剩余区域填充黑色。
- 维护 `render_rect`，鼠标事件先映射到该矩形，再换算为设备坐标。
- 帧队列容量 3，渲染优先取最新帧。
- 截图模式按 100 ms 轮询，避免空转。

### 7.5 音频播放

- 使用 `sounddevice.RawOutputStream`，48 kHz、双声道、16 bit。
- 抖动缓冲 80–150 ms，自适应调整。
- 以视频 PTS 为主时钟；偏差 > 200 ms 时丢帧或补静音。
- 音频设备不可用时弹一次提示并静音，不中断视频。
- 录制时音频与视频写入同一 MP4。

### 7.6 输入映射

- 点击：`uinput -T -d <x> <y>`
- 拖动：按下后每 60 ms 发送 `uinput -T -m <x1> <y1> <x2> <y2>`，抬起结束
- 按键映射：

| 界面按键 | keycode |
|---|---|
| Home | 3 |
| 返回 | 2 |
| 音量+ | 17 |
| 音量- | 18 |
| 电源 | 26 |
| 解锁 | 滑动手势或 `uinput -K` |

### 7.7 应用管理

| 功能 | 实现 |
|---|---|
| 拖拽安装 HAP | `hdc install -r <本地.hap>`，失败回退 `hdc shell bm install -p <远程路径>` |
| 应用列表 | `hdc shell bm dump -a`，解析 bundleName / versionName |
| 卸载应用 | 选中应用 → 确认框 → `hdc shell bm uninstall -n <bundleName>` |
| 安装结果 | 解析 hdc 输出，成功/失败/已存在分别提示 |
| 签名 | 不做绕过，安装失败时提示检查签名与设备授权 |

### 7.8 设备重启

- 工具栏“重启设备”按钮，二次确认后执行 `hdc shell reboot`。
- 重启后进入“等待设备上线”，每 2 秒扫描一次，最长 60 秒。
- 上线后自动恢复该设备的会话；失败则提示手动重连。

### 7.9 剪贴板同步

- 全局开关，默认关闭；开启后仅对当前选中设备生效。
- PC→设备：监听 PC 剪贴板，变化后发送 `CLIPBOARD(dir=0)`。
- 设备→PC：收到 `CLIPBOARD(dir=1)` 后写入 PC 剪贴板。
- CRC32 去重，避免回环；超过 64 KB 截断并提示。
- 设备端不支持时，仅保留“发送文本到设备”（通过 `uinput` 输入）。

### 7.10 录屏

- H.264 模式：视频流直接封装 MP4，音频 AAC 直接封装，保留 PTS。
- 截图模式：RGB 帧用 libx264 编码，15 fps，无音频。
- 停止时 flush 并关闭容器；文件名 `record_<sn>_YYYYMMDD_HHMMSS.mp4`。
- 录屏期间状态栏显示时长与文件大小。

### 7.11 文件传输

- 拖拽文件（非 HAP）：`hdc file send <本地> /data/local/tmp/<文件名>`。
- 拖拽 `.hap`：走 7.7 安装流程，不当作普通文件。
- 状态栏显示进度；完成后提供“复制设备路径”。

### 7.12 错误处理

| 场景 | 行为 |
|---|---|
| hdc 通道未就绪 | 提示重插 USB 或重启设备，不尝试安装 |
| 首次部署重启失败/超时 | 提示手动重启，保留已安装文件 |
| 服务端安装失败 | 显示具体失败步骤 |
| 无编码器或无采集权限 | 自动切换截图模式 |
| 音频失败 | 关闭音频，视频继续 |
| 剪贴板接口不可用 | 切换为仅发送模式 |
| HAP 安装失败 | 显示 hdc/bm 原始错误摘要 |
| 解码失败 | 连续 3 帧失败重建解码器，仍失败则重连 |

---

## 8. 工程结构

```
OHScrcpyMini/
├─ client/
│  ├─ main.py
│  ├─ core/
│  ├─ ui/
│  ├─ features/
│  └─ resources/
├─ server/
│  ├─ src/
│  │  ├─ main.cpp
│  │  ├─ config.cpp
│  │  ├─ capture.cpp
│  │  ├─ audio.cpp
│  │  ├─ clipboard.cpp
│  │  ├─ network.cpp
│  │  ├─ sender.cpp
│  │  └─ logger.cpp
│  ├─ include/
│  ├─ build_ndk.bat
│  ├─ ohscrcpy_mini.cfg
│  └─ bin/aarch64/ohscrcpy_mini_server
├─ tools/hdc/
├─ tests/
│  ├─ test_protocol.py
│  ├─ test_coordinates.py
│  ├─ test_audio_sync.py
│  ├─ test_package_manager.py
│  └─ test_clipboard.py
├─ docs/DESIGN.md
├─ build_client.bat
└─ run_client.bat
```

---

## 9. 构建与打包

### 9.1 设备端

`server/build_ndk.bat`：

1. 查找 `OHOS_SDK`、`%LOCALAPPDATA%\OpenHarmony\Sdk\12\native`、DevEco Studio SDK。
2. `clang++.exe --target=aarch64-linux-ohos --sysroot=<sdk>\sysroot`。
3. 关键参数：
   - `-D__MUSL__ -std=c++17 -O2 -fPIE -pie -static-libstdc++`
   - `-I<sysroot>\usr\include\multimedia\player_framework`
   - `-I<sysroot>\usr\include\multimedia`
   - `-I<sysroot>\usr\include\native_buffer`
4. 链接：`-lnative_avscreen_capture -lnative_media_core -lnative_media_codecbase -lnative_buffer -ldl`
5. 产物复制到 `server/bin/aarch64/`。

### 9.2 客户端

```
pip install pyav pillow sounddevice
pyinstaller --noconfirm --windowed --onedir --name OHScrcpyMini ^
  --add-binary "tools/hdc;hdc" ^
  --add-data "server/bin;server/bin" ^
  --collect-binaries sounddevice ^
  client/main.py
```

需要一并打包 PortAudio 运行库（sounddevice 依赖）。

---

## 10. 性能预算

| 项目 | 1080p30 | 720p30 |
|---|---|---|
| 视频码率 | 8 Mbps | 4 Mbps |
| 音频码率 | 128 kbps | 128 kbps |
| USB2 占用（单设备） | < 18% | < 10% |
| 客户端解码 CPU（单设备） | 10–20% | 5–10% |
| 客户端内存（单设备） | 60–100 MB | 40–70 MB |
| 4 设备并发（720p30） | 约 16 Mbps，CPU 30–50% | 同左 |

截图模式：单帧 JPEG 约 100–200 KB，3 fps 时带宽 < 0.6 MB/s。

---

## 11. 安全与隐私

- 设备端只监听 `127.0.0.1`，必须经 hdc 转发访问。
- 需要设备 root 权限执行安装、重启、`uinput`、`snapshot_display`。
- 首次部署会写入 `/system` 并重启设备，必须由用户主动触发并在 UI 明确提示。
- 安装 HAP 不绕过签名校验，不修改系统应用。
- 剪贴板内容不写日志；同步默认关闭，需用户显式开启。
- 录屏文件保存在用户指定目录，不上传。
- 日志不记录剪贴板内容、文件内容与用户输入文本。

---

## 12. 测试计划

### 12.1 单元测试

- 协议头编解码、越界长度、非法 magic
- 配置 JSON 解析与缺省值（含音频字段）
- 坐标映射（缩放、黑边、旋转）
- CRC32 去重与剪贴板回环防护
- HAP 安装输出解析
- 音频抖动缓冲与丢帧策略

### 12.2 集成测试

- Python 假服务端 → 客户端视频/音频/剪贴板链路
- 真机：首次部署 → 自动重启 → 服务启动 → 推流
- 无编码器设备：截图降级
- 多设备并发：2/4 台同时投屏
- 应用管理：安装、列表、卸载、重启
- hdc 通道异常：提示与恢复

### 12.3 手工验收

- 1080p30 画面流畅，音画偏差 ≤ 100 ms
- 悬停/点击坐标误差 ≤ 2 px
- 4 台设备并发时无明显卡顿
- 连续运行 2 小时内存稳定
- 录屏文件含音频且可播放
- 重启后 30 秒内自动恢复会话

### 12.4 兼容矩阵

| 场景 | OH 5.x 无编码器 | OH 6.x 有编码器 |
|---|---|---|
| 首次部署重启 | 必须通过 | 必须通过 |
| 画面 | 截图模式 | H.264 |
| 音频 | 可用则开启，否则提示 | 必须通过 |
| 触摸/按键 | 必须通过 | 必须通过 |
| 截图/录屏 | 必须通过 | 必须通过 |
| 文件推送 | 必须通过 | 必须通过 |
| HAP 安装/卸载 | 必须通过 | 必须通过 |
| 多设备 | 必须通过 | 必须通过 |
| 剪贴板 | 可用则开启 | 可用则开启 |

---

## 13. 里程碑

| 阶段 | 交付物 | 验收标准 |
|---|---|---|
| M0 | 设计文档 v1.1 | 本文档定稿 |
| M1 | 工程骨架 + 协议库 + Python 假服务端 | 单元测试通过 |
| M2 | 设备端视频 H.264 推流 | OH 6.1 真机 720p/1080p 出画面 |
| M3 | 客户端视频渲染与控制 | 触摸、按键、断线重连可用 |
| M4 | 截图降级模式 | OH 5.0 真机可出画面并控制 |
| M5 | 首次部署重启 + init 服务 | 自动重启后服务可用 |
| M6 | 音频转发与音画同步 | 偏差 ≤ 100 ms |
| M7 | 多设备、应用管理、剪贴板 | 对应验收用例全部通过 |
| M8 | 录屏、文件传输、打包 | 生成可分发目录 |

---

## 14. 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| 首次部署重启导致设备短暂离线 | 体验中断 | UI 明确倒计时提示，最长等待 60 秒，失败给出手动重启指引 |
| 音频采集权限或能力缺失 | 无声音 | 音频独立开关，失败只提示不降级视频 |
| 音画不同步 | 观感差 | 视频主时钟 + 200 ms 容差 + 抖动缓冲 |
| 多设备 USB 带宽不足 | 卡顿 | 默认 720p，最多 4 台，实时码率统计 |
| Pasteboard 接口不可用 | 剪贴板不可用 | dlopen 探测，失败切换为仅发送模式 |
| HAP 签名不匹配 | 安装失败 | 展示原始错误摘要，不绕过签名 |
| OH 6.1 采集启动后崩溃 | 无法推流 | 独立崩溃日志、客户端拉起与降级，M2 专项排查 |
| hdc 通道卡死 | 全部功能不可用 | 健康检查、hdc server 重启、明确提示 |
| 重启后服务未启动 | 无法连接 | 校验 `service_control status`，失败再重启一次 |

---

## 15. 决策记录

| 编号 | 决策 | 结论 |
|---|---|---|
| D1 | 工程目录名 | `OHScrcpyMini`，纯 ASCII，无特殊字符 |
| D2 | 兼容范围 | OpenHarmony 5.x 与 6.1 均支持 |
| D3 | 首次部署 | 安装到 /system + init 服务 + **自动重启** |
| D4 | 客户端界面 | tkinter |
| D5 | 首版功能 | 投屏、控制、截图、录屏、文件、HAP 安装/卸载、重启、音频、多设备、剪贴板 |
| D6 | 音频 | v1.1 起支持，AAC 128 kbps |
| D7 | 设备端依赖 | 纯 NDK + 可选 dlopen Pasteboard |
| D8 | 传输方式 | hdc fport + 单 TCP 连接（音视频复用） |
| D9 | 编码方式 | AVScreenCapture ES 直通优先，客户端截图降级 |
| D10 | 多设备上限 | 4 台 |
| D11 | 剪贴板范围 | 仅纯文本，默认关闭 |
| D12 | 重启行为 | 首次部署强制重启；手动重启需二次确认 |

---

## 附录 A：CONFIG JSON 字段定义

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|---|---|---|---|---|
| width | int | 是 | 设备原生 | 采集宽度 |
| height | int | 是 | 设备原生 | 采集高度 |
| fps | int | 是 | 30 | 视频帧率 |
| codec | string | 是 | h264 | 视频编码 |
| bitrate | int | 是 | 8000000 | 视频码率 bps |
| rotation | int | 是 | 0 | 0/90/180/270 |
| mode | string | 是 | h264 | h264 或 jpeg |
| audioEnabled | bool | 是 | true | 音频总开关 |
| audioCodec | string | 是 | aac | 音频编码 |
| audioSampleRate | int | 是 | 48000 | 采样率 |
| audioChannels | int | 是 | 2 | 声道数 |
| audioBitrate | int | 是 | 128000 | 音频码率 |
| audioSource | string | 是 | inner | inner/mic/both |
| clipboardEnabled | bool | 是 | false | 剪贴板同步开关 |
| deviceModel | string | 否 | 空 | 设备型号 |
| displayId | uint64 | 否 | 0 | 显示 ID |
| serverVersion | string | 否 | 空 | 服务端版本 |

示例：

```json
{
  "width": 1280,
  "height": 720,
  "fps": 30,
  "codec": "h264",
  "bitrate": 4000000,
  "rotation": 0,
  "mode": "h264",
  "audioEnabled": true,
  "audioCodec": "aac",
  "audioSampleRate": 48000,
  "audioChannels": 2,
  "audioBitrate": 128000,
  "audioSource": "inner",
  "clipboardEnabled": true,
  "deviceModel": "ohos",
  "displayId": 0,
  "serverVersion": "v1.1.0"
}
```

## 附录 B：错误码

| code | 名称 | 触发条件 | 客户端动作 |
|---|---|---|---|
| 1001 | capture_permission_denied | 采集返回 OPERATE_NOT_PERMIT | 切换截图模式 |
| 1002 | capture_start_failed | StartScreenCapture 其他错误 | 切换截图模式 |
| 1003 | no_encoder | H.264 能力探测为空 | 切换截图模式 |
| 1004 | ack_timeout | 10 秒未收到 ACK | 断开重连 |
| 1005 | heartbeat_timeout | 5 秒无客户端数据 | 断开等待重连 |
| 1006 | internal_error | 未分类异常 | 重连 1 次后降级 |
| 1007 | port_in_use | 监听失败 | 端口 +1 重试 |
| 1010 | audio_capture_failed | 音频采集失败 | 关闭音频，保留视频 |
| 1011 | audio_encoder_failed | 音频编码失败 | 关闭音频，保留视频 |
| 1012 | clipboard_unavailable | Pasteboard 接口不可用 | 切换为仅发送模式 |
| 1013 | clipboard_too_large | 文本超过 64 KB | 截断并提示 |
| 1014 | package_install_failed | HAP 安装失败 | 展示错误摘要 |
| 1015 | package_uninstall_failed | 卸载失败 | 展示错误摘要 |

## 附录 C：接口清单

### C.1 服务端启动参数

见第 6.2 节。

### C.2 客户端关键接口

| 模块 | 接口 | 职责 |
|---|---|---|
| HdcExecutor | `execute(args, need_sn=True, timeout=5.0)` | 执行 hdc 命令，统一超时与错误识别 |
| HdcExecutor | `check_file_exists(remote)` | 远程文件检查，过滤错误文本 |
| DeviceManager | `discover_devices()` / `select_device(sn)` | 设备发现与选择 |
| DeviceManager | `is_ready()` | 通道健康探测 |
| DeviceManager | `setup_port_forwarding(local, remote)` | fport |
| DeviceManager | `uinput_tap/swipe/key` | 输入注入 |
| SessionManager | `create_session(sn)` / `close_session(sn)` | 多设备会话管理 |
| StreamClient | `connect/disconnect/wait_first_frame` | 视频链路 |
| AudioPlayer | `start(stream_info)` / `push(frame)` / `stop()` | 音频播放 |
| ClipboardSync | `start(session)` / `stop()` | 剪贴板同步 |
| PackageManager | `install_hap(path)` / `list_apps()` / `uninstall(bundle)` | 应用管理 |
| PackageManager | `reboot()` | 设备重启 |
| Recorder | `start(path, with_audio)` / `stop()` | 录屏 |
| FileTransfer | `push(local, remote_dir)` | 文件推送 |

## 附录 D：验收用例

| 编号 | 用例 | 步骤 | 预期结果 |
|---|---|---|---|
| AC1 | 设备发现 | 启动客户端 | 列出所有在线设备 |
| AC2 | 首次部署 | 连接未部署设备 | 安装完成后自动重启，重启后自动连上 |
| AC3 | 无编码器降级 | 连接 OH 5.0 | 自动进入截图模式并标注 |
| AC4 | H.264 推流 | 连接 OH 6.1 | 720p30 持续刷新 |
| AC5 | 触摸映射 | 点击四角与中心 | 位置误差 ≤ 2 px |
| AC6 | 拖动 | 拖动 200 px | 设备产生对应滑动 |
| AC7 | 按键 | 依次点击各按键 | 设备响应正确 |
| AC8 | 音频 | 播放设备音乐 | PC 出声，音画偏差 ≤ 100 ms |
| AC9 | 截图 | 点击截图 | 生成 PNG，尺寸一致 |
| AC10 | 录屏 | 录制 30 秒 | 生成含音频的 MP4，可播放 |
| AC11 | HAP 拖拽安装 | 拖入 HAP | 安装成功并出现在应用列表 |
| AC12 | 应用卸载 | 选中应用卸载 | 卸载成功，列表更新 |
| AC13 | 设备重启 | 点击重启并确认 | 设备重启，30 秒内自动恢复会话 |
| AC14 | 多设备 | 同时连接 4 台 | 4 个标签页均可操作，互不影响 |
| AC15 | 剪贴板 PC→设备 | 开启同步，复制文本 | 设备剪贴板内容一致 |
| AC16 | 剪贴板 设备→PC | 设备复制文本 | PC 剪贴板内容一致 |
| AC17 | 文件推送 | 拖拽 10 MB 文件 | 文件到达 /data/local/tmp，大小一致 |
| AC18 | 长时间运行 | 连续 2 小时 | 无内存增长与崩溃 |

## 附录 E：文件、端口与临时资源

| 资源 | 位置 | 说明 |
|---|---|---|
| 服务端可执行文件 | `/system/bin/ohscrcpy_mini_server` | aarch64，静态 libc++ |
| init 配置 | `/system/etc/init/ohscrcpy_mini.cfg` | 首次部署写入 |
| 服务端日志 | `/data/local/tmp/ohscrcpy_mini/server.log` | 2 MB 轮转 |
| 截图临时文件 | `/data/local/tmp/ohscrcpy_mini/frame.jpeg` | 每帧覆盖 |
| HAP 临时文件 | `/data/local/tmp/ohscrcpy_mini/<name>.hap` | 安装后可选删除 |
| 客户端日志 | `logs/client_YYYYMMDD_HHMMSS.log` | 分级日志 |
| 客户端录屏 | 用户选择目录，默认 `./recordings/` | 含音频轨 |
| 设备监听端口 | `127.0.0.1:27183` | 仅本机 |
| PC 本地端口 | 27183–27190 | 每台设备一个 |

---

## 附录 F：实现与验证记录

本节记录首版实现落地时的真机结论，供后续维护参考，不改变前文设计范围。

### F.1 编码能力实测

| 设备 | 能力查询 | `CreateByMime` | AVScreenCapture ES Init |
|---|---|---|---|
| OH 6.1.0.31（ohos） | `video/avc` hw=1 | 返回 NULL | 2（OPERATE_NOT_PERMIT） |
| OH 5.0.0.71（DT-7000I30） | hw=0 / sw=0 | 返回 NULL | 2 |

hilog 关键证据：`codec_hdi_omx: can not find component[OMX.rk.video_encoder.avc] in core`，即设备厂商镜像未提供可用的 H.264 编码组件。因此两台设备均以截图通道交付画面，H.264 链路保留给具备可用编码器的机型。

### F.2 采集通道（服务端）

`ohscrcpy_mini_server` 按以下顺序尝试，成功后通过带 `configChanged` 标志的 CONFIG 通知客户端：

1. `ES`：`OH_ENCODED_STREAM` + `OH_VIDEO_SOURCE_SURFACE_ES`（H.264/AAC 直通）。
2. `RGBA`：`OH_ORIGINAL_STREAM` + `OH_VIDEO_SOURCE_SURFACE_RGBA` + 内置硬件编码器（音频为 PCM）。
3. `JPEG`：以子进程方式调用 `/bin/snapshot_display`，逐帧转发 JPEG（本机实测约 5–6 fps）。

### F.3 部署与角色判定

- 实测部分系统版本会忽略 init 配置中的 `args` 字段，导致两个服务争抢默认端口。
- 因此服务端按运行用户判定角色：`uid == 0` 使用截图通道并监听 `27184`，`uid == media` 使用采集通道并监听 `27183`。
- 截图通道在 init 服务中需要 `CAP_DAC_OVERRIDE` 等能力与 `graphics` 组，否则 `snapshot_display` 写文件失败；配置见 `server/ohscrcpy_mini.cfg`。
- 截图通道还必须在服务配置中授予 `ohos.permission.CAPTURE_SCREEN`（同时写入 `permission` 与 `permission_acls`）。5.0 设备缺少该权限时 `snapshot_display` 以 “write failed” 形式失败，补齐后恢复；权限变更需重启设备生效。
- `service_control` 只对开机时已解析的服务生效，修改 init 配置后需重启设备。

### F.4 客户端降级顺序

1. 转发到 `27183`，握手成功且 5 秒内出帧则使用服务端采集通道。
2. 转发到 `27184`，同上则使用服务端截图通道。
3. 均失败时使用本地截图通道（单次 `hdc shell` + base64，实测约 2.5–3 fps）。

### F.5 与设计的差异

| 项 | 设计 | 实现 | 原因 |
|---|---|---|---|
| 首帧分辨率 | 设备原生 | 默认 1280x720（5.0 原屏 1920x1080，截图按 720p 输出） | init 无法传参，客户端按画面等比缩放 |
| 音频 | AAC 128 kbps | ES 通道 AAC；RGBA 通道 PCM；截图通道无音频 | 硬件编码器缺失，截图通道无音频源 |
| 剪贴板设备 → PC | Pasteboard 接口 | 发送 `ERROR(1012)`，降级为 uinput 文本输入 | 系统未导出 Pasteboard NDK 库 |
| 录屏 | 流复制封装 | 渲染帧经 PyAV/libx264 重新编码 | 截图通道无原始码流 |

### F.6 真机验证结果（2026-12-30）

| 项目 | 结果 |
|---|---|
| 设备发现 | 两台设备（5.0 / 6.1）均正确识别型号与版本 |
| 单设备投屏 | 两台设备均走服务端截图通道，实测 5.0 为 5.3~5.6 fps、6.1 为 4.3~4.4 fps。`snapshot_display -f /data/local/tmp/x.jpeg -w 1280 -h 720` 单帧耗时 5.0 约 180 ms、6.1 约 231 ms，已接近该通道上限；输出改原生尺寸（1920x1080 / 1280x1024）反而更慢，故维持 720p |
| 多设备同时投屏 | 两台并发连接：5.0 为 5.6 fps、6.1 为 4.4 fps，画面互不影响；关闭其中一台后另一台继续出帧 |
| 本地端口占用 | 27183/27184 被占用时自动改用 27185 及之后端口，不再降级到本地快照（后者仅 2.8 fps） |
| 剪贴板 | 设备无 Pasteboard 接口，PC→设备走 `uitest uiInput inputText x y text` 注入（实测文本成功写入设备输入框）；设备→PC 不可用 |
| 触摸注入 | 点击 `uinput -T -c x y`、滑动 `uinput -T -m x1 y1 x2 y2 ms`；坐标必须按画面→原生分辨率缩放 |
| 按键注入 | `uitest uiInput keyEvent Home/Back/Power` 或数字 keyCode（`uinput -K -d/-u` 在该系统上无效）；OH 键码：Home=1、Back=2、音量+=16、音量-=17、电源=18（勿用 Android 的 17/18/26） |
| 应用列表 | `bm dump -a` 解析到 49 个应用 |
| 文件推送 | 推送至 `/data/local/tmp/ohscrcpy_mini` 成功 |
| 文本注入 | `uinput -K -t` 成功 |
| 截图 | 生成 1280x720 PNG |
| 录屏 | 生成 MP4（PyAV 19.1 / 3.10 环境） |
| 卸载失败提示 | 正确回显 `bm uninstall` 原始错误 |
| 设备信息 | 型号/版本/架构/分辨率/内存/存储/电量温度/亮度/音量/开机时长均正确读取 |
| 网络信息 | 无 Wi-Fi 硬件（`WifiDevice` 报 inactive），网卡为 eth0/eth1 且未分配地址；`ifconfig` 解析正常 |
| 网络诊断 | `ping`、PC 侧端口连通性检测、`/proc/net/route` 路由解析可用 |
| 亮度设置 | `power-shell display -s <0..255>` 生效，读回一致 |
| 音量设置 | 无直接设值接口，按目标百分比换算后逐级下发 16/17 键，实测 25%→27%、60%→60% |
| 命令终端 | `hidumper -ls`、`ps -ef`、`df -h`、`bm dump -a` 等均正常回显 |
| 日志 | `hilog -x -L <级别> -z <条数> -e <正则>` 拉取与导出可用 |
| 性能监控 | `/proc/stat` 差分算 CPU，`/proc/meminfo` 算内存，1 秒采样正常（实测 CPU 约 14%、内存 16.6%） |
| PC 键盘输入 | OH 键码：字母 a-z=2017..2042、数字 0-9=2000..2009、空格=2050、退格=2055、回车=2054、方向键=2012..2015；批量下发实测输入成功 |
| 群控 | 开启后音量键同时作用于两台设备（5.0 10→11、6.1 7→8） |
| 截图到剪贴板 | 画面转 CF_DIB（24 位）写入 Windows 剪贴板，回读位图头为 1280x720、像素非空，可直接在其它程序粘贴 |
| 标签页右键 | 画面标签右键弹出菜单：关闭该连接、打开信息中心、复制 SN、关闭全部连接；实测关闭后标签与会话同时清理 |

