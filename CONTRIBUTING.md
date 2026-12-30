# 贡献指南

感谢你愿意为 OHScrcpyMini 贡献代码。提交前请确认以下事项。

## 开发环境

- Python 3.10（`av` 在 3.13 无预编译包），依赖见 `requirements.txt`
- 构建服务端需要 OpenHarmony Native SDK，交叉编译目标 `aarch64-linux-ohos`
- 建议至少一台 OpenHarmony 5.0 或 6.1 真机用于验证

## 提交前自检

```bat
py -3.10 -m unittest discover -s tests -v
```

涉及真机行为（输入注入、采集通道、协议变更）的改动，请在 PR 描述中附上设备型号、
系统版本与实测结论。真机结论请同步更新 `docs/DESIGN.md` 的附录 F。

## 代码风格

- Python 遵循 PEP 8，四空格缩进，单行不超过 100 列
- C++ 遵循现有文件风格：四空格缩进，命名空间内小写函数、成员变量带下划线后缀
- 注释使用中文，只在逻辑不自明处添加，不写无信息量的注释

## 提交信息

采用 `<类型>: <简述>` 格式，类型取 `feat` / `fix` / `docs` / `refactor` / `test` / `chore`。

示例：

```
fix: 修正音量键码映射，避免误触电源键
feat: 新增截图到系统剪贴板
```

## 许可证

本项目使用 Apache License 2.0。提交代码即表示你同意以同一许可证授权你的贡献，
新增源文件请在文件头部保留 SPDX 标识：

```
# Copyright 2026 Guanglin Liu (lam)
# SPDX-License-Identifier: Apache-2.0
```

## 第三方代码

引入新的第三方组件时，请同步更新 `NOTICE`，说明组件名称、许可证与用途。
