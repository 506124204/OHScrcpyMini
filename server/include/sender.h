// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

/*
 * OHScrcpyMini 发送器：有界队列 + 独立发送线程，按优先级调度控制/视频/音频。
 */
#ifndef OHSCRCPY_MINI_SENDER_H
#define OHSCRCPY_MINI_SENDER_H

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace mini {

struct Packet {
    std::vector<uint8_t> data;
    uint8_t type = 0;
};

class Sender {public:
    explicit Sender(int fd);
    ~Sender();

    void Start();
    void Stop();

    void PushConfig(const std::string &json, uint8_t flags = 0);
    void PushVideo(const uint8_t *payload, size_t len, bool keyFrame);
    void PushJpeg(const uint8_t *payload, size_t len);
    void PushAudio(const uint8_t *payload, size_t len);
    void PushError(uint16_t code, const std::string &message);
    void PushStats(const std::string &json);
    void PushClipboardAck(uint32_t hash);
    void PushClipboard(const std::string &text, uint8_t dir);

    bool HasVideoPending() const;
    uint64_t DroppedVideo() const { return dropped_video_.load(); }
    uint64_t DroppedAudio() const { return dropped_audio_.load(); }

private:
    void Loop();
    std::vector<uint8_t> Build(uint8_t type, uint8_t flags, const uint8_t *payload, size_t len);

    int fd_;
    std::atomic<bool> running_{false};
    std::atomic<bool> stopped_{false};
    std::thread thread_;
    mutable std::mutex mutex_;
    std::condition_variable cond_;
    std::deque<std::vector<uint8_t>> control_queue_;
    std::deque<std::vector<uint8_t>> video_queue_;
    std::deque<std::vector<uint8_t>> audio_queue_;
    std::atomic<uint16_t> seq_{0};
    std::atomic<uint64_t> dropped_video_{0};
    std::atomic<uint64_t> dropped_audio_{0};
    std::atomic<bool> audio_starved_{false};

    static constexpr size_t kVideoQueueMax = 3;
    static constexpr size_t kAudioQueueMax = 30;
    static constexpr size_t kControlQueueMax = 64;
};

} // namespace mini

#endif // OHSCRCPY_MINI_SENDER_H
