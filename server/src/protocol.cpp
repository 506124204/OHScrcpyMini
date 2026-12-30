// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

#include "protocol.h"

namespace mini {

namespace {
bool StartsWithAnnexB(const uint8_t *data, size_t len)
{
    if (len >= 4 && data[0] == 0 && data[1] == 0 && data[2] == 0 && data[3] == 1) {
        return true;
    }
    return len >= 3 && data[0] == 0 && data[1] == 0 && data[2] == 1;
}
} // namespace

std::vector<uint8_t> NormalizeH264(const uint8_t *data, size_t len)
{
    std::vector<uint8_t> out;
    if (data == nullptr || len == 0) {
        return out;
    }
    if (StartsWithAnnexB(data, len)) {
        out.assign(data, data + len);
        return out;
    }
    static const uint8_t kStartCode[4] = {0, 0, 0, 1};
    size_t pos = 0;
    bool ok = true;
    while (pos + 4 <= len) {
        uint32_t nalLen = (static_cast<uint32_t>(data[pos]) << 24) |
                          (static_cast<uint32_t>(data[pos + 1]) << 16) |
                          (static_cast<uint32_t>(data[pos + 2]) << 8) |
                          static_cast<uint32_t>(data[pos + 3]);
        pos += 4;
        if (nalLen == 0 || pos + nalLen > len) {
            ok = false;
            break;
        }
        out.insert(out.end(), kStartCode, kStartCode + 4);
        out.insert(out.end(), data + pos, data + pos + nalLen);
        pos += nalLen;
    }
    if (!ok || pos != len || out.empty()) {
        out.assign(data, data + len);
    }
    return out;
}

} // namespace mini
