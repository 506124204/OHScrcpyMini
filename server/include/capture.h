// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

/*
 * OHScrcpyMini 屏幕采集：优先 AVScreenCapture ES 直通（H.264/AAC），
 * 不可用时回退 RGBA + 硬件编码器（H.264 + PCM）。
 */
#ifndef OHSCRCPY_MINI_CAPTURE_H
#define OHSCRCPY_MINI_CAPTURE_H

#include <atomic>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <thread>

struct OH_AVScreenCapture;

namespace mini {

struct CaptureOptions {
    int width = 1280;
    int height = 720;
    int fps = 30;
    int bitrate = 4000000;
    bool audioEnabled = true;
    std::string audioSource = "inner"; // inner / mic / both
    bool snapshotOnly = false;         // 仅使用截图通道（-m snapshot）
};

class Encoder;

class Capture {
public:
    using VideoSink = std::function<void(const uint8_t *data, size_t len, uint64_t ptsUs, bool key)>;
    using AudioSink = std::function<void(const uint8_t *data, size_t len, uint64_t ptsUs)>;
    using ErrorSink = std::function<void(int32_t code)>;
    using JpegSink = std::function<void(const uint8_t *data, size_t len)>;

    Capture();
    ~Capture();

    void SetSinks(VideoSink video, AudioSink audio, ErrorSink error, JpegSink jpeg = nullptr);

    // 返回 0 成功；2 采集无权限；3 采集启动失败
    int Start(const CaptureOptions &options);
    void Stop();

    bool Running() const { return running_; }
    uint64_t VideoFrames() const { return videoFrames_; }
    uint64_t AudioFrames() const { return audioFrames_; }
    // RGBA 回退通道的音频为 PCM，需要通知客户端
    bool IsPcmAudio() const { return pcmAudio_; }
    bool IsJpegMode() const { return pipeline_ == 3; }
    const char *PipelineName() const
    {
        return pipeline_ == 1 ? "es" : (pipeline_ == 2 ? "rgba" : (pipeline_ == 3 ? "jpeg" : "none"));
    }

    // 供 C 回调转发
    void DispatchError(int32_t code);
    void DispatchVideo(bool isReady);
    void DispatchAudio(bool isReady, int type);

private:
    int StartEncoded();
    int StartRgba();
    int StartJpeg();
    void ReleaseCapture();
    void HandleVideo();
    void HandleAudio(int type);
    void JpegLoop(const std::string &path);

    OH_AVScreenCapture *capture_ = nullptr;
    std::unique_ptr<Encoder> encoder_;
    std::thread jpegThread_;
    std::atomic<bool> jpegStop_{false};
    CaptureOptions options_;
    VideoSink videoSink_;
    AudioSink audioSink_;
    ErrorSink errorSink_;
    JpegSink jpegSink_;
    std::atomic<bool> running_{false};
    std::atomic<uint64_t> videoFrames_{0};
    std::atomic<uint64_t> audioFrames_{0};
    std::atomic<bool> loggedConfig_{false};
    bool pcmAudio_ = false;
    int pipeline_ = 0;
};

// 能力探测：是否存在可用的 H.264 编码器
bool HasH264Encoder();

} // namespace mini

#endif // OHSCRCPY_MINI_CAPTURE_H
