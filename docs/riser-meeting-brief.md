# RISER architecture and integration review

Meeting briefing • 25 November 2026

**Purpose:** Explain what the RISER repository provides, what has been demonstrated, what its limitations mean for experiments, and how it can connect to the perturbation UI and myRIO. The recommended next milestone is a verified GUI-to-Gazebo experiment workflow. Physical robot deployment requires additional driver, calibration, and safety work.

**Review scope:** The local `riser-control-main/riser-control-main` checkout, its nine packages, launch and configuration files, controller and simulator implementations, model evidence, test definitions, and available build logs. The perturbation UI entry point and unfinished RISER adapter were also checked. This was a source and evidence review; no new robot commands, hardware operations, builds, or tests were executed. The extracted checkout has no `.git` directory, so findings identify paths rather than an upstream commit. Source references are collected at the end.

## 1 Executive assessment

RISER is a ROS 2 and ros2_control platform for developing a balance robot in simulation. It includes a CAD-derived robot model, independent backboard and footplate pitch, coordinated lateral motion, two simulated force plates, homing, wrench processing, a sagittal robot controller, and a simplified participant model. It already supports a documented AP torque perturbation experiment. It is a useful simulation foundation, but it is not a completed physical robot control system. [S1–S9]

| Area | Current conclusion | Evidence and boundary |
| --- | --- | --- |
| Software build | Confirmed successful | All nine packages returned exit code 0 in the 23 November build log. |
| ROS and Gazebo startup | Confirmed in the user's session | Gazebo server and GUI processes, controller manager, and simulation clock were reported. GUI rendering and trajectory accuracy were not established by those process listings. |
| Controller activation | Confirmed in the user's session | Position controller, joint broadcaster, ankle-wrench provider, and ankle-wrench broadcaster were active. |
| Motion and force feedback | Implemented | Source exposes position/velocity commands and measured simulation states. A quantitative motion trial has not been supplied in this conversation. |
| Homing and participant experiment | Implemented, not session-verified | Procedures and source exist; no completed homing, tare, weighing, and participant-run results were supplied here. |
| Automated tests | Present, execution not verified | Test definitions cover substantial numerical and interface behavior. No saved test-result XML or test run directory was found in the reviewed build/log trees. |
| Physical EtherCAT robot | Not implemented | Driver explicitly refuses configuration; no bus is opened. |
| Perturbation UI connection | Incomplete | Read-only adapter and tab drafts exist but are not wired into application startup or MainWindow. No verified GUI-to-RISER execution exists. |

**Suggested meeting statement:** “We have built and started the RISER simulation and confirmed its controllers are active. The repository contains the main simulation and AP perturbation components. Our next task is to integrate a supervised GUI workflow and verify it in Gazebo. EtherCAT hardware control and experimental safety validation remain separate work.”

## 2 What the robot represents

RISER models a participant-supporting balance robot. Backboard pitch and footplate pitch are independently controlled. Torso and hip carriages can move laterally; the normal public interface coordinates both slides using a single medial–lateral angle. AP means anterior–posterior, or forward/backward. ML means medial–lateral, or sideways. A wrench is a force vector plus a torque vector. [S2, S3]

| Interface | Coordinate order | Units |
| --- | --- | --- |
| Public angular commands | `backboard_pitch`, `foot_plate_pitch`, `ml_angle` | rad or rad/s |
| Independent actuator commands | `top_actuator`, `torso_actuator`, `hip_actuator`, `bottom_actuator` | m or m/s |
| Internal kinematics coordinates | Frame pitch, torso slide, hip slide, foot pitch | rad, m, m, rad |

These orders are different. Integration code should resolve named interfaces rather than assume all four-element or three-element arrays have the same meaning. Direct effort commands are not offered by the public command-mode selection, even though the simulator internally applies physical forces and torques.

Operational neutral is a vertical backboard, flat footplate, and centred carriage contact points. The standalone mapping library retains the original CAD-relative coordinates; the Gazebo adapter applies fixed neutral offsets. Neither convention supplies session encoder calibration.

The independent linkage mapping converts positions and velocities between joint coordinates and actuator strokes. Its Jacobian relates stroke speed to joint speed. ML coordination is separate: `y_torso = h_torso × tan(ML)` and `y_hip = h_hip × tan(ML)`, with configured heights 1.348575 m and 0.6215 m. This explains why a single ML request produces different torso and hip travel. [S3]

## 3 Architecture and package responsibilities

The current simulation has two main paths:

```text
Motion request
  → trajectory or velocity controller
  → ros2_control command interfaces
  → RISER Gazebo adapter and coordinate mapping
  → simulated forces and torques
  → robot motion and sensor measurements

Force plates
  → validity checks and physical-axis conversion
  → ankle-wrench aggregation and tare
  → optional synthetic AP torque
  → inverted-pendulum controller
  → backboard velocity command
```

The controller manager owns controller lifecycle and interface claims. A controller must claim the command interfaces it writes. Reading another controller's exported state is distinct from commanding its reference interfaces. The ankle-wrench controller is chainable because it exports state; `is_chained=False` in the observed status does not mean its output is unavailable. [S4, S6]

| Package | Main responsibility | Important entry points |
| --- | --- | --- |
| `riser_bringup` | Starts the system and supplies robot description, parameters, world, bridges, and state adapters | `launch/control.launch.py`, `urdf/riser.urdf.xacro`, `config/controllers.yaml` |
| `riser_kinematics` | ROS-independent C++17 linkage and ML mappings | `mapping.hpp`, `lateral.hpp`, `command_mode.hpp` |
| `riser_gazebo` | Implements simulated actuator control, physics timing, sensors, switches, and mode changes | `src/riser_system.cpp`, `src/physics_clock_plugin.cpp` |
| `riser_hardware` | Declares the intended hardware boundary and mapping types | `src/ethercat_boundary.cpp` |
| `riser_calibration` | Runs sequential actuator homing | `src/calibration_controller.cpp` |
| `riser_wrench_aggregation` | Transforms and combines force plates; provides tare, weighing, and AP perturbations | `wrench_aggregation_logic.hpp`, `torque_perturbation.hpp` |
| `riser_inverted_pendulum` | Computes the robot's sagittal backboard velocity response | `inverted_pendulum_logic.hpp` and ROS controller adapter |
| `riser_human_balance` | Supplies a simplified participant with ankle balance and backboard coupling | `human_balance_system.cpp`, `ankle_balance.hpp`, `models/participant.sdf` |
| `riser_subject_simulation` | Applies externally specified world-frame wrenches to simulated plates | `wrench_plugin.cpp`, `scripts/wrench_input.py` |

C++ implements the control and simulation plugins. Python implements launch orchestration, utilities, model generation, and the small external-wrench GUI. Configuration uses YAML/JSON; URDF/Xacro describes the robot, and SDF describes the Gazebo world and participant. The existing external-wrench GUI uses PyQt5; our perturbation UI uses PySide6. They should communicate through interfaces rather than combine both Qt bindings in one process.

## 4 Simulation modes and timing

`backend:=mock` is the launch default and uses mock control hardware without Gazebo physics. `backend:=gazebo` provides the physical simulation. `backend:=ethercat` creates an unfinished hardware boundary and leaves it unconfigured. Actuator command modes and participant support currently require Gazebo. [S1, S2, S10]

Position mode uses a JointTrajectoryController. Velocity mode uses a ForwardCommandController. Angular and actuator modes each have position and velocity variants. Runtime switching checks that a complete command family is selected; mixed or partial families are rejected. The simulator reseeds references from feedback and clears velocity commands on a mode transition. With no motion controller, its servo holds the captured pose; that is different from deactivating the hardware component, which removes drive effort. [S2]

| Timing item | Configured value | Interpretation |
| --- | --- | --- |
| Physics step | 1 ms | Simulation integration interval |
| Controller-manager update | 1000 Hz | Configured simulation control rate |
| Force-plate sensors | 1000 Hz by default | Set by `force_plate_rate`; transport remains asynchronous |
| Physical joint-state publication | 100 Hz | For physical-state/TF inspection |
| Optional ankle plot broadcaster | 25 Hz | Appropriate for live display, not a complete high-rate recording |
| Participant telemetry | At most about 50 Hz | Published when connected, based on a 0.02 s simulation interval |

The world requests a real-time factor of 1.2; this is not evidence that the computer achieves it. Rendering, contacts, CPU load, and scheduling affect wall-clock speed. The custom physics-clock plugin provides exact physics-step context to the adapter. `RiserSystem/read_time` stamps a read cycle; ROS `/clock` message delivery does not determine the adapter's integration interval. [S2, S9]

Force-plate source samples are validated against simulation time with a default 0.1 s timeout. Unavailable values become NaN with `valid=0`. A common read-cycle timestamp does not prove that both plates sampled simultaneously; the read cycle can reuse the latest received sensor sample.

## 5 Measurement and experiment logic

### Force plates and ankle wrench

The two plate topics report force in N and torque in N·m at plate surface centres. Their Gazebo-frame convention includes positive upward support force. The controller state interfaces convert to physical axes, and the aggregated ankle frame rotates with the footplate: X left, Y forward, Z down at neutral. These components must not be labelled as fixed world-frame values. [S2, S4]

Processing applies optional matrices and scalar gains, sums forces, shifts torques using `plate torque + moment arm × plate force`, subtracts a tare, then adds the enabled AP perturbations to `torque.x`. Arbitrary configured matrices are experimental transforms, not automatically geometric frame rotations. Factory sensor calibration is retained as reference data and bypassed for simulated SI-unit readings.

Three preparation operations are different:

| Operation | Purpose | Conditions and effect |
| --- | --- | --- |
| Empty tare | Measure the unloaded platform baseline | Flat plate; clears the previously measured mass |
| Measure mass | Estimate supported participant mass | Requires empty tare and flat plate; uses vertical load magnitude divided by 9.81 m/s² |
| Standing tare | Define the standing posture as the wrench zero | Replaces the six-component offset; retains empty baseline and measured mass |

Each capture averages one second of valid read-cycle data. Empty tare and weighing require footplate pitch within 0.01 rad of flat. This is an offset/weight preparation routine, not complete dynamic force compensation or an automatic stillness guarantee. Plate weight and inertial loads change during motion; a constant tare cannot remove all of them. Parameter changes require deactivation and reconfiguration. [S4]

### Homing

Calibration proceeds top → torso → hip → bottom. Each axis seeks its lower switch, seeks its upper switch, then commands home. Home is halfway through measured travel for the first three axes and one quarter from the lower switch for the bottom. Simulated switches are inset 3 mm from hard stops. Each phase has a 180 s simulation-time timeout. Invalid feedback, contradictory switches, or timeout fail the sequence while retaining the last targets. [S5]

The completion condition is that the command reaches the home target. It does not certify measured settling, hardware encoder zero, or safe participant occupancy. A GUI needs explicit progress/failure/settling status rather than treating controller activation as “homing complete.”

### Robot and participant controllers

The robot's inverted-pendulum controller currently computes the backboard velocity only; ML and footplate velocity outputs remain zero. It snapshots a measured or overridden participant mass at activation and uses height, viscosity, anthropometric coefficients, ankle torque, and the controller period. It integrates model acceleration and clamps the commanded backboard rate. Several broader experimental parameters remain listed as future work. Invalid input yields zero velocity output and an error; a finite timestamp alone is not an independent end-to-end freshness watchdog. [S6]

The participant is a separate Gazebo model: 1.70 m, 70 kg, a sagittal ankle hinge, and a pitch spring/damper coupling to the backboard. Both visible feet form one rigid base welded to the left plate, so use the summed force signal for weighing and do not infer realistic bilateral foot loading. Upright ankle feedback is a PD model limited to ±120 N·m; strap torque is limited to ±160 N·m. An optional ankle pulse lasts 0.65 s. This supports functional controller experiments, not validated human biomechanics or ML balance. [S9]

### Three different perturbation mechanisms

1. **Synthetic ankle torque:** Added to the processed measurement before the robot pendulum controller reads it. This changes what the robot controller perceives; it is not a direct motor-torque or myRIO analog-output command.
2. **Participant ankle pulse:** A physical torque contribution in the simulated participant model.
3. **External plate wrench:** A world-frame load applied by the subject-wrench plugin to a simulated force plate.

These mechanisms must be named separately in the UI and experiment records. Enabling more than one changes the experiment. The external-wrench GUI starts with nonzero values of 1 in each force/torque component; its plugin retains the last command without a timeout. Closing that GUI does not explicitly zero the retained load. Use `wrench_input:=false` for an isolated participant/AP experiment. [S7, S9, S11]

## 6 AP waveform support and GUI implications

The built-in multisine contains five linearly spaced frequencies between configured low/high bounds, equal-amplitude zero-phase sine components, and 0.5 s fade-in/fade-out. Its `peak` parameter bounds the summed waveform after division by five; it is not a promise that every finite record reaches that peak. No log-spacing selector is present in this generator. [S7]

CSV playback accepts one finite torque value in N·m per line, no header or time column, at least two samples, and zero first/last values. The sample period is configured separately. The file is loaded before activation; playback uses linear interpolation against read time, runs once, and returns to zero. Editing a file does not update an already configured controller. CSV and multisine add together when both are enabled. The reviewed validation does not establish an experiment-specific cap on their combined amplitude. [S7]

`play_perturbation` reports that playback was queued, not that the full trial completed successfully. There is no dedicated CSV cancellation service among the implemented perturbation services. Invalid input/deactivation resets playback, but deactivating a provider also affects its consumers. A GUI Abort workflow therefore needs a defined robot-side contract; switching a button label or sending a neutral position is insufficient.

| Researcher control | Existing endpoint or mechanism | Integration work |
| --- | --- | --- |
| Connection and controller status | `/controller_manager/list_controllers` | Async client, timeout, stale status |
| Move to a pose | `/riser_position_controller/joint_trajectory` | Units, validated limits, feedback; verify action endpoint for completion/cancellation |
| Velocity command | `/riser_velocity_controller/commands` | Hold/timeout/stop policy; avoid persistent unattended velocity |
| Home robot | Activate `calibration_controller` in actuator mode | Progress, fault and measured-settling contract |
| Empty tare / standing tare | `/ankle_wrench/tare`, `SetBool` true / false | Preconditions, request progress and response handling |
| Measure mass | `/ankle_wrench/measure_mass`, `Trigger` | Require successful empty tare and show measured result |
| Multisine on/off | `/ankle_wrench/set_multisine`, `SetBool` | Configure before activation and show actual acknowledged state |
| Play prepared CSV | `/ankle_wrench/play_perturbation`, `Trigger` | Prepare/upload/configure first; add completion and abort semantics |
| Live position display | `/g5_plot/joint_states`, `/riser/physical_joint_states` | Name-based extraction, frames, units, bounded display updates |
| Ankle-wrench display | `/ankle_wrench_plot_broadcaster/dynamic_joint_states` (25 Hz on a6e1541; the 1 kHz ankle_wrench_state_broadcaster was removed) | Decode named fields, sample time and valid flag |
| Before/after perturbation plots | `/riser/plot/ankle_before_perturbation`, `/riser/plot/ankle_exported` | Enable `plot_telemetry`; distinguish display from recording |

The ROS graph should be inspected on the installed build before finalizing endpoint names, action availability, and QoS. The source already establishes the named services and topics above; a service's existence does not mean its preconditions are satisfied.

## 7 Geometry and model limits

| Coordinate | Estimated geometric range |
| --- | --- |
| Backboard pitch | −13.18° to +12.40° |
| Footplate pitch | −27.42° to +12.65° |
| Coupled ML angle | Approximately ±13.95° |
| Top, torso and hip actuator strokes | −335 to +335 mm |
| Bottom actuator stroke | −80 to +240 mm |

These ranges derive from approximate user-measured travel and canonical linkage geometry. They are not approved participant operating limits or certified collision limits. The reported +6° operating policy in the motion-envelope report is not implemented as a separate software-limit layer. [S3, S8]

The active Gazebo Xacro derives speed caps from each axis's travel divided by one second. Consequently, Gazebo does not simply use the slower baseline `velocity` entries in `kinematics.yaml`: its pitch caps are about 0.4464 and 0.6993 rad/s, and ML about 0.4633 rad/s. These are provisional simulation settings. Use the generated robot description when auditing actual configured limits. [S2, S8]

The reduced pitch dynamics table covers only CAD angles ±0.08 rad, approximately ±4.58°. Larger geometric travel holds the table's endpoint coefficients rather than extending the dynamics. The omitted rods/stages are represented by reduced inertia, gravity, and damping, with acceleration feedback delayed by one physics step. Full-travel dynamic accuracy has no quantified error bound. CAD materials and densities also include estimates; source CAD and extraction tools are not bundled. [S8]

Effort feedback in the Gazebo adapter includes commanded equivalent actuator efforts derived using virtual work. It is not measured motor force or reconstructed bearing load. That distinction matters for both graph labels and interpretation of experimental results. [S2]

## 8 Verification and readiness gaps

The build log records successful completion of all nine packages on 23 November. The user's subsequent session reported an active position controller and three measurement/broadcast controllers, plus a clock sample at 95.34 s. These establish build/startup progress, not a passed complete experiment or real-time performance. [S12]

The repository includes tests for:

- Linkage mapping, inverse branches, Jacobians, Python parity, geometry provenance, ML residuals, and allocation behavior.
- Command-family switching, reference rates, and force-plate validity, timestamps and stale data.
- Tare/weighing and perturbation interpolation, summation, endpoints and invalid-data reset.
- Pendulum rate limiting and participant ankle/strap calculations.
- Xacro interfaces, neutral geometry, bounds and startup modes.

Test presence is not evidence of test success. The next verification run should retain `colcon test` and `colcon test-result --verbose` output, then add a recorded Gazebo scenario covering homing, tare, mass, mode switch, perturbation, cancellation, stale telemetry, and restart. No equivalent complete automated scenario was established by this review. [S13]

| Gap | Practical consequence | Recommended next evidence |
| --- | --- | --- |
| EtherCAT implementation absent | Cannot operate the real robot through this backend | Verified topology, PDO mapping, drive enable and fault handling |
| No unified experiment lifecycle | GUI cannot infer READY/ARMED/COMPLETE from controller activation | Robot-side preparation/start/completion/abort state contract |
| Homing is command-complete | Home message can precede physical settling | Measured position/velocity tolerances and settling duration |
| Incomplete hardware protections | Simulation bounds do not establish participant safety | Encoder calibration, watchdogs, interlocks, approved force/speed/position limits |
| Approximate dynamics beyond table | Wide-travel simulation may misrepresent response | Regenerated CAD tables and measured model validation |
| High-rate execution not benchmarked | 1000 Hz configuration can be mistaken for guaranteed timing | Loop latency/jitter and simulation real-time-factor measurements |
| Cross-device time not integrated | myRIO and robot recordings cannot automatically be aligned | Clock definition, synchronization method, timestamps and uncertainty |
| Trial recording not unified | A plot or delivered service request is not a complete experiment record | Configuration IDs, waveform identity, timestamps, events and loss checks |

Several paths are written with fixed storage and configuration outside update, especially the kinematics and wrench logic. The entire Gazebo/homing stack is not a hard-real-time hardware implementation: some paths allocate, publish, lock, log, or throw exceptions. Reusing its architecture does not certify hardware timing.

## 9 Integration with the perturbation UI and myRIO

The perturbation UI already provides library selection, waveform previews, scheduling, an experiment state model, and myRIO monitoring/playback code. Its current composition root selects the mock experiment backend or a myRIO executor. It does not select a RISER execution adapter. The drafted `robot_interface.py`, `riser_ros.py`, and `robot_tab.py` are not connected to `main.py`/`MainWindow` and have not been verified as a working feature. [S14]

The intended architecture should preserve the project's existing boundary:

```text
Researcher GUI
  → Experiment manager and validation
  → Prepared waveform and explicit robot operation
  → ROS adapter
  → RISER controller and hardware abstraction
  → Gazebo first, physical hardware after validation

myRIO acquisition → timestamped data and recording → monitor/analysis
```

ROS communication should run outside the Qt rendering path. The UI presents status and sends supervisory requests; it must not generate the robot's real-time control samples. Use the Ubuntu/Jazzy environment for the first ROS-enabled GUI test so `rclpy` and the simulation share an environment. Keeping the production GUI on Windows is a separate deployment choice requiring a defined bridge or supported ROS environment.

The UI's variable-specific A–F perturbation library is broader than RISER's current single AP torque input. Initial integration should explicitly map one selected variable to `ankle_wrench/torque.x`, validate N·m units, zero endpoints, sampling and amplitude, and prepare the CSV before controller activation. Unsupported variables must be rejected or clearly left unmapped. A voltage waveform for myRIO AO is not interchangeable with a robot torque waveform.

myRIO can remain an external sensor/acquisition subsystem. Its USB/Wi-Fi/SSH/UDP paths do not automatically create ROS topics, synchronize it with Gazebo, or make it the robot's real-time master. If myRIO is to coordinate hardware triggering or become the system master, the timing, ownership, and failure behavior must be specified explicitly.

Recommended implementation milestones:

1. **Telemetry:** Wire the read-only adapter into the UI; verify controller status, positions, wrench validity, disconnects and stale-data presentation against Gazebo.
2. **Supervised preparation:** Add typed pose requests, homing progress, tare and weighing with controller-mode and experiment-state interlocks.
3. **Experiment execution:** Prepare one AP waveform, establish completion/cancel/abort semantics, and connect the existing UI state machine to acknowledged robot state.
4. **Recording and synchronization:** Record commands, applied perturbation, measurements, controller events and myRIO data with explicit clock relationships.
5. **Hardware readiness:** Implement and validate the EtherCAT driver and protection mechanisms independently before physical experiments.

## 10 Decisions for the meeting

| Decision | Proposed starting point |
| --- | --- |
| First integrated experiment | One AP ankle-torque perturbation in Gazebo with the simulated participant |
| GUI deployment for the prototype | Run the existing PySide6 application inside Ubuntu/WSL with a ROS adapter |
| Motion ownership | One complete command family and one supervising experiment manager |
| Stop semantics | Define separately: cancel a trajectory, stop a perturbation, hold position, disable drives, emergency stop |
| Accepted operating envelope | Choose experimental limits independently of geometric travel and provisional simulator caps |
| myRIO role | External acquisition initially; decide later whether it supplies synchronization triggers |
| Evidence required before declaring integration complete | Automated test results plus a recorded end-to-end Gazebo run, including failure and abort cases |
| Physical hardware work owner | Assign EtherCAT, encoder/homing calibration, interlocks and measured timing responsibilities |

Suggested meeting sequence: confirm simulation progress; explain the two signal paths; choose the initial AP experiment; agree on UI/robot operation contracts; assign hardware and model-validation gaps; agree on acceptance evidence.

## Appendix A Reproducible simulation entry points

These commands are for Ubuntu with ROS 2 Jazzy and the built workspace sourced. They start or inspect simulation; they do not establish hardware readiness.

```bash
source /opt/ros/jazzy/setup.bash
cd /mnt/c/Users/owner/Documents/riser-control-main/riser-control-main
source install/setup.bash

# Basic simulation without extra plotting or external loads
ros2 launch riser_bringup control.launch.py \
  backend:=gazebo plot:=false wrench_input:=false
```

In a second sourced terminal:

```bash
ros2 node list
ros2 topic list -t
ros2 service call /controller_manager/list_controllers \
  controller_manager_msgs/srv/ListControllers '{}'
ros2 topic echo /clock --once
```

Use `ros2 launch riser_bringup control.launch.py --show-args` to inspect launch options. After stopping the basic launch, `backend:=gazebo command_mode:=actuator_position calibrate:=true human:=true plot:=false wrench_input:=false` starts the documented preparation scenario. Complete homing/settling, empty tare, participant spawn, weighing, standing tare, and the strict controller switch in that order; follow the source tutorial for full commands. Avoid activating competing motion controllers.

For test evidence:

```bash
colcon test
colcon test-result --verbose
```

## Appendix B Documentation discrepancies

- The root README says subject dynamics and a balance controller are not implemented, despite the participant and pendulum implementations and tutorial. Treat that sentence as stale.
- The root README describes zero as the saved CAD pose. The current Gazebo implementation uses operational neutral; the standalone mapping library remains CAD-relative.
- The configuration guide contains a startup-only command-family statement. The implementation has runtime `prepare_command_mode_switch` and `perform_command_mode_switch` hooks.
- The motion-envelope report lists older low rate caps. Current Gazebo Xacro derives travel-per-second caps; other backends retain baseline values.
- Some model prose predates participant support. The existence of a participant model still does not establish validated human mechanics.
- Four package manifests retain `TODO: License declaration`: `riser_calibration`, `riser_inverted_pendulum`, `riser_subject_simulation`, and `riser_wrench_aggregation`. Clarify their licensing before external redistribution.

These inconsistencies should be corrected in the source repository before the documentation becomes an integration specification. No source files were changed during this review.

## Appendix C Source and evidence index

All RISER paths are relative to `C:\Users\owner\Documents\riser-control-main\riser-control-main`. UI paths are relative to `C:\Users\owner\Documents\perturbation-ui`.

| Reference | Files inspected or evidence used |
| --- | --- |
| S1 | `README.md`; `src/riser_bringup/launch/control.launch.py`; all nine `package.xml` manifests |
| S2 | `src/riser_gazebo/README.md`; `src/riser_gazebo/src/riser_system.cpp`; `src/riser_bringup/urdf/backends.xacro` |
| S3 | `src/riser_kinematics/README.md`; mapping/ML/command-mode headers and test definitions; `evidence/README.md`; canonical mapping JSON provenance |
| S4 | `src/riser_bringup/config/README.md`; `controllers.yaml`; wrench controller and `wrench_aggregation_logic.hpp` |
| S5 | `src/riser_calibration/src/calibration_controller.cpp`; homing parameters in `controllers.yaml` |
| S6 | `src/riser_inverted_pendulum/include/riser_inverted_pendulum/inverted_pendulum_logic.hpp`; its controller adapter; `reports/controller-development.md` |
| S7 | `src/riser_wrench_aggregation/include/riser_wrench_aggregation/torque_perturbation.hpp`; service definitions; `config/perturbation-tutorial.md` |
| S8 | `reports/model.md`; `reports/motion-envelope.md`; `urdf/model/kinematics.yaml`; `config/control_coordinates.json`; `urdf/riser.urdf.xacro` |
| S9 | Participant logic and system plugin; `src/riser_human_balance/config/pendulum.yaml`; `riser_world.sdf`; `physics_clock_plugin.cpp` |
| S10 | `src/riser_hardware/src/ethercat_boundary.cpp` |
| S11 | `src/riser_subject_simulation/src/wrench_plugin.cpp`; `scripts/wrench_input.py` |
| S12 | `log/build_2026-11-23_21-18-26/events.log`; user-supplied build and ROS runtime outputs from 23 November |
| S13 | Package CMake test registrations; `src/*/test/`; absence of saved test-result XML in reviewed build/log directories |
| S14 | UI `main.py`, `main_window.py`, `backend/interface.py`, and the three unconnected RISER draft files |

This briefing is a meeting-oriented engineering review, not a hardware commissioning sign-off or an exhaustive line-by-line code audit.
