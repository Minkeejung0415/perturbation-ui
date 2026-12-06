# myRIO device program: icm20948_stream

Real-time acquisition program that runs **on the myRIO-1900** (NI Linux RT). The
perturbation UI's *myRIO sensor monitor* starts and stops it over SSH, receives its
live UDP stream, and downloads its binary log after Stop. The binary log on the
myRIO is the complete record; UDP is a live preview.

| What | Rate | Interface |
|---|---|---|
| ICM-20948 accel + gyro + temp (sensor FIFO) | ~1125 Hz (chip maximum in filtered/DLPF mode) | MXP A SPI, CS = DIO0 |
| AK09916 magnetometer, every conversion | 100 Hz | via the ICM auxiliary I2C |
| MXP B analog input AI0-AI3 (optional) | 10-5000 Hz, same clock as the IMU | pins 3/5/7/9, AGND pin 6, 0-5 V |
| MXP B analog output square wave (optional) | <= analog rate / 8 | AO0 pin 2 / AO1 pin 4, 0-5 V |
| MXP B analog output perturbation playback (`--playback`, v8) | library rate <= analog rate | same pins; commands on stdin, see `icm20948_stream/playback.h` |

Every sample is either in the log or accounted for by an explicit loss event
(FIFO_OVERFLOW, FIFO_RESYNC, MAG_SKIP, AI_GAP, DISK_DROP); each stream ends with a
count record (STOP, AI_STOP). `icm20948_stream/icm_log.py` checks this and prints
`COMPLETE` only when nothing was lost. Hardware results so far: 20-minute runs at
1127 Hz IMU / 100 Hz magnetometer / 1000 Hz AI with zero losses; AO0 -> AI0 loopback
followed 2444/2444 edges within one 1 ms sample, settled error < 5 mV.

## Layout

```
device/myrio/
  build_myrio.ps1           build the myRIO binary (or -Mock for the Windows test build)
  icm20948_stream/          the program (main.cpp, icm.h, records.h, ...), log analyzer,
                            UDP receiver, mock test suite (test_stream.py)
  bus/                      FPGA SPI/AI/AO bus (fpga_bus.cpp) and simulated bus (mock_bus.cpp)
  ni_capi/                  NI FPGA Interface C API + myRIO personality headers (from NI)
```

The record format (`icm20948_stream/records.h`) is mirrored by the UI in
`src/perturbation_ui/backend/icm_stream.py` and `icm_device_log.py`; change them together.

## Build

```powershell
powershell -ExecutionPolicy Bypass -File device\myrio\build_myrio.ps1        # -> build\myrio\icm20948_stream
powershell -ExecutionPolicy Bypass -File device\myrio\build_myrio.ps1 -Mock  # -> build\myrio\icm20948_stream_mock.exe
```

Uses zig (`-Zig PATH`, `$env:ZIG`, `..\myRIO-EVS\build\accel-tools\ziglang\zig.exe`, or `zig` on
PATH): Windows Smart App Control blocks NI's unsigned ARM linker. Output is an ARM
soft-float binary for glibc 2.24 with the C++ runtime linked statically. The script
deletes the old binary first and prints the version compiled into the new one.

## Deploy and run

```powershell
scp "build\myrio\icm20948_stream" admin@172.16.0.1:/home/admin/icm20948_stream_v8
```
```sh
chmod +x /home/admin/icm20948_stream_v8
LD_LIBRARY_PATH=/usr/local/natinst/lib /home/admin/icm20948_stream_v8 --run --aux-cycled --spi-khz 1000 \
    --duration 120 --udp <PC IP>:55010 --out /home/admin/imu_logs [--ai-b 0 --ai-hz 1000] [--ao-square 1,0,5]
```

Normally the UI does this. Opening the FPGA resets it: no other FPGA program may run,
and experimental actuators must be disconnected. Keep the sensor still for the first
3 s (baseline). `--help` lists all options.

## Test (no hardware)

```powershell
powershell -ExecutionPolicy Bypass -File device\myrio\build_myrio.ps1 -Mock
python device\myrio\icm20948_stream\test_stream.py build\myrio\icm20948_stream_mock.exe
# or through pytest:
set PERTURBATION_UI_DEVICE_TESTS=1 && python -m pytest tests\test_myrio_device.py
```

The mock simulates the sensor FIFO, magnetometer, a 10 Hz square wave on AI0 and an
AO0 -> AI0 jumper. Windows timing is coarser than the myRIO's real-time kernel, so the
tests accept a stall only when the program reported it as a loss; zero-loss results
come from hardware runs.

## Analyse a log

```powershell
python device\myrio\icm20948_stream\icm_log.py <name>_device.bin [--csv PREFIX]
```

Prints completeness, rates, events, and (with AO) the AO -> AI loopback delay and error.
