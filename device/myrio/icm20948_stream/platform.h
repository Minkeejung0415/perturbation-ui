#pragma once
// Thin OS layer: real target is NI Linux RT (myRIO); _WIN32 exists only so the
// native mock build and tests run on the development PC.
#include <cstdint>
#include <cstdio>
#include <string>
#include <chrono>
#include <thread>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#include <sys/stat.h>
#else
#include <arpa/inet.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <pthread.h>
#include <sched.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <time.h>
#include <unistd.h>
#include <cerrno>
#endif

namespace plat {

inline int64_t unixNs() {
#ifdef _WIN32
    FILETIME ft; GetSystemTimeAsFileTime(&ft);
    const uint64_t t = (uint64_t(ft.dwHighDateTime) << 32) | ft.dwLowDateTime;
    return int64_t((t - 116444736000000000ULL) * 100);
#else
    timespec ts; clock_gettime(CLOCK_REALTIME, &ts);
    return int64_t(ts.tv_sec) * 1000000000LL + ts.tv_nsec;
#endif
}

// Mock only: ask Windows for 1 ms timer resolution so poll sleeps resemble the
// myRIO's real-time scheduling instead of Windows' default ~15.6 ms tick.
inline void initTimers() {
#ifdef _WIN32
    typedef unsigned (__stdcall *TimeBeginPeriod)(unsigned);
    if (HMODULE winmm = LoadLibraryA("winmm.dll"))
        if (auto f = reinterpret_cast<TimeBeginPeriod>(reinterpret_cast<void*>(GetProcAddress(winmm, "timeBeginPeriod")))) f(1);
#endif
}

// Sub-millisecond pause. NI Linux RT honours short sleeps (measured wake
// lateness 0.1 ms); Windows rounds them up to ~15 ms, so the mock spins.
inline void shortDelayUs(unsigned us) {
#ifdef _WIN32
    const auto end = std::chrono::steady_clock::now() + std::chrono::microseconds(us);
    while (std::chrono::steady_clock::now() < end) {}
#else
    std::this_thread::sleep_for(std::chrono::microseconds(us));
#endif
}

// Absolute-deadline sleep. NI Linux RT: plain sleep_until (accurate to ~0.1 ms).
// Windows (mock only): sleep until 2 ms early, then spin, to mimic the RT kernel.
template <class TimePoint>
inline void sleepUntilPrecise(TimePoint deadline) {
#ifdef _WIN32
    const auto early = deadline - std::chrono::milliseconds(2);
    if (std::chrono::steady_clock::now() < early) std::this_thread::sleep_until(early);
    while (std::chrono::steady_clock::now() < deadline) {}
#else
    std::this_thread::sleep_until(deadline);
#endif
}

// ---- Files: open exclusive, write fully, fsync, atomic rename ----
struct File {
    int fd = -1;
    bool open(const std::string& path) {
#ifdef _WIN32
        fd = _open(path.c_str(), _O_WRONLY | _O_CREAT | _O_EXCL | _O_BINARY, _S_IREAD | _S_IWRITE);
#else
        fd = ::open(path.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0644);
#endif
        return fd >= 0;
    }
    bool writeAll(const void* data, size_t n) {
        const char* p = static_cast<const char*>(data);
        while (n) {
#ifdef _WIN32
            const int w = _write(fd, p, unsigned(n > (1u << 30) ? (1u << 30) : n));
#else
            const ssize_t w = ::write(fd, p, n);
            if (w < 0 && errno == EINTR) continue;
#endif
            if (w <= 0) return false;
            p += w; n -= size_t(w);
        }
        return true;
    }
    bool sync() {
#ifdef _WIN32
        return _commit(fd) == 0;
#else
        return ::fsync(fd) == 0;
#endif
    }
    bool close() {
        if (fd < 0) return true;
#ifdef _WIN32
        const bool ok = _close(fd) == 0;
#else
        const bool ok = ::close(fd) == 0;
#endif
        fd = -1; return ok;
    }
};
inline bool renameFile(const std::string& from, const std::string& to) {
#ifdef _WIN32
    return MoveFileExA(from.c_str(), to.c_str(), MOVEFILE_WRITE_THROUGH) != 0;
#else
    return std::rename(from.c_str(), to.c_str()) == 0;
#endif
}
inline void syncDir(const std::string& dir) {
#ifndef _WIN32
    const int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY);
    if (fd >= 0) { ::fsync(fd); ::close(fd); }
#else
    (void)dir;
#endif
}
inline bool makeOneDir(const std::string& dir) {
#ifdef _WIN32
    return CreateDirectoryA(dir.c_str(), nullptr) || GetLastError() == ERROR_ALREADY_EXISTS;
#else
    return ::mkdir(dir.c_str(), 0755) == 0 || errno == EEXIST;
#endif
}
inline bool makeDir(const std::string& dir) { // like mkdir -p
    for (size_t i = 1; i < dir.size(); ++i)
        if ((dir[i] == '/' || dir[i] == '\\') && dir[i - 1] != ':') makeOneDir(dir.substr(0, i));
    return makeOneDir(dir);
}
// Free bytes for an unprivileged writer; negative when unknown.
inline double freeBytes(const std::string& dir) {
#ifdef _WIN32
    ULARGE_INTEGER avail; if (GetDiskFreeSpaceExA(dir.c_str(), &avail, nullptr, nullptr)) return double(avail.QuadPart);
    return -1;
#else
    struct statvfs s; if (statvfs(dir.c_str(), &s) == 0) return double(s.f_bavail) * double(s.f_frsize);
    return -1;
#endif
}

// ---- UDP (non-blocking, unconnected; send failures are counted, never fatal) ----
struct Udp {
#ifdef _WIN32
    SOCKET s = INVALID_SOCKET;
#else
    int s = -1;
#endif
    sockaddr_in dest{};
    bool open(const std::string& host, int port, std::string& error) {
#ifdef _WIN32
        WSADATA w; if (WSAStartup(MAKEWORD(2, 2), &w) != 0) { error = "WSAStartup failed"; return false; }
#endif
        addrinfo hints{}, *res = nullptr; hints.ai_family = AF_INET; hints.ai_socktype = SOCK_DGRAM;
        if (getaddrinfo(host.c_str(), nullptr, &hints, &res) != 0 || !res) { error = "cannot resolve " + host; return false; }
        dest = *reinterpret_cast<sockaddr_in*>(res->ai_addr); dest.sin_port = htons(uint16_t(port));
        freeaddrinfo(res);
        s = socket(AF_INET, SOCK_DGRAM, 0);
#ifdef _WIN32
        if (s == INVALID_SOCKET) { error = "socket failed"; return false; }
        u_long nb = 1; ioctlsocket(s, FIONBIO, &nb);
#else
        if (s < 0) { error = "socket failed"; return false; }
        fcntl(s, F_SETFL, fcntl(s, F_GETFL) | O_NONBLOCK);
#endif
        int buf = 1 << 20; setsockopt(s, SOL_SOCKET, SO_SNDBUF, reinterpret_cast<const char*>(&buf), sizeof buf);
        return true;
    }
    bool send(const void* data, size_t n) {
        return sendto(s, static_cast<const char*>(data), int(n), 0,
                      reinterpret_cast<const sockaddr*>(&dest), sizeof dest) == int(n);
    }
    void close() {
#ifdef _WIN32
        if (s != INVALID_SOCKET) { closesocket(s); WSACleanup(); }
        s = INVALID_SOCKET;
#else
        if (s >= 0) ::close(s);
        s = -1;
#endif
    }
};

// ---- Real-time setup (Linux only; failures are reported, not fatal) ----
inline std::string lockMemory() {
#ifdef _WIN32
    return "skipped (mock platform)";
#else
    return mlockall(MCL_CURRENT | MCL_FUTURE) == 0 ? "locked" : "FAILED (page faults may add latency; run as admin)";
#endif
}
inline std::string makeRealtime(std::thread& t, int priority, int cpu) {
#ifdef _WIN32
    (void)t; (void)priority; (void)cpu; return "skipped (mock platform)";
#else
    std::string result;
    if (priority > 0) {
        sched_param p{}; p.sched_priority = priority;
        result = pthread_setschedparam(t.native_handle(), SCHED_FIFO, &p) == 0
            ? "SCHED_FIFO " + std::to_string(priority) : "SCHED_FIFO FAILED (normal priority; run as admin)";
    } else result = "normal priority (--rt-prio 0)";
    if (cpu >= 0) {
        cpu_set_t set; CPU_ZERO(&set); CPU_SET(cpu, &set);
        result += pthread_setaffinity_np(t.native_handle(), sizeof set, &set) == 0
            ? ", pinned to CPU " + std::to_string(cpu) : ", CPU pin FAILED";
    }
    return result;
#endif
}
// CPU seconds consumed by a thread; negative when unavailable.
inline double threadCpuSeconds(std::thread& t) {
#ifdef _WIN32
    (void)t; return -1;
#else
    clockid_t id; timespec ts;
    if (pthread_getcpuclockid(t.native_handle(), &id) != 0 || clock_gettime(id, &ts) != 0) return -1;
    return double(ts.tv_sec) + ts.tv_nsec * 1e-9;
#endif
}
} // namespace plat
