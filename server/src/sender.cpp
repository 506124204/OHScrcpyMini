// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

#include "sender.h"

#include "logger.h"
#include "protocol.h"

#include <cerrno>
#include <chrono>
#include <cstring>
#include <sys/socket.h>
#include <unistd.h>

namespace mini {

Sender::Sender(int fd) : fd_(fd) {}

Sender::~Sender()
{
    Stop();
}

void Sender::Start()
{
    if (running_.exchange(true)) {
        return;
    }
    stopped_ = false;
    thread_ = std::thread([this]() { Loop(); });
}

void Sender::Stop()
{
    if (!running_.exchange(false)) {
        if (thread_.joinable()) {
            thread_.join();
        }
        return;
    }
    stopped_ = true;
    cond_.notify_all();
    if (thread_.joinable()) {
        thread_.join();
    }
}

std::vector<uint8_t> Sender::Build(uint8_t type, uint8_t flags, const uint8_t *payload, size_t len)
{
    std::vector<uint8_t> packet(kHeaderSize + len);
    uint16_t seq = seq_.fetch_add(1);
    WriteHeader(packet.data(), type, flags, seq, static_cast<uint32_t>(len));
    if (len > 0 && payload != nullptr) {
        memcpy(packet.data() + kHeaderSize, payload, len);
    }
    return packet;
}

void Sender::Loop()
{
    while (running_) {
        std::vector<uint8_t> packet;
        {
            std::unique_lock<std::mutex> lock(mutex_);
            cond_.wait_for(lock, std::chrono::milliseconds(50), [this]() {
                return !running_ || !control_queue_.empty() || !video_queue_.empty() ||
                       !audio_queue_.empty();
            });
            if (!control_queue_.empty()) {
                packet = std::move(control_queue_.front());
                control_queue_.pop_front();
            } else if (!video_queue_.empty() &&
                       (audio_queue_.empty() || video_queue_.size() >= audio_queue_.size())) {
                packet = std::move(video_queue_.front());
                video_queue_.pop_front();
            } else if (!audio_queue_.empty()) {
                packet = std::move(audio_queue_.front());
                audio_queue_.pop_front();
            } else {
                if (!running_) {
                    break;
                }
                continue;
            }
        }

        size_t sent = 0;
        while (sent < packet.size()) {
            ssize_t n = send(fd_, packet.data() + sent, packet.size() - sent, MSG_NOSIGNAL);
            if (n <= 0) {
                if (errno == EINTR) {
                    continue;
                }
                LOG_W("Sender", "发送失败: %s", strerror(errno));
                running_ = false;
                if (fd_ >= 0) {
                    shutdown(fd_, SHUT_RDWR);
                }
                return;
            }
            sent += static_cast<size_t>(n);
        }
    }
}

void Sender::PushConfig(const std::string &json, uint8_t flags)
{
    auto packet = Build(kPktConfig, flags, reinterpret_cast<const uint8_t *>(json.data()), json.size());
    std::lock_guard<std::mutex> lock(mutex_);
    control_queue_.push_back(std::move(packet));
    cond_.notify_one();
}

void Sender::PushVideo(const uint8_t *payload, size_t len, bool keyFrame)
{
    if (!running_) {
        return;
    }
    auto packet = Build(kPktVideo, keyFrame ? kFlagKeyFrame : 0, payload, len);
    std::lock_guard<std::mutex> lock(mutex_);
    if (video_queue_.size() >= kVideoQueueMax) {
        if (!keyFrame) {
            dropped_video_.fetch_add(1);
            return;
        }
        video_queue_.pop_front();
        dropped_video_.fetch_add(1);
    }
    video_queue_.push_back(std::move(packet));
    cond_.notify_one();
}

void Sender::PushJpeg(const uint8_t *payload, size_t len)
{
    if (!running_) {
        return;
    }
    auto packet = Build(kPktJpeg, 0, payload, len);
    std::lock_guard<std::mutex> lock(mutex_);
    if (video_queue_.size() >= kVideoQueueMax) {
        video_queue_.pop_front();
        dropped_video_.fetch_add(1);
    }
    video_queue_.push_back(std::move(packet));
    cond_.notify_one();
}

void Sender::PushAudio(const uint8_t *payload, size_t len)
{
    if (!running_) {
        return;
    }
    auto packet = Build(kPktAudio, 0, payload, len);
    std::lock_guard<std::mutex> lock(mutex_);
    if (audio_queue_.size() >= kAudioQueueMax) {
        audio_queue_.pop_front();
        dropped_audio_.fetch_add(1);
    }
    audio_queue_.push_back(std::move(packet));
    cond_.notify_one();
}

void Sender::PushError(uint16_t code, const std::string &message)
{
    std::vector<uint8_t> payload(2 + message.size());
    PutU16(payload.data(), code);
    if (!message.empty()) {
        memcpy(payload.data() + 2, message.data(), message.size());
    }
    auto packet = Build(kPktError, 0, payload.data(), payload.size());
    std::lock_guard<std::mutex> lock(mutex_);
    if (control_queue_.size() >= kControlQueueMax) {
        control_queue_.pop_front();
    }
    control_queue_.push_back(std::move(packet));
    cond_.notify_one();
}

void Sender::PushStats(const std::string &json)
{
    auto packet = Build(kPktStats, 0, reinterpret_cast<const uint8_t *>(json.data()), json.size());
    std::lock_guard<std::mutex> lock(mutex_);
    if (control_queue_.size() >= kControlQueueMax) {
        control_queue_.pop_front();
    }
    control_queue_.push_back(std::move(packet));
    cond_.notify_one();
}

void Sender::PushClipboardAck(uint32_t hash)
{
    uint8_t payload[4] = {0};
    PutU32(payload, hash);
    auto packet = Build(kPktClipboardAck, 0, payload, sizeof(payload));
    std::lock_guard<std::mutex> lock(mutex_);
    if (control_queue_.size() >= kControlQueueMax) {
        control_queue_.pop_front();
    }
    control_queue_.push_back(std::move(packet));
    cond_.notify_one();
}

void Sender::PushClipboard(const std::string &text, uint8_t dir)
{
    std::vector<uint8_t> payload(5 + text.size());
    payload[0] = dir;
    uint32_t hash = Crc32(reinterpret_cast<const uint8_t *>(text.data()), text.size());
    PutU32(payload.data() + 1, hash);
    memcpy(payload.data() + 5, text.data(), text.size());
    auto packet = Build(kPktClipboard, 0, payload.data(), payload.size());
    std::lock_guard<std::mutex> lock(mutex_);
    if (control_queue_.size() >= kControlQueueMax) {
        control_queue_.pop_front();
    }
    control_queue_.push_back(std::move(packet));
    cond_.notify_one();
}

bool Sender::HasVideoPending() const
{
    std::lock_guard<std::mutex> lock(mutex_);
    return !video_queue_.empty();
}

} // namespace mini
