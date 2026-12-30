// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

/*
 * OHScrcpyMini 监听与连接管理。
 */
#ifndef OHSCRCPY_MINI_NETWORK_H
#define OHSCRCPY_MINI_NETWORK_H

#include <cstddef>
#include <cstdint>

namespace mini {

class TcpServer {
public:
    TcpServer() = default;
    ~TcpServer();

    // 返回 0 成功；5 端口占用；6 其他错误
    int Listen(uint16_t port);
    // 返回已连接 fd，失败返回 -1
    int Accept(int timeoutMs);
    void Close();
    int ListenFd() const { return listenFd_; }

private:
    int listenFd_ = -1;
};

// 阻塞读满 len 字节，返回实际读取字节数（0 表示对端关闭）
long ReadFull(int fd, uint8_t *buffer, size_t len, int timeoutMs);

// 完整写出 len 字节，成功返回 true
bool WriteFull(int fd, const uint8_t *buffer, size_t len, int timeoutMs);

} // namespace mini

#endif // OHSCRCPY_MINI_NETWORK_H
