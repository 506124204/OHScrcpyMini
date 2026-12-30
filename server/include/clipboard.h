// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

/*
 * OHScrcpyMini 剪贴板桥接（可选能力）。
 * 通过 dlopen 探测 Pasteboard NDK 接口；不可用时由客户端切换为“仅发送文本”。
 */
#ifndef OHSCRCPY_MINI_CLIPBOARD_H
#define OHSCRCPY_MINI_CLIPBOARD_H

#include <string>

namespace mini {

// 设备是否具备可用的 Pasteboard 接口
bool ClipboardSupported();

// 读取当前剪贴板文本；内容变化时返回 true 并通过 text 返回
bool ClipboardPoll(std::string *text);

// 写入剪贴板文本；失败返回 false
bool ClipboardSet(const std::string &text);

} // namespace mini

#endif // OHSCRCPY_MINI_CLIPBOARD_H
