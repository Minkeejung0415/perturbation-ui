#include "bus.h"
#include "spi_completion.h"
#include "MyRio.h"
#include <chrono>
#include <cmath>
#include <thread>
#include <stdexcept>
#include <string>

namespace {
void check(NiFpga_Status s) {
    if (s != 0) throw std::runtime_error("NiFpga status " + std::to_string(s));
}
// SPI.x.CNFG: FLEN = frame length - 1 in bits [7:4]; DORD/CPOL/CPHA = 0 (mode 0, MSB first).
const uint16_t CNFG_8BIT = 0x70, CNFG_16BIT = 0xF0;
class FpgaBus : public Bus {
    NiFpga_Session session = 0;
    bool initialized = false, opened = false, configured = false, aoUsed = false;
    uint8_t originalSelect = 0, originalDir = 0, originalOut = 0;
    uint8_t out = 0;          // Shadow of DIOA_70OUT; this program has exclusive access.
    uint16_t cnfg = CNFG_8BIT; // Frame length currently programmed.
    uint8_t get8(uint32_t reg) { uint8_t v; check(NiFpga_ReadU8(session, reg, &v)); return v; }
    void put8(uint32_t reg, uint8_t v) { check(NiFpga_WriteU8(session, reg, v)); }
    void idle() {
        const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(100);
        while (get8(SPIASTAT) & 1) {
            if (std::chrono::steady_clock::now() >= end) throw std::runtime_error("SPI busy timeout");
        }
    }
    // Frame length may only change while idle; every frame below waits for completion.
    void frame(uint16_t want) {
        if (cnfg != want) { check(NiFpga_WriteU16(session, SPIACNFG, want)); cnfg = want; }
    }
    uint16_t shift(uint16_t v) {
        check(NiFpga_WriteU16(session, SPIADATO, v));
        check(NiFpga_WriteBool(session, SPIAGO, NiFpga_True));
        const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(100);
        awaitSpiCompletion(
            [&]() { NiFpga_Bool go; check(NiFpga_ReadBool(session, SPIAGO, &go)); return go != 0; },
            [&]() { return (get8(SPIASTAT) & 1) != 0; },
            [&]() { return std::chrono::steady_clock::now() >= end; });
        uint16_t result; check(NiFpga_ReadU16(session, SPIADATI, &result));
        return result;
    }
public:
    ~FpgaBus() { try { close(); } catch (...) {} }
    void open() override {
        check(NiFpga_Initialize()); initialized = true;
        check(NiFpga_Open("/var/local/natinst/bitfiles/" MyRio_Bitfile,
              MyRio_Signature, "RIO0", NiFpga_OpenAttribute_NoRun, &session));
        opened = true;
        check(NiFpga_Reset(session)); check(NiFpga_Run(session, 0));
        const auto end = std::chrono::steady_clock::now() + std::chrono::seconds(5);
        for (;;) {
            NiFpga_Bool ready; check(NiFpga_ReadBool(session, SYSRDY, &ready));
            if (ready) break;
            if (std::chrono::steady_clock::now() >= end) throw std::runtime_error("FPGA ready timeout");
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
    }
    void configure() override {
        originalSelect = get8(SYSSELECTA); originalDir = get8(DIOA_70DIR);
        originalOut = get8(DIOA_70OUT); configured = true;
        // Set CS high BEFORE making DIO0 an output.
        out = originalOut | 1;
        put8(DIOA_70OUT, out); put8(DIOA_70DIR, originalDir | 1);
        check(NiFpga_WriteU16(session, SPIACNFG, CNFG_8BIT)); cnfg = CNFG_8BIT; // 8 bits, MSB, mode 0
        check(NiFpga_WriteU16(session, SPIACNT, 199)); // 40MHz / (2 * 200) = 100kHz
        put8(SYSSELECTA, originalSelect | 3); // full-duplex SPI on DIO5..7
        idle();
    }
    double setClockKHz(double khz) override {
        // Personality reference: f = 40 MHz / (2 * (CNT + 1)), CS bits = 0, max 4 MHz.
        if (!(khz >= 1 && khz <= 4000)) throw std::runtime_error("SPI clock must be 1..4000 kHz");
        const long cnt = std::lround(20000.0 / khz) - 1;
        if (cnt < 4 || cnt > 65535) throw std::runtime_error("SPI divider out of range");
        idle();
        check(NiFpga_WriteU16(session, SPIACNT, uint16_t(cnt)));
        return 20000.0 / double(cnt + 1);
    }
    void select(bool active) override {
        out = active ? uint8_t(out & ~1) : uint8_t(out | 1);
        put8(DIOA_70OUT, out);
    }
    uint8_t transfer(uint8_t v) override {
        idle();
        frame(CNFG_8BIT);
        return static_cast<uint8_t>(shift(v));
    }
    uint16_t readAnalogB(unsigned channel) override {
        // Indicator registers only; no SPI state touched (safe from another thread,
        // the NI FPGA Interface C API is thread-safe per session).
        static const uint32_t regs[4] = {AIB_0VAL, AIB_1VAL, AIB_2VAL, AIB_3VAL};
        if (channel > 3) throw std::runtime_error("MXP B analog input channel must be 0..3");
        uint16_t v; check(NiFpga_ReadU16(session, regs[channel], &v));
        return v;
    }
    void writeAnalogOutB(unsigned channel, uint16_t counts) override {
        static const uint32_t regs[2] = {AOB_0VAL, AOB_1VAL};
        if (channel > 1) throw std::runtime_error("MXP B analog output channel must be 0..1");
        if (counts > 4095) counts = 4095;
        NiFpga_Bool before; check(NiFpga_ReadBool(session, AOSYSSTAT, &before));
        check(NiFpga_WriteU16(session, regs[channel], counts));
        check(NiFpga_WriteBool(session, AOSYSGO, NiFpga_True)); // applies all AO VAL registers
        aoUsed = true;
        const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(5);
        for (;;) { // AO.SYS.STAT toggles when the update has been written to the DAC
            NiFpga_Bool now; check(NiFpga_ReadBool(session, AOSYSSTAT, &now));
            if (now != before) return;
            if (std::chrono::steady_clock::now() >= end) throw std::runtime_error("analog output update not confirmed (AO.SYS.STAT)");
        }
    }
    uint16_t transfer16(uint16_t v) override {
        // No leading idle(): every frame (8- or 16-bit) already waited for completion.
        frame(CNFG_16BIT);
        return shift(v);
    }
    void close() override {
        NiFpga_Status error = 0;
        if (opened) {
            if (aoUsed) { // never leave a test voltage on the output pins
                try {
                    check(NiFpga_WriteU16(session, AOB_0VAL, 0)); check(NiFpga_WriteU16(session, AOB_1VAL, 0));
                    check(NiFpga_WriteBool(session, AOSYSGO, NiFpga_True));
                } catch (...) { error = -1; }
                aoUsed = false;
            }
            if (configured) {
                try {
                    select(false); put8(SYSSELECTA, originalSelect);
                    put8(DIOA_70DIR, originalDir); put8(DIOA_70OUT, originalOut);
                    check(NiFpga_WriteU16(session, SPIACNFG, CNFG_8BIT));
                } catch (...) { error = -1; }
                configured = false;
            }
            NiFpga_Status s = NiFpga_Close(session, 0); opened = false;
            if (s != 0) error = s;
        }
        if (initialized) {
            NiFpga_Status s = NiFpga_Finalize(); initialized = false;
            if (s != 0) error = s;
        }
        check(error);
    }
};
}
std::unique_ptr<Bus> makeBus() { return std::unique_ptr<Bus>(new FpgaBus); }
