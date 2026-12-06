// icm20948_stream: ~1.1 kHz ICM-20948 accel/gyro (+100 Hz magnetometer) capture
// on myRIO-1900 MXP A SPI, logged to local disk and streamed over UDP.
//
// Threads (none of them block another):
//   acquisition (SCHED_FIFO): polls the sensor FIFO every --poll-ms, pushes records
//                             into two lock-free rings. Never touches disk/network.
//   writer:  ring -> binary log file (.part), fsync every --fsync-ms, rename on close.
//   udp:     ring -> batched datagrams; lossy by design (drops are counted).
//   main:    status once per second, signal handling, orderly shutdown.
#include "icm.h"
#include "platform.h"
#include "records.h"
#include "ring.h"
#include "playback.h"
#include <algorithm>
#include <cmath>
#include <csignal>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <mutex>

std::atomic<bool> icm::stopRequested(false);
static void onSignal(int) { icm::stopRequested = true; }

using icm::Clock;
static const char* BUILD = "icm20948_stream v8";

struct Options {
    double durationS = 10; bool continuous = false, durationSet = false;
    std::string outDir = "/home/admin/imu_logs";
    std::string udpHost; int udpPort = 0; unsigned udpMs = 5;
    double spiKHz = 1000; unsigned pollMs = 5, fsyncMs = 1000, minFreeMb = 50;
    int rtPrio = 70, cpu = -1;
    unsigned aiMask = 0; double aiHz = 1000; // MXP B analog input (bit n = AIn); 0 = off
    int aoChannel = -1; double aoHz = 1, aoLowV = 0, aoHighV = 5; // MXP B AO square wave; -1 = off
    bool playback = false; double aoSafeV = 2.5; unsigned watchdogMs = 2000; // perturbation playback (stdin commands)
    double aoMinV = 0, aoMaxV = 5;                                            // hard output limits in playback
    bool analog() const { return aiMask || aoChannel >= 0 || playback; }
    bool squareWave() const { return aoChannel >= 0 && !playback; }
    icm::Config sensor;
};

struct Shared {
    Clock::time_point t0;
    std::atomic<bool> acqDone{false}, aiDone{true}; // aiDone false only while the analog thread runs
    std::atomic<uint64_t> imu{0}, mag{0}, overflows{0}, resyncs{0}, late{0}, nacks{0}, magSkips{0}, magTimeouts{0},
        diskDrops{0}, udpDrops{0}, udpPackets{0}, udpErrors{0}, diskBytes{0}, polls{0}, ai{0}, aiGaps{0}, aoEdges{0};
    std::atomic<unsigned> fifoPeak{0}, maxWakeLateUs{0}, maxPollUs{0};
    std::mutex m; std::string failure;
    void fail(const std::string& why) {
        { std::lock_guard<std::mutex> g(m); if (failure.empty()) failure = why; }
        icm::stopRequested = true;
    }
    std::string failed() { std::lock_guard<std::mutex> g(m); return failure; }
};
// Declared after the queues so all workers finish before their storage dies.
struct Workers {
    Shared& sh;
    std::thread writerThread, udpThread, acquisitionThread, analogThread;
    explicit Workers(Shared& shared) : sh(shared) {}
    void join() {
        if (acquisitionThread.joinable()) acquisitionThread.join();
        else sh.acqDone = true;
        if (analogThread.joinable()) analogThread.join();
        else sh.aiDone = true;
        if (writerThread.joinable()) writerThread.join();
        if (udpThread.joinable()) udpThread.join();
    }
    ~Workers() { icm::stopRequested = true; join(); }
};
static void startupFault(const char* point) {
#ifdef ICM_STREAM_MOCK
    const char* fault = std::getenv("ICM_STREAM_FAIL");
    if (fault && std::strcmp(fault, point) == 0)
        throw std::runtime_error(std::string("injected startup failure: ") + point);
#else
    (void)point;
#endif
}
static int64_t sinceNs(const Shared& sh, Clock::time_point t) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t - sh.t0).count();
}
static void atomicMax(std::atomic<unsigned>& a, unsigned v) {
    unsigned cur = a.load();
    while (v > cur && !a.compare_exchange_weak(cur, v)) {}
}
static int16_t be16(const uint8_t* p) { return int16_t(uint16_t((p[0] << 8) | p[1])); }
static int16_t le16(const uint8_t* p) { return int16_t(uint16_t(p[0] | (p[1] << 8))); }

// ---------------------------------------------------------------- acquisition
static void acquire(icm::Device& dev, const Options& o, Shared& sh,
                    Ring<rec::Record>& disk, Ring<rec::Record>& udp) {
    try {
        const double odr = o.sensor.gyroOdrHz();
        const int64_t T = int64_t(std::llround(1e9 / odr));
        const auto period = std::chrono::milliseconds(o.pollMs);
        std::vector<uint8_t> fifoBuffer(icm::FIFO_COUNT_MAX + 1);
        uint8_t* fifo = fifoBuffer.data();
        uint32_t seq = 0, magSeq = 0;
        uint64_t pendingDrops = 0;
        bool gap = false, haveTemp = false, firstMag = true;
        double lastTempC = 0;
        auto prevMagCheck = Clock::now(); // last ST1 check known to precede any pending conversion
        int64_t lastT = -1; // estimated time of the last delivered IMU sample

        const bool udpOn = o.udpPort != 0;
        auto push = [&](const rec::Record& r) {
            if (!disk.push(r)) { ++sh.diskDrops; ++pendingDrops; }
            if (udpOn && !udp.push(r)) ++sh.udpDrops;
        };
        auto event = [&](uint16_t code, int64_t t, int32_t a, int32_t b = 0, int32_t c = 0, int32_t d = 0) {
            rec::Record r; r.setEvent(code, seq, t, a, b, c, d); push(r);
        };

        dev.fifoReset();
        auto next = Clock::now();
        event(rec::EV_START, sinceNs(sh, next), int32_t(std::llround(odr * 1000)));
        while (!icm::stopRequested) {
            const auto wake = Clock::now();
            const unsigned lateUs = unsigned(std::max<int64_t>(0,
                std::chrono::duration_cast<std::chrono::microseconds>(wake - next).count()));
            atomicMax(sh.maxWakeLateUs, lateUs);

            const uint8_t overflowBits = dev.intStatus2() & 0x1f;
            const unsigned count = dev.fifoCount();
            // Timestamp the moment the count was latched: the newest counted frame
            // was produced just before this, regardless of any delay since wake.
            const int64_t tr = sinceNs(sh, Clock::now());
            atomicMax(sh.fifoPeak, count);
            // Only the device's latched overflow flag means data was lost. A count
            // above the 512-byte planning budget is just a backlog: drain it all.
            const bool overflow = overflowBits != 0;
            const unsigned n = std::min(count, icm::FIFO_COUNT_MAX) / icm::FRAME;
            if (count > icm::FIFO_CAPACITY / 2) event(rec::EV_LATE_POLL, tr, int32_t(lateUs), int32_t(count));

            if (n) {
                dev.readFifo(fifo, n * icm::FRAME);
                // Alignment check: temperature is the 7th word of every frame and
                // physically cannot jump. A shifted frame boundary makes it garbage.
                bool aligned = true; double t = lastTempC; bool have = haveTemp;
                for (unsigned i = 0; i < n && aligned; ++i) {
                    const double c = be16(fifo + i * icm::FRAME + 12) / icm::TEMP_LSB_PER_C + icm::TEMP_OFFSET_C;
                    if (c < -40 || c > 85 || (have && std::fabs(c - t) > 5)) aligned = false;
                    t = c; have = true;
                }
                if (!aligned) {
                    ++sh.resyncs; event(rec::EV_FIFO_RESYNC, tr, int32_t(n));
                    dev.fifoReset(); gap = true;
                } else {
                    lastTempC = t; haveTemp = true;
                    // Normal batch: the last frame was sampled just before the count read,
                    // earlier frames step back by the nominal period — but never before the
                    // previous batch, so a delayed read (host jitter) cannot make time run
                    // backwards; frames are then spread evenly up to tr.
                    // Overflow (snapshot) batch: frames directly follow the previous batch,
                    // so continue from lastT, capped at the read time.
                    int64_t first = tr - int64_t(n - 1) * T;
                    if (lastT >= 0 && !gap && first <= lastT) first = std::min(lastT + T, tr);
                    const int64_t step = n > 1 ? (tr - first) / int64_t(n - 1) : 0;
                    for (unsigned i = 0; i < n; ++i) {
                        const uint8_t* f = fifo + i * icm::FRAME;
                        rec::Record r; std::memset(&r, 0, sizeof r);
                        r.type = rec::IMU; r.seq = seq++;
                        r.t_ns = (overflow && lastT >= 0) ? std::min(lastT + int64_t(i + 1) * T, tr)
                                                          : (i + 1 == n ? tr : first + int64_t(i) * step);
                        for (int k = 0; k < 7; ++k) r.v[k] = be16(f + 2 * k);
                        for (int k = 0; k < 3; ++k) if (r.v[k] == 32767 || r.v[k] == -32768) r.flags |= rec::ACCEL_SAT;
                        for (int k = 3; k < 6; ++k) if (r.v[k] == 32767 || r.v[k] == -32768) r.flags |= rec::GYRO_SAT;
                        if (gap) { r.flags |= rec::AFTER_GAP; gap = false; }
                        push(r);
                    }
                    lastT = (overflow && lastT >= 0) ? std::min(lastT + int64_t(n) * T, tr) : tr;
                    sh.imu += n;
                }
            }
            if (overflow) {
                const int64_t lost = lastT >= 0 ? std::max<int64_t>(0, (tr - lastT) / T) : -1;
                ++sh.overflows; event(rec::EV_FIFO_OVERFLOW, tr, int32_t(lost), int32_t(count));
                dev.fifoReset(); gap = true; lastT = -1;
            }

            // Magnetometer: one record per AK09916 conversion. EXT_00 is ST1, polled
            // passively by SLV0. On DRDY, enable the SLV1 data read, wait until SLV0
            // sees DRDY cleared (proof a complete HXL..ST2 read happened after the
            // conversion), take EXT_01..08, disable SLV1. Detection is within one
            // poll period of the conversion, so the read window always ends well
            // before the next conversion (10 ms). ST1.DOR reports any loss anyway.
            //
            // Loss accounting (nothing may be lost silently):
            //  * a conversion never read before the next one -> AK09916 sets ST1.DOR;
            //  * a read window that might overlap the next conversion is detected by
            //    timing: conversion k finished after the previous clean ST1 check
            //    (prevMagCheck) and k+1 needs >= 9 ms more (10 ms nominal), so a
            //    confirmation later than prevMagCheck + 9 ms is reported as a
            //    possible loss (EV_MAG_SKIP, b = 1). On the myRIO this is ~6 ms.
            uint8_t m[9]; dev.readMagShadow(m);
            const auto magCheck = Clock::now();
            if (dev.masterStatus() & 0x03) {
                const uint64_t k = ++sh.nacks;
                if (k == 1 || k % 1000 == 0) event(rec::EV_SLV0_NACK, tr, int32_t(k));
            } else if (!(m[0] & 0x01)) {
                prevMagCheck = magCheck;
            } else {
                uint8_t st1 = m[0];
                dev.magDataRead(true);
                bool consumed = false;
                const auto deadline = Clock::now() + std::chrono::milliseconds(3);
                do {
                    plat::shortDelayUs(300);
                    dev.readMagShadow(m);
                    st1 |= uint8_t(m[0] & 0x02); // DOR seen at any point counts
                    if (!(m[0] & 0x01)) { consumed = true; break; }
                } while (Clock::now() < deadline);
                dev.magDataRead(false);
                if (!consumed) { // SLV1 may have completed in the final cycle: look once more
                    plat::shortDelayUs(1500);
                    dev.readMagShadow(m);
                    st1 |= uint8_t(m[0] & 0x02);
                    consumed = !(m[0] & 0x01);
                }
                const auto confirmed = Clock::now();
                const bool late = confirmed - prevMagCheck > std::chrono::milliseconds(9);
                if (!consumed) {
                    const uint64_t k = ++sh.magTimeouts; event(rec::EV_MAG_TIMEOUT, tr, int32_t(k));
                } else {
                    prevMagCheck = confirmed;
                    rec::Record r; std::memset(&r, 0, sizeof r);
                    r.type = rec::MAG; r.seq = magSeq++; r.t_ns = tr; r.flags = rec::MAG_DRDY;
                    for (int k = 0; k < 3; ++k) r.v[k] = le16(m + 1 + 2 * k);
                    r.v[3] = st1; r.v[4] = m[8]; r.v[5] = m[7];
                    if (m[8] & 0x08) r.flags |= rec::MAG_OVERFLOW;
                    // The first conversion of a capture may report DOR from conversions
                    // made during setup, before recording began; those are not losses.
                    if (!firstMag && ((st1 & 0x02) || late)) {
                        r.flags |= rec::MAG_DOR;
                        const uint64_t k = ++sh.magSkips;
                        event(rec::EV_MAG_SKIP, tr, int32_t(k), (st1 & 0x02) ? 0 : 1);
                    }
                    firstMag = false;
                    push(r); ++sh.mag;
                }
            }
            if (pendingDrops && disk.size() < disk.capacity() / 2) {
                event(rec::EV_DISK_DROP, tr, int32_t(std::min<uint64_t>(pendingDrops, 0x7fffffff)));
                pendingDrops = 0;
            }

            if (sh.imu >= 10) startupFault("during-capture");
            ++sh.polls;
            const auto done = Clock::now();
            atomicMax(sh.maxPollUs, unsigned(std::chrono::duration_cast<std::chrono::microseconds>(done - wake).count()));
            next += period;
            if (done > next) { ++sh.late; next = done; } // FIFO absorbs it; never try to "catch up"
            std::this_thread::sleep_until(next);
        }
        rec::Record r;
        r.setEvent(rec::EV_STOP, seq, sinceNs(sh, Clock::now()), int32_t(sh.imu.load()), int32_t(sh.mag.load()),
                   int32_t(sh.overflows.load()), int32_t(sh.resyncs.load()));
        push(r);
    } catch (const std::exception& e) {
        sh.fail(std::string("acquisition: ") + e.what());
    }
    sh.acqDone = true;
}

// --------------------------------------------------------------- analog input
// MXP B AI0..AI3 at a fixed rate on the same clock (sh.t0) as the IMU. Each
// sample is stamped at the midpoint of its register reads (a few us apart).
// A period that could not be sampled on time is never filled in or faked: the
// next sample carries its true time and an EV_AI_GAP record states how many
// periods were missed. The stream ends with EV_AI_STOP (sample/gap counts).
static int64_t steadyNs(Clock::time_point t) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t.time_since_epoch()).count();
}

static void sampleAnalog(Bus& bus, const Options& o, Shared& sh, Ring<rec::Record>& disk, Ring<rec::Record>& udp,
                         play::Control* pb) {
    const bool udpOn = o.udpPort != 0;
    const bool square = o.squareWave();
    uint32_t seq = 0; uint64_t gaps = 0; int64_t lastT = -1;
    int aoCounts = -1; // -1: not written yet
    auto push = [&](const rec::Record& r) {
        if (!disk.push(r)) ++sh.diskDrops;
        if (udpOn && !udp.push(r)) ++sh.udpDrops;
    };
    auto toCounts = [](double v) { return std::min(4095, int(std::lround(std::min(5.0, std::max(0.0, v)) / 0.001220703))); };
    // Change the output and log the moment the FPGA confirmed it (same clock as AI/IMU).
    auto setAo = [&](int counts, int32_t trial = 0, int32_t index = -1) {
        bus.writeAnalogOutB(unsigned(o.aoChannel), uint16_t(std::min(counts, 4095)));
        rec::Record e; e.setEvent(rec::EV_AO_SET, seq, sinceNs(sh, Clock::now()), counts, o.aoChannel, trial, index);
        push(e); aoCounts = counts; ++sh.aoEdges;
    };
    auto event = [&](uint16_t code, int32_t a, int32_t b = 0, int32_t c = 0, int32_t d = 0) {
        rec::Record e; e.setEvent(code, seq, sinceNs(sh, Clock::now()), a, b, c, d); push(e);
    };
    // ---- playback state (real-time thread only) ----
    const int safeCounts = toCounts(o.aoSafeV);
    const play::Plan* pending = nullptr;   // newest loaded plan, not yet armed
    const play::Plan* plan = nullptr;      // armed / playing plan
    int32_t trial = 0; int64_t lastIndex = -1; size_t nextStep = 0;
    Clock::time_point startAt, t0;
    auto finish = [&](bool complete, int reason) { // output back to safe first, then record
        const int64_t played = pb->state == play::PLAYING ? (complete ? int64_t(plan->counts.size()) : lastIndex + 1) : 0;
        if (aoCounts != safeCounts) setAo(safeCounts, trial, -1);
        event(rec::EV_PLAY_END, trial, int32_t(played), complete ? 1 : 0, complete ? 0 : reason);
        if (complete) pb->post("END trial=%d played=%lld", trial, (long long)played);
        else pb->post("ABORTED trial=%d reason=%d played=%lld", trial, reason, (long long)played);
        plan = nullptr; pb->state = play::IDLE;
    };
    try {
        const auto period = std::chrono::nanoseconds(int64_t(std::llround(1e9 / o.aiHz)));
        const int64_t periodNs = period.count();
        const int lowCounts = toCounts(o.aoLowV), highCounts = toCounts(o.aoHighV);
        auto next = Clock::now();
        const auto start = next;
        if (pb) setAo(safeCounts);   // idle level before anything can be armed
        while (!icm::stopRequested) {
            next += period;
            plat::sleepUntilPrecise(next);
            rec::Record r; std::memset(&r, 0, sizeof r);
            if (square) { // square wave: high for the first half of each period, phase from the start of this thread
                const double cycles = std::chrono::duration<double>(Clock::now() - start).count() * o.aoHz;
                const int want = (cycles - std::floor(cycles)) < 0.5 ? highCounts : lowCounts;
                if (want != aoCounts) setAo(want);
                r.v[5] = int16_t(aoCounts); r.v[6] = int16_t(o.aoChannel + 1);
            }
            if (pb) { // perturbation playback: commands in, samples out by time
                const auto now = Clock::now();
                if (const play::Plan* p = pb->loaded.exchange(nullptr)) {
                    pending = p;
                    event(rec::EV_PLAY_LOADED, int32_t(p->counts.size()), int32_t(std::lround(p->rateHz * 1000)),
                          int32_t(p->crc), int32_t(p->steps.size()));
                }
                const int req = pb->request.exchange(play::NONE);
                const bool silent = o.watchdogMs && steadyNs(now) - pb->lastLineNs.load() > int64_t(o.watchdogMs) * 1000000;
                if (pb->state != play::IDLE && (req == play::ABORT || pb->linkLost || silent))
                    finish(false, pb->linkLost ? play::LINK_LOST : req == play::ABORT ? play::BY_COMMAND : play::WATCHDOG);
                else if (req == play::ABORT) pb->post("ABORTED trial=0 reason=1 played=0");
                else if (req == play::ARM) {
                    if (pb->state != play::IDLE) pb->post("ERROR arm refused: already armed or playing");
                    else if (!pending) pb->post("ERROR arm refused: no playback file loaded");
                    else {
                        plan = pending; pending = nullptr; trial = pb->armTrial;
                        startAt = now + std::chrono::nanoseconds(pb->armDelayNs.load());
                        pb->state = play::ARMED;
                        pb->post("ARMED trial=%d delay_ms=%lld", trial, (long long)(pb->armDelayNs / 1000000));
                    }
                }
                if (pb->state == play::ARMED && now >= startAt) {
                    t0 = now; lastIndex = -1; nextStep = 0; pb->state = play::PLAYING;
                    event(rec::EV_PLAY_START, trial, int32_t(plan->counts.size()), int32_t(std::lround(plan->rateHz * 1000)),
                          int32_t(plan->crc));
                    pb->post("START trial=%d samples=%u t_s=%.6f", trial, unsigned(plan->counts.size()), sinceNs(sh, t0) / 1e9);
                }
                if (pb->state == play::PLAYING) {
                    // Index from elapsed time on the analog clock, never from tick counts.
                    const int64_t index = int64_t(std::chrono::duration<double>(now - t0).count() * plan->rateHz + 1e-9);
                    if (index >= int64_t(plan->counts.size())) { lastIndex = index; finish(true, 0); }
                    else if (index != lastIndex) {
                        while (nextStep < plan->steps.size() && plan->steps[nextStep] <= index) {
                            event(rec::EV_PLAY_STEP, trial, int32_t(nextStep + 1), int32_t(plan->steps[nextStep]));
                            ++nextStep;
                        }
                        const int want = plan->counts[size_t(index)];
                        if (want != aoCounts) setAo(want, trial, int32_t(index));
                        lastIndex = index;
                    }
                }
                r.v[5] = int16_t(aoCounts); r.v[6] = int16_t(o.aoChannel + 1);
            }
            const auto a = Clock::now();
            for (unsigned ch = 0; ch < 4; ++ch)
                if (o.aiMask & (1u << ch)) r.v[ch] = int16_t(bus.readAnalogB(ch));
            const auto b = Clock::now();
            const int64_t t = sinceNs(sh, a + (b - a) / 2);
            if (lastT >= 0 && t - lastT > periodNs * 3 / 2) {
                ++gaps; ++sh.aiGaps;
                rec::Record g;
                g.setEvent(rec::EV_AI_GAP, seq, t, int32_t((t - lastT + periodNs / 2) / periodNs - 1),
                           int32_t((t - lastT) / 1000));
                push(g);
            }
            r.type = rec::AI; r.seq = seq++; r.t_ns = t; r.v[4] = int16_t(o.aiMask);
            push(r); ++sh.ai; lastT = t;
            if (Clock::now() > next + period) next = Clock::now(); // resume the grid; never burst to catch up
        }
    } catch (const std::exception& e) {
        sh.fail(std::string("analog input/output: ") + e.what());
    }
    if (pb) { // stopping (Ctrl+C, duration, failure, link loss): safe voltage, then record how the trial ended
        try {
            if (pb->state != play::IDLE) finish(false, pb->linkLost ? play::LINK_LOST : play::STOPPING);
            else if (aoCounts != safeCounts) setAo(safeCounts);
        } catch (const std::exception& e) { sh.fail(std::string("analog output safe reset: ") + e.what()); }
    } else if (square && aoCounts != 0) { // leave the pin at 0 V (FpgaBus::close repeats this as a backstop)
        try { setAo(0); } catch (const std::exception& e) { sh.fail(std::string("analog output reset: ") + e.what()); }
    }
    rec::Record end;
    end.setEvent(rec::EV_AI_STOP, seq, sinceNs(sh, Clock::now()), int32_t(seq), int32_t(gaps));
    disk.push(end); if (udpOn) udp.push(end);
    sh.aiDone = true;
}

// ------------------------------------------------------------ playback commands
// Reads stdin (the PC's SSH session) line by line. Not real-time: it may block,
// read files and print. It never touches the hardware; the analog thread acts on
// the atomics it sets. EOF means the PC session is gone: playback goes to the safe
// voltage (analog thread, next tick) and the capture stops so the log is finalized.
static void commandLoop(const Options& o, play::Control& pb) {
    const double vpc = 0.001220703;
    const int minCounts = std::max(0, int(std::ceil(o.aoMinV / vpc - 1e-9)));
    const int maxCounts = std::min(4095, int(std::floor(o.aoMaxV / vpc + 1e-9)));
    char buf[1024];
    pb.lastLineNs = steadyNs(Clock::now());
    while (std::fgets(buf, sizeof buf, stdin)) {
        pb.lastLineNs = steadyNs(Clock::now());
        std::string line(buf);
        while (!line.empty() && (line.back() == '\n' || line.back() == '\r' || line.back() == ' ')) line.pop_back();
        const size_t sp = line.find(' ');
        const std::string cmd = line.substr(0, sp), rest = sp == std::string::npos ? "" : line.substr(sp + 1);
        if (cmd.empty() || cmd == "PING") continue;
        if (cmd == "LOAD") {
            std::string error;
            std::unique_ptr<play::Plan> plan = play::loadFile(rest, unsigned(o.aoChannel), minCounts, maxCounts, o.aiHz, error);
            if (!plan) { std::fprintf(stderr, "[PLAY] ERROR load: %s\n", error.c_str()); continue; }
            play::Plan* raw = plan.get();
            { std::lock_guard<std::mutex> g(pb.plansMutex); pb.plans.push_back(std::move(plan)); }
            pb.loaded = raw;
            std::fprintf(stderr, "[PLAY] LOADED samples=%u rate_hz=%g steps=%u crc=%08x\n",
                         unsigned(raw->counts.size()), raw->rateHz, unsigned(raw->steps.size()), raw->crc);
        } else if (cmd == "ARM") {
            long long delayMs = -1; int trial = 0; char tail = 0;
            if (std::sscanf(rest.c_str(), "%lld %d %c", &delayMs, &trial, &tail) != 2 || delayMs < 0 || delayMs > 3600000 || trial < 1) {
                std::fprintf(stderr, "[PLAY] ERROR usage: ARM <delay_ms 0..3600000> <trial >= 1>\n"); continue;
            }
            pb.armDelayNs = delayMs * 1000000; pb.armTrial = trial; pb.request = play::ARM;
        } else if (cmd == "ABORT") pb.request = play::ABORT;
        else if (cmd == "STATUS") std::fprintf(stderr, "[PLAY] STATUS state=%s\n",
                                               pb.state == play::IDLE ? "idle" : pb.state == play::ARMED ? "armed" : "playing");
        else std::fprintf(stderr, "[PLAY] ERROR unknown command: %s\n", cmd.c_str());
    }
    pb.linkLost = true;
    std::fprintf(stderr, "[PLAY] LINK_LOST stdin closed: output to safe voltage, capture stopping\n");
    icm::stopRequested = true;
}

// --------------------------------------------------------------------- writer
// Two single-producer rings: sensor (IMU/MAG/events) and analog input. Each
// stream keeps its own order and ends with its own STOP record.
static void writer(const Options& o, Shared& sh, Ring<rec::Record>& ring, Ring<rec::Record>& aiRing, plat::File& file) {
    std::vector<rec::Record> chunk(4096);
    auto lastSync = Clock::now(), lastSpace = Clock::now();
    bool failed = false;
    for (;;) {
        size_t n = 0;
        for (Ring<rec::Record>* r : {&ring, &aiRing}) {
            const size_t k = r->pop(chunk.data(), chunk.size());
            if (k && !file.writeAll(chunk.data(), k * sizeof(rec::Record))) { sh.fail("disk write failed (disk full or removed?)"); failed = true; break; }
            sh.diskBytes += k * sizeof(rec::Record); n += k;
        }
        if (failed) break;
        const auto now = Clock::now();
        if (now - lastSync >= std::chrono::milliseconds(o.fsyncMs)) {
            if (!file.sync()) { sh.fail("fsync failed"); break; }
            lastSync = now;
        }
        if (now - lastSpace >= std::chrono::seconds(5)) {
            lastSpace = now;
            const double free = plat::freeBytes(o.outDir);
            if (free >= 0 && free < o.minFreeMb * 1e6) { sh.fail("free disk space below --min-free-mb; stopped cleanly"); }
        }
        if (!n) {
            if (sh.acqDone && sh.aiDone && ring.size() == 0 && aiRing.size() == 0) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
        }
    }
    // Drain anything left after a failure stop, best effort.
    for (Ring<rec::Record>* r : {&ring, &aiRing})
        for (size_t n; (n = r->pop(chunk.data(), chunk.size())) != 0;)
            if (!file.writeAll(chunk.data(), n * sizeof(rec::Record))) break;
}

// ------------------------------------------------------------------------ udp
static void sender(const Options& o, Shared& sh, Ring<rec::Record>& ring, Ring<rec::Record>& aiRing, plat::Udp& udp, const rec::ConfigRecord& cfg) {
    char packet[sizeof(rec::UdpHeader) + rec::UDP_MAX_RECORDS * sizeof(rec::Record)];
    rec::Record recs[rec::UDP_MAX_RECORDS];
    uint32_t packetSeq = 0; uint64_t reportedDrops = 0;
    auto lastConfig = Clock::now() - std::chrono::seconds(10);
    for (;;) {
        const auto now = Clock::now();
        const bool configDue = now - lastConfig >= std::chrono::seconds(1);
        const size_t room = rec::UDP_MAX_RECORDS - (configDue ? 1 : 0);
        size_t n = ring.pop(recs, room);
        n += aiRing.pop(recs + n, room - n);
        if (n || configDue) {
            rec::UdpHeader h; std::memcpy(h.magic, "ICMU", 4);
            h.version = 1; h.record_size = sizeof(rec::Record); h.packet_seq = packetSeq++;
            const uint64_t drops = sh.udpDrops.load();
            h.dropped = uint16_t(std::min<uint64_t>(drops - reportedDrops, 0xffff)); reportedDrops = drops;
            h.count = uint16_t(n + (configDue ? 1 : 0)); h.t_send_ns = sinceNs(sh, now);
            char* p = packet; std::memcpy(p, &h, sizeof h); p += sizeof h;
            if (configDue) { std::memcpy(p, &cfg, sizeof cfg); p += sizeof cfg; lastConfig = now; }
            std::memcpy(p, recs, n * sizeof(rec::Record)); p += n * sizeof(rec::Record);
            if (udp.send(packet, size_t(p - packet))) ++sh.udpPackets; else ++sh.udpErrors;
        }
        if (n < room) {
            if (sh.acqDone && sh.aiDone && ring.size() == 0 && aiRing.size() == 0) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(o.udpMs));
        }
    }
}

// ------------------------------------------------------------------------ cli
static void usage() {
    std::puts(
        "icm20948_stream v8 --run [--duration S | --continuous] [options]\n"
        "  --out DIR           log directory (default /home/admin/imu_logs; prefer a USB stick)\n"
        "  --udp HOST:PORT     also stream to HOST (e.g. 172.16.0.2:55010); omitted = disk only\n"
        "  --odr-div N         0..255; gyro 1100/(1+N) Hz, accel 1125/(1+N) Hz (default 0 = ~1.1 kHz)\n"
        "  --accel-fs G        2|4|8|16 (default 8)      --gyro-fs DPS  250|500|1000|2000 (default 1000)\n"
        "  --spi-khz K         10..4000 (default 1000); startup integrity test rejects unreliable speeds\n"
        "  --poll-ms M         FIFO poll period 1..20 (default 5)\n"
        "  --udp-ms M          UDP batching period 1..100 (default 5)\n"
        "  --fsync-ms M        disk sync interval (not a loss bound), 100..10000 (default 1000)\n"
        "  --min-free-mb M     stop cleanly below this free space (default 50)\n"
        "  --rt-prio P         SCHED_FIFO priority for acquisition, 0 = normal (default 70)\n"
        "  --cpu N             pin acquisition thread to CPU N (default: not pinned)\n"
        "  --aux-cycled        LP_CONFIG I2C_MST_CYCLE, as in icm20948_test (use if v13 needed it)\n"
        "  --ai-b LIST         also sample MXP B analog inputs, e.g. 0 or 0,1,2,3 (0-5 V; AGND = pin 6)\n"
        "  --ai-hz F           analog sample rate 10..5000 Hz (default 1000), same clock as the IMU\n"
        "  --ao-square F,LO,HI square wave on MXP B analog output, e.g. 1,0,5 (Hz, V, V; 0-5 V)\n"
        "  --ao-b N            analog output channel: 0 = AO0 pin 2 (default), 1 = AO1 pin 4\n"
        "  --playback          perturbation playback on the AO channel, driven by stdin commands\n"
        "                      (PING, LOAD <file>, ARM <delay_ms> <trial>, ABORT, STATUS); see playback.h\n"
        "  --ao-safe-v V       playback idle/abort/link-loss voltage (default 2.5)\n"
        "  --ao-min-v / --ao-max-v V  hard playback output limits (default 0 / 5); files outside are refused\n"
        "  --watchdog-ms M     abort playback to the safe voltage if the PC is silent this long (default 2000, 0 = off)\n"
        "MXP A SPI, CS=DIO0. Opens/resets the FPGA: exclusive access required. Ctrl+C stops cleanly.");
}
static bool number(const char* s, double lo, double hi, double& out) {
    char* end; out = std::strtod(s, &end);
    return *s && !*end && std::isfinite(out) && out >= lo && out <= hi;
}
static int parse(int argc, char** argv, Options& o) {
    bool run = false, aoSquare = false;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        const bool hasValue = i + 1 < argc;
        double v = 0;
        auto need = [&](double lo, double hi) {
            if (!hasValue || !number(argv[++i], lo, hi, v)) { std::fprintf(stderr, "Invalid value for %s (%g..%g)\n", a.c_str(), lo, hi); return false; }
            return true;
        };
        if (a == "--help") { usage(); return 1; }
        else if (a == "--run") run = true;
        else if (a == "--continuous") o.continuous = true;
        else if (a == "--aux-cycled") o.sensor.auxCycled = true;
        else if (a == "--duration") { if (!need(0.01, 7 * 86400)) return 2; o.durationS = v; o.durationSet = true; }
        else if (a == "--out" && hasValue) o.outDir = argv[++i];
        else if (a == "--udp" && hasValue) {
            const std::string s = argv[++i]; const size_t c = s.rfind(':');
            double port;
            if (c == std::string::npos || c == 0 || !number(s.c_str() + c + 1, 1, 65535, port)) { std::fprintf(stderr, "--udp expects HOST:PORT\n"); return 2; }
            o.udpHost = s.substr(0, c); o.udpPort = int(port);
        }
        else if (a == "--odr-div") { if (!need(0, 255)) return 2; o.sensor.odrDiv = unsigned(v); }
        else if (a == "--accel-fs") { if (!need(2, 16) || (v != 2 && v != 4 && v != 8 && v != 16)) { std::fprintf(stderr, "--accel-fs must be 2|4|8|16\n"); return 2; } o.sensor.accelFsG = unsigned(v); }
        else if (a == "--gyro-fs") { if (!need(250, 2000) || (v != 250 && v != 500 && v != 1000 && v != 2000)) { std::fprintf(stderr, "--gyro-fs must be 250|500|1000|2000\n"); return 2; } o.sensor.gyroFsDps = unsigned(v); }
        else if (a == "--spi-khz") { if (!need(10, 4000)) return 2; o.spiKHz = v; }
        else if (a == "--poll-ms") { if (!need(1, 20)) return 2; o.pollMs = unsigned(v); }
        else if (a == "--udp-ms") { if (!need(1, 100)) return 2; o.udpMs = unsigned(v); }
        else if (a == "--fsync-ms") { if (!need(100, 10000)) return 2; o.fsyncMs = unsigned(v); }
        else if (a == "--min-free-mb") { if (!need(0, 1e6)) return 2; o.minFreeMb = unsigned(v); }
        else if (a == "--rt-prio") { if (!need(0, 98)) return 2; o.rtPrio = int(v); }
        else if (a == "--cpu") { if (!need(0, 63)) return 2; o.cpu = int(v); }
        else if (a == "--ai-hz") { if (!need(10, 5000)) return 2; o.aiHz = v; }
        else if (a == "--ao-b") { if (!need(0, 1)) return 2; o.aoChannel = int(v); }
        else if (a == "--ao-square" && hasValue) {
            double f, lo, hi; char tail;
            if (std::sscanf(argv[++i], "%lf,%lf,%lf%c", &f, &lo, &hi, &tail) != 3 || !std::isfinite(f) ||
                f < 0.01 || f > 500 || !(lo >= 0 && lo <= 5) || !(hi >= 0 && hi <= 5)) {
                std::fprintf(stderr, "--ao-square expects FREQ_HZ,LOW_V,HIGH_V with 0.01..500 Hz and 0..5 V, e.g. 1,0,5\n");
                return 2;
            }
            o.aoHz = f; o.aoLowV = lo; o.aoHighV = hi;
            if (o.aoChannel < 0) o.aoChannel = 0;
            aoSquare = true;
        }
        else if (a == "--playback") o.playback = true;
        else if (a == "--ao-safe-v") { if (!need(0, 5)) return 2; o.aoSafeV = v; }
        else if (a == "--ao-min-v") { if (!need(0, 5)) return 2; o.aoMinV = v; }
        else if (a == "--ao-max-v") { if (!need(0, 5)) return 2; o.aoMaxV = v; }
        else if (a == "--watchdog-ms") {
            if (!need(0, 60000) || (v != 0 && v < 200)) { std::fprintf(stderr, "--watchdog-ms must be 0 (off) or 200..60000\n"); return 2; }
            o.watchdogMs = unsigned(v);
        }
        else if (a == "--ai-b" && hasValue) {
            const std::string list = argv[++i]; o.aiMask = 0;
            for (size_t k = 0; k < list.size(); ++k) {
                const char c = list[k];
                if (c >= '0' && c <= '3' && (k + 1 == list.size() || list[k + 1] == ',')) { o.aiMask |= 1u << (c - '0'); ++k; }
                else { std::fprintf(stderr, "--ai-b expects channels 0..3, e.g. 0 or 0,1\n"); return 2; }
            }
        }
        else { std::fprintf(stderr, "Unknown/incomplete option: %s\n", a.c_str()); return 2; }
    }
    if (!run || (o.continuous && o.durationSet)) { std::fprintf(stderr, "Use --run and at most one of --duration/--continuous; see --help\n"); return 2; }
    if (o.playback) {
        if (aoSquare) { std::fprintf(stderr, "--playback and --ao-square both drive the analog output; use one\n"); return 2; }
        if (o.aoChannel < 0) o.aoChannel = 0;
        if (!(o.aoMinV < o.aoMaxV) || o.aoSafeV < o.aoMinV || o.aoSafeV > o.aoMaxV) {
            std::fprintf(stderr, "--ao-safe-v %g must lie within --ao-min-v %g .. --ao-max-v %g\n", o.aoSafeV, o.aoMinV, o.aoMaxV);
            return 2;
        }
    }
    // The square wave is updated on the analog sample grid: each half period needs
    // at least 4 ticks so edges are placed within a quarter of a half period.
    if (o.squareWave() && o.aoHz * 8 > o.aiHz) {
        std::fprintf(stderr, "--ao-square %g Hz is too fast for --ai-hz %g (need ai-hz >= 8 x ao frequency)\n", o.aoHz, o.aiHz);
        return 2;
    }
    // Keep a full poll interval well inside the (assumed) 512-byte FIFO.
    const double bytesPerPoll = o.sensor.gyroOdrHz() * o.pollMs / 1000.0 * icm::FRAME;
    if (bytesPerPoll > icm::FIFO_CAPACITY * 0.4) {
        std::fprintf(stderr, "--poll-ms %u would fill %.0f of %u FIFO bytes per poll; use a shorter poll or larger --odr-div\n",
                     o.pollMs, bytesPerPoll, icm::FIFO_CAPACITY);
        return 2;
    }
    // SPI must outrun the sensor. Required wire rate: FIFO bytes plus ~17 bytes of
    // status/count/magnetometer reads per poll, 8 bits each; x3 margin for FPGA
    // call overhead (measured 2026-11-06: 1-byte read 23 us at 1 MHz). 100 kHz at
    // 1125 Hz cannot keep up: the 2026-11-13 run grew the FIFO until it overflowed
    // every ~150 ms and delivered only 770 Hz.
    const double needBitsPerS = (o.sensor.gyroOdrHz() * icm::FRAME + 1000.0 / o.pollMs * 17) * 8;
    const double minKHz = std::ceil(needBitsPerS * 3 / 1000 / 10) * 10;
    if (o.spiKHz < minKHz) {
        std::fprintf(stderr, "--spi-khz %g is too slow for %.0f Hz capture: needs at least %.0f kHz (1000 recommended), "
                     "or raise --odr-div\n", o.spiKHz, o.sensor.gyroOdrHz(), minKHz);
        return 2;
    }
    return 0;
}

static std::string timestampName() {
    const std::time_t now = std::time(nullptr); std::tm tm{};
#ifdef _WIN32
    localtime_s(&tm, &now);
#else
    localtime_r(&now, &tm);
#endif
    char b[64]; std::strftime(b, sizeof b, "icm_%Y%m%d_%H%M%S", &tm); return b;
}

// ----------------------------------------------------------------------- main
int main(int argc, char** argv) {
    Options o;
    plat::initTimers();
    if (const int r = parse(argc, argv, o)) return r == 1 ? 0 : r;
    const double odr = o.sensor.gyroOdrHz();

    // Everything that can fail without hardware is checked before the FPGA opens.
    if (!plat::makeDir(o.outDir)) { std::fprintf(stderr, "[FAIL] cannot create --out %s\n", o.outDir.c_str()); return 1; }
    const double bytesPerSecond = (odr + 100 + (o.aiMask ? o.aiHz : 0)) * sizeof(rec::Record);
    const double free = plat::freeBytes(o.outDir);
    const double needed = o.minFreeMb * 1e6 + (o.continuous ? 0 : o.durationS * bytesPerSecond * 1.1);
    std::fprintf(stderr, "[DISK] %s: %.1f MB free; log grows %.1f MB/hour\n", o.outDir.c_str(), free / 1e6, bytesPerSecond * 3600 / 1e6);
    if (free >= 0 && free < needed) { std::fprintf(stderr, "[FAIL] need %.1f MB free for this run (incl. --min-free-mb)\n", needed / 1e6); return 1; }
    if (plat::unixNs() < 1577836800LL * 1000000000LL) // before 2020: clock never set
        std::fprintf(stderr, "[WARN] myRIO clock is not set (file names/start_unix_ns use 1970). On the myRIO: date -s \"YYYY-MM-DD HH:MM:SS\"\n");
    // Never overwrite: an existing name (e.g. same second after a reboot with an
    // unset clock) gets a _1, _2, ... suffix; .bin and .part are both checked.
    std::string partPath, finalPath;
    plat::File file;
    for (int k = 0; k < 1000 && file.fd < 0; ++k) {
        const std::string base = o.outDir + "/" + timestampName() + (k ? "_" + std::to_string(k) : "");
        partPath = base + ".part"; finalPath = base + ".bin";
        if (std::FILE* existing = std::fopen(finalPath.c_str(), "rb")) { std::fclose(existing); continue; }
        file.open(partPath);
    }
    if (file.fd < 0) { std::fprintf(stderr, "[FAIL] cannot create a log file in %s\n", o.outDir.c_str()); return 1; }
    plat::Udp udp; bool udpOn = !o.udpHost.empty();
    if (udpOn) {
        std::string err;
        if (!udp.open(o.udpHost, o.udpPort, err)) { file.close(); std::remove(partPath.c_str()); std::fprintf(stderr, "[FAIL] UDP: %s\n", err.c_str()); return 1; }
    }

    std::signal(SIGINT, onSignal); std::signal(SIGTERM, onSignal);
#ifdef SIGHUP
    std::signal(SIGHUP, onSignal);
#endif
#ifdef SIGPIPE
    std::signal(SIGPIPE, SIG_IGN);
#endif

    auto bus = makeBus();
    icm::Device dev(*bus);
    Shared sh;
    const char* stage = "1 FPGA";
    bool streaming = false, headerWritten = false;
    double spiActual = 100;
    try {
        std::fprintf(stderr, "[BUILD] %s\n[START] 1 FPGA: opening/resetting\n", BUILD);
        bus->open();
        stage = "2 SPI"; bus->configure();
        stage = "3 ICM identity"; dev.identity();
        std::fprintf(stderr, "[PASS] 3 WHO_AM_I=0xEA at 100 kHz\n");
        stage = "3a sensor initialization"; dev.initialize();
        std::fprintf(stderr, "[PASS] 3a reset/wake/configuration verified at 100 kHz before speed test\n");
        stage = "3b SPI speed"; spiActual = bus->setClockKHz(o.spiKHz);
        dev.integrityCheck(500);
        std::fprintf(stderr, "[PASS] 3b SPI integrity at %.1f kHz (500 ID reads, 8 write/readback patterns, 50 bursts)\n", spiActual);
        stage = "4b bus benchmark"; {
            auto t = Clock::now(); for (int i = 0; i < 300; ++i) dev.read(0, 0);
            const double small = std::chrono::duration<double, std::micro>(Clock::now() - t).count() / 300;
            uint8_t b[14]; t = Clock::now(); for (int i = 0; i < 100; ++i) dev.readBlock(0, 0x2d, b, 14);
            const double frame = std::chrono::duration<double, std::micro>(Clock::now() - t).count() / 100;
            const double polls = 1000.0 / o.pollMs;
            const double load = (polls * (3 * small + frame * 10 / 14) + odr * std::max(0.0, frame - small)) / 1e6;
            std::fprintf(stderr, "[BENCH] 1-byte read %.1f us; 14-byte read %.1f us; estimated acquisition load %.0f%% of one core\n",
                         small, frame, load * 100);
            if (load > 0.7) std::fprintf(stderr, "[WARN] estimated load is high: raise --spi-khz, raise --odr-div, or lengthen --poll-ms\n");
        }
        stage = "5 magnetometer"; dev.initializeMag(o.sensor.auxCycled);
        std::fprintf(stderr, "[PASS] 5 AK09916 identity/reset, continuous 100 Hz\n");
        stage = "6 stream configuration"; dev.configureStream(o.sensor);
        std::fprintf(stderr, "[PASS] 6 FIFO accel+gyro+temp at %.1f Hz nominal; accel +/-%ug, gyro +/-%u dps; magnetometer every conversion (DRDY-gated SLV0 ST1 + SLV1 data)\n",
                     odr, o.sensor.accelFsG, o.sensor.gyroFsDps);

        // Header and a CONFIG record make the file self-describing.
        sh.t0 = Clock::now();
        rec::FileHeader h; std::memset(&h, 0, sizeof h);
        std::memcpy(h.magic, "ICM20948LOG", 12); h.version = 2; h.header_size = sizeof h; h.record_size = sizeof(rec::Record);
        h.odr_hz = odr; h.accel_lsb_per_g = o.sensor.accelLsbPerG(); h.gyro_lsb_per_dps = o.sensor.gyroLsbPerDps();
        h.mag_ut_per_lsb = icm::MAG_UT_PER_LSB; h.temp_lsb_per_c = icm::TEMP_LSB_PER_C; h.temp_offset_c = icm::TEMP_OFFSET_C;
        h.spi_khz = spiActual; h.start_unix_ns = plat::unixNs();
        h.start_mono_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(sh.t0.time_since_epoch()).count();
        h.odr_div = o.sensor.odrDiv; h.accel_fs_g = o.sensor.accelFsG; h.gyro_fs_dps = o.sensor.gyroFsDps; h.poll_us = o.pollMs * 1000;
        h.mag_dly = 0; h.aux_cycled = o.sensor.auxCycled ? 1 : 0;
        h.ai_mask = o.aiMask; h.ai_hz = o.analog() ? float(o.aiHz) : 0.f; h.ai_volts_per_count = 0.001220703f;
        h.ao_channel_plus1 = uint32_t(o.aoChannel + 1);
        h.ao_hz = o.squareWave() ? float(o.aoHz) : 0.f;
        h.ao_low_v = float(o.aoLowV); h.ao_high_v = float(o.aoHighV);
        h.playback = o.playback ? 1 : 0; h.ao_safe_v = float(o.aoSafeV); h.watchdog_ms = o.playback ? o.watchdogMs : 0;
        h.mag_policy = 2; // one record per AK09916 conversion; losses reported by EV_MAG_SKIP
        std::strncpy(h.build, BUILD, sizeof h.build - 1);
        rec::ConfigRecord cfg; std::memset(&cfg, 0, sizeof cfg);
        cfg.type = rec::CONFIG; cfg.version = 1; cfg.odr_hz = float(odr); cfg.accel_lsb_per_g = float(h.accel_lsb_per_g);
        cfg.gyro_lsb_per_dps = float(h.gyro_lsb_per_dps); cfg.mag_ut_per_lsb = float(icm::MAG_UT_PER_LSB);
        if (!file.writeAll(&h, sizeof h) || !file.writeAll(&cfg, sizeof cfg) || !file.sync())
            throw std::runtime_error("cannot write log header");
        headerWritten = true;

        stage = "7 capture";
        std::fprintf(stderr, "[MEMORY] %s\n", plat::lockMemory().c_str());
        Ring<rec::Record> diskRing(1u << 17), udpRing(1u << 13); // ~110 s / ~7 s of buffering at 1.2k rec/s
        Ring<rec::Record> aiDiskRing(1u << 17), aiUdpRing(1u << 13);  // analog stream: ~130 s / ~8 s at 1 kHz
        if (o.analog()) sh.aiDone = false;
        Workers workers(sh);
        workers.writerThread = std::thread([&] {
            try { writer(o, sh, diskRing, aiDiskRing, file); }
            catch (const std::exception& e) { sh.fail(std::string("writer: ") + e.what()); }
        });
        startupFault("after-writer");
        if (udpOn) workers.udpThread = std::thread([&] {
            try { sender(o, sh, udpRing, aiUdpRing, udp, cfg); }
            catch (const std::exception& e) { sh.fail(std::string("UDP sender: ") + e.what()); }
        });
        startupFault("before-acquisition");
        workers.acquisitionThread = std::thread(acquire, std::ref(dev), std::cref(o), std::ref(sh), std::ref(diskRing), std::ref(udpRing));
        streaming = true;
        auto& tAcq = workers.acquisitionThread;
        std::fprintf(stderr, "[RT] acquisition: %s\n", plat::makeRealtime(tAcq, o.rtPrio, o.cpu).c_str());
        if (o.squareWave())
            std::fprintf(stderr, "[AO] MXP B AO%d (pin %d): %g Hz square wave %.3f V / %.3f V, switched on the analog sample grid; 0 V on exit\n",
                         o.aoChannel, 2 + 2 * o.aoChannel, o.aoHz, o.aoLowV, o.aoHighV);
        // Lives for the whole process: the detached command thread may still be in fgets at exit.
        static play::Control playControl;
        play::Control* pb = o.playback ? &playControl : nullptr;
        if (pb) {
            std::fprintf(stderr, "[PLAYBACK] MXP B AO%d (pin %d): safe %.3f V (idle, abort, link loss), limits %.3f..%.3f V, "
                         "watchdog %u ms; commands on stdin\n", o.aoChannel, 2 + 2 * o.aoChannel, o.aoSafeV, o.aoMinV, o.aoMaxV, o.watchdogMs);
            pb->lastLineNs = steadyNs(Clock::now());
        }
        if (o.analog()) {
            workers.analogThread = std::thread(sampleAnalog, std::ref(*bus), std::cref(o), std::ref(sh), std::ref(aiDiskRing),
                                               std::ref(aiUdpRing), pb);
            // One level above acquisition: its short register reads keep the sample grid even.
            std::fprintf(stderr, "[RT] analog input MXP B mask 0x%X at %.0f Hz: %s\n", o.aiMask, o.aiHz,
                         plat::makeRealtime(workers.analogThread, o.rtPrio > 0 ? std::min(o.rtPrio + 1, 98) : 0, -1).c_str());
        }
        if (pb) std::thread(commandLoop, std::cref(o), std::ref(*pb)).detach();
        auto report = [&] { // real-time thread -> PC messages, printed from this (non-real-time) thread
            play::Msg m;
            while (pb && pb->messages.pop(&m, 1)) std::fprintf(stderr, "[PLAY] %s\n", m.text);
        };
        std::fprintf(stderr, "[CAPTURE] %s -> %s%s%s\n", partPath.c_str(), finalPath.c_str(),
                     udpOn ? "; UDP " : "", udpOn ? (o.udpHost + ":" + std::to_string(o.udpPort)).c_str() : "");

        // Monitor: once per second, rates over the last interval.
        uint64_t lastImu = 0, lastMag = 0, lastPk = 0, lastAi = 0; double lastCpu = plat::threadCpuSeconds(tAcq);
        auto lastT = Clock::now(); const auto start = lastT;
        while (!sh.acqDone) {
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            report();
            const auto now = Clock::now();
            if (!o.continuous && std::chrono::duration<double>(now - start).count() >= o.durationS) icm::stopRequested = true;
            const double dt = std::chrono::duration<double>(now - lastT).count();
            if (dt < 1.0) continue;
            const uint64_t imu = sh.imu, mag = sh.mag, pk = sh.udpPackets; const double cpu = plat::threadCpuSeconds(tAcq);
            char cpuText[32] = "n/a";
            if (cpu >= 0 && lastCpu >= 0) std::snprintf(cpuText, sizeof cpuText, "%.0f%%", (cpu - lastCpu) / dt * 100);
            std::fprintf(stderr, "[STATUS] t=%.0fs imu=%.1fHz mag=%.1fHz mag_skip=%llu mag_timeout=%llu fifo_peak=%uB late=%llu ovf=%llu resync=%llu nack=%llu "
                "wake_late_max=%.1fms poll_max=%.2fms disk_q=%zu disk=%.1fMB disk_drop=%llu udp=%.0fpk/s udp_drop=%llu udp_err=%llu acq_cpu=%s ai=%.1fHz ai_gap=%llu ao_edges=%llu\n",
                std::chrono::duration<double>(now - start).count(), (imu - lastImu) / dt, (mag - lastMag) / dt,
                (unsigned long long)sh.magSkips, (unsigned long long)sh.magTimeouts,
                sh.fifoPeak.load(), (unsigned long long)sh.late, (unsigned long long)sh.overflows, (unsigned long long)sh.resyncs,
                (unsigned long long)sh.nacks, sh.maxWakeLateUs / 1000.0, sh.maxPollUs / 1000.0, diskRing.size(),
                sh.diskBytes / 1e6, (unsigned long long)sh.diskDrops, (pk - lastPk) / dt,
                (unsigned long long)sh.udpDrops, (unsigned long long)sh.udpErrors, cpuText,
                (sh.ai - lastAi) / dt, (unsigned long long)sh.aiGaps, (unsigned long long)sh.aoEdges);
            lastAi = sh.ai; lastImu = imu; lastMag = mag; lastPk = pk; lastCpu = cpu; lastT = now;
        }
        workers.join();
        report(); // final END/ABORTED lines posted while the analog thread stopped
        streaming = false;
        stage = "8 cleanup";
    } catch (const std::exception& e) {
        streaming = false; // Workers has joined before this handler
        sh.fail(std::string(stage) + ": " + e.what());
    }

    bool fileOk = file.sync();
#ifdef ICM_STREAM_MOCK
    const char* finalFault = std::getenv("ICM_STREAM_FAIL");
    if (finalFault && std::strcmp(finalFault, "final-sync") == 0) fileOk = false;
#endif
    fileOk = file.close() && fileOk;
    const bool keep = headerWritten && sh.imu.load() + sh.mag.load() > 0;
    bool finalized = false;
    if (keep && fileOk && sh.failed().empty() && sh.diskDrops == 0) {
        finalized = plat::renameFile(partPath, finalPath);
        if (finalized) plat::syncDir(o.outDir); else fileOk = false;
    } else if (!keep) std::remove(partPath.c_str());
    if (udpOn) udp.close();
    if (!streaming) {
        try { if (stage == std::string("8 cleanup")) dev.shutdown(); } catch (const std::exception& e) { std::fprintf(stderr, "[WARN] sensor shutdown: %s\n", e.what()); }
        try { bus->close(); } catch (const std::exception& e) { std::fprintf(stderr, "[FAIL] FPGA cleanup: %s\n", e.what()); }
    }
    std::fprintf(stderr, "[SUMMARY] imu=%llu mag=%llu mag_skips=%llu mag_timeouts=%llu overflows=%llu resyncs=%llu late_polls=%llu fifo_peak=%uB disk_drops=%llu udp_packets=%llu udp_drops=%llu ai=%llu ai_gaps=%llu\n",
                 (unsigned long long)sh.imu, (unsigned long long)sh.mag, (unsigned long long)sh.magSkips,
                 (unsigned long long)sh.magTimeouts, (unsigned long long)sh.overflows,
                 (unsigned long long)sh.resyncs, (unsigned long long)sh.late, sh.fifoPeak.load(),
                 (unsigned long long)sh.diskDrops, (unsigned long long)sh.udpPackets, (unsigned long long)sh.udpDrops,
                 (unsigned long long)sh.ai, (unsigned long long)sh.aiGaps);
    if (keep) std::fprintf(stderr, "[FILE] %s %s\n", finalized ? finalPath.c_str() : partPath.c_str(), finalized ? "closed and synced" : "PARTIAL recording; inspect diagnostics");
    const std::string failure = sh.failed();
    if (!failure.empty()) {
        const bool interrupted = failure.find("interrupted") != std::string::npos;
        std::fprintf(stderr, "[%s] %s\n", interrupted ? "STOPPED" : "FAIL", failure.c_str());
        return interrupted ? 130 : 1;
    }
    if (!fileOk || sh.diskDrops != 0) return 1;
    std::fprintf(stderr, "[COMPLETE] capture finished\n");
    return 0;
}
