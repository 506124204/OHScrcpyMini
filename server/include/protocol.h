// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

/*
 * OHScrcpyMini 设备端通信协议定义（12 字节包头，小端）。
 */
#ifndef OHSCRCPY_MINI_PROTOCOL_H
#define OHSCRCPY_MINI_PROTOCOL_H

#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace mini {

constexpr char kMagic[4] = {'H', 'S', 'M', '1'};
constexpr size_t kHeaderSize = 12;

// 包类型，与设计文档 5.3 一致
enum PacketType : uint8_t {
    kPktConfig = 1,
    kPktVideo = 2,
    kPktJpeg = 3,
    kPktHeartbeat = 4,
    kPktAck = 5,
    kPktError = 6,
    kPktStats = 7,
    kPktAudio = 8,
    kPktClipboard = 9,
    kPktClipboardAck = 10,
};

// 标志位
constexpr uint8_t kFlagKeyFrame = 0x01;
constexpr uint8_t kFlagConfigChanged = 0x02;

// 错误码，与设计文档附录 B 一致
enum ErrorCode : uint16_t {
    kErrCapturePermissionDenied = 1001,
    kErrCaptureStartFailed = 1002,
    kErrNoEncoder = 1003,
    kErrAckTimeout = 1004,
    kErrHeartbeatTimeout = 1005,
    kErrInternal = 1006,
    kErrPortInUse = 1007,
    kErrAudioCaptureFailed = 1010,
    kErrAudioEncoderFailed = 1011,
    kErrClipboardUnavailable = 1012,
    kErrClipboardTooLarge = 1013,
};

constexpr size_t kMaxPayload = 8 * 1024 * 1024;
constexpr size_t kMaxClipboardBytes = 64 * 1024;

inline void WriteHeader(uint8_t *out, uint8_t type, uint8_t flags, uint16_t seq, uint32_t length)
{
    memcpy(out, kMagic, 4);
    out[4] = type;
    out[5] = flags;
    out[6] = static_cast<uint8_t>(seq & 0xFF);
    out[7] = static_cast<uint8_t>((seq >> 8) & 0xFF);
    out[8] = static_cast<uint8_t>(length & 0xFF);
    out[9] = static_cast<uint8_t>((length >> 8) & 0xFF);
    out[10] = static_cast<uint8_t>((length >> 16) & 0xFF);
    out[11] = static_cast<uint8_t>((length >> 24) & 0xFF);
}

inline uint16_t ReadU16(const uint8_t *p)
{
    return static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8);
}

inline uint32_t ReadU32(const uint8_t *p)
{
    return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
}

inline void PutU16(uint8_t *p, uint16_t v)
{
    p[0] = static_cast<uint8_t>(v & 0xFF);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFF);
}

inline void PutU32(uint8_t *p, uint32_t v)
{
    p[0] = static_cast<uint8_t>(v & 0xFF);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFF);
    p[2] = static_cast<uint8_t>((v >> 16) & 0xFF);
    p[3] = static_cast<uint8_t>((v >> 24) & 0xFF);
}

inline void PutU64(uint8_t *p, uint64_t v)
{
    for (int i = 0; i < 8; ++i) {
        p[i] = static_cast<uint8_t>((v >> (i * 8)) & 0xFF);
    }
}

inline uint64_t ReadU64(const uint8_t *p)
{
    uint64_t v = 0;
    for (int i = 7; i >= 0; --i) {
        v = (v << 8) | static_cast<uint64_t>(p[i]);
    }
    return v;
}

// H.264 码流归一化：AVCC 长度前缀转 Annex-B；已是 Annex-B 则原样返回
std::vector<uint8_t> NormalizeH264(const uint8_t *data, size_t len);

// CRC32（IEEE 802.3），用于剪贴板去重与防回环
inline uint32_t Crc32(const uint8_t *data, size_t len)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        for (int bit = 0; bit < 8; ++bit) {
            crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
        }
    }
    return crc ^ 0xFFFFFFFFu;
}

} // namespace mini

#endif // OHSCRCPY_MINI_PROTOCOL_H
