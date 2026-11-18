# myRIO external IMU live monitor

## Capture from the UI

1. Connect/power the myRIO and open **Live Monitor**.
2. Select **myRIO ICM-20948 over SSH**.
3. Enter the myRIO IPv4 address in Host and `admin` in User.
4. Select **Password** and enter the SSH password in the masked field underneath.
   SSH key authentication is also available. Passwords are not saved and the field
   is cleared when capture starts.
5. Check that the device executable path is correct. The default is
   `/home/admin/icm20948_stream_v5`; this executable must already exist on myRIO.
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
