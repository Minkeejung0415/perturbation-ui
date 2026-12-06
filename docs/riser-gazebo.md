# RISER Gazebo experiments in ExpMaster

ExpMaster can run the RISER balance experiment from its RISER tab.
This backend is simulation-only. The RISER source workspace remains unmodified.
The default application backend is still the mock experiment.

## Architecture

The UI calls RobotSession and BackendInterface. RiserService queues work through
ROS and process ports. ROS imports are isolated in the ROS port; the UI does not
publish motor commands or run a real-time loop. RISER's ankle_wrench controller
plays the prepared CSV. CSV parsing and configuration happen before playback.

## WSL prerequisites

Use Ubuntu 24.04 inside WSL with ROS 2 Jazzy, Gazebo Harmonic and WSLg.
Build and source the RISER workspace using its own README first.
Plan 06-17 requires human confirmation of the PlotJuggler package before installation.
The user runs these setup commands; ExpMaster does not run sudo:

```bash
sudo apt install python3-pip python3-venv libxcb-cursor0 ros-jazzy-plotjuggler-ros
python3 -m venv --system-site-packages ~/expmaster-venv
~/expmaster-venv/bin/pip install -e "/mnt/c/Users/owner/Documents/perturbation-ui[dev]"
```

## Start the application

In a WSL Bash terminal:

```bash
source /opt/ros/jazzy/setup.bash
source /mnt/c/Users/owner/Documents/riser-control-main/riser-control-main/install/setup.bash
~/expmaster-venv/bin/expmaster --riser
```

EXPMASTER_BACKEND=riser selects the same backend. On Windows, --riser reports
that the application must run beside ROS inside WSL.
EXPMASTER_RISER_WS overrides the full path to the workspace install/setup.bash.
ExpMaster reuses a sourced Jazzy environment when it resolves RISER bringup from
that workspace. Otherwise it sources both setup scripts with a 120-second
timeout. Set EXPMASTER_RISER_ROS_SETUP_TIMEOUT_S to override that timeout.
EXPMASTER_RISER_HEADLESS=1 selects headless simulation settings.
EXPMASTER_RISER_BAG_TOPICS overrides the comma-separated recording topics.
The tab's Headless Gazebo checkbox controls each explicit launch.

## Run the lab sequence

1. Select Simulation in the Parameters sidebar. Load or create a perturbation
   library in Generator. Session and researcher fields are in Parameters.
2. Open RISER and press Launch RISER. Wait for HOMED: home logs and settling
   must both complete. Use Attach only for a launch that is already running.
3. Keep the platform empty and press Tare empty platform.
4. Press Spawn participant. The visual model uses the Fixed subject dimensions.
5. Press Weigh subject. The force-plate mass and standing tare are captured.
6. Press Engage pendulum. Calibration and pendulum swap in one strict request.
7. Select the AP-torque library variable and choose a recording folder.
8. In Schedule, arm a trial. Rest uses simulation time; playback starts when
   preparation and recording are ready. The trial then completes automatically.

Only the mapped AP-torque channel reaches RISER ankle_wrench torque.x.
Its unit must be N m; other variables are preview-only. The CSV must have finite
samples, zero endpoints and values within the configured cap. Nothing is repaired.
The CSV period comes from the library sample rate, overriding the Parameters value.
Parameters mass 0 uses the measured/carried subject mass; a positive value overrides it.
Reconfiguration clears RISER's measured mass, so later trials carry the first weighing
into the pendulum's mass parameter and capture a new standing tare.

## Abort and return home

The persistent ABORT control aborts an armed/running trial. Abort RISER motion
in the RISER tab also stops the motion and faults an active trial.
ABORT disables perturbations, deactivates the pendulum and restores stock controller
parameters. The robot holds its current pose; it does not move home.
The saved Parameters file and visual dimensions are kept.
Return to home is a separate confirmed action that re-runs calibration, requiring
about 12+ simulated seconds. Never use it as an implicit part of ABORT.

## Recordings and live plots

Every trial starts a separate ros2 bag recording with mcap storage and simulation
timestamps. The destination is a unique child of the selected folder. Prefer a WSL
folder such as /home/<user>/expmaster-bags; Windows-mounted drives can be slow.
Last recording shows a destination only after metadata.yaml is present.
Check it later with ros2 bag info <directory>.

Open live plot starts the UI-owned PlotJuggler process with four tabs: AP torque,
joint states, plate forces and subject mass. If asked Start Streaming?, press Yes
and OK in the topic dialog. Subject-mass curve naming needs target verification
(research A7); adjust the single SUBJECT_MASS_CURVE constant if necessary.
PlotJuggler is for live monitoring only; recorded-bag review is outside this phase.

## Limitations and troubleshooting

- Real mode hides the simulation workflow. Running in Real mode requires a
  physical RISER backend that supports homing.
- Models provides a local pendulum preview and motor selection controls. It
  does not alter the Gazebo model or send commands to physical motors.

- No hardware or EtherCAT integration; no ML participant balance.
- Segment lengths change visuals only; stock inertia and ankle gains stay fixed.
- Parameters change between trials. Invalid input is refused and listed verbatim.
- LabVIEW-only parameters remain saved but do not affect this RISER controller.
- Simulation seconds can run slower than wall time. A stalled /clock faults a trial.
- Restart the launch to return to an empty platform or replace an existing participant.
- Run only one RISER launch. Stop a manually launched session yourself; Attach
  never gives ExpMaster ownership of that external launch.
- If a Qt xcb plugin is missing, check libxcb-cursor0 and try QT_QPA_PLATFORM=xcb.
- All nodes need the same ROS_DOMAIN_ID. Start the UI in a sourced ROS terminal.
- Closing ExpMaster stops its owned recorder, PlotJuggler and launch processes.

## Verification

Windows-safe unit tests use fake ports and never start Gazebo.
The opt-in tests/test_riser_gazebo_e2e.py requires Linux, rclpy and RISER_WS and
must be run only after the human checkpoints in plan 06-17. A skipped integration
test is not evidence of a successful target run.
