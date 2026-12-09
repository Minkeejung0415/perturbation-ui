# RISER hardware attachment

Use this workflow only after the corresponding behavior has passed in Gazebo and on the mock bench, with the operator present and the emergency stop in reach. The operator owns commissioning and fault reset through g5_console. The UI attaches to an existing ROS launch and reports commissioning_disabled.

## Running from the app (no terminal)

1. Install the shortcut once: `powershell -ExecutionPolicy Bypass -File scripts\install-desktop-shortcut.ps1`. It creates `ExpMaster (RISER)` on the Desktop and starts the app in WSL Ubuntu-24.04 with ROS Jazzy and the local riser-control workspace sourced. The app starts disconnected.
2. Choose Backend `Real robot (riserms)` and fill in Host, User, ROS domain ID (default 63), Axes, Pendulum mode, Force plates and Robot CSV folder.
3. On the first Connect, compare the SHA256 host fingerprint shown by the app with the output of `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` run by the lab admin on riserms. Then enter the one-time `smplab` password; it is never saved.
4. **Start robot** always starts the bringup with motion inhibited (`commissioning_disabled:=1`, `calibrate:=true`).
5. **Enable motion** is a confirmed restart with motion allowed. It is refused while a trial is armed or running. After it, Calibrate and Confirm real-robot motion again. **Inhibit motion** is a confirmed restart with motion inhibited (D-01).
6. Disconnect and closing the app leave the robot running; reconnecting re-attaches. **Stop robot** sends Ctrl+C (SIGINT) to the bringup, then SIGTERM, never SIGKILL. "Stop not confirmed" means check the robot itself (D-02).
7. The remote state directory is `~/.local/state/expmaster-ui/` on riserms (`bringup.pid`, `bringup.json`, `bringup.log`).
8. Unchecking Force plates is refused for the real robot.
9. Fault reset, brake release and G5 shutdown stay in g5_console (deferred).
10. DDS is not authenticated (SROS2 deferred); the ROS domain ID is not a security boundary.

The manual procedure below (including `~/expmaster-real.sh`) is the diagnostic fallback.

## Manual procedure (diagnostic fallback)

The operator launches the backend on riserms (riser-control `development`, a6e1541 or later):

```bash
ros2 launch riser_bringup control.launch.py backend:=ethercat commissioning_disabled:=1 calibrate:=true enabled_axes:=bottom,hip,torso force_plates:=true pendulum_mode:=footplate
```

`calibrate:=true` only loads the motion controllers inactive (the UI needs calibration_controller and inverted_pendulum loaded); it does not start calibration. The real launch loads no g5_plot or plot-broadcaster controllers, while the telemetry topics are unchanged. The `inverted_pendulum` parameter `home_position_rad` must be 0, and the UI refuses trials otherwise (the UI never writes it).

The operator provides the ROS domain, enabled axes and pendulum mode. Match ROS_DOMAIN_ID and verify DDS discovery before any movement. Start with an inhibited read-only attachment and compare the drive rows, angle position and feedback validity with g5_console.

Set EXPMASTER_RISER_KIND=real. Configure EXPMASTER_RISER_ROBOT_HOST as an SSH host alias and EXPMASTER_RISER_REMOTE_CSV_DIR as an absolute directory provisioned by the operator. Verify the host fingerprint out of band before recording it in known_hosts. The app rejects unknown or mismatched host keys and uses key-based login.

1. Select **Attach** and inspect the backend and commissioning indicators.
2. Once the operator has cleared the area for motion, use **Confirm real-robot motion**. For calibration, clear the platform and confirm the calibration dialog separately.
3. Tare the empty platform, then weigh the participant standing still on both force plates.
4. Select the AP torque variable and recording folder. Verify the laboratory torque cap and use the approved waveform.
5. Arm and start from VERTICAL (the UI label for the backend HOLDING state at home 0 rad). Completion waits for `return_to_home` (home = 0 rad) to settle and for recorder finalization. ABORT stops multisine and requests `return_to_home` (the old name was return_to_vertical). CSV playback may continue because the backend does not expose cancellation.

Correct any gate refusal before a new attempt. Stale telemetry or an unknown commissioning state requires checking ROS discovery and publisher health. A drive must report operation-enabled and valid feedback. Calibration and force-plate validity are required for playback. Any other active motion controller must release its claimed resources first.

| Host fault | Meaning |
| --- | --- |
| 1 | I/O, sync or command error |
| 2 | Cycle interval exceeded |
| 3 | Feedback lost or acquisition timeout |
| 4 | Unexpected drive disable |
| 5 | Drive fault |
| 6 | Invalid feedback |
| 7 | Travel limit |
| 8 | Speed limit |
| 9 | Mode mismatch |

Rehearse the status and inhibit checks with EXPMASTER_RISER_KIND=mock_bench. Record operator sign-off separately from simulation results. Useful backend follow-ups include publishing pendulum state directly, exposing CSV cancellation, and exposing adjustable delay and damping parameters.
