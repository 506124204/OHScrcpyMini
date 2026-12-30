# OHScrcpyMini

面向 OpenHarmony 设备的 PC 端投屏与远程控制工具。服务端以 init 服务形态运行在设备上，
客户端使用 Python + tkinter 实现，通过 hdc 端口转发与设备通信，支持多设备同时投屏、
触摸与按键注入、截图、录屏、文件推送、HAP 安装、剪贴板文本下发等功能。

- 许可证：Apache License 2.0（见 [LICENSE](LICENSE)）
- 当前版本：v1.0.0
- 作者：lam
- e-mail：lglin506124204@gmail.com

## 下载

已编译的 Windows 版本见 [Releases](../../releases)。解压后直接运行 `OHScrcpyMini.exe`，
目标机器无需安装 Python。

## 特性

| 分类 | 功能 |
|---|---|
| 投屏 | 多设备同时投屏（上限 4 台）、独立标签页、标签右键关闭连接；连接断开时自动关闭画面 |
| 采集 | 三级降级：H.264 编码流 → RGBA 硬件编码 → JPEG 快照通道（无编码器设备可用）；截图通道支持多路并发抓帧 |
| 输入 | 点击、滑动、Home/Back/音量/电源按键、解锁、群控多设备同步下发 |
| 键盘 | 投屏画面获得焦点后，PC 键盘字符、退格、回车、方向键直接送入设备 |
| 截图 | 保存 PNG、一键复制到系统剪贴板（Windows CF_DIB） |
| 录屏 | 按渲染帧重新编码为 MP4（PyAV/libx264） |
| 文件 | 文件推送、HAP 安装（按钮或拖拽）、应用列表与卸载、设备重启 |
| 文本 | 剪贴板同步（设备无 Pasteboard 时降级为文本注入）、Ctrl+V 粘贴到设备输入框 |
| 信息 | 设备信息、网络信息、网络诊断、命令终端、hilog 日志查看与导出 |
| 调节 | 音量/亮度滑条、保持常亮、快捷面板、实时 CPU 与内存占用 |
| 外观 | 深色/浅色主题切换（菜单「外观」），可在 exe 同目录 `theme.json` 的 `colors` 中覆盖任意配色；录屏时按钮变红并显示录制路径 |
| 帧率 | 「功能 → 流畅度」三档：省电（约 11fps）、均衡（自动，约 18fps）、流畅（约 25fps），保存在 `settings.json` |

## 环境要求

- 客户端：Windows 10/11，Python 3.10（`av` 在 3.13 无预编译包），依赖见 [requirements.txt](requirements.txt)
- 服务端：OpenHarmony 5.0 / 6.1 设备，需要 root 权限部署 init 服务
- 构建服务端：OpenHarmony Native SDK（NDK），交叉编译目标 `aarch64-linux-ohos`

## 快速开始

```bat
:: 1. 安装依赖
py -3.10 -m pip install -r requirements.txt

:: 2. 部署服务端（首次或更新服务端时执行，需要设备已通过 hdc 连接）
server\deploy_one.bat

:: 3. 启动客户端
run_client.bat
```

客户端启动后，左侧列表会自动发现设备；不选择设备直接点“连接”会连接全部设备（上限 4 台），
也可双击单台设备只连它。

打包为可执行文件：

```bat
build_client.bat
```

## 目录结构

```
OHScrcpyMini/
├── client/                  PC 端客户端
│   ├── core/                协议、连接、解码、会话与设备管理
│   ├── features/            录屏、剪贴板、性能监控、设备信息采集等
│   ├── ui/                  主窗口、画布、工具栏、信息中心、快捷面板
│   └── main.py              客户端入口
├── server/                  设备端服务（C++）
│   ├── src/                 采集、协议、网络、剪贴板实现
│   ├── include/             头文件
│   ├── bin/aarch64/         构建产物输出目录
│   ├── ohscrcpy_mini.cfg    init 服务配置
│   ├── build_ndk.bat        交叉编译脚本
│   └── deploy_one.bat       单设备部署脚本
├── tests/                   单元测试（协议、坐标映射、剪贴板）
├── tools/                   辅助工具（fake_server、hdc）
├── docs/DESIGN.md           设计文档与真机验证记录
├── requirements.txt
├── LICENSE                  Apache License 2.0
└── NOTICE                   第三方组件声明
```

## 测试

```bat
py -3.10 -m unittest discover -s tests -v
```

## 设计文档

协议格式、采集降级策略、坐标系换算、真机实测结论见 [docs/DESIGN.md](docs/DESIGN.md)。

## 贡献

提交前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。变更记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可证

本项目基于 [Apache License 2.0](LICENSE) 发布，第三方组件声明见 [NOTICE](NOTICE)。
