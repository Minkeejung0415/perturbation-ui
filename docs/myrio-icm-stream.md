# myRIO external IMU live monitor

## Capture from the UI

1. Connect/power the myRIO and open **Live Monitor**.
2. Select **myRIO ICM-20948 over SSH**.
3. Enter the myRIO IPv4 address in Host and `admin` in User.
4. Select **Password** and enter the SSH password in the masked field underneath.
   SSH key authentication is also available. Passwords are not saved and the field
   is cleared when capture starts.
5. Check that the device executable path is correct. The default is
   `/home/admin/icm20948_stream_v8`; this executable must already exist on myRIO. The program source, build script and tests live in `device/myrio/` (see its README).
6. Confirm the FPGA is exclusively available and experimental actuators are
   disconnected. Starting the executable resets the FPGA.
7. Choose a new PC CSV path, a duration or Continuous, then click **Start capture**.
8. Click **Stop capture** to send Ctrl+C to the dedicated remote process. The UI
   waits for its exit before reporting a confirmed stop. Duration expiry also
   stops the remote process.

The program binds UDP port 55010 before launching hardware, authenticates over
SSH with strict known-host verification, derives the PC destination IPv4 address
from the SSH connection, and starts the device program automatically. No separate
terminal launch is needed. If the host has never been verified, connect once with
`ssh admin@MYRIO_IP` in a terminal and verify its host key, then retry in the UI.
Windows must allow inbound UDP on the selected port. Both USB networking and
myRIO Wi-Fi work when the Host address is reachable.

SSH manages the process; UDP carries live data. No ROS controller or experiment
execution is added. A diagnostic capture still excludes experiment arming. If SSH
fails or remote exit cannot be confirmed, the UI reports an error; check the device
before restarting. Closing the SSH channel is not treated as proof of remote exit.

## Data and limitations

Three plots show acceleration (g), angular velocity (degrees/s), and magnetic field
(microtesla). Magnetic records represent XYZ changes, not confirmed conversions.
Device timestamps are estimates, and magnetic conversions are not synchronized
with IMU samples. PC CSV stores separate IMU, magnetic, and event rows.

The device binary log under `/home/admin/imu_logs` remains the primary recording.
UDP may lose data; the PC reports packet gaps, sender queue drops, malformed and
old packets, and records received before scaling metadata. The wire format has
no session identifier; an apparent sender restart stops reception rather than
mixing recordings. Full received display history is retained with fewer rendered
points for long captures. Display queue skips do not themselves discard CSV rows.

CSV is created only after a scaled sensor record and never overwrites an existing
file. Failures preserve any partial recording and report the error. A confirmed
process exit or STOP packet does not prove lossless sensor acquisition.

The existing simulated/internal-accelerometer options remain available. The ICM
receiver supports the existing v2 executable's ICMU v1 wire format. The revised
v3 source retains that format; its ARM linker remains blocked by Windows policy.

## SPI integrity failure
SPI speed defaults to 1000 kHz. [OUTDATED as of 2026-11-17] The earlier 100 kHz default was a diagnostic response to a stage 3b write/readback failure; that failure came from a stale v2 binary testing SPI before waking the sensor (fixed in v3). At 100 kHz the bus cannot carry 1125 Hz data (15.75 KB/s): a 2026-11-13 capture overflowed the FIFO every ~150 ms and delivered 770 Hz. v4+ refuses speeds below 460 kHz at full rate.

## Complete device log download (2026-11-17)

The UDP CSV is a live copy and can miss packets (a 34-minute v4 capture received 99.967%).
The myRIO's binary log is the complete record. With "After Stop, download the complete device
log" checked (default), the UI waits for the confirmed device exit, reads the `[FILE] <path>`
line the device prints, downloads that file over the same SSH connection (SFTP, size-verified),
and converts it next to the UDP CSV:

- `<name>_device.bin`: exact copy of the device log
- `<name>_device.csv`: same columns as the UDP CSV, every recorded row

The final status line states `COMPLETE` (contiguous IMU and magnetometer sequences, STOP counts
match, no overflow/resync/magnetometer-skip/disk-drop/NACK events) or lists each problem.
"Then delete it from the myRIO" is off by default; it deletes only a finished `.bin` after a
size-verified download, never a `.part`. A download or conversion problem is reported in the
status line and leaves the file on the myRIO (copy it with `scp`).

## MXP B analog input (icm20948_stream v6, 2026-11-20)

Tick AI0..AI3 in the monitor and choose a rate (default 1000 Hz, 10-5000 Hz). The myRIO
samples those channels in a dedicated real-time thread and stamps every sample with the
same device clock as the IMU, so IMU and analog data share one timeline.

Wiring (MXP B): AI0 pin 3, AI1 pin 5, AI2 pin 7, AI3 pin 9, AGND pin 6. Input range 0-5 V,
12-bit (1.22 mV/count). Set a function generator to 0-5 V (offset 2.5 V for a 5 Vpp wave);
anything below 0 V reads as 0. Protection is +/-16 V. Connect the generator ground to AGND.

Each analog row in `<name>_device.csv` has kind `ai` and volts in `ai0_V`..`ai3_V` (empty for
channels not sampled). A sample period that could not be read on time is never filled in: an
`AI_GAP` event states how many periods were missed, and the completeness check reports it.
The analog stream ends with its own `AI_STOP` record (sample count), checked like `STOP`.
The live plot shows the last 5 s at full resolution. Storage: +115 MB/hour at 1 kHz.

## Pre-recording baseline (2026-11-20)

The ICM monitor defaults to **Calibrate before recording**. Start capture connects
and starts device sampling; keep the IMU still for three seconds. Motion, sensor
error flags, or sequence gaps restart the window. When **Ready** appears, press
**Start recording**. The duration starts with the first recorded sensor row, not
with SSH connection or calibration. Stop remains available throughout.

The PC live CSV excludes calibration and Ready time. `<name>_baseline.json`
stores the accepted gyro bias, acceleration/magnetic starting readings, and
`recording_start_s` in the original device time coordinate. Timestamps and sample
sequence numbers are not renumbered. A nonzero first sequence in the live CSV is
therefore expected. Raw live plots and CSV measurements remain uncorrected.

The downloaded device binary and device CSV retain ALL preparation samples for
auditability; use `t_est_s >= recording_start_s` to select the recording interval.
Device CSV corrected columns use the accepted pre-recording baseline, including
when initial movement required a retry. The conversion calibration JSON also
contains this boundary. This is a gyro rest-bias / starting-pose baseline, not a
full accelerometer or magnetometer calibration. Disabling the checkbox retains
the earlier immediate-recording / post-capture first-three-seconds behavior.

This change requires restarting the PC UI, not rebuilding the myRIO executable.

## MXP B analog output and AO -> AI loopback (icm20948_stream v7, 2026-11-20)

Tick "MXP B analog output square wave on", choose AO0 (pin 2) or AO1 (pin 4), frequency and
low/high voltage (0-5 V). The myRIO generates the square wave in the analog thread, switching
on the analog sample clock (rate must be >= 8 x frequency), and returns the pin to 0 V at Stop.
Every change is logged as `AO_SET` with the time the FPGA confirmed the new voltage, and each
analog row carries `ao_V`, the output value in effect. Loopback: jumper pin 2 -> pin 3 and tick
AI0. `python icm_log.py <file>_device.bin` (myRIO-EVS) reports whether each AI channel follows
the output, the delay from confirmed change to AI reading, and the settled AI - AO error.
The analog plot uses a fixed 0-5 V scale with the AO set value dashed, so 1-count (1.2 mV)
noise can no longer be magnified into an apparent waveform.

## Perturbation playback on the myRIO (icm20948_stream v8, 2026-11-23)

Experiment trials can be played on MXP B analog output by the myRIO itself, on the same
real-time clock as the IMU and analog input. Nothing is driven yet: AO0 (pin 2) is jumpered
to AI0 (pin 3) as the check.

1. Start ExpMaster with `--myrio` (or `EXPMASTER_BACKEND=myrio`). Without it the experiment is
   the PC-clock simulation, as before.
2. In the myRIO sensor monitor tick "Perturbation playback" (AO0 by default), optionally an
   output variable (blank = first library variable) and V per unit (blank = from the declared
   library limits), tick AI0 for the loopback, and Start capture. The hardware field then reads
   "myRIO playback on AO0 (pin 2), safe 2.5 V".
3. Arm in the Experiment tab. At Arm the trial is exported (`backend/myrio_playback.py`),
   uploaded to the myRIO's /tmp over the capture's SSH session, checked (CRC, range, rate) and
   armed with its rest/countdown; the myRIO starts it on its own clock.

Scaling: `volts = 2.5 + value x V_per_unit`; by default the declared +/- limit maps to 0/5 V
(force_x +/-20 N -> 0.125 V/N). Samples outside 0-5 V are refused at Arm, never clipped.
Safe voltage 2.5 V (= value 0): held while idle, and applied within one analog tick on Abort,
after 2 s without a heartbeat from the PC (watchdog), or when the SSH session is lost; each is
logged (PLAY_END with reason) and recording continues (link loss also stops and finalizes the
capture). After the device program exits the FPGA is released and outputs return to 0 V.

The device log records PLAY_START/PLAY_STEP/PLAY_END and every output change (AO_SET with
trial and sample index, at the FPGA-confirmed time), plus the commanded value in each analog
row (ao_V). `python device/myrio/icm20948_stream/icm_log.py <file>_device.bin` reports per trial:
start time, completion or abort reason, output timing vs schedule, and AI0 - commanded error.
