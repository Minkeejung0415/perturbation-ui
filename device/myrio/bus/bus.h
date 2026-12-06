#pragma once
#include <cstdint>
#include <memory>
#include <stdexcept>

// CS remains asserted across address and all data bytes.
struct Bus {
    virtual ~Bus() {}
    virtual void open() = 0;
    virtual void configure() = 0;
    virtual void select(bool active) = 0;
    virtual uint8_t transfer(uint8_t value) = 0;
    virtual void close() = 0;
    // Optional fast path used by icm20948_stream. Defaults keep older users
    // (icm20948_test v13, mock) working unchanged: 100 kHz, 8-bit frames.
    // Returns the actual clock in kHz after rounding to the FPGA divider.
    virtual double setClockKHz(double khz) { (void)khz; return 100.0; }
    // One 16-bit frame, MSB first: high byte is clocked out first, exactly as
    // two consecutive 8-bit frames would be. CS is not touched.
    virtual uint16_t transfer16(uint16_t value) {
        const uint16_t hi = transfer(uint8_t(value >> 8));
        return uint16_t((hi << 8) | transfer(uint8_t(value & 0xff)));
    }
    // MXP B analog input AI0..AI3 (pins 3,5,7,9; AGND pin 6): latest 12-bit
    // conversion, 0..4095 = 0..5 V (1.220703 mV/count). The FPGA converts
    // continuously; reading only fetches the newest value. Called from a
    // separate thread than SPI: implementations must not share SPI state.
    virtual uint16_t readAnalogB(unsigned channel) {
        (void)channel; throw std::runtime_error("analog input not supported by this bus");
    }
    // MXP B analog output AO0/AO1 (pins 2/4), 0..4095 = 0..5 V. Returns after the
    // FPGA confirms the new voltage is applied (AO.SYS.STAT toggled). Same thread
    // as readAnalogB; outputs are returned to 0 V by close().
    virtual void writeAnalogOutB(unsigned channel, uint16_t counts) {
        (void)channel; (void)counts; throw std::runtime_error("analog output not supported by this bus");
    }
};
std::unique_ptr<Bus> makeBus();
