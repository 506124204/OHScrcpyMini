// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

/*
 * OHScrcpyMini 设备端日志：同时输出到 stderr 与文件，文件超过 2 MB 轮转。
 */
#ifndef OHSCRCPY_MINI_LOGGER_H
#define OHSCRCPY_MINI_LOGGER_H

#include <cstdarg>
#include <string>

namespace mini {

enum class LogLevel { kError = 0, kWarn = 1, kInfo = 2, kDebug = 3 };

void LoggerInit(const std::string &path, LogLevel level);
void LoggerClose();
void LogWrite(LogLevel level, const char *tag, const char *fmt, ...);
void LogSetLevel(LogLevel level);

} // namespace mini

#define LOG_E(tag, ...) ::mini::LogWrite(::mini::LogLevel::kError, tag, __VA_ARGS__)
#define LOG_W(tag, ...) ::mini::LogWrite(::mini::LogLevel::kWarn, tag, __VA_ARGS__)
#define LOG_I(tag, ...) ::mini::LogWrite(::mini::LogLevel::kInfo, tag, __VA_ARGS__)
#define LOG_D(tag, ...) ::mini::LogWrite(::mini::LogLevel::kDebug, tag, __VA_ARGS__)

#endif // OHSCRCPY_MINI_LOGGER_H
