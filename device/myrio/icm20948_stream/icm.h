#pragma once
// ICM-20948 driver for high-rate FIFO streaming over the myRIO FPGA SPI.
// Startup (reset, wake, auxiliary master, AK09916 identity/reset) follows the
// sequence proven by examples/icm20948_test v13. Capture differs: accel+gyro+temp
// go through the on-chip FIFO, so host scheduling jitter no longer loses samples.
#include "../bus/bus.h"
#include <atomic>
#include <chrono>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace icm {
using Clock = std::chrono::steady_clock;
extern std::atomic<bool> stopRequested;

inline std::string hex(uint8_t v) { char b[8]; std::snprintf(b, sizeof b, "0x%02X", v); return b; }
inline void delayMs(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

// One FIFO frame: ACCEL_X..Z, GYRO_X..Z, TEMP; big-endian int16 each.
const unsigned FRAME = 14;
// Planning budget for poll sizing / "late" reporting only. The real FIFO is
// larger: hardware (2026-11-13) reported counts of 560-602 bytes. Overflow is
// decided solely by INT_STATUS_2, and every whole frame present is read.
const unsigned FIFO_CAPACITY = 512;
const unsigned FIFO_COUNT_MAX = 8191; // FIFO_COUNTH[4:0]:FIFO_COUNTL, 13 bits
const unsigned FIFO_CHUNK = 504;      // bytes per SPI transaction when draining (36 frames)
const double TEMP_LSB_PER_C = 333.87, TEMP_OFFSET_C = 21.0;
const double MAG_UT_PER_LSB = 0.15;

struct Config {
    unsigned odrDiv = 0;      // FIFO frame rate 1125/(1+div) Hz
    unsigned accelFsG = 8;    // 2,4,8,16
    unsigned gyroFsDps = 1000; // 250,500,1000,2000
    bool auxCycled = false;
    // The datasheet gives gyro 1.1 kHz, accel 1.125 kHz. Hardware (2026-11-06,
    // div 0) measured 1124-1131 Hz FIFO frames, so 1125 is the nominal rate.
    double gyroOdrHz() const { return 1125.0 / (1 + odrDiv); }
    double accelLsbPerG() const { return 32768.0 / accelFsG; }
    double gyroLsbPerDps() const { return 32768.0 / gyroFsDps; }
};

inline uint8_t fsBits(unsigned value, const unsigned* table) {
    for (uint8_t i = 0; i < 4; ++i) if (table[i] == value) return i;
    throw std::runtime_error("unsupported full-scale value " + std::to_string(value));
}

class Device {
    Bus& bus;
    int currentBank = -1;
    std::vector<uint8_t> tx, rx; // Preallocated: no heap allocation inside capture.
public:
    explicit Device(Bus& b) : bus(b), tx(FIFO_CAPACITY + 64), rx(FIFO_CAPACITY + 64) {}

    // Address byte + n data bytes, CS held low. Bytes are packed two per 16-bit
    // frame; an odd final byte uses one 8-bit frame. Never pads: an extra byte
    // would consume FIFO data on reads or write the next register on writes.
    void transaction(uint8_t address, uint8_t* data, size_t n, bool reading) {
        const size_t total = n + 1;
        if (total > tx.size()) throw std::runtime_error("SPI transaction too long");
        tx[0] = uint8_t(address | (reading ? 0x80 : 0));
        for (size_t i = 0; i < n; ++i) tx[i + 1] = reading ? 0 : data[i];
        bus.select(true);
        try {
            size_t i = 0;
            for (; i + 1 < total; i += 2) {
                const uint16_t r = bus.transfer16(uint16_t((tx[i] << 8) | tx[i + 1]));
                rx[i] = uint8_t(r >> 8); rx[i + 1] = uint8_t(r & 0xff);
            }
            if (i < total) rx[i] = bus.transfer(tx[i]);
            bus.select(false);
        } catch (...) { try { bus.select(false); } catch (...) {} throw; }
        if (reading) for (size_t i = 0; i < n; ++i) data[i] = rx[i + 1];
    }
    void bank(uint8_t b) {
        if (currentBank == b) return;
        uint8_t v = uint8_t(b << 4); transaction(0x7f, &v, 1, false); currentBank = b;
    }
    void forgetBank() { currentBank = -1; }
    uint8_t read(uint8_t b, uint8_t reg) { bank(b); uint8_t v = 0; transaction(reg, &v, 1, true); return v; }
    void readBlock(uint8_t b, uint8_t reg, uint8_t* out, size_t n) { bank(b); transaction(reg, out, n, true); }
    void write(uint8_t b, uint8_t reg, uint8_t v) { bank(b); transaction(reg, &v, 1, false); }
    void expect(uint8_t b, uint8_t reg, uint8_t value) {
        const uint8_t actual = read(b, reg);
        if (actual != value) throw std::runtime_error("bank " + std::to_string(b) + " register " + hex(reg) +
            " expected " + hex(value) + ", got " + hex(actual));
    }
    void verified(uint8_t b, uint8_t reg, uint8_t v) { write(b, reg, v); expect(b, reg, v); }
    void wait(uint8_t b, uint8_t reg, uint8_t mask, uint8_t expected, const char* what) {
        const auto end = Clock::now() + std::chrono::milliseconds(500);
        do {
            if (stopRequested) throw std::runtime_error("interrupted");
            if ((read(b, reg) & mask) == expected) return;
            delayMs(1);
        } while (Clock::now() < end);
        throw std::runtime_error(std::string(what) + " timeout");
    }

    // ---- Startup (v13 sequence) ----
    void identity() { write(0, 0x03, 0x10); expect(0, 0x00, 0xea); }

    // Repeated WHO_AM_I reads plus write/readback patterns at the active clock.
    // Run after reset/wake. A mismatch can indicate state, bank selection or transfer errors.
    void integrityCheck(unsigned reads) {
        for (unsigned i = 0; i < reads; ++i) {
            const uint8_t v = read(0, 0x00);
            if (v != 0xea) throw std::runtime_error("SPI integrity: WHO_AM_I read " + std::to_string(i) +
                " returned " + hex(v) + "; lower --spi-khz");
        }
        const uint8_t patterns[] = {0x55, 0xAA, 0xFF, 0x00, 0x5A, 0xA5, 0x01, 0x80};
        for (uint8_t p : patterns) {
            write(2, 0x00, p); // GYRO_SMPLRT_DIV is rewritten later in configureStream().
            const uint8_t v = read(2, 0x00);
            if (v != p) throw std::runtime_error("SPI integrity: bank 2 GYRO_SMPLRT_DIV (0x00): write " + hex(p) + " read back " + hex(v) + "; check state/bank/transfer; speed alone is not established as the cause");
        }
        uint8_t block[14];
        for (unsigned i = 0; i < 50; ++i) readBlock(0, 0x2d, block, sizeof block); // exercises 16+8-bit packing
        expect(0, 0x00, 0xea);
    }

    void initialize() {
        write(0, 0x06, 0x80); currentBank = -1; delayMs(100);
        wait(0, 0x06, 0x80, 0, "sensor reset");
        expect(0, 0, 0xea);
        write(0, 0x06, 0x01); delayMs(100); expect(0, 0x06, 0x01); // wake, auto clock
        write(0, 0x03, 0x10); delayMs(10); expect(0, 0x03, 0x10);  // SPI only
        verified(0, 0x07, 0x00); // accel + gyro axes on
        verified(0, 0x05, 0x00); // no low-power cycling
        verified(2, 0x00, 0);
        verified(2, 0x01, 0x19);
        verified(2, 0x10, 0); verified(2, 0x11, 0);
        verified(2, 0x14, 0x19);
        delayMs(100);
    }

    // Fully verified SLV4 single-register access (v13 legacy path; startup only).
    uint8_t mag(uint8_t reg, bool reading = true, uint8_t value = 0) {
        read(0, 0x17); // clear old DONE/NACK
        verified(3, 0x13, reading ? 0x8c : 0x0c);
        verified(3, 0x14, reg);
        if (!reading) write(3, 0x16, value);
        write(3, 0x15, 0x80);
        const auto end = Clock::now() + std::chrono::milliseconds(100);
        do {
            const uint8_t s = read(0, 0x17);
            if (s & 0x30) throw std::runtime_error("magnetometer auxiliary I2C NACK/arbitration error: " + hex(s));
            if (s & 0x40) return reading ? read(3, 0x17) : 0;
            if (stopRequested) throw std::runtime_error("interrupted");
            delayMs(1);
        } while (Clock::now() < end);
        throw std::runtime_error("magnetometer auxiliary I2C transaction timeout");
    }

    void initializeMag(bool cycled) {
        verified(0, 0x0f, 0);    // bypass off
        verified(0, 0x03, 0x10); // master off before reset
        verified(0, 0x05, cycled ? 0x40 : 0x00);
        write(0, 0x03, 0x12); delayMs(100);
        wait(0, 0x03, 2, 0, "auxiliary master reset");
        verified(3, 0x00, 0);
        verified(3, 0x02, 0);
        verified(3, 0x01, 0x17); // ~345.6 kHz auxiliary I2C
        verified(0, 0x03, 0x30); delayMs(100); expect(0, 0x03, 0x30);
        uint8_t id1 = 0, id2 = 0;
        for (int attempt = 1; attempt <= 3; ++attempt) {
            try { id1 = mag(0); id2 = mag(1); break; }
            catch (const std::runtime_error& e) {
                const std::string reason = e.what();
                if (attempt == 3 || reason.find("magnetometer auxiliary I2C") != 0) throw;
                std::fprintf(stderr, "[RETRY] %s; reset enabled auxiliary master\n", e.what());
                write(0, 0x03, 0x32); delayMs(10);
                wait(0, 0x03, 2, 0, "enabled auxiliary master reset");
                expect(0, 0x03, 0x30);
                verified(3, 0x01, 0x17); delayMs(10);
            }
        }
        if (id1 != 0x48 || id2 != 0x09)
            throw std::runtime_error("AK09916 expected 0x48/0x09, got " + hex(id1) + "/" + hex(id2));
        mag(0x32, false, 1); delayMs(100);
        if (mag(0x32) & 1) throw std::runtime_error("magnetometer reset did not clear");
        mag(0x31, false, 0); delayMs(1);
        mag(0x31, false, 8); // continuous 100 Hz
        if (mag(0x31) != 8) throw std::runtime_error("magnetometer continuous mode readback failed");
    }

    // ---- Streaming configuration ----
    void configureStream(const Config& c) {
        static const unsigned accelTable[] = {2, 4, 8, 16}, gyroTable[] = {250, 500, 1000, 2000};
        if (c.odrDiv > 255) throw std::runtime_error("odr divider must be 0..255");
        const uint8_t afs = fsBits(c.accelFsG, accelTable), gfs = fsBits(c.gyroFsDps, gyroTable);
        verified(3, 0x05, 0); delayMs(20);           // SLV0 off while reconfiguring
        verified(0, 0x03, 0x30);                      // FIFO off, master on, SPI only
        verified(0, 0x66, 0x00); verified(0, 0x67, 0x00);
        verified(2, 0x09, 0x01);                      // ODR_ALIGN_EN: align accel/gyro start
        verified(2, 0x00, uint8_t(c.odrDiv));         // GYRO_SMPLRT_DIV
        // DLPF config 0 (gyro ~197 Hz, accel ~246 Hz 3 dB): anti-aliasing below
        // the 550 Hz Nyquist of 1.1 kHz sampling. FCHOICE=1 enables DLPF + divider.
        verified(2, 0x01, uint8_t((0 << 3) | (gfs << 1) | 1));
        verified(2, 0x10, 0); verified(2, 0x11, uint8_t(c.odrDiv)); // ACCEL_SMPLRT_DIV
        verified(2, 0x14, uint8_t((0 << 3) | (afs << 1) | 1));
        // Magnetometer, every conversion exactly once (hardware 2026-11-13: blind
        // ST1..ST2 reads at ~1125/s lost ~22% of conversions, ST1.DOR=1, because
        // a conversion finishing during AK09916 data protection is discarded).
        //  SLV0: ST1 only -> EXT_00, every aux cycle. Per the AK09916 datasheet,
        //        protection starts only when HXL..TMPS or ST2 is read, so this is passive.
        //  SLV1: HXL..ST2 (8 bytes) -> EXT_01..08. Disabled; the host enables it
        //        only after seeing DRDY, so data reads happen right after a
        //        conversion and finish milliseconds before the next one.
        // DELAY_ES_SHADOW publishes the shadow only after a complete aux cycle.
        verified(3, 0x15, 0);    // I2C_MST_DLY = 0 (no slave delays)
        verified(3, 0x02, 0x80);
        verified(3, 0x07, 0x8c); verified(3, 0x08, 0x11); verified(3, 0x09, 0x08);
        verified(3, 0x03, 0x8c); verified(3, 0x04, 0x10); verified(3, 0x05, 0x81);
        // FIFO: accel + gyro XYZ + temperature (14-byte frames). Snapshot mode:
        // when full, new data is dropped instead of overwriting (and misaligning)
        // older frames; overflow is detected and handled as a logged gap.
        verified(0, 0x67, 0x1f);
        write(0, 0x69, 0x1f);
        delayMs(50); // DLPF settling; this data is discarded by the reset below
        fifoReset();
    }

    void fifoReset() {
        write(0, 0x03, 0x30); // FIFO_EN off
        write(0, 0x68, 0x1f); write(0, 0x68, 0x00);
        read(0, 0x1b);        // clear latched overflow status
        verified(0, 0x03, 0x70); // FIFO_EN | I2C_MST_EN | I2C_IF_DIS
    }
    unsigned fifoCount() { uint8_t c[2]; readBlock(0, 0x70, c, 2); return unsigned((c[0] & 0x1f) << 8) | c[1]; }
    uint8_t intStatus2() { return read(0, 0x1b); }          // FIFO_OVERFLOW_INT[4:0], clear on read
    uint8_t masterStatus() { return read(0, 0x17); }        // bit0 SLV0_NACK, bit1 SLV1_NACK
    void magDataRead(bool on) { write(3, 0x09, on ? 0x88 : 0x08); } // SLV1 enable, 8 bytes
    // FIFO_R_W does not auto-increment; consecutive transactions continue the
    // same byte stream, so large backlogs are drained in bounded chunks.
    void readFifo(uint8_t* out, size_t n) {
        for (size_t done = 0; done < n; done += FIFO_CHUNK)
            readBlock(0, 0x72, out + done, std::min<size_t>(FIFO_CHUNK, n - done));
    }
    void readMagShadow(uint8_t* out9) { readBlock(0, 0x3b, out9, 9); }

    void shutdown() {
        // Leave the sensor quiet: FIFO and auxiliary reads off, magnetometer powered down.
        write(0, 0x03, 0x30);
        verified(3, 0x05, 0); verified(3, 0x09, 0); delayMs(20);
        mag(0x31, false, 0);
    }
};
} // namespace icm
