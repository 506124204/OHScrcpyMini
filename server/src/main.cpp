// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

#include "capture.h"
#include "clipboard.h"
#include "logger.h"
#include "network.h"
#include "protocol.h"
#include "sender.h"

#include <atomic>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

using namespace mini;

namespace {

constexpr const char *kVersion = "v1.1.0";
constexpr const char *kDefaultLog = "/data/local/tmp/ohscrcpy_mini/server.log";
constexpr const char *kWorkDir = "/data/local/tmp/ohscrcpy_mini";

struct Options {
    uint16_t port = 27183;
    int width = 1280;
    int height = 720;
    int fps = 30;
    int bitrate = 8000000;
    bool audio = true;
    std::string audioSource = "inner";
    std::string logPath = kDefaultLog;
    bool snapshotOnly = false;
    bool portSpecified = false;
};

std::atomic<bool> g_stop{false};

void OnSignal(int) { g_stop = true; }

int64_t NowMs()
{
    timespec ts{};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<int64_t>(ts.tv_sec) * 1000LL + ts.tv_nsec / 1000000;
}

void PrintUsage()
{
    fprintf(stderr,
            "ohscrcpy_mini_server %s\n"
            "用法: ohscrcpy_mini_server [选项]\n"
            "  -p, --port <port>        监听端口，默认 27183\n"
            "  -r, --resolution <WxH>   采集分辨率，默认 1280x720\n"
            "  -f, --fps <n>            帧率，默认 30\n"
            "  -b, --bitrate <bps>      视频码率，默认 8000000\n"
            "  -a, --audio <on|off>     音频开关，默认 on\n"
            "  -s, --audio-source <inner|mic|both>  音频源，默认 inner\n"
            "  -m, --mode <h264|probe|snapshot>  采集模式，默认 probe\n"
            "  -l, --log <path>         日志路径\n"
            "  -h, --help               显示帮助\n",
            kVersion);
}

bool NextArg(int argc, char **argv, int *index, std::string *value)
{
    if (*index + 1 >= argc) {
        return false;
    }
    *value = argv[++(*index)];
    return true;
}

bool ParseArgs(int argc, char **argv, Options *options)
{
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        std::string value;
        if (arg == "-p" || arg == "--port") {
            if (!NextArg(argc, argv, &i, &value)) {
                return false;
            }
            options->port = static_cast<uint16_t>(atoi(value.c_str()));
            options->portSpecified = true;
        } else if (arg == "-r" || arg == "--resolution") {
            if (!NextArg(argc, argv, &i, &value)) {
                return false;
            }
            size_t split = value.find('x');
            if (split == std::string::npos) {
                return false;
            }
            options->width = atoi(value.substr(0, split).c_str());
            options->height = atoi(value.substr(split + 1).c_str());
        } else if (arg == "-f" || arg == "--fps") {
            if (!NextArg(argc, argv, &i, &value)) {
                return false;
            }
            options->fps = atoi(value.c_str());
        } else if (arg == "-b" || arg == "--bitrate") {
            if (!NextArg(argc, argv, &i, &value)) {
                return false;
            }
            options->bitrate = atoi(value.c_str());
        } else if (arg == "-a" || arg == "--audio") {
            if (!NextArg(argc, argv, &i, &value)) {
                return false;
            }
            options->audio = (value == "on" || value == "1" || value == "true");
        } else if (arg == "-s" || arg == "--audio-source") {
            if (!NextArg(argc, argv, &i, &value)) {
                return false;
            }
            options->audioSource = value;
        } else if (arg == "-m" || arg == "--mode") {
            if (!NextArg(argc, argv, &i, &value)) {
                return false;
            }
            // probe/h264 使用 ES 优先链路；snapshot 仅走截图通道
            options->snapshotOnly = (value == "snapshot");
        } else if (arg == "-l" || arg == "--log") {
            if (!NextArg(argc, argv, &i, &value)) {
                return false;
            }
            options->logPath = value;
        } else if (arg == "-h" || arg == "--help") {
            PrintUsage();
            exit(0);
        } else {
            return false;
        }
    }
    if (options->width <= 0 || options->height <= 0 || options->fps <= 0 || options->bitrate <= 0) {
        return false;
    }
    return true;
}

std::string BuildConfigJson(const Options &options, const char *audioCodec, const char *mode,
                            bool audioEnabled)
{
    char buffer[1024] = {0};
    snprintf(buffer, sizeof(buffer),
             "{\"width\":%d,\"height\":%d,\"fps\":%d,\"codec\":\"h264\",\"bitrate\":%d,"
             "\"rotation\":0,\"mode\":\"%s\",\"audioEnabled\":%s,\"audioCodec\":\"%s\","
             "\"audioSampleRate\":48000,\"audioChannels\":2,\"audioBitrate\":128000,"
             "\"audioSource\":\"%s\",\"clipboardEnabled\":%s,\"displayId\":0,"
             "\"serverVersion\":\"%s\"}",
             options.width, options.height, options.fps, options.bitrate, mode,
             audioEnabled ? "true" : "false", audioCodec, options.audioSource.c_str(),
             ClipboardSupported() ? "true" : "false", kVersion);
    return std::string(buffer);
}

std::string BuildStatsJson(int64_t videoDelta, int64_t audioDelta, const Sender &sender)
{
    char buffer[512] = {0};
    snprintf(buffer, sizeof(buffer),
             "{\"fps\":%lld,\"audioFps\":%lld,\"droppedVideo\":%llu,\"droppedAudio\":%llu}",
             static_cast<long long>(videoDelta), static_cast<long long>(audioDelta),
             static_cast<unsigned long long>(sender.DroppedVideo()),
             static_cast<unsigned long long>(sender.DroppedAudio()));
    return std::string(buffer);
}

// 读取一个完整包；返回 1 成功，0 断开，-2 超时，-1 错误
int ReadPacket(int fd, uint8_t *type, std::vector<uint8_t> *payload, int timeoutMs)
{
    uint8_t header[kHeaderSize] = {0};
    long n = ReadFull(fd, header, kHeaderSize, timeoutMs);
    if (n == -2) {
        return -2;
    }
    if (n <= 0) {
        return 0;
    }
    if (memcmp(header, kMagic, 4) != 0) {
        LOG_W("Main", "非法包头");
        return -1;
    }
    uint32_t length = ReadU32(header + 8);
    if (length > kMaxPayload) {
        LOG_W("Main", "负载超限: %u", length);
        return -1;
    }
    payload->assign(length, 0);
    if (length > 0) {
        long got = ReadFull(fd, payload->data(), length, 2000);
        if (got <= 0) {
            return 0;
        }
    }
    *type = header[4];
    return 1;
}

// 返回进程退出码：0 正常会话结束；2/3/4/5 需要客户端降级
int HandleClient(int fd, const Options &options, bool hasEncoder)
{
    Sender sender(fd);
    sender.Start();

    Capture capture;
    capture.SetSinks(
        [&sender](const uint8_t *data, size_t len, uint64_t ptsUs, bool key) {
            std::vector<uint8_t> stream = NormalizeH264(data, len);
            if (stream.empty()) {
                return;
            }
            std::vector<uint8_t> payload(8 + stream.size());
            PutU64(payload.data(), ptsUs);
            memcpy(payload.data() + 8, stream.data(), stream.size());
            sender.PushVideo(payload.data(), payload.size(), key);
        },
        [&sender](const uint8_t *data, size_t len, uint64_t ptsUs) {
            std::vector<uint8_t> payload(8 + len);
            PutU64(payload.data(), ptsUs);
            memcpy(payload.data() + 8, data, len);
            sender.PushAudio(payload.data(), payload.size());
        },
        [&sender](int32_t code) {
            sender.PushError(kErrInternal, "capture error " + std::to_string(code));
        },
        [&sender](const uint8_t *data, size_t len) { sender.PushJpeg(data, len); });

    sender.PushConfig(BuildConfigJson(options, "aac", "h264", options.audio));
    if (!ClipboardSupported()) {
        sender.PushError(kErrClipboardUnavailable, "pasteboard unavailable");
    }
    if (!hasEncoder && options.snapshotOnly == false) {
        sender.PushError(kErrNoEncoder, "no hardware encoder");
        usleep(200 * 1000);
        sender.Stop();
        return 0;
    }
    LOG_I("Main", "已发送 CONFIG，等待 ACK");

    bool acked = false;
    int64_t deadline = NowMs() + 10000;
    uint8_t type = 0;
    std::vector<uint8_t> payload;
    while (!g_stop && NowMs() < deadline) {
        int result = ReadPacket(fd, &type, &payload, 300);
        if (result == -2) {
            continue;
        }
        if (result <= 0) {
            LOG_W("Main", "握手期间连接断开");
            sender.Stop();
            return 0;
        }
        if (type == kPktAck) {
            acked = true;
            break;
        }
    }
    if (!acked) {
        LOG_E("Main", "等待 ACK 超时");
        sender.PushError(kErrAckTimeout, "ack timeout");
        usleep(200 * 1000);
        sender.Stop();
        return 0;
    }
    LOG_I("Main", "收到 ACK，启动采集");

    CaptureOptions captureOptions;
    captureOptions.width = options.width;
    captureOptions.height = options.height;
    captureOptions.fps = options.fps;
    captureOptions.bitrate = options.bitrate;
    captureOptions.audioEnabled = options.audio;
    captureOptions.audioSource = options.audioSource;
    captureOptions.snapshotOnly = options.snapshotOnly;

    int startCode = capture.Start(captureOptions);
    if (startCode != 0) {
        uint16_t errorCode = startCode == 2 ? kErrCapturePermissionDenied : kErrCaptureStartFailed;
        sender.PushError(errorCode, startCode == 2 ? "capture permission denied" : "capture start failed");
        LOG_E("Main", "采集启动失败，退出码 %d", startCode);
        usleep(300 * 1000);
        sender.Stop();
        return startCode;
    }

    int64_t lastRx = NowMs();
    int64_t lastStats = NowMs();
    uint64_t lastVideoFrames = capture.VideoFrames();
    uint64_t lastAudioFrames = capture.AudioFrames();
    bool clipboardNotice = ClipboardSupported();
    std::string lastClipboard;
    int64_t lastClipboardPoll = NowMs();

    LOG_I("Main", "采集通道: %s, 音频: %s", capture.PipelineName(),
          capture.IsPcmAudio() ? "pcm" : (capture.IsJpegMode() ? "off" : "aac"));
    if (capture.IsJpegMode()) {
        sender.PushConfig(BuildConfigJson(options, "none", "jpeg", false), kFlagConfigChanged);
    } else if (capture.IsPcmAudio()) {
        sender.PushConfig(BuildConfigJson(options, "pcm_s16le", "h264", options.audio),
                          kFlagConfigChanged);
    }

    while (!g_stop) {
        int result = ReadPacket(fd, &type, &payload, 300);
        if (result == -2) {
            if (NowMs() - lastRx > 5000) {
                LOG_W("Main", "客户端心跳超时");
                sender.PushError(kErrHeartbeatTimeout, "heartbeat timeout");
                usleep(100 * 1000);
                break;
            }
        } else if (result <= 0) {
            LOG_I("Main", "客户端断开");
            break;
        } else {
            lastRx = NowMs();
            if (type == kPktClipboard && clipboardNotice && payload.size() > 5) {
                std::string text(reinterpret_cast<const char *>(payload.data() + 5), payload.size() - 5);
                uint32_t hash = ReadU32(payload.data() + 1);
                ClipboardSet(text);
                sender.PushClipboardAck(hash);
            }
        }

        int64_t now = NowMs();
        if (now - lastStats >= 1000) {
            uint64_t video = capture.VideoFrames();
            uint64_t audio = capture.AudioFrames();
            sender.PushStats(BuildStatsJson(static_cast<int64_t>(video - lastVideoFrames),
                                            static_cast<int64_t>(audio - lastAudioFrames), sender));
            lastVideoFrames = video;
            lastAudioFrames = audio;
            lastStats = now;
        }

        if (clipboardNotice && now - lastClipboardPoll >= 500) {
            lastClipboardPoll = now;
            std::string text;
            if (ClipboardPoll(&text) && text != lastClipboard) {
                lastClipboard = text;
                sender.PushClipboard(text, 1);
            }
        }
    }

    capture.Stop();
    sender.Stop();
    LOG_I("Main", "会话结束");
    return 0;
}

} // namespace

int main(int argc, char **argv)
{
    Options options;
    if (!ParseArgs(argc, argv, &options)) {
        PrintUsage();
        return 1;
    }

    mkdir(kWorkDir, 0755);
    LoggerInit(options.logPath, LogLevel::kInfo);

    // init 服务的配置项在部分系统版本会被忽略，这里按运行用户自动判定角色：
    // root 进程只提供截图通道（端口 27184），media 进程提供采集/编码通道（端口 27183）。
    if (getuid() == 0) {
        options.snapshotOnly = true;
        if (!options.portSpecified) {
            options.port = 27184;
        }
        options.audio = false;
    } else if (!options.portSpecified) {
        options.port = 27183;
    }
    LOG_I("Main", "角色: uid=%d, 端口=%u, 模式=%s", getuid(), options.port,
          options.snapshotOnly ? "snapshot" : "probe");

    signal(SIGINT, OnSignal);
    signal(SIGTERM, OnSignal);
    signal(SIGPIPE, SIG_IGN);

    LOG_I("Main", "OHScrcpyMini server %s 启动, pid=%d", kVersion, getpid());

    bool hasEncoder = HasH264Encoder();
    if (!hasEncoder) {
        // 无编码器时不退出，保持监听并告知客户端降级，避免 init 反复重启
        LOG_W("Main", "设备无可用 H.264 编码器，仅提供降级通道");
    }

    TcpServer server;
    int listenResult = server.Listen(options.port);
    if (listenResult != 0) {
        LoggerClose();
        return listenResult;
    }

    while (!g_stop) {
        int fd = server.Accept(400);
        if (fd < 0) {
            continue;
        }
        LOG_I("Main", "客户端已连接, fd=%d", fd);
        int sessionCode = HandleClient(fd, options, hasEncoder);
        close(fd);
        if (sessionCode == 5) {
            LOG_E("Main", "端口被占用(%d)，进程退出", sessionCode);
            server.Close();
            LoggerClose();
            return sessionCode;
        }
        if (sessionCode != 0 && sessionCode != 6) {
            // 采集不可用时保持监听，避免 init 反复重启进程
            LOG_W("Main", "本设备采集不可用(%d)，继续监听等待客户端降级", sessionCode);
            sleep(1);
        }
    }

    server.Close();
    LOG_I("Main", "进程正常退出");
    LoggerClose();
    return 0;
}
