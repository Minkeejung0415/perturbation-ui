#pragma once
// Fixed 32-byte little-endian records shared by the log file and UDP packets.
// Byte 0 is always the record type. Raw sensor counts are stored (no floats),
// scale factors live in the file header / CONFIG record. See README.md.
#include <cstdint>
#include <cstring>

namespace rec {
enum Type : uint8_t { IMU = 1, MAG = 2, EVENT = 3, CONFIG = 4, AI = 5 };
enum ImuFlag : uint8_t { ACCEL_SAT = 1, GYRO_SAT = 2, AFTER_GAP = 4 };
enum MagFlag : uint8_t { MAG_OVERFLOW = 1, MAG_DRDY = 2, MAG_DOR = 4 };
enum Event : uint16_t {
    EV_START = 1,         // a = nominal gyro ODR (mHz)
    EV_FIFO_OVERFLOW = 2, // a = estimated frames lost, b = FIFO bytes at detection
    EV_FIFO_RESYNC = 3,   // a = frames discarded (temperature/alignment check failed)
    EV_SLV0_NACK = 4,     // a = cumulative NACK count
    EV_DISK_DROP = 5,     // a = records dropped since last report (disk too slow)
    EV_STOP = 6,          // a = IMU records, b = MAG records, c = overflows, d = resyncs
    EV_LATE_POLL = 7,     // a = lateness (us), b = FIFO bytes; logged when FIFO > 50% full
    EV_MAG_SKIP = 8,      // a = cumulative count; b = 0: ST1.DOR, a conversion was lost;
                          //   b = 1: read window exceeded 9 ms, a loss was possible
    EV_MAG_TIMEOUT = 9,   // a = cumulative count; ready conversion not read within 3 ms (retried next poll)
    EV_AI_STOP = 10,      // last record of the analog stream: a = AI samples, b = AI gap events
    EV_AI_GAP = 11,       // a = missed sample periods, b = actual interval (us)
    EV_AO_SET = 12,       // analog output changed: a = new counts (0..4095), b = AO channel,
                          //   c = playback trial (0 = none), d = playback sample index (-1 = safe/idle);
                          //   t_ns = when the FPGA confirmed the new voltage (AO.SYS.STAT)
    EV_PLAY_LOADED = 13,  // playback file accepted: a = samples, b = rate (mHz), c = crc32, d = steps
    EV_PLAY_START = 14,   // trial output began: a = trial, b = samples, c = rate (mHz), d = crc32
    EV_PLAY_END = 15,     // trial output ended (output back at safe): a = trial, b = samples played,
                          //   c = 1 complete / 0 aborted, d = abort reason (1 command, 2 watchdog,
                          //   3 PC link lost, 4 program stopping)
    EV_PLAY_STEP = 16     // a = trial, b = step number (1-based), c = first sample index of the step
};

#pragma pack(push, 1)
struct Record {
    uint8_t type, flags;
    uint16_t code;   // EVENT: event code; otherwise 0
    uint32_t seq;    // IMU: sample counter; MAG: magnetic counter; EVENT: IMU seq at event
    int64_t t_ns;    // host monotonic time (ns since capture start); IMU: estimated, see README
    int16_t v[7];    // IMU: ax ay az gx gy gz temp (raw); MAG: mx my mz st1 st2 tmps 0;
                     // AI: MXP B AI0..AI3 raw counts (0..4095, 0 when not sampled), channel mask,
                     //     AO counts in effect at this sample, AO channel + 1 (0 = AO off)
    uint16_t pad;
    // EVENT payload: bytes 16..31 (v[] + pad) hold four little-endian int32 a, b, c, d.
    void setEvent(uint16_t c, uint32_t s, int64_t t, int32_t a, int32_t b = 0, int32_t cc = 0, int32_t d = 0) {
        std::memset(this, 0, sizeof *this);
        type = EVENT; code = c; seq = s; t_ns = t;
        int32_t p[4] = {a, b, cc, d}; std::memcpy(reinterpret_cast<char*>(this) + 16, p, 16);
    }
};
struct ConfigRecord { // type CONFIG; repeated periodically on UDP, once in the file
    uint8_t type, flags; uint16_t version; uint32_t seq; int64_t t_ns;
    float odr_hz, accel_lsb_per_g, gyro_lsb_per_dps, mag_ut_per_lsb;
};
struct FileHeader {
    char magic[12];          // "ICM20948LOG\0"
    uint32_t version, header_size, record_size;
    double odr_hz, accel_lsb_per_g, gyro_lsb_per_dps, mag_ut_per_lsb;
    double temp_lsb_per_c, temp_offset_c, spi_khz;
    int64_t start_unix_ns, start_mono_ns;
    uint32_t odr_div, accel_fs_g, gyro_fs_dps, poll_us;
    char build[32];
    uint32_t mag_dly, aux_cycled, mag_policy; // v2 extension; policy 1 = XYZ changes, 2 = every conversion (DRDY-gated)
    uint32_t ai_mask;        // MXP B channels sampled (bit n = AIn); 0 = analog input off
    float ai_hz, ai_volts_per_count; // nominal sample rate; 0.001220703 V/count
    uint32_t ao_channel_plus1;       // MXP B AO channel + 1 driven with a square wave; 0 = AO off
    float ao_hz, ao_low_v, ao_high_v;
    uint32_t playback;               // 1 = perturbation playback mode (commands on stdin)
    float ao_safe_v;                 // output voltage when idle / after abort / on link loss
    uint32_t watchdog_ms;            // playback aborts if the PC is silent this long (0 = off)
    uint8_t reserved[60];
};
struct UdpHeader {
    char magic[4];           // "ICMU"
    uint16_t version, record_size;
    uint32_t packet_seq;
    uint16_t count, dropped; // dropped: records the UDP queue discarded since last packet (saturating)
    int64_t t_send_ns;
};
#pragma pack(pop)
static_assert(sizeof(Record) == 32, "record size");
static_assert(sizeof(ConfigRecord) == 32, "config record size");
static_assert(sizeof(FileHeader) == 256, "header size");
static_assert(sizeof(UdpHeader) == 24, "udp header size");
const unsigned UDP_MAX_RECORDS = 44; // 24 + 44*32 = 1432 bytes, below a 1472-byte Ethernet UDP payload
} // namespace rec
