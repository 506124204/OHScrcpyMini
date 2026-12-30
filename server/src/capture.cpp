// Copyright 2026 lam <lglin506124204@gmail.com>
// SPDX-License-Identifier: Apache-2.0

#include "capture.h"

#include "logger.h"
#include "protocol.h"

#include <cstdio>
#include <ctime>
#include <cstring>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#include <vector>

#include <native_avbuffer.h>
#include <native_avbuffer_info.h>
#include <native_avcapability.h>
#include <native_avcodec_base.h>
#include <native_avcodec_videoencoder.h>
#include <native_avformat.h>
#include <native_avscreen_capture.h>
#include <native_avscreen_capture_base.h>
#include <native_avscreen_capture_errors.h>
#include <native_buffer.h>
#include <native_window/external_window.h>

namespace mini {

namespace {

Capture *g_captureInstance = nullptr;

int64_t NowUs()
{
    timespec ts{};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<int64_t>(ts.tv_sec) * 1000000LL + ts.tv_nsec / 1000;
}

bool IsKeyFrame(const uint8_t *data, size_t len)
{
    size_t pos = 0;
    while (pos + 3 < len) {
        if (data[pos] == 0 && data[pos + 1] == 0 && data[pos + 2] == 0 && data[pos + 3] == 1) {
            pos += 4;
            break;
        }
        if (data[pos] == 0 && data[pos + 1] == 0 && data[pos + 2] == 1) {
            pos += 3;
            break;
        }
        ++pos;
    }
    if (pos >= len) {
        return false;
    }
    int nalType = data[pos] & 0x1F;
    return nalType == 5 || nalType == 7 || nalType == 8;
}

// ES 模式编码流缓冲长度：stride 承载编码后字节数
size_t EncodedLength(const OH_NativeBuffer_Config &config)
{
    int64_t candidate = config.stride;
    if (candidate <= 0) {
        candidate = config.width;
    }
    if (candidate <= 0 || static_cast<uint64_t>(candidate) > kMaxPayload) {
        return 0;
    }
    return static_cast<size_t>(candidate);
}

void OnCaptureError(OH_AVScreenCapture *capture, int32_t errorCode)
{
    (void)capture;
    if (g_captureInstance != nullptr) {
        g_captureInstance->DispatchError(errorCode);
    }
}

void OnCaptureAudio(OH_AVScreenCapture *capture, bool isReady, OH_AudioCaptureSourceType type)
{
    (void)capture;
    if (g_captureInstance != nullptr) {
        g_captureInstance->DispatchAudio(isReady, static_cast<int>(type));
    }
}

void OnCaptureVideo(OH_AVScreenCapture *capture, bool isReady)
{
    (void)capture;
    if (g_captureInstance != nullptr) {
        g_captureInstance->DispatchVideo(isReady);
    }
}

constexpr const char *kSnapshotDir = "/data/local/tmp/ohscrcpy_mini";

bool RunSnapshotCommand(const std::string &path, int width, int height)
{
    pid_t pid = fork();
    if (pid < 0) {
        return false;
    }
    if (pid == 0) {
        // 子进程输出重定向，便于排查快照失败原因
        std::string errorLog = std::string(kSnapshotDir) + "/snapshot.err";
        int fd = open(errorLog.c_str(), O_CREAT | O_WRONLY | O_TRUNC, 0644);
        if (fd >= 0) {
            dup2(fd, STDOUT_FILENO);
            dup2(fd, STDERR_FILENO);
            close(fd);
        }
        if (width > 0 && height > 0) {
            std::string widthText = std::to_string(width);
            std::string heightText = std::to_string(height);
            execl("/bin/snapshot_display", "snapshot_display", "-f", path.c_str(), "-w",
                  widthText.c_str(), "-h", heightText.c_str(), static_cast<char *>(nullptr));
        } else {
            // 不传宽高时 snapshot_display 输出设备原生分辨率
            execl("/bin/snapshot_display", "snapshot_display", "-f", path.c_str(),
                  static_cast<char *>(nullptr));
        }
        _exit(127);
    }
    int status = 0;
    if (waitpid(pid, &status, 0) < 0) {
        return false;
    }
    if (!WIFEXITED(status) || WEXITSTATUS(status) != 0) {
        LOG_W("Capture", "snapshot_display 退出异常: status=%d", status);
        return false;
    }
    return true;
}

// 从 JPEG 的 SOF 段解析实际宽高，用于原生分辨率下回填 CONFIG
bool ReadJpegSize(const std::vector<uint8_t> &data, int *width, int *height)
{
    size_t pos = 2;
    while (pos + 9 < data.size()) {
        if (data[pos] != 0xFF) {
            ++pos;
            continue;
        }
        uint8_t marker = data[pos + 1];
        if (marker == 0xD8 || marker == 0x01 || (marker >= 0xD0 && marker <= 0xD7)) {
            pos += 2;
            continue;
        }
        if (marker == 0xD9 || marker == 0xDA) {
            break;
        }
        size_t segment = (static_cast<size_t>(data[pos + 2]) << 8) | data[pos + 3];
        if (segment < 2) {
            break;
        }
        bool sof = (marker >= 0xC0 && marker <= 0xC3) || (marker >= 0xC5 && marker <= 0xC7) ||
                   (marker >= 0xC9 && marker <= 0xCB) || (marker >= 0xCD && marker <= 0xCF);
        if (sof && pos + 8 < data.size()) {
            int h = (static_cast<int>(data[pos + 5]) << 8) | data[pos + 6];
            int w = (static_cast<int>(data[pos + 7]) << 8) | data[pos + 8];
            if (w > 0 && h > 0) {
                *width = w;
                *height = h;
                return true;
            }
            return false;
        }
        pos += 2 + segment;
    }
    return false;
}

bool ReadFileAll(const std::string &path, std::vector<uint8_t> *out)
{
    FILE *file = fopen(path.c_str(), "rb");
    if (file == nullptr) {
        return false;
    }
    fseek(file, 0, SEEK_END);
    long size = ftell(file);
    fseek(file, 0, SEEK_SET);
    if (size <= 4 || static_cast<uint64_t>(size) > kMaxPayload) {
        fclose(file);
        return false;
    }
    out->resize(static_cast<size_t>(size));
    size_t got = fread(out->data(), 1, out->size(), file);
    fclose(file);
    return got == out->size();
}

} // namespace

// RGBA 回退通道使用的硬件编码器（Surface 输入）
class Encoder {
public:
    using Sink = std::function<void(const uint8_t *data, size_t len, uint64_t ptsUs, bool key)>;

    ~Encoder() { Destroy(); }

    bool Create(int width, int height, int fps, int bitrate, Sink sink)
    {
        sink_ = std::move(sink);
        codec_ = OH_VideoEncoder_CreateByMime(OH_AVCODEC_MIMETYPE_VIDEO_AVC);
        if (codec_ == nullptr) {
            LOG_E("Encoder", "CreateByMime(video/avc) 失败");
            return false;
        }
        OH_AVCodecCallback callback = {&Encoder::OnError, &Encoder::OnStreamChanged,
                                       &Encoder::OnNeedInput, &Encoder::OnOutput};
        if (OH_VideoEncoder_RegisterCallback(codec_, callback, this) != 0) {
            LOG_E("Encoder", "RegisterCallback 失败");
            return false;
        }
        OH_AVFormat *format = OH_AVFormat_Create();
        if (format == nullptr) {
            return false;
        }
        OH_AVFormat_SetIntValue(format, OH_MD_KEY_WIDTH, width);
        OH_AVFormat_SetIntValue(format, OH_MD_KEY_HEIGHT, height);
        OH_AVFormat_SetDoubleValue(format, OH_MD_KEY_FRAME_RATE, fps);
        OH_AVFormat_SetLongValue(format, OH_MD_KEY_BITRATE, bitrate);
        OH_AVFormat_SetIntValue(format, OH_MD_KEY_PIXEL_FORMAT, AV_PIXEL_FORMAT_RGBA);
        OH_AVFormat_SetIntValue(format, OH_MD_KEY_VIDEO_ENCODE_BITRATE_MODE, BITRATE_MODE_VBR);
        OH_AVFormat_SetIntValue(format, OH_MD_KEY_I_FRAME_INTERVAL, 2000);
        OH_AVFormat_SetIntValue(format, OH_MD_KEY_PROFILE, AVC_PROFILE_MAIN);
        int32_t ret = OH_VideoEncoder_Configure(codec_, format);
        OH_AVFormat_Destroy(format);
        if (ret != 0) {
            LOG_E("Encoder", "Configure 失败: %d", ret);
            return false;
        }
        if (OH_VideoEncoder_GetSurface(codec_, &surface_) != 0 || surface_ == nullptr) {
            LOG_E("Encoder", "GetSurface 失败");
            return false;
        }
        if (OH_VideoEncoder_Prepare(codec_) != 0) {
            LOG_E("Encoder", "Prepare 失败");
            return false;
        }
        return true;
    }

    bool Start()
    {
        if (codec_ == nullptr) {
            return false;
        }
        if (OH_VideoEncoder_Start(codec_) != 0) {
            LOG_E("Encoder", "Start 失败");
            return false;
        }
        started_ = true;
        return true;
    }

    void Stop()
    {
        if (codec_ != nullptr && started_) {
            OH_VideoEncoder_NotifyEndOfStream(codec_);
            OH_VideoEncoder_Stop(codec_);
            started_ = false;
        }
    }

    OHNativeWindow *Surface() const { return surface_; }

    void Destroy()
    {
        if (codec_ != nullptr) {
            Stop();
            OH_VideoEncoder_Destroy(codec_);
            codec_ = nullptr;
            surface_ = nullptr;
        }
    }

private:
    static void OnError(OH_AVCodec *codec, int32_t errorCode, void *userData)
    {
        (void)codec;
        (void)userData;
        LOG_E("Encoder", "编码器错误: %d", errorCode);
    }

    static void OnStreamChanged(OH_AVCodec *codec, OH_AVFormat *format, void *userData)
    {
        (void)codec;
        (void)format;
        (void)userData;
        LOG_I("Encoder", "编码输出格式变更");
    }

    static void OnNeedInput(OH_AVCodec *codec, uint32_t index, OH_AVBuffer *buffer, void *userData)
    {
        (void)codec;
        (void)index;
        (void)buffer;
        (void)userData;
        // Surface 输入模式无需填充输入缓冲
    }

    static void OnOutput(OH_AVCodec *codec, uint32_t index, OH_AVBuffer *buffer, void *userData)
    {
        Encoder *self = static_cast<Encoder *>(userData);
        if (self != nullptr && buffer != nullptr) {
            OH_AVCodecBufferAttr attr{};
            if (OH_AVBuffer_GetBufferAttr(buffer, &attr) == 0 && attr.size > 0) {
                uint8_t *address = OH_AVBuffer_GetAddr(buffer);
                if (address != nullptr && self->sink_) {
                    bool key = (attr.flags & AVCODEC_BUFFER_FLAGS_SYNC_FRAME) != 0;
                    self->sink_(address + attr.offset, static_cast<size_t>(attr.size),
                                attr.pts > 0 ? static_cast<uint64_t>(attr.pts)
                                             : static_cast<uint64_t>(NowUs()),
                                key);
                }
            }
        }
        if (codec != nullptr) {
            OH_VideoEncoder_FreeOutputBuffer(codec, index);
        }
    }

    OH_AVCodec *codec_ = nullptr;
    OHNativeWindow *surface_ = nullptr;
    Sink sink_;
    bool started_ = false;
};

bool HasH264Encoder()
{
    OH_AVCapability *capability =
        OH_AVCodec_GetCapabilityByCategory(OH_AVCODEC_MIMETYPE_VIDEO_AVC, true, HARDWARE);
    if (capability == nullptr) {
        capability = OH_AVCodec_GetCapabilityByCategory(OH_AVCODEC_MIMETYPE_VIDEO_AVC, true, SOFTWARE);
    }
    return capability != nullptr;
}

Capture::Capture() = default;

Capture::~Capture()
{
    Stop();
}

void Capture::SetSinks(VideoSink video, AudioSink audio, ErrorSink error, JpegSink jpeg)
{
    videoSink_ = std::move(video);
    audioSink_ = std::move(audio);
    errorSink_ = std::move(error);
    jpegSink_ = std::move(jpeg);
}

int Capture::Start(const CaptureOptions &options)
{
    if (!jpegThreads_.empty()) {
        // 运行中重配置：先让旧截图线程退出
        Stop();
    }
    options_ = options;
    pipeline_ = 0;

    if (options_.snapshotOnly) {
        int snapshotResult = StartJpeg();
        if (snapshotResult == 0) {
            pipeline_ = 3;
            LOG_I("Capture", "采集已启动(截图模式): %dx%d", options.width, options.height);
            return 0;
        }
        LOG_E("Capture", "截图通道启动失败(%d)", snapshotResult);
        ReleaseCapture();
        return snapshotResult;
    }

    int result = StartEncoded();
    if (result == 0) {
        pipeline_ = 1;
        running_ = true;
        LOG_I("Capture", "采集已启动(ES 直通): %dx%d@%d", options.width, options.height, options.fps);
        return 0;
    }
    LOG_W("Capture", "ES 直通不可用(%d)，回退 RGBA + 编码器", result);
    ReleaseCapture();

    result = StartRgba();
    if (result == 0) {
        pipeline_ = 2;
        pcmAudio_ = true;
        running_ = true;
        LOG_I("Capture", "采集已启动(RGBA+编码器): %dx%d@%d", options.width, options.height, options.fps);
        return 0;
    }
    LOG_W("Capture", "RGBA+编码器不可用(%d)，回退截图模式", result);
    ReleaseCapture();

    result = StartJpeg();
    if (result == 0) {
        pipeline_ = 3;
        LOG_I("Capture", "采集已启动(截图模式): %dx%d", options.width, options.height);
        return 0;
    }
    LOG_E("Capture", "采集启动失败(%d)", result);
    ReleaseCapture();
    return result;
}

void Capture::ReleaseCapture()
{
    if (capture_ != nullptr) {
        OH_AVScreenCapture_StopScreenCapture(capture_);
        OH_AVScreenCapture_Release(capture_);
        capture_ = nullptr;
    }
    if (encoder_) {
        encoder_->Destroy();
        encoder_.reset();
    }
    g_captureInstance = nullptr;
}

void Capture::Stop()
{
    running_ = false;
    jpegStop_ = true;
    JoinJpegWorkers();
    if (capture_ != nullptr) {
        OH_AVScreenCapture_StopScreenCapture(capture_);
        OH_AVScreenCapture_Release(capture_);
        capture_ = nullptr;
        LOG_I("Capture", "采集已停止");
    }
    if (encoder_) {
        encoder_->Destroy();
        encoder_.reset();
    }
    g_captureInstance = nullptr;
}

int Capture::StartEncoded()
{
    g_captureInstance = this;
    capture_ = OH_AVScreenCapture_Create();
    if (capture_ == nullptr) {
        LOG_E("Capture", "OH_AVScreenCapture_Create 失败");
        return 3;
    }

    OH_AVScreenCaptureCallback callback = {&OnCaptureError, &OnCaptureAudio, &OnCaptureVideo};
    int32_t ret = OH_AVScreenCapture_SetCallback(capture_, callback);
    if (ret != AV_SCREEN_CAPTURE_ERR_OK) {
        LOG_E("Capture", "SetCallback 失败: %d", ret);
        return 3;
    }

    OH_AVScreenCaptureConfig config;
    memset(&config, 0, sizeof(config));
    config.captureMode = OH_CAPTURE_HOME_SCREEN;
    config.dataType = OH_ENCODED_STREAM;
    config.videoInfo.videoCapInfo.videoFrameWidth = options_.width;
    config.videoInfo.videoCapInfo.videoFrameHeight = options_.height;
    config.videoInfo.videoCapInfo.videoSource = OH_VIDEO_SOURCE_SURFACE_ES;
    config.videoInfo.videoEncInfo.videoCodec = OH_H264;
    config.videoInfo.videoEncInfo.videoBitrate = options_.bitrate;
    config.videoInfo.videoEncInfo.videoFrameRate = options_.fps;
    config.audioInfo.innerCapInfo.audioSampleRate = 48000;
    config.audioInfo.innerCapInfo.audioChannels = 2;
    config.audioInfo.innerCapInfo.audioSource = OH_ALL_PLAYBACK;
    config.audioInfo.micCapInfo.audioSampleRate = 48000;
    config.audioInfo.micCapInfo.audioChannels = 2;
    config.audioInfo.micCapInfo.audioSource = OH_MIC;
    config.audioInfo.audioEncInfo.audioBitrate = 128000;
    config.audioInfo.audioEncInfo.audioCodecformat = OH_AAC_LC;

    ret = OH_AVScreenCapture_Init(capture_, config);
    if (ret != AV_SCREEN_CAPTURE_ERR_OK) {
        LOG_E("Capture", "ES Init 失败: %d", ret);
        return ret == AV_SCREEN_CAPTURE_ERR_OPERATE_NOT_PERMIT ? 2 : 3;
    }

    OH_AVScreenCapture_SetMicrophoneEnabled(capture_, options_.audioSource != "inner" &&
                                                         options_.audioEnabled);
    ret = OH_AVScreenCapture_StartScreenCapture(capture_);
    if (ret != AV_SCREEN_CAPTURE_ERR_OK) {
        LOG_E("Capture", "ES StartScreenCapture 失败: %d", ret);
        return ret == AV_SCREEN_CAPTURE_ERR_OPERATE_NOT_PERMIT ? 2 : 3;
    }
    return 0;
}

int Capture::StartRgba()
{
    g_captureInstance = this;
    encoder_ = std::make_unique<Encoder>();
    bool created = encoder_->Create(
        options_.width, options_.height, options_.fps, options_.bitrate,
        [this](const uint8_t *data, size_t len, uint64_t ptsUs, bool key) {
            if (videoSink_) {
                videoSink_(data, len, ptsUs, key);
                videoFrames_.fetch_add(1);
            }
        });
    if (!created || !encoder_->Start()) {
        return 3;
    }

    capture_ = OH_AVScreenCapture_Create();
    if (capture_ == nullptr) {
        return 3;
    }
    OH_AVScreenCaptureCallback callback = {&OnCaptureError, &OnCaptureAudio, &OnCaptureVideo};
    if (OH_AVScreenCapture_SetCallback(capture_, callback) != AV_SCREEN_CAPTURE_ERR_OK) {
        return 3;
    }

    OH_AVScreenCaptureConfig config;
    memset(&config, 0, sizeof(config));
    config.captureMode = OH_CAPTURE_HOME_SCREEN;
    config.dataType = OH_ORIGINAL_STREAM;
    config.videoInfo.videoCapInfo.videoFrameWidth = options_.width;
    config.videoInfo.videoCapInfo.videoFrameHeight = options_.height;
    config.videoInfo.videoCapInfo.videoSource = OH_VIDEO_SOURCE_SURFACE_RGBA;
    config.videoInfo.videoEncInfo.videoCodec = OH_H264;
    config.videoInfo.videoEncInfo.videoBitrate = options_.bitrate;
    config.videoInfo.videoEncInfo.videoFrameRate = options_.fps;
    config.audioInfo.innerCapInfo.audioSampleRate = 48000;
    config.audioInfo.innerCapInfo.audioChannels = 2;
    config.audioInfo.innerCapInfo.audioSource = OH_ALL_PLAYBACK;
    config.audioInfo.micCapInfo.audioSampleRate = 48000;
    config.audioInfo.micCapInfo.audioChannels = 2;
    config.audioInfo.micCapInfo.audioSource = OH_MIC;

    int32_t ret = OH_AVScreenCapture_Init(capture_, config);
    if (ret != AV_SCREEN_CAPTURE_ERR_OK) {
        LOG_E("Capture", "RGBA Init 失败: %d", ret);
        return ret == AV_SCREEN_CAPTURE_ERR_OPERATE_NOT_PERMIT ? 2 : 3;
    }
    OH_AVScreenCapture_SetMicrophoneEnabled(capture_, options_.audioSource != "inner" &&
                                                         options_.audioEnabled);
    ret = OH_AVScreenCapture_StartScreenCaptureWithSurface(capture_, encoder_->Surface());
    if (ret != AV_SCREEN_CAPTURE_ERR_OK) {
        LOG_E("Capture", "StartScreenCaptureWithSurface 失败: %d", ret);
        return ret == AV_SCREEN_CAPTURE_ERR_OPERATE_NOT_PERMIT ? 2 : 3;
    }
    return 0;
}

void Capture::JoinJpegWorkers()
{
    for (auto &thread : jpegThreads_) {
        if (thread.joinable()) {
            thread.join();
        }
    }
    jpegThreads_.clear();
}

int Capture::StartJpeg()
{
    // 每进程独立文件，避免与其他实例/客户端截图文件名冲突导致写入失败
    std::string prefix = std::string(kSnapshotDir) + "/frame_" + std::to_string(getpid());
    std::string probePath = prefix + "_probe.jpeg";
    unlink(probePath.c_str());
    if (!RunSnapshotCommand(probePath, options_.width, options_.height)) {
        LOG_E("Capture", "snapshot_display 执行失败，截图模式不可用");
        return 3;
    }
    std::vector<uint8_t> frame;
    if (!ReadFileAll(probePath, &frame) || frame.size() < 4 || frame[0] != 0xFF || frame[1] != 0xD8) {
        LOG_E("Capture", "截图文件无效，截图模式不可用");
        return 3;
    }
    unlink(probePath.c_str());

    int width = options_.width;
    int height = options_.height;
    if (!ReadJpegSize(frame, &width, &height)) {
        if (width <= 0 || height <= 0) {
            width = 1280;
            height = 720;
        }
    }
    jpegWidth_ = width;
    jpegHeight_ = height;

    int workers = options_.jpegWorkers;
    if (workers < 1) {
        workers = 1;
    }
    if (workers > 4) {
        workers = 4;
    }

    running_ = true;
    jpegStop_ = false;
    jpegSeq_ = 0;
    jpegPushed_ = 0;
    LOG_I("Capture", "截图通道并发数=%d, 输出=%dx%d", workers, width, height);
    for (int i = 0; i < workers; ++i) {
        std::string path = prefix + "_" + std::to_string(i) + ".jpeg";
        jpegThreads_.emplace_back([this, i, path]() { JpegWorker(i, path); });
    }
    return 0;
}

void Capture::JpegWorker(int worker, const std::string &path)
{
    (void)worker;
    int consecutiveFailures = 0;
    while (!jpegStop_ && running_) {
        // 记录发起顺序：迟到的旧帧不再下发，避免画面倒退
        uint64_t seq = jpegSeq_.fetch_add(1) + 1;
        unlink(path.c_str());
        if (RunSnapshotCommand(path, options_.width, options_.height)) {
            std::vector<uint8_t> frame;
            if (ReadFileAll(path, &frame) && frame.size() > 4 && frame[0] == 0xFF && frame[1] == 0xD8) {
                if (seq > jpegPushed_.load()) {
                    jpegPushed_ = seq;
                    if (jpegSink_) {
                        jpegSink_(frame.data(), frame.size());
                    }
                    videoFrames_.fetch_add(1);
                }
                consecutiveFailures = 0;
            }
        } else if (++consecutiveFailures == 5 && errorSink_) {
            errorSink_(1002);
        }
    }
    unlink(path.c_str());
}

void Capture::DispatchError(int32_t code){
    LOG_E("Capture", "采集回调错误: %d", code);
    if (errorSink_) {
        errorSink_(code);
    }
}

void Capture::DispatchVideo(bool isReady)
{
    if (!isReady || !running_ || pipeline_ != 1) {
        return;
    }
    HandleVideo();
}

void Capture::DispatchAudio(bool isReady, int type)
{
    if (!isReady || !running_ || !options_.audioEnabled) {
        return;
    }
    HandleAudio(type);
}

void Capture::HandleVideo()
{
    if (capture_ == nullptr) {
        return;
    }
    int32_t fence = -1;
    int64_t timestamp = 0;
    OH_Rect region{};
    OH_NativeBuffer *buffer = OH_AVScreenCapture_AcquireVideoBuffer(capture_, &fence, &timestamp, &region);
    if (buffer == nullptr) {
        return;
    }

    OH_NativeBuffer_Config config{};
    OH_NativeBuffer_GetConfig(buffer, &config);
    void *address = nullptr;
    if (OH_NativeBuffer_Map(buffer, &address) == 0 && address != nullptr) {
        size_t length = EncodedLength(config);
        if (!loggedConfig_.exchange(true)) {
            LOG_I("Capture", "首帧缓冲: width=%d height=%d stride=%d format=%d region=%d,%d %dx%d",
                  config.width, config.height, config.stride, config.format, region.x, region.y,
                  region.width, region.height);
        }
        if (length > 0) {
            uint64_t ptsUs = timestamp > 0 ? static_cast<uint64_t>(timestamp / 1000)
                                           : static_cast<uint64_t>(NowUs());
            bool key = IsKeyFrame(static_cast<const uint8_t *>(address), length);
            if (videoSink_) {
                videoSink_(static_cast<const uint8_t *>(address), length, ptsUs, key);
            }
            videoFrames_.fetch_add(1);
        }
        OH_NativeBuffer_Unmap(buffer);
    }
    OH_AVScreenCapture_ReleaseVideoBuffer(capture_);
}

void Capture::HandleAudio(int type)
{
    if (capture_ == nullptr) {
        return;
    }
    OH_AudioCaptureSourceType source = static_cast<OH_AudioCaptureSourceType>(type);
    if (source != OH_ALL_PLAYBACK && source != OH_MIC && source != OH_APP_PLAYBACK) {
        return;
    }
    OH_AudioBuffer *buffer = nullptr;
    if (OH_AVScreenCapture_AcquireAudioBuffer(capture_, &buffer, source) != AV_SCREEN_CAPTURE_ERR_OK) {
        return;
    }
    if (buffer != nullptr && buffer->buf != nullptr && buffer->size > 0) {
        uint64_t ptsUs = buffer->timestamp > 0 ? static_cast<uint64_t>(buffer->timestamp / 1000)
                                               : static_cast<uint64_t>(NowUs());
        if (audioSink_) {
            audioSink_(buffer->buf, static_cast<size_t>(buffer->size), ptsUs);
        }
        audioFrames_.fetch_add(1);
    }
    OH_AVScreenCapture_ReleaseAudioBuffer(capture_, source);
}

} // namespace mini
