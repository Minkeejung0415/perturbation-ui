# myRIO live monitor

Open ExpMaster > Live Monitor. Choose Simulated sensor and Capture to exercise plotting and PC recording without hardware. The CSV path is unique by default; choose a new filename before repeating. Existing files are never overwritten.

For hardware, connect to RIO Wi-Fi, select myRIO over SSH, host 172.16.0.1 and user admin. Confirm exclusive FPGA access and disconnected actuators. Capture invokes the updated /home/admin/accel_test --run with LD_LIBRARY_PATH=/usr/local/natinst/lib. The duration-capable executable must be uploaded once; older binaries reject the new flags. It resets/runs the FPGA. Choose a duration in seconds or Continuous (until Stop); acquisition remains nominally 20 Hz. Do not run the standalone viewer simultaneously.

Select Password authentication and enter the same SSH password used in the terminal. Password input is masked, cleared when capture begins, and never written to configuration, command arguments or log files. Paramiko is used for password / keyboard-interactive fallback; the existing OpenSSH path remains available under SSH key.

The host identity must already exist in ~/.ssh/known_hosts. Unknown or changed keys are rejected. If needed, verify the device identity using `ssh admin@172.16.0.1` in a terminal first. Authentication failures are displayed in the tab. Enter the password again and choose a fresh CSV filename when retrying. Python strings are not guaranteed to be securely wiped from memory; application references are cleared after authentication/failure and on shutdown.

Captured columns: sample, read_start_s, read_end_s, ax_g, ay_g, az_g. Timestamps are sequential-read software timestamps relative to the myRIO test start, not network arrival or exact sensor sample times. Axes include gravity and use g. GUI polling does not control acquisition timing.

The backend TelemetrySource contract separates simulation/SSH transport from the widget. A worker receives and flushes CSV; the GUI polls events and updates bounded plot history. Malformed rows, gaps, nonfinite data, SSH failure, and empty streams are errors. Short successful streams are marked partial. Received rows survive interruption. No local myRIO backup is added.

Stop capture sends S over SSH stdin, continues draining CSV, and waits for a zero remote exit status before confirming Stop. The updated executable handles S, stdin EOF, SIGINT/SIGTERM/SIGHUP, a five-second heartbeat timeout, and stdout write errors, then closes its FPGA session. The PC sends P heartbeats every second. Blocking hardware API calls are still not guaranteed interruptible, so a timeout is never reported as a confirmed stop. Local stream errors retain received CSV rows. The plot retains the entire current capture, including samples older than 60 seconds; CSV continues for the whole capture. Plot history resets on the next capture. Memory usage grows with recording length.

The default duration is ten seconds; finite duration supports 0.1 seconds through one year, or Continuous has no preset time limit. Disk capacity and connection health still limit capture. Simulation uses the same duration controls. This remains diagnostic polling, not hard real-time acquisition.

Upload from PowerShell while connected to RIO Wi-Fi (close existing captures first):

```powershell
scp "C:\Users\owner\Documents\myRIO-EVS\build\accel-arm\accel_test" admin@172.16.0.1:/home/admin/accel_test.new
ssh admin@172.16.0.1 "chmod +x /home/admin/accel_test.new && /home/admin/accel_test.new --help"
ssh admin@172.16.0.1 "cp -p /home/admin/accel_test /home/admin/accel_test.before-duration && mv /home/admin/accel_test.new /home/admin/accel_test"
```

Restart the UI. Select duration/Continuous, enter password, confirm FPGA availability, then Capture. Stop capture ends the remote acquisition when the connection is healthy. This does not add local myRIO backup recording.

Verification: 38 targeted tests passed (telemetry, tabs, experiment UI flow, abort flow). Simulated UI received/plotted/saved 200 rows; failures and cancellations tested. The integrated hardware path has not been run by the agent.
