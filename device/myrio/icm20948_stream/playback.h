#pragma once
// Perturbation playback on MXP B analog output (--playback).
//
// The PC uploads one trial as a playback file (format below), then sends text
// commands on this program's stdin (the SSH session):
//   PING                     heartbeat (any line counts); resets the watchdog
//   LOAD <path>              read + validate a playback file (non-real-time thread)
//   ARM <delay_ms> <trial>   start playing the loaded file after delay_ms (rest/countdown)
//   ABORT                    output -> safe voltage on the next analog tick
//   STATUS                   print the current state
// The analog thread (real-time) plays samples by time on the IMU clock and logs
// every output change. It never prints: it posts PlayMsg records that the main
// thread prints as "[PLAY] ..." lines for the PC to parse.
//
// Playback file (little endian):
//   char magic[8] = "ICMPLAY1"; u32 version = 1; u32 channel (MXP B AO 0/1);
//   u32 sample_count; f64 sample_rate_hz; u32 step_count; u32 crc32;
//   u32 step_start[step_count];            sample index where each step begins
//   u16 counts[sample_count];              AO counts, 0..4095 = 0..5 V
// crc32 (zlib polynomial) covers step_start[] and counts[] bytes.
#include "ring.h"
#include <atomic>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

namespace play {

enum State : int { IDLE = 0, ARMED = 1, PLAYING = 2 };
enum Request : int { NONE = 0, ARM = 1, ABORT = 2 };
enum AbortReason : int { BY_COMMAND = 1, WATCHDOG = 2, LINK_LOST = 3, STOPPING = 4 };

inline uint32_t crc32(const uint8_t* p, size_t n, uint32_t crc = 0) {
    crc = ~crc;
    for (size_t i = 0; i < n; ++i) {
        crc ^= p[i];
        for (int k = 0; k < 8; ++k) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}

struct Plan {
    uint32_t channel = 0, crc = 0;
    double rateHz = 0;
    std::vector<uint32_t> steps;
    std::vector<uint16_t> counts;
};

// Validate everything before the real-time thread may see the plan.
inline std::unique_ptr<Plan> loadFile(const std::string& path, unsigned aoChannel, int minCounts, int maxCounts,
                                      double maxRateHz, std::string& error) {
    std::unique_ptr<std::FILE, int (*)(std::FILE*)> f(std::fopen(path.c_str(), "rb"), std::fclose);
    if (!f) { error = "cannot open " + path; return nullptr; }
    char magic[8]; uint32_t version, channel, n, stepCount, crc; double rate;
    if (std::fread(magic, 1, 8, f.get()) != 8 || std::memcmp(magic, "ICMPLAY1", 8) != 0) { error = "not a playback file"; return nullptr; }
    if (std::fread(&version, 4, 1, f.get()) != 1 || version != 1) { error = "unsupported playback file version"; return nullptr; }
    if (std::fread(&channel, 4, 1, f.get()) != 1 || std::fread(&n, 4, 1, f.get()) != 1 ||
        std::fread(&rate, 8, 1, f.get()) != 1 || std::fread(&stepCount, 4, 1, f.get()) != 1 ||
        std::fread(&crc, 4, 1, f.get()) != 1) { error = "truncated playback header"; return nullptr; }
    if (channel != aoChannel) { error = "file is for AO" + std::to_string(channel) + " but playback is on AO" + std::to_string(aoChannel); return nullptr; }
    if (n == 0 || n > 50u * 1000 * 1000) { error = "sample count out of range"; return nullptr; }
    if (!(rate > 0) || rate > maxRateHz) { error = "sample rate " + std::to_string(rate) + " Hz must be > 0 and <= the analog rate"; return nullptr; }
    if (stepCount > n) { error = "more steps than samples"; return nullptr; }
    std::unique_ptr<Plan> plan(new Plan);
    plan->channel = channel; plan->rateHz = rate; plan->crc = crc;
    plan->steps.resize(stepCount); plan->counts.resize(n);
    if ((stepCount && std::fread(plan->steps.data(), 4, stepCount, f.get()) != stepCount) ||
        std::fread(plan->counts.data(), 2, n, f.get()) != n) { error = "truncated playback data"; return nullptr; }
    uint8_t extra; if (std::fread(&extra, 1, 1, f.get()) == 1) { error = "unexpected bytes after playback data"; return nullptr; }
    uint32_t check = crc32(reinterpret_cast<const uint8_t*>(plan->steps.data()), plan->steps.size() * 4);
    check = crc32(reinterpret_cast<const uint8_t*>(plan->counts.data()), plan->counts.size() * 2, check);
    if (check != crc) { error = "checksum mismatch (corrupt upload)"; return nullptr; }
    for (size_t i = 0; i < plan->steps.size(); ++i)
        if (plan->steps[i] >= n || (i && plan->steps[i] <= plan->steps[i - 1])) { error = "step starts must increase and lie inside the trial"; return nullptr; }
    for (size_t i = 0; i < n; ++i)
        if (plan->counts[i] < minCounts || plan->counts[i] > maxCounts) {
            error = "sample " + std::to_string(i) + " = " + std::to_string(plan->counts[i]) + " counts is outside the allowed output range";
            return nullptr;
        }
    return plan;
}

// Real-time thread -> main thread messages (printed as [PLAY] lines).
struct Msg { char text[120]; };

struct Control {
    // command thread -> real-time thread
    std::atomic<Plan*> loaded{nullptr};      // newest validated plan (owned by `plans`)
    std::atomic<int> request{NONE};
    std::atomic<int64_t> armDelayNs{0};
    std::atomic<int32_t> armTrial{0};
    std::atomic<int64_t> lastLineNs{0};      // steady clock, for the watchdog
    std::atomic<bool> linkLost{false};       // stdin closed: the PC session is gone
    // real-time thread -> everyone (read-only)
    std::atomic<int> state{IDLE};
    // storage: plans are never freed while the program runs, so the real-time
    // thread can hold a raw pointer without locking
    std::mutex plansMutex;
    std::vector<std::unique_ptr<Plan>> plans;
    Ring<Msg> messages{256};                 // single producer: the real-time thread only
    void post(const char* fmt, ...) __attribute__((format(printf, 2, 3)));
};

inline void Control::post(const char* fmt, ...) {
    Msg m; va_list ap; va_start(ap, fmt); std::vsnprintf(m.text, sizeof m.text, fmt, ap); va_end(ap);
    messages.push(m); // drops only if 256 messages are pending (reporter prints every 20 ms)
}

} // namespace play
