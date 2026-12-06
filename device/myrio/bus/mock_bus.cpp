#include "bus.h"
#include <cstdlib>
#include <string>
#include <stdexcept>
#include <cstdio>
#include <cstring>
#include <chrono>
#include <deque>
#include <cmath>

namespace {
class MockBus : public Bus {
    uint8_t regs[4][128] = {}, magnetic[256] = {};
    uint8_t bank = 0, address = 0;
    bool selected = false, first = false, reading = false, opened = false;
    std::string fault;
    int samples = 0, bursts = 0, readyReads = 0;
    bool enabledReset = false;
    unsigned slowPolls = 0; uint8_t slowStatus = 0, slowDi = 0;
    // ---- icm20948_stream emulation: active only while USER_CTRL.FIFO_EN is set ----
    typedef std::chrono::steady_clock Clock;
    const Clock::time_point created = Clock::now();
    std::deque<uint8_t> fifo;
    Clock::time_point fifoStart;
    uint64_t framesMade = 0, globalFrame = 0;
    unsigned latchedCount = 0;
    bool fifoOverflow = false, overflowInjected = false, misalignInjected = false, fast = false;
    // AK09916 continuous 100 Hz model for the DRDY-gated stream reader:
    // conversion k completes at k*10 ms; SLV0 reads ST1 (passive), SLV1 (bank3
    // 0x09 bit7) reads HXL..ST2 and consumes the pending conversion.
    long consumedK = -1, skipK = -1, consumedCount = 0;
    uint8_t magData[8] = {};
    bool streamFifo() const { return (regs[0][3] & 0x40) && regs[0][0x67]; }
    uint8_t magSt1() {
        const long k = long(std::chrono::duration<double>(Clock::now() - created).count() * 100);
        if (consumedK < 0) consumedK = k - 1;
        if (fault == "mag_skip" && skipK < 0 && consumedCount >= 50) skipK = consumedK + 1; // host "misses" one conversion
        const bool pending = k > consumedK && k != skipK;
        const uint8_t st1 = pending ? uint8_t(1 | (k > consumedK + 1 ? 2 : 0)) : 0; // DRDY | DOR
        if (pending && (regs[3][9] & 0x80)) {
            // Data encodes the conversion index (mz) so tests can prove none is lost.
            const int mv[] = {100 + int(k % 7), -200, int(k % 1000)};
            for (int i = 0; i < 3; ++i) { magData[2*i] = uint8_t(mv[i] & 0xff); magData[2*i+1] = uint8_t((mv[i] & 0xffff) >> 8); }
            magData[6] = 0; magData[7] = 0;
            consumedK = k; ++consumedCount;
        }
        return st1;
    }
    void restartFifo() { fifo.clear(); fifoOverflow = false; fifoStart = Clock::now(); framesMade = 0; }
    void pushFrame() {
        if (fifoOverflow) return; // snapshot mode: stop writing once full
        if (fifo.size() + 14 > 1024) { fifoOverflow = true; return; } // hardware showed > 602 B
        const uint64_t k = globalFrame++;
        // Accel/gyro constants as the v13 mock; gz is a frame counter so tests
        // can prove no sample is lost or duplicated. Temperature ~25 C.
        const int values[] = {16384, -8192, 4096, 131, -262, int(k % 20000) - 10000, 1335};
        size_t first = fifo.size();
        for (int v : values) { fifo.push_back(uint8_t((v & 0xffff) >> 8)); fifo.push_back(uint8_t(v & 0xff)); }
        if (fault == "fifo_misalign" && !misalignInjected && k == 400) { misalignInjected = true; fifo.erase(fifo.begin() + long(first)); }
    }
    void pump() {
        const double odr = 1125.0 / (1 + regs[2][0]);
        const uint64_t due = uint64_t(std::chrono::duration<double>(Clock::now() - fifoStart).count() * odr);
        while (framesMade < due) {
            ++framesMade;
            if (fault == "fifo_overflow" && !overflowInjected && globalFrame == 300) {
                overflowInjected = true; // host "stalled": FIFO fills completely
                while (!fifoOverflow) pushFrame();
            }
            pushFrame();
        }
    }
    void require(bool ok, const char* text) { if (!ok) throw std::runtime_error(text); }
    void reset() {
        std::memset(regs, 0, sizeof regs); bank = 0;
        regs[0][0] = fault == "identity" ? 0xff : 0xea;
        regs[0][6] = 0x41;
        // Big endian: +1g, -0.5g, +0.25g; +1,-2,+3 degrees/s.
        const int values[] = {16384, -8192, 4096, 131, -262, 393};
        for (int i = 0; i < 6; ++i) {
            regs[0][0x2d+2*i] = (values[i] & 0xffff) >> 8;
            regs[0][0x2e + 2*i] = values[i] & 0xff;
        }
        magnetic[0] = 0x48; magnetic[1] = fault == "mag_identity" ? 0 : 9;
        // Little endian: +100, -200, +300 raw -> +15,-30,+45uT.
        const int mv[] = {100, -200, 300};
        for (int i = 0; i < 3; ++i) {
            magnetic[0x11+2*i] = mv[i] & 0xff;
            magnetic[0x12+2*i] = (mv[i] & 0xffff) >> 8;
        }
    }
    void aux() {
        require((regs[0][3] & 0x30) == 0x30 && regs[3][1] == 0x17, "mock: auxiliary master not configured");
        // A stale DONE would let the host accept DI before this transaction ends.
        require(!(regs[0][0x17] & 0x40), "mock: SLV4 started with unconsumed DONE");
        if (fault == "mag_timeout" || (fault == "mag_recover" && !enabledReset) ||
            (fault == "requires_cycled" && regs[0][5] != 0x40)) return;
        regs[0][0x17] = fault == "mag_nack" ? 0x50 : 0x40;
        if (fault == "slv4_slow") { slowStatus = regs[0][0x17]; slowPolls = 2; regs[0][0x17] = 0; }
        uint8_t reg = regs[3][0x14];
        require((regs[3][0x13] & 0x7f) == 0x0c, "mock: wrong AK09916 address");
        if (regs[3][0x13] & 0x80) {
            if(reg>=0x11 && reg<=0x18) require(!(regs[3][5]&0x80), "mock: magnetic data read with automatic reader active");
            if(reg==0x10) ++readyReads;
            regs[3][0x17] = ((fault=="stale_ready" || (fault=="stale_after_preflight" && readyReads>1)) && reg==0x10) ? 0 : magnetic[reg];
            if (reg == 0x18) magnetic[0x10] = 0;
        } else {
            if (reg == 0x31 && regs[3][0x16] == 1)
                require(!(regs[3][5]&0x80), "mock: direct single shot while automatic reader enabled");
            magnetic[reg] = regs[3][0x16];
            if (reg == 0x32) magnetic[reg] = 0;
            if (reg == 0x31 && (magnetic[reg] == 1 || magnetic[reg] == 8)) {
                magnetic[0x10] = fault == "mag_not_ready" ? 0 : 1;
                magnetic[0x18] = fault == "overflow" ? 8 : 0;
            }
        }
        regs[3][0x15] = 0;
        // Delayed completion: DI holds garbage until DONE becomes visible.
        if (slowPolls) { slowDi = regs[3][0x17]; regs[3][0x17] = 0xEE; }
    }
public:
    MockBus() : fault(std::getenv("ICM_MOCK_FAIL") ? std::getenv("ICM_MOCK_FAIL") : "") { reset(); }
    void open() override { if (fault == "open") throw std::runtime_error("mock FPGA open failure"); opened = true; }
    void configure() override { require(opened, "mock not open"); }
    void select(bool active) override {
        if (active) require(!selected, "mock CS already asserted");
        selected = active; first = active;
    }
    uint8_t transfer(uint8_t v) override {
        require(opened && selected, "mock SPI without active CS/session");
        if (fault == "spi") throw std::runtime_error("mock SPI busy timeout");
        if (first) { address = v & 0x7f; reading = v & 0x80; first = false; return 0; }
        uint8_t reg = address;
        if (!(bank == 0 && reg == 0x72)) ++address; // FIFO_R_W does not auto-increment
        require(reg < 128, "mock SPI address overflow");
        if (reading && bank == 0 && streamFifo()) {
            pump();
            if (reg == 0x72) { if (fifo.empty()) return 0; uint8_t b = fifo.front(); fifo.pop_front(); return b; }
            if (reg == 0x70) { latchedCount = unsigned(fifo.size()); return uint8_t((latchedCount >> 8) & 0x1f); }
            if (reg == 0x71) return uint8_t(latchedCount & 0xff);
            if (reg == 0x1b) return fifoOverflow ? 0x1f : 0;
            if (reg == 0x17 && fault == "stream_nack") return 1;
            if (reg >= 0x3b && reg <= 0x43 && regs[3][5] == 0x81 && regs[3][4] == 0x10) {
                require(regs[3][8] == 0x11 && regs[3][7] == 0x8c, "mock: SLV1 not configured for HXL..ST2");
                return reg == 0x3b ? magSt1() : magData[reg - 0x3c];
            }
        }
        if (reading) {
            if(bank==0 && reg==0x3b && regs[3][5]==0x81) {
                magnetic[0x10]=fault=="mag_not_ready" ? 0 : 1;
                if(fault=="slv0_nack") regs[0][0x17]=1;
                return magnetic[0x10];
            }
            if (bank == 0 && reg == 0x17 && slowPolls && --slowPolls == 0) {
                regs[0][0x17] = slowStatus; regs[3][0x17] = slowDi;
                return 0; // This poll still misses DONE; the next one sees it.
            }
            if (bank == 0 && reg == 0x1a) return fault == "not_ready" ? 0 : 1;
            if (bank == 0 && reg == 0x2d) {
                if (regs[3][5] & 0x80) {
                    const unsigned length=regs[3][5]&15;
                    require(regs[3][3] == 0x8c && regs[3][4] == 0x10 &&
                            (length==1 || length==8 || length==9) && magnetic[0x31] == 8,
                            "mock: invalid automatic read configuration");
                    ++bursts;
                    for (unsigned i = 0; i < length; ++i) regs[0][0x3b+i] = magnetic[0x10+i];
                    if (fault == "mag_delayed" && bursts % 3 != 0) regs[0][0x3b] = 0;
                    if (fault == "slv0_nack") regs[0][0x17] = 1;
                }
                if (fault == "midstream" && ++samples >= 5) throw std::runtime_error("mock midstream transfer failure");
            }
            uint8_t result = regs[bank][reg];
            if (bank == 0 && reg == 0x17) regs[bank][reg] = 0;
            return result;
        }
        if (reg == 0x7f) { bank = (v >> 4) & 3; return 0; }
        if (bank == 0 && reg == 6 && v == 0x80) { reset(); return 0; }
        // Regression scenario: USER_CTRL writes do not latch while asleep.
        // This is a simulated failure condition, not a claim about all silicon.
        if (bank == 0 && reg == 3 && (regs[0][6] & 0x40)) return 0;
        if (fault == "wake" && bank == 0 && reg == 6) return 0;
        if (fault == "user_ctrl" && bank == 0 && reg == 3) return 0;
        if (bank == 0 && reg == 0x68 && v) restartFifo();
        if (bank == 0 && reg == 3 && (v & 0x40) && !(regs[0][3] & 0x40)) restartFifo();
        if (!(fault == "readback" && bank == 2 && reg == 1)) regs[bank][reg] = v;
        if (bank == 0 && reg == 3 && (v & 2) && fault != "master_reset") regs[0][3] = v & ~2;
        if (bank == 0 && reg == 3 && v == 0x32) enabledReset = true;
        if (bank == 3 && reg == 0x15 && v == 0x80) aux();
        return 0;
    }
    double setClockKHz(double khz) override { fast = khz > 100; return khz; }
    // Simulated function generator on MXP B: AI0 10 Hz square 0/5 V (first half
    // of each period high), AI1 2.5 V DC, AI2 1 Hz square, AI3 0 V. Pure function
    // of time: safe to call from the analog thread.
    // Once AO0 has been written, AI0 follows it (pin 2 jumpered to pin 3), so the
    // loopback test can be exercised; otherwise AI0 is the simulated generator.
    uint16_t aoB[2] = {0, 0}; bool aoWritten = false;
    void writeAnalogOutB(unsigned channel, uint16_t counts) override {
        require(channel <= 1, "mock: MXP B AO channel must be 0..1");
        aoB[channel] = counts > 4095 ? 4095 : counts; aoWritten = true;
    }
    uint16_t readAnalogB(unsigned channel) override {
        require(channel <= 3, "mock: MXP B channel must be 0..3");
        const double t = std::chrono::duration<double>(Clock::now() - created).count();
        if (channel == 0 && aoWritten) return aoB[0];
        switch (channel) {
            case 0: return std::fmod(t, 0.1) < 0.05 ? 4095 : 0;
            case 1: return 2048;
            case 2: return std::fmod(t, 1.0) < 0.5 ? 4095 : 0;
            default: return 0;
        }
    }
    uint16_t transfer16(uint16_t v) override {
        const uint16_t r = Bus::transfer16(v);
        return fault == "spi_fast_corrupt" && fast ? uint16_t(r ^ 0x0004) : r; // marginal wiring at speed
    }
    void close() override {
        if (opened) {
            require(!selected, "mock CS left asserted on failure"); opened = false;
            std::fprintf(stderr, "[MOCK] CS released; session closed\n");
        }
    }
};
}
std::unique_ptr<Bus> makeBus() { return std::unique_ptr<Bus>(new MockBus); }
