# Running ExpMaster with the real RISER robot

Use this workflow after the corresponding behavior has passed in Gazebo and on the mock bench. Keep the operator present and the emergency stop in reach. The operator owns fault reset through g5_console.

## Running from the app

1. In Windows PowerShell in this repository, run `powershell -ExecutionPolicy Bypass -File scripts\install-desktop-shortcut.ps1`. Open **ExpMaster (RISER)** from the Desktop and select the **RISER** tab. The app opens without connecting.
2. In **Robot connection**, choose **Real robot (riserms)**. Enter the host, user, ROS domain ID, commissioned axes, and robot CSV folder. Leave **Force plates connected** checked. **Advanced** exposes the port and robot workspace. The app saves settings on **Connect** and on close. Use a domain shared with the robot.
3. Click **Connect**. On first use, compare the displayed fingerprint with the result of `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` obtained separately by the lab administrator on `riserms`. Choose **Trust and continue** only if they match. Otherwise choose **Don't connect**. If key setup is needed, enter the one-time password and click **Set up**. Reconnecting uses the installed key.
4. Click **Start robot** and wait for the robot to be running and attached. Startup inhibits motion. Check the motion badge, drive feedback, and the robot log before proceeding.
5. After the operator clears the attended procedure, **Enable motion** opens a checklist. **Keep motion inhibited** leaves the current process running. **Restart with motion enabled** starts a new session and requires calibration and **Confirm real-robot motion** before a trial. Use **Inhibit motion** and **Restart inhibited** to return to the inhibited state.
6. **Disconnect** leaves the remote launch running. On close, **Leave robot running** is the default. **Stop robot and close** is offered only while connected to an app-managed bringup that can be stopped. A failed stop leaves the window open and reports **Stop not confirmed. Check the robot before restarting.**

The robot stores `bringup.pid`, `bringup.json` (with `commissioning_disabled`), `bringup.log`, `bringup.log.1`, and `start.lock` under `~/.local/state/expmaster-ui/`. Its private `ros_home/` contains ROS logs and `locks/ros2-control-controller-spawner.lock`. Local app-owned launches use `~/.cache/expmaster/riser/ros_home` by default. If the app reports **Another ROS launch holds the controller spawner lock**, stop the launch holding that lock or wait for it to finish, then retry. If the app requires a restart after switching ROS discovery range, close it and reopen it in the intended mode before retrying.

## Manual procedure (diagnostic fallback)

## 1. Start RISER with motion inhibited on the robot computer

The operator runs this in a terminal on `riserms` with ROS Jazzy and the built riser-control workspace sourced (`development`, a6e1541 or later). The domain and axes below are examples. Use the operator-approved values.

```bash
export ROS_DOMAIN_ID=63
export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
ros2 launch riser_bringup control.launch.py backend:=ethercat commissioning_disabled:=1 calibrate:=true enabled_axes:=bottom,hip,torso force_plates:=true pendulum_mode:=footplate
```

`calibrate:=true` only loads the motion controllers inactive (the UI needs calibration_controller and inverted_pendulum loaded); it does not start calibration. The real launch loads no g5_plot or plot-broadcaster controllers, while the telemetry topics are unchanged. The `inverted_pendulum` parameter `home_position_rad` must be 0, and the UI refuses trials otherwise (the UI never writes it).

## 2. Set up SSH and launch ExpMaster from laptop WSL

Use an SSH alias already configured in WSL for your robot account. For example, if your alias is `riserms`, check key-based login with `ssh riserms` and type `exit` to return to WSL. On first connection, compare the SSH fingerprint with the one the lab admin reads from the robot using `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` before accepting it.

Run this block in Ubuntu 24.04 on the laptop. The workspace and virtual environment paths are the documented defaults. Use the same ROS domain as the robot, your SSH alias, and the existing robot-side folder the operator has made writable by your robot account. The remote folder receives the selected trial waveform CSV. You load the perturbation library separately in ExpMaster.

```bash
source /opt/ros/jazzy/setup.bash
source ~/riser-control/install/setup.bash

export ROS_DOMAIN_ID=63
export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export EXPMASTER_RISER_KIND=real
export EXPMASTER_RISER_ROBOT_HOST=riserms
export EXPMASTER_RISER_REMOTE_CSV_DIR=/home/smplab/perturbation_csv

ros2 topic echo --once /g5_plot/dynamic_joint_states
~/expmaster-venv/bin/expmaster --riser
```

Run the telemetry check before opening ExpMaster. If it waits without returning a sample, press Ctrl+C and have the operator check ROS discovery and the publisher. After attaching, compare the drive rows, angle position, and feedback validity with g5_console.

## 3. Attach and run the first attended test

1. Select **Real robot (riserms)** and use **Connect** to attach to the running process. Older builds expose **Attach to running RISER** for this step. Inspect the commissioning indicators and check that the UI refuses ARM while motion is inhibited.
2. Before proceeding, have the operator confirm the [07-22 prerequisites](../.planning/phases/07-riser-dev-backend-alignment-real-robot-and-gazebo-through-on/07-22-PLAN.md), including the response to stale angle feedback and the agreed torque cap. The operator controls commissioning on the robot.
3. After the operator clears motion and enables it on the robot, use **Confirm real-robot motion**. Clear the platform and confirm calibration separately, or verify that calibration performed by the operator is valid.
4. Tare the empty platform, then weigh the participant standing still on both force plates.
5. Load the perturbation library, select the approved low-amplitude AP torque waveform within the agreed lab cap, and select the recording folder.
6. Arm and start from VERTICAL (the UI label for HOLDING at home 0 rad). Confirm the waveform was uploaded, the robot returned home, the UI shows COMPLETE, and the bag exists. During recording, run `ros2 node list` from another WSL terminal with the same ROS setup and verify `/rosbag2_recorder` appears.
7. Rehearse **ABORT** with the operator and verify the trial reaches ABORTED. ABORT stops multisine and requests `return_to_home`. The backend may continue a CSV it has already started because it has no CSV cancellation service. Agree on the stop response with the operator before the trial.
8. At the end of the session, have the operator return the robot to its lab-approved inhibited state and stop the bringup from the robot terminal. Closing ExpMaster leaves the separate bringup running.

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

Rehearse the status and inhibit checks with `EXPMASTER_RISER_KIND=mock_bench`. Record the operator's sign-off and any issues separately from the simulation results.
