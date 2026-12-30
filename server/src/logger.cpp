// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

#include "logger.h"

#include <cstdio>
#include <cstring>
#include <ctime>
#include <mutex>
#include <sys/stat.h>
#include <unistd.h>

namespace mini {

namespace {
std::mutex g_mutex;
FILE *g_file = nullptr;
std::string g_path;
LogLevel g_level = LogLevel::kInfo;
constexpr long kMaxFileSize = 2 * 1024 * 1024;

const char *LevelName(LogLevel level)
{
    switch (level) {
        case LogLevel::kError: return "E";
        case LogLevel::kWarn: return "W";
        case LogLevel::kInfo: return "I";
        case LogLevel::kDebug: return "D";
        default: return "?";
    }
}

void RotateIfNeeded()
{
    if (g_file == nullptr) {
        return;
    }
    long size = ftell(g_file);
    if (size < kMaxFileSize) {
        return;
    }
    fclose(g_file);
    std::string backup = g_path + ".1";
    remove(backup.c_str());
    rename(g_path.c_str(), backup.c_str());
    g_file = fopen(g_path.c_str(), "a");
}
} // namespace

void LoggerInit(const std::string &path, LogLevel level)
{
    std::lock_guard<std::mutex> lock(g_mutex);
    g_path = path;
    g_level = level;
    if (g_file != nullptr) {
        fclose(g_file);
        g_file = nullptr;
    }
    if (!path.empty()) {
        g_file = fopen(path.c_str(), "a");
    }
}

void LoggerClose()
{
    std::lock_guard<std::mutex> lock(g_mutex);
    if (g_file != nullptr) {
        fclose(g_file);
        g_file = nullptr;
    }
}

void LogSetLevel(LogLevel level)
{
    std::lock_guard<std::mutex> lock(g_mutex);
    g_level = level;
}

void LogWrite(LogLevel level, const char *tag, const char *fmt, ...)
{
    if (level > g_level) {
        return;
    }
    char body[2048] = {0};
    va_list args;
    va_start(args, fmt);
    vsnprintf(body, sizeof(body), fmt, args);
    va_end(args);

    timespec ts{};
    clock_gettime(CLOCK_REALTIME, &ts);
    tm local{};
    time_t seconds = ts.tv_sec;
    localtime_r(&seconds, &local);

    char line[2300] = {0};
    snprintf(line, sizeof(line), "%04d-%02d-%02d %02d:%02d:%02d.%03ld [%s][%s] %s\n",
             local.tm_year + 1900, local.tm_mon + 1, local.tm_mday, local.tm_hour, local.tm_min,
             local.tm_sec, ts.tv_nsec / 1000000, LevelName(level), tag, body);

    std::lock_guard<std::mutex> lock(g_mutex);
    fputs(line, stderr);
    fflush(stderr);
    if (g_file != nullptr) {
        fputs(line, g_file);
        fflush(g_file);
        RotateIfNeeded();
    }
}

} // namespace mini
