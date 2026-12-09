# RISER in Gazebo

Build the source from a WSL copy of the riser-control git clone (branch development, a6e1541) (not the older development snapshot folder). Keep the Windows source folder read-only. From Ubuntu 24.04 with ROS 2 Jazzy and Gazebo Harmonic installed, use a fresh copy or sync the changed source files into the existing WSL workspace.

```bash
mkdir -p ~/riser-control/src
rsync -a /mnt/c/Users/owner/Documents/riser-control/src/ ~/riser-control/src/
cd ~/riser-control
source /opt/ros/jazzy/setup.bash
colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release
source install/setup.bash
~/expmaster-venv/bin/expmaster --riser
```

Install ExpMaster in a Python environment with access to the ROS system packages. The ROS control CLI used for diagnostics is provided by `ros-jazzy-ros2controlcli`. The app uses the ROS interfaces directly.

| Setting | Purpose |
| --- | --- |
| `EXPMASTER_RISER_WS` | Workspace setup script, default `$HOME/riser-control/install/setup.bash` in WSL |
| `EXPMASTER_RISER_KIND` | `gazebo`, `mock_bench`, or `real` |
| `EXPMASTER_RISER_PENDULUM_MODE` | `backboard` by default in Gazebo, `footplate` on hardware |
| `EXPMASTER_RISER_ENABLED_AXES` | Comma-separated selection from top, torso, hip, bottom |
| `EXPMASTER_RISER_BAG_TOPICS` | Optional comma-separated topic list |
| `EXPMASTER_RISER_HEADLESS` | Set to 1 for headless Gazebo |
| `ROS_DOMAIN_ID` | ROS discovery domain shared by the session and backend |

1. Open RISER and launch. Wait for CONNECTED, then select **Calibrate** and wait for HOMED.
2. Tare the empty platform, spawn the participant, and weigh the subject.
3. Load or create a perturbation library. Select the AP torque variable and a recording folder.
4. Set the pendulum parameters. Mass must be positive. **Use measured mass** uses the last weighing when available. Saved max-rate values migrate to `max_rate_rad_s`. The delay and damping controls display reference values and are disabled.
5. Arm the trial. The pendulum controller must establish VERTICAL before playback. START activates the pendulum and begins playback. The trial completes after return to vertical settles and the recording closes.
6. ABORT requests return to vertical and disables multisine. The bag is kept. The backend may continue a CSV that it has already started because it provides no cancel service.

INACTIVE means the controller has no active motion authority. VERTICAL means the backend is in its HOLDING state at home 0 rad. PENDULUM_ACTIVE indicates playback can run. RETURN_TO_VERTICAL means the UI is waiting for the return_to_home settle. UNKNOWN means telemetry does not establish the state. The gate reasons in the RISER tab explain blocked operations.

For bench rehearsal, use `EXPMASTER_RISER_KIND=mock_bench`. The app launches the mock drive backend and displays drive and commissioning state. The bench does not offer trial playback. See [real robot procedure](riser-real-robot.md) for the attended hardware workflow.
