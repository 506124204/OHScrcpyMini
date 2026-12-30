// Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
// SPDX-License-Identifier: Apache-2.0

#include "network.h"

#include "logger.h"

#include <arpa/inet.h>
#include <cerrno>
#include <cstring>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

namespace mini {

TcpServer::~TcpServer()
{
    Close();
}

int TcpServer::Listen(uint16_t port)
{
    Close();
    listenFd_ = socket(AF_INET, SOCK_STREAM, 0);
    if (listenFd_ < 0) {
        LOG_E("Net", "socket 创建失败: %s", strerror(errno));
        return 6;
    }
    int reuse = 1;
    setsockopt(listenFd_, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse));

    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(listenFd_, reinterpret_cast<sockaddr *>(&address), sizeof(address)) != 0) {
        int code = errno == EADDRINUSE ? 5 : 6;
        LOG_E("Net", "bind %u 失败: %s", port, strerror(errno));
        Close();
        return code;
    }
    if (listen(listenFd_, 4) != 0) {
        LOG_E("Net", "listen 失败: %s", strerror(errno));
        Close();
        return 6;
    }
    LOG_I("Net", "监听 127.0.0.1:%u", port);
    return 0;
}

int TcpServer::Accept(int timeoutMs)
{
    if (listenFd_ < 0) {
        return -1;
    }
    pollfd pfd{listenFd_, POLLIN, 0};
    int ready = poll(&pfd, 1, timeoutMs);
    if (ready <= 0) {
        return -1;
    }
    int fd = accept(listenFd_, nullptr, nullptr);
    if (fd < 0) {
        return -1;
    }
    int noDelay = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &noDelay, sizeof(noDelay));
    return fd;
}

void TcpServer::Close()
{
    if (listenFd_ >= 0) {
        close(listenFd_);
        listenFd_ = -1;
    }
}

long ReadFull(int fd, uint8_t *buffer, size_t len, int timeoutMs)
{
    size_t received = 0;
    while (received < len) {
        pollfd pfd{fd, POLLIN, 0};
        int ready = poll(&pfd, 1, timeoutMs);
        if (ready == 0) {
            return -2; // 超时
        }
        if (ready < 0) {
            if (errno == EINTR) {
                continue;
            }
            return -1;
        }
        ssize_t n = recv(fd, buffer + received, len - received, 0);
        if (n == 0) {
            return 0;
        }
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            return -1;
        }
        received += static_cast<size_t>(n);
    }
    return static_cast<long>(received);
}

bool WriteFull(int fd, const uint8_t *buffer, size_t len, int timeoutMs)
{
    size_t sent = 0;
    while (sent < len) {
        pollfd pfd{fd, POLLOUT, 0};
        int ready = poll(&pfd, 1, timeoutMs);
        if (ready <= 0) {
            if (ready < 0 && errno == EINTR) {
                continue;
            }
            return false;
        }
        ssize_t n = send(fd, buffer + sent, len - sent, MSG_NOSIGNAL);
        if (n <= 0) {
            if (n < 0 && errno == EINTR) {
                continue;
            }
            return false;
        }
        sent += static_cast<size_t>(n);
    }
    return true;
}

} // namespace mini
