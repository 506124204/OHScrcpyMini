// Copyright 2026 lam <lglin506124204@gmail.com>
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
#include <vector>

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
    // 截图通道并发数：多路 snapshot_display 并行抓帧，线性提升帧率（1..4）
    int jpegWorkers = 3;
    // 截图通道宽高为 0 时输出设备原生分辨率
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
    // 截图通道实际输出分辨率（原生尺寸时宽高由首帧解析得出）
    int JpegWidth() const { return jpegWidth_; }
    int JpegHeight() const { return jpegHeight_; }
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
    void JpegWorker(int worker, const std::string &path);
    void JoinJpegWorkers();

    OH_AVScreenCapture *capture_ = nullptr;
    std::unique_ptr<Encoder> encoder_;
    std::vector<std::thread> jpegThreads_;
    std::atomic<bool> jpegStop_{false};
    std::atomic<uint64_t> jpegSeq_{0};
    std::atomic<uint64_t> jpegPushed_{0};
    std::atomic<int> jpegWidth_{0};
    std::atomic<int> jpegHeight_{0};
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
