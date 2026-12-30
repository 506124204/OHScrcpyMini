// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

#include "clipboard.h"

#include "logger.h"
#include "protocol.h"

#include <dlfcn.h>

namespace mini {

namespace {
// Pasteboard NDK C 接口符号前缀；未在系统库中导出时视为不可用
constexpr const char *kPasteboardLibs[] = {
    "libpasteboard_ndk.z.so",
    "libpasteboard_framework.z.so",
};

void *gHandle = nullptr;
int gProbeState = -1; // -1 未探测，0 不可用，1 可用

int32_t (*gGetData)(void *, void **, int32_t *) = nullptr;
int32_t (*gSetData)(void *, void *) = nullptr;

void Probe()
{
    if (gProbeState >= 0) {
        return;
    }
    for (const char *name : kPasteboardLibs) {
        void *handle = dlopen(name, RTLD_NOW);
        if (handle == nullptr) {
            continue;
        }
        gGetData = reinterpret_cast<int32_t (*)(void *, void **, int32_t *)>(
            dlsym(handle, "OH_Pasteboard_GetData"));
        gSetData = reinterpret_cast<int32_t (*)(void *, void *)>(
            dlsym(handle, "OH_Pasteboard_SetData"));
        if (gGetData != nullptr && gSetData != nullptr) {
            gHandle = handle;
            gProbeState = 1;
            LOG_I("Clipboard", "Pasteboard 接口可用: %s", name);
            return;
        }
        dlclose(handle);
    }
    gProbeState = 0;
    LOG_W("Clipboard", "Pasteboard 接口不可用，剪贴板降级为仅发送模式");
}
} // namespace

bool ClipboardSupported()
{
    Probe();
    return gProbeState == 1;
}

bool ClipboardPoll(std::string *text)
{
    Probe();
    if (gProbeState != 1 || gGetData == nullptr || text == nullptr) {
        return false;
    }
    // 具体 Pasteboard 数据结构依赖私有头文件，首版仅保留能力探测
    return false;
}

bool ClipboardSet(const std::string &text)
{
    Probe();
    if (gProbeState != 1 || gSetData == nullptr) {
        return false;
    }
    return false;
}

} // namespace mini
