# Phase 7: RISER dev backend alignment - real robot and Gazebo through one interface - Research

**Researched:** 2026-12-04
**Domain:** ROS 2 Jazzy / ros2_control adapter retarget (Python, rclpy behind ports, pytest fakes); dev backend `riser-control-development` (read-only)
**Confidence:** HIGH on dev-backend facts (read from source), MEDIUM on runtime behaviour that was not executed (no dev workspace is built yet), LOW on real-robot network/DDS (unverified by the backend team too)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **D-01:** **ARM = controller switch to `inverted_pendulum` -> VERTICAL** (holds zero velocity; this is where a future delay buffer fills). **START = `~/activate_pendulum` (PENDULUM_ACTIVE) then start the AP perturbation** (multisine / CSV as in Phase 6). "Activate is not start."
- **D-02:** **ABORT = stop perturbation (multisine/CSV) + `~/return_to_vertical`**, controller stays active and ends in VERTICAL; experiment state -> ABORTED. Replaces Phase 6 "deactivate -> hold current pose". ABORT must stay available in every RUNNING sub-state.
- **D-03:** **Normal trial end = automatic `return_to_vertical`**; the UI waits until the pendulum reports VERTICAL (settled) before COMPLETE / arming the next trial. Backend refuses state requests while RETURN_TO_VERTICAL - the UI must not send them and must show "returning...".
- **D-04:** **Backend-initiated exit from PENDULUM_ACTIVE** (separation limit forcing RETURN_TO_VERTICAL, controller deactivated/errored, hardware fault) **= treated as ABORT with the backend reason** shown in the error panel; perturbation and recording stop, the bag is kept, the trial is marked ABORTED and must be re-armed.
- **D-05:** The pendulum state (INACTIVE / VERTICAL / PENDULUM_ACTIVE / RETURN_TO_VERTICAL) is shown live in the UI (status strip / RISER tab). Planner decides how it is read (the dev controller has no state topic - see research item R-1).
- Carried forward from Phase 6: only AP ankle torque perturbs (`ankle_wrench` multisine + CSV, `torque.x`); one library variable mapped, others preview-only. RECORD = `ros2 bag record` to a user-chosen folder, one bag per trial; PlotJuggler for live monitoring; pyqtgraph for in-app previews. UI owns launch as a managed subprocess, can also attach; rclpy only inside the ROS port, lazily imported; all logic tested behind fakes. Measured mass is carried forward between trials (reconfiguring `ankle_wrench` wipes tares/mass).
- **D-06:** Pendulum `mass` must be **> 0** (dev `prepare()` rejects <= 0, default 70). The Phase 6 rule "0 = use measured" is replaced: the UI writes the measured mass (from `/ankle_wrench/measure_mass` -> `subject_mass_kg`) or the researcher's value; a non-positive value is a validation error, never sent. Parameters schema default changes accordingly.
- **D-07:** Joint/actuator names are `*_motor` (e.g. `bottom_motor`); launch is `control.launch.py backend:=mock|gazebo|ethercat enabled_axes:=... pendulum_mode:=footplate|backboard|ml wrench_input:=...`; real robot via `ethercat.launch.py drive_backend:=real|mock force_plates:=... commissioning_disabled:=...`. All names/args come from config, not hard-coded.
- **D-08:** Pendulum model params (mass, height, viscosity, gravity, max_rate, soft limits) are **live-editable within the startup hard bounds**; `mode` change requires deactivate -> unconfigure -> set -> configure -> activate (between trials only). "Fixed/Before" lock levels from the Parameters tab still apply: no edits while RUNNING.

### Claude's Discretion (defaults chosen safety-first)
- **Real-robot safety gating:** the UI never sets `commissioning_disabled:=0` silently - enabling motion on the real robot is an explicit, confirmed researcher action shown persistently. ARM/START are blocked unless every enabled drive reports operation-enabled (`ready=2`), `feedback_valid`, no guard/host fault, calibration valid, and force plates valid (when used). Faults are shown with the host fault code and text. Fault reset / brake / shutdown operations are NOT reimplemented - the operator uses `g5_console`.
- **Launch & connection:** Gazebo and mock bench are launched locally in WSL as in Phase 6. For the real robot the UI **attaches** to an already-running `ethercat.launch.py` on the robot PC (riserms, same ROS_DOMAIN_ID) by default; remote launch over SSH is optional/out of scope unless trivial. Coexist with `g5_console`.
- **Tabs:** fold the uncommitted read-only Robot tab monitor (`robot_interface.py`, `riser_ros.py`, `robot_tab.py`) into the Phase 6 RISER tab/session as the hardware-state + telemetry view, updated to `*_motor` names and `/dynamic_joint_states`. Researcher should commit or confirm that WIP before execution touches it.
- **Delay / damping placeholders:** show "AP delay (max, active)" and "Torque damping" as disabled entries (commented-out schema entries, same pattern as Phase 6 LabVIEW-only parameters), labelled "not yet supported by backend", defaults from V11 reference (damping 15 1/s; max delay 1 s).
- **One movement at a time:** the UI will not activate a jog/CSV profile controller while the pendulum claims the axis, and vice versa; claim conflicts from controller_manager are surfaced as errors, not retried.

### Deferred Ideas (OUT OF SCOPE)
- AP/ML delay buffer and torque-damping time constant as working features - need backend support first.
- V11 model extras: inertia gain, b scaling, load stiffness, stability polynomial, Loram passive torque, `moveTowards` (go to start angle), min-jerk position perturbations, button control, cyclic stability.
- Remote launch of the real robot over SSH; reimplementing g5_console commissioning / fault reset in the UI.
- ML pendulum mode perturbations (only AP torque perturbs).
</user_constraints>

## Project Constraints (from CLAUDE.md)

- Architecture boundary: UI -> Experiment Manager -> library/validation -> prepared buffer -> REAL-TIME BOUNDARY -> ros2_control controller -> hardware. UI never becomes the control loop. The UI-side status poll / observer must stay "UI-side, non-real-time".
- Real-time rules apply to any `ros2_control` update loop; nothing in this phase may add CSV parsing / filesystem / blocking I/O to the C++ side (backend is read-only anyway).
- State machine IDLE/READY/ARMED/RUNNING/COMPLETE/ABORTED/ERROR is explicit and unchanged: START impossible before ARMED; config cannot change while RUNNING; ABORT available while RUNNING; invalid libraries cannot reach READY.
- Safety: no new code connected to physical hardware until the corresponding behaviour is tested with mock/simulated hardware; never bypass safety limits to make a test pass; no destructive system/hardware/deploy commands without explicit user approval.
- GSD workflow: do not silently expand scope; every phase has automated tests where practical and explicit verification evidence.
- Tech direction: Python + PySide6 + pyqtgraph; abstract interface first, rclpy adapter; pytest; "do not introduce additional frameworks without a concrete need" (this research proposes none).
- Dev backend repos are read-only. (`C:/Users/owner/Documents/riser-control-development` has no commits yet - `git log` is empty; treat as a moving target, see Pitfall 12.)

<phase_requirements>
## Phase Requirements

No requirement IDs were assigned. Proposed IDs (add to REQUIREMENTS.md under "RISER dev backend (Phase 7)"):

| ID | Description | Research Support |
|----|-------------|------------------|
| RISER2-01 | Launch/attach retargeted to dev: `control.launch.py` (gazebo) with dev args (drop `calibrate`/`command_mode`, add explicit `pendulum_mode`, `enabled_axes`), `ethercat.launch.py` (mock bench / real) attach-only for real; per-backend-kind expected-controller sets; dev workspace sourcing | Change table, Launch args sections |
| RISER2-02 | Calibration is an explicit action: activate `calibration_controller`, wait until `<pendulum joint>/valid == 1` (and `result.<axis>_motor.valid` params), deactivate; failure text from `/rosout` "Calibration stopped: ..." | Calibration section |
| RISER2-03 | Live pendulum state (INACTIVE/VERTICAL/PENDULUM_ACTIVE/RETURN_TO_VERTICAL/UNKNOWN) via a pure `PendulumObserver` fed by controller activity, service results, joint telemetry | R-1 section |
| RISER2-04 | ARM/START/ABORT/auto-return flow per D-01..D-04 incl. `ABORTED`-with-reason path through `ExperimentController`; waits for settled VERTICAL before COMPLETE | Flow section |
| RISER2-05 | Hardware-state monitor (per-drive ready/feedback_valid/host_fault/fault_code/discovered, calibration valid, wrench valid, commissioning inhibited) shown live and gating ARM/START; WIP Robot tab folded in | Hardware state section |
| RISER2-06 | Mass > 0 rule, schema migration (`max_backboard_rate_rad_s` -> `max_rate_rad_s`, new soft-limit/gravity entries, mass default), live-edit of model params with pre-validation and verbatim backend rejection reasons | Parameters section |
| RISER2-07 | One-movement-at-a-time guard (list_controllers `claimed_interfaces` + known profile names) and surfaced `switch_controller` refusals | R-6 section |
| RISER2-08 | Backend kinds (GAZEBO / MOCK_BENCH / REAL): time source (sim `/clock` vs wall), bag topics per kind, CSV hand-off to a robot-visible path | Backend kinds section |
| RISER2-09 | Disabled placeholders for AP delay (max, active) and torque damping, labelled "not yet supported by backend" | Parameters section |
| RISER2-10 | Real-robot safety gating and human checkpoints (explicit motion-enable confirmation, persistent banner, no silent `commissioning_disabled:=0`, mock/Gazebo evidence before real) | Validation + Security |
| RISER2-11 | All new logic behind ports/fakes on Windows without ROS; AST architecture guards extended | Validation Architecture |
| RISER2-12 | Docs: `docs/riser-gazebo.md` updated + new real/mock-bench procedure; dev workspace build recipe | Environment Availability |
</phase_requirements>

## Summary

The dev backend changes the contract the Phase 6 adapter was written against in five material ways. (1) The **pendulum is now a four-state machine** driven by two Trigger services; the controller publishes **no state** (no topic, no state interface, no parameter - verified in `inverted_pendulum_controller.cpp`), so the UI must *infer* state. The best available inputs are `/controller_manager/activity` (event-driven, reliable + transient_local, Jazzy 4.50.0, verified installed), service success results, and the angle joint's position/velocity from `/g5_plot/dynamic_joint_states`; the same thresholds the controller uses for "settled" (0.002 rad, 0.001 rad/s) can be mirrored. (2) **Calibration is no longer automatic in Gazebo**: `calibration_controller` and `inverted_pendulum` are loaded *inactive* by the launch, so the Phase 6 launch-readiness set, homing detection (log text `bottom_actuator: home commanded`) and the engage switch are all wrong for dev. (3) The **mock G5 bench cannot run the pendulum or `ankle_wrench` at all**: `ethercat.launch.py` raises "ELM3604 force plates require the real backend" for `force_plates:=true` with `drive_backend:=mock`, and `control.launch.py backend:=mock` only spawns `joint_state_broadcaster` + a position/velocity controller. Pendulum/perturbation behaviour can therefore be validated only in Gazebo (and real); the mock bench validates hardware-state display, gating, commissioning inhibit and attach. (4) **Names changed** (`*_actuator` -> `*_motor`; `max_backboard_rate_rad_s` -> `max_rate_rad_s`; pendulum default mode is now `footplate`, so `human:=true` with the Phase 6 backboard participant now REQUIRES an explicit `pendulum_mode:=backboard`). (5) The **real robot has no `/clock`**, no `/riser/physical_joint_states`, no `ankle_wrench_state_broadcaster`, and the CSV must be readable *by the controller host*, so time source, bag topics and CSV path handling must become per-backend-kind.

Wrench/perturbation interface names are unchanged (`/ankle_wrench/tare`, `measure_mass`, `set_multisine`, `play_perturbation`, same types, same CSV format). One hard backend gap for D-02: **there is no service to cancel an in-flight CSV playback** (only controller deactivation or invalid input cancels it). Because the pendulum ignores user torque outside PENDULUM_ACTIVE, `return_to_vertical` neutralises it functionally; the CSV tail still shows in `torque.x` in the bag, so mark the abort in the `/expmaster/trial_event` marker.

**Primary recommendation:** Keep the Phase 6 ports-and-fakes structure; add (a) `BackendKind`, (b) a `TelemetryPort` read surface (hardware snapshot + controller activity + wall/sim time) on `RclpyRosPort`, (c) a pure `PendulumObserver` + `HardwareGate` + `MovementGuard`, (d) a new dev-aligned trial flow (ARM = activate -> VERTICAL; START = activate_pendulum + perturbation; ABORT/auto-end = return_to_vertical), and (e) a small `ExperimentController` hook so a backend-initiated exit becomes ABORTED-with-reason instead of ERROR. Do all of it behind fakes first; validate pendulum behaviour in Gazebo; keep real robot behind explicit human checkpoints.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Pendulum state machine (INACTIVE..RETURN) | ros2_control controller (C++, backend) | - | Backend owns it; UI only requests via Trigger services. Read-only to us. |
| Pendulum state *display/inference* | Backend adapter (`backend/riser/`, Qt-free) | Researcher UI (render only) | Pure Python observer, testable; UI renders `RobotSessionSnapshot` fields |
| ARM/START/ABORT orchestration | Experiment Manager / RiserService worker thread | ExperimentController (state machine unchanged + backend-abort hook) | Non-real-time sequencing of switches/services; never in the UI thread |
| Perturbation waveform (CSV/multisine) playback | ros2_control `ankle_wrench` (real-time boundary) | - | Prepared before RT boundary (CSV export + `configure`), played by controller |
| Hardware readiness / faults | Hardware plugin (`RiserSystem`/Gazebo) state interfaces | Adapter (snapshot + gate), UI (display) | Interfaces exist in `/g5_plot/dynamic_joint_states` |
| Calibration | `calibration_controller` | Adapter (activate/wait/deactivate, explicit) | UI never drives motors itself |
| One-movement-at-a-time | controller_manager + `RiserSystem::prepare_command_mode_switch` (authoritative) | Adapter pre-check (friendly early refusal) | Backend refuses conflicting claims; UI pre-check only improves messages |
| CSV file hand-off | Adapter (writes file) | Robot PC filesystem (real) | `ankle_wrench` reads the path in `on_configure` on the controller host |
| Recording | `ros2 bag record` subprocess (UI-owned) | robot-host recorder (future) | High-rate recording should stay local to riserms (backend report) |
| Real-robot motion enable (`commissioning_disabled`) | Operator via launch/`g5_console` | UI shows state + blocks | Not implemented in UI (decision) |

## Standard Stack

No new external packages. Everything is stdlib + existing project dependencies + ROS 2 Jazzy packages already present in WSL.

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| rclpy (Jazzy) | system, lazily imported in `ros_port.py` only | ROS access | Project boundary rule; AST guard `test_ros_imported_only_by_ros_ports` |
| controller_manager_msgs | ros2_control 4.50.0 [VERIFIED: apt policy in WSL] | `ListControllers`, `SwitchController`, `ControllerManagerActivity` | Already used; `ControllerState` has `claimed_interfaces`, `required_state_interfaces`, `type` [VERIFIED: /opt/ros/jazzy msg file] |
| control_msgs/DynamicJointState | Jazzy | hardware + wrench telemetry | Same type `g5_console` consumes on `/g5_plot/dynamic_joint_states` with `qos_profile_sensor_data` [VERIFIED: g5_console source] |
| std_srvs Trigger/SetBool, rcl_interfaces | Jazzy | pendulum/wrench services, parameters | Unchanged from Phase 6 |
| pytest 8 + pytest-qt | pyproject dev extra | tests | Existing |
| paramiko (existing dep) | `>=3.5,<5` | only if CSV must be copied to the robot PC (Open Question 2) | Already used by `icm_ssh.py`; no new dependency |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `/controller_manager/activity` subscription | poll `list_controllers` at 2-5 Hz | Poll works everywhere and is already implemented; activity is event-driven and catches a controller dropped by an update error immediately. Use activity as primary with a 1 s poll as safety net (activity QoS is verified at source level, not yet on a live graph). |
| New `rclpy` node in WIP `riser_ros.py` | extend `RclpyRosPort` | A second rclpy context/node duplicates connection state; consolidate into the single port (Recommendation 7). |

**Installation:** none. Dev workspace build (not in the repo - see Environment Availability):
```bash
# WSL Ubuntu-24.04, Jazzy. ~/riser-control-development is an exact copy of the Windows dev repo src (verified identical 2026-12-04), not yet built.
source /opt/ros/jazzy/setup.bash
cd ~/riser-control-development && colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release   # RISER_WITH_IGH defaults OFF: Gazebo/mock build without IgH
```
Point `EXPMASTER_RISER_WS` at `.../install/setup.bash` of the dev workspace (Phase 6 default points at riser-control-main).

## Package Legitimacy Audit

No new external packages are recommended for install (Python or ROS). `paramiko`, `PyYAML`, `numpy` are existing dependencies; ROS packages are already installed from the Jazzy apt repo in WSL (`controller_manager 4.50.0`, `ros_gz_sim`, `ros_gz_bridge`, `gz_ros2_control`, `plotjuggler`, `rosbag2`, `rosbag2_storage_mcap`, `control_msgs`, `controller_manager_msgs`, `xacro`, `mock_components` all present [VERIFIED: WSL `/opt/ros/jazzy/share`]). slopcheck not run (nothing to check).

**Packages removed due to slopcheck [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** none

## Architecture Patterns

### System Architecture Diagram

```
Researcher UI (Qt thread; renders RobotSessionSnapshot; never imports backend.riser)
     |  RobotSession protocol (arm/start/abort-ish actions, snapshot())
     v
RiserService (worker threads: job thread + abort thread)         ExperimentController (unchanged states)
  |  begin_trial / start_playback / end_trial  <-- RiserExecutor (UI-side poll; NOT the control loop)
  |      ^ phases: preparing -> prepared -> starting -> playing -> returning -> finished | failed | backend_abort(new)
  |
  +-- PendulumObserver (pure) <- inputs: activity events, service results, angle telemetry, UI requests
  +-- HardwareGate (pure)     <- inputs: HardwareSnapshot  -> list of blocking reasons (ARM/START)
  +-- MovementGuard (pure)    <- inputs: list_controllers (claimed_interfaces, state)
  +-- trial flow (prepare/start/finish/abort)     config_export / csv_export (Phase 6, retargeted)
  |
  v  ports (stdlib-only Protocols)                      ProcessPort (subprocess, bag, PlotJuggler, launch)
RosPort (RclpyRosPort, lazy rclpy)  --- DDS --->  controller_manager / ankle_wrench / inverted_pendulum
  subs: /g5_plot/dynamic_joint_states (best-effort 25 Hz), /controller_manager/activity (transient_local),
        /rosout, /clock (Gazebo only), /robot_description (transient_local, for commissioning_disabled)
  srvs: list_controllers, switch_controller, configure_controller, set_parameters(+_atomically),
        get_parameters, /ankle_wrench/{tare,measure_mass,set_multisine,play_perturbation},
        /inverted_pendulum/{activate_pendulum,return_to_vertical}
============================ REAL-TIME BOUNDARY ===========================
ros2_control: ankle_wrench (adds multisine+CSV to torque.x) -> inverted_pendulum (VERTICAL/ACTIVE/RETURN) -> velocity cmd
  -> Gazebo RiserSystem | mock GenericSystem (no pendulum!) | RiserSystem (EtherCAT G5) -> hardware
```

### Recommended Project Structure
```
src/perturbation_ui/backend/riser/
├── settings.py        # + BackendKind, per-kind expected controllers/topics, time_mode, remote csv dir; fix defaults
├── ports.py           # + HardwareSnapshot, ControllerActivity, time source on RosPort, TRIAL_PHASES += returning, backend_abort
├── pendulum.py        # NEW pure: PendulumState, PendulumObserver, SETTLE_ANGLE_RAD/SETTLE_RATE_RAD_S
├── hardware.py        # NEW pure: parse DynamicJointState -> HardwareSnapshot; HardwareGate; host fault text table
├── movement.py        # NEW pure: MovementGuard over ControllerInfo(+claimed_interfaces)
├── calibration.py     # NEW: activate/wait valid/deactivate (replaces bringup.wait_homed)
├── trial.py           # retarget: prepare (no spawner, dynamic consumers), start (activate_pendulum then CSV), finish (return, wait settle)
├── abort.py           # rewrite: stop multisine + return_to_vertical (+ marker); no deactivate/restore
├── bringup.py/commands.py/ros_port.py/service.py/config_export.py # retarget per change table
backend/robot_session.py  # snapshot += pendulum_state, hardware, backend_kind, gate_reasons, motion_enabled
backend/riser_ros.py + robot_interface.py  # fold into RclpyRosPort; delete or keep as thin adapter (Recommendation 7)
widgets/tabs/riser_tab.py  # + pendulum state, hardware table, gate reasons; robot_tab.py content moves here
tests/fakes_riser.py       # extend FakeRosPort (pendulum services, activity, telemetry, wall clock)
```

### Pattern 1: Pendulum state inference (R-1) - recommended design
**What:** `PendulumObserver` is a pure state tracker; it never talks to ROS. Inputs are method calls from the port reader and the flow code.
**Inference rules** (each rule is derived from `inverted_pendulum_logic.hpp`):
1. Controller lifecycle != `active` -> `INACTIVE` (authoritative: `~/activity` event or `list_controllers`).
2. Lifecycle becomes `active` -> `VERTICAL` (`on_activate` -> `logic_.activate()` sets state and requested state to VERTICAL; it holds zero velocity at the *current* angle, which may not be 0 rad).
3. `activate_pendulum` returned `success=true` -> `PENDULUM_ACTIVE` (request accepted; the controller applies it on the next 1 kHz update). `success=false` means: inactive, already active, or returning (the services never set `message`; disambiguate with rule 1 and the observer's own state).
4. `return_to_vertical` returned `success=true` -> `RETURN_TO_VERTICAL`. It is accepted from VERTICAL as well (then completes within one update if already within tolerance).
5. `RETURN_TO_VERTICAL` -> `VERTICAL` when the angle joint (footplate: `foot_plate_pitch`; backboard: `backboard_pitch`; ml: `ml_angle`, chosen from `get_parameters('inverted_pendulum',['mode'])`) has `|position| <= 0.002 rad` and `|velocity| <= 0.001 rad/s` on fresh telemetry for N consecutive samples (mirror of constants in `return_to_vertical()`; at 25 Hz telemetry hold >= 0.2 s). Because the controller transitions the instant it meets the thresholds, UI "settled" is slightly later - never earlier - than the backend.
6. Backend-initiated PENDULUM_ACTIVE -> RETURN_TO_VERTICAL (ML separation limit only; `separation_limit` state interface exists only for `ml_angle`): detect `ml_angle/separation_limit == 1` in telemetry; for AP footplate/backboard there is NO such forced transition. Unobservable backend-initiated exits for AP are: controller dropped by an update error (lifecycle -> inactive via `~/activity`; `/rosout` text "Deactivating controllers : [...] as their update resulted in an error!" [CITED: ros2_control jazzy controller_manager.cpp]), drive fault (`ready != 2`, `host_fault != 0`), `valid` (calibrated) dropping, `ankle_wrench/valid == 0`.
7. Anything else (no telemetry for > 1 s, contradictory inputs) -> `UNKNOWN`; ARM/START are blocked while UNKNOWN.

**Documented gap (R-1):** state is not exposed. Recommend a non-blocking upstream request to the backend owners: a read-only `inverted_pendulum/state` state interface (or a latched topic). Isolate inference behind `PendulumObserver` so a future backend-published state replaces rules 3-6 without touching the flow.

### Pattern 2: Dev-aligned trial flow
```
ARM  (RiserExecutor.arm -> driver.begin_trial; during startup_delay + rest_s)
  1. Gate: HardwareGate.ok() and MovementGuard.ok() and calibrated and mass>0 else refuse with reasons.
  2. prepare: pendulum -> INACTIVE if active (switch deactivate), deactivate ankle consumers (dynamic list: every active controller whose
     required_state_interfaces include an "ankle_wrench/" interface, i.e. JSB, g5_plot, ankle_wrench_*_broadcaster), then ankle_wrench;
     set_parameters ankle_wrench (csv_path, period, multisine); configure ankle_wrench; activate ankle_wrench then consumers;
     standing tare (needs flat plate and pendulum inactive); set pendulum model params (live-editable; no reconfigure needed except mode);
     activate inverted_pendulum  -> VERTICAL.
  3. If |angle| > 0.002 rad after activation: request return_to_vertical, wait settled (VERTICAL at 0) before reporting "prepared".
  4. start recording (bag) -> phase "prepared".
START (at deadline)
  5. activate_pendulum (must return success) -> PENDULUM_ACTIVE;  6. play_perturbation (+ set_multisine True if peak>0); publish marker.
END (playback done: samples/rate + margin)
  7. set_multisine False; return_to_vertical; phase "returning"; wait observer == VERTICAL (timeout); stop bag; phase "finished"
     -> executor returns COMPLETED only now (D-03).
ABORT (any time, abort thread preempts queue)
  8. return_to_vertical FIRST (safety), then set_multisine False, marker "aborted", stop bag, keep bag. Controller stays active (D-02).
     CSV playback cannot be cancelled (no service); it is harmless to motion once state != PENDULUM_ACTIVE.
BACKEND EXIT (observer sees INACTIVE/fault/limit while RUNNING)
  9. executor raises BackendAbort(reason) -> ExperimentController ABORTED with reason (not ERROR). set_multisine False if still callable;
     bag kept; re-arm required.
```

### Pattern 3: ABORTED-with-reason through `ExperimentController`
`ExperimentController.advance()` catches any executor exception and calls `_enter_error` (state ERROR). D-04 requires ABORTED. Add a tiny typed exception (e.g. `ExecutorAbort(reason)` in `backend/experiment/executor.py`) that `advance()` maps to `_stop_and_record(Outcome.ABORTED, error_reason=reason)` + `transition(ABORTED)`. `Outcome.ABORTED` and `error_reason` on `TrialRecord` already exist, and `abort()` already follows exactly this path. `RiserExecutor.tick()` raises it when status phase is `backend_abort`. This is the only change to the experiment package and keeps the state machine itself untouched. Note `controller.py` currently has an uncommitted WIP edit (`executor` injection, needed by RiserExecutor/DeviceExecutor wiring) - commit it first.

### Anti-Patterns to Avoid
- **Sending `activate_pendulum`/`return_to_vertical` blindly:** `set_state` returns false in INACTIVE, same-state and RETURN_TO_VERTICAL; the UI would then claim a state it is not in. Always consume the result.
- **Treating `success=true` as "arrived":** it is only "request accepted".
- **Reusing the Phase 6 `engage` (one STRICT switch calibration -> pendulum with calibration still active):** in dev, deactivate calibration separately after `valid==1`.
- **Spawning controllers on the real robot from the UI** (`controller_manager spawner ... --param-file merged`): bypasses the commissioned launch parameters. Real attach must be read/switch-only.
- **Using `/clock`-based time on real/mock bench** (no `/clock`): executor would raise "simulation /clock is unavailable".
- **Blocking on `ListControllers` for state in the Qt thread:** keep reads on the worker/port threads.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Detect controller lifecycle change / error drop | Custom polling loop only | `/controller_manager/activity` (`ControllerManagerActivity`) + existing `list_controllers` safety poll | Event-driven, transient_local so late join gets last state [CITED: ros2_control jazzy `controller_manager.cpp`: `QoS(1).reliable().transient_local()`] |
| Hardware-state transport | New topic/service | `/g5_plot/dynamic_joint_states` (25 Hz, best-effort) | Exactly what `g5_console` consumes; all state interfaces of all joints [VERIFIED: g5_console + launch files] |
| Calibration algorithm | UI jog loop | `calibration_controller` activation | Backend owns limit-switch search; UI only sequences |
| Drive fault reset / brake / shutdown | UI reimplementation | `g5_console` / `riser_hardware/scripts/*.sh` | Locked decision; safety |
| Pendulum return-to-vertical profile | UI-driven motion | `~/return_to_vertical` | Quintic ramp 0.05 rad/s, 0.5 s, backend-guarded |
| Soft-limit/mass validation | Different rules in UI | Mirror `InvertedPendulumLogic::prepare()` rules as *pre-validation only*; backend `reason` is authoritative and shown verbatim | Avoid drift; never "repair" |
| Subject mass | Own estimator | `/ankle_wrench/measure_mass` + `subject_mass_kg` param | Unchanged |
| YAML merge, argv builders, safe paths | New helpers | Existing `config_export`, `commands`, `paths` | Phase 6 tested |

**Key insight:** the UI's job in this phase is sequencing and observation. Every safety-critical decision (limits, ramps, claims) already lives in the backend; duplicating it would create two sources of truth.

## Runtime State Inventory

This is a retarget/rename phase (names, launch args, workspace). Categories:

| Category | Items Found | Action Required |
|----------|-------------|------------------|
| Stored data | User Parameters values YAML (`default_parameters_path()`) may contain `inverted_pendulum.max_backboard_rate_rad_s` and `inverted_pendulum.mass: 0.0`; `parameters.py` rejects unknown keys as errors | **Data migration + code edit**: loader alias/migration for the renamed key; mass 0 -> flagged invalid (see Parameters) |
| Live service config | No persistent external service config. Gazebo/launch are started fresh per session. Real robot: launch args live in the operator's shell (not in git) | none for UI; document required robot launch args in docs |
| OS-registered state | None found - UI registers no tasks/services. (`atexit` handler for shutdown is process-local.) | none |
| Secrets/env vars | `EXPMASTER_RISER_WS` (default points at riser-control-main install), `EXPMASTER_RISER_HEADLESS/BAG_TOPICS/ROS_SETUP_TIMEOUT_S`, `ROS_DOMAIN_ID` | **Code edit**: default workspace path -> dev workspace; new env vars for backend kind/remote host. No rename of existing env var names |
| Build artifacts | The dev repo is NOT built anywhere (no `install/` in Windows tree or WSL copy). Phase 6 Gazebo used `riser-control-main/.../install` via `/mnt/c`. `bag` outputs in WSL home from Phase 6 runs are independent | **Build task**: colcon build of dev workspace in WSL (outside the read-only Windows repo); old install remains for reference |

## Common Pitfalls

### Pitfall 1: Launch-readiness waits for `calibration_controller` ACTIVE (it is loaded INACTIVE in dev)
**What goes wrong:** `LAUNCH_READY_CONTROLLERS` includes `calibration_controller`; dev launches load it with `--inactive` (control.launch.py `inactive = ["calibration_controller", "inverted_pendulum", ...profiles]`), so `wait_launch_ready` times out at 180 s.
**How to avoid:** readiness = `{active set per backend kind}` AND `{loaded-inactive set}` (see Backend kinds table). Verify `inverted_pendulum` is loaded when the pendulum axis is enabled.
**Warning signs:** "controllers not active: calibration_controller".

### Pitfall 2: `human:=true` without `pendulum_mode` selects footplate (dev default) but the Phase 6 participant is the backboard model
**What goes wrong:** dev stock `controllers.yaml` sets `mode: footplate`; `pendulum.yaml` (human) does not override mode. Pendulum then claims `foot_plate_pitch` while the spawned participant balances the backboard.
**How to avoid:** always pass `pendulum_mode:=<mode>` from settings; default Gazebo to `backboard` (keeps Phase 6 participant SDF and `ros_gz_sim create` path; verified `spawn_participant.py` non-footplate-only path unchanged), default real to `footplate`. Footplate-only participant (new `--footplate-only`: tilted plate 0.015-0.06 rad, guide joint, `footplate_only` plugin tag) is Open Question 1. Note backboard mode needs `top` in `enabled_axes` (default all four in Gazebo).

### Pitfall 3: Mock bench has no pendulum/ankle_wrench
**What goes wrong:** assuming `ethercat.launch.py drive_backend:=mock force_plates:=true` works. It raises `ELM3604 force plates require the real backend`. `control.launch.py backend:=mock` spawns only `joint_state_broadcaster` + chosen position/velocity controller; calibration refused ("requires Gazebo or EtherCAT").
**How to avoid:** BackendKind.MOCK_BENCH capability set = {hardware-state monitor, commissioning inhibit, attach, jog profiles}; ARM/START disabled with reason "this backend has no pendulum / force plates". Do not promise pendulum validation on the bench.

### Pitfall 4: Real robot: no `/clock`, no `/riser/physical_joint_states`, no `ankle_wrench_state_broadcaster`
**What goes wrong:** `RiserExecutor` needs `sim_time_s()`; `bag_record_argv` hard-codes `--use-sim-time`; `DEFAULT_BAG_TOPICS` lists topics that do not exist on real; settle logic reads `/riser/physical_joint_states`.
**How to avoid:** `TimeSource` in the port (`/clock` for GAZEBO; node wall clock for MOCK/REAL; `bag_record_argv(use_sim_time=...)`); per-kind topics; telemetry from `/g5_plot/dynamic_joint_states` everywhere. Real topics: `/g5_plot/dynamic_joint_states`, `/ankle_wrench_plot_broadcaster/dynamic_joint_states` (needs `force_plates:=true`), `/expmaster/trial_event`; avoid recording 1 kHz `/dynamic_joint_states` over DDS - the backend report says "Keep high-rate recording local to riserms" and laptop DDS acceptance is "pending" [CITED: reports/g5-motion-bringup.md].

### Pitfall 5: g5_plot and JSB are `ankle_wrench` consumers
**What goes wrong:** Phase 6 `ANKLE_CONSUMERS = (JSB, ankle_wrench_state_broadcaster, ankle_wrench_plot_broadcaster)`. Dev adds `g5_plot` (general broadcaster selecting all states -> dependent consumer [CITED: bringup config README "Tare and weigh"]). Reconfiguring `ankle_wrench` without deactivating it makes the STRICT switch fail. Real launch has no `ankle_wrench_state_broadcaster`.
**How to avoid:** compute consumers dynamically from `list_controllers`: active controllers with `required_state_interfaces` containing `ankle_wrench/` (field verified in `ControllerState.msg`) plus `joint_state_broadcaster`-type controllers. Deactivate in reverse dependency order (pendulum first, then consumers, then `ankle_wrench`); reactivate provider first.

### Pitfall 6: Calibration must now be commanded; old completion signal is gone
**What goes wrong:** `HOME_DONE_TEXT = "bottom_actuator: home commanded"` never appears. Dev logs: `"<joint>: lower limit %.6f m"`, `"<joint>: upper limit %.6f m; home %.6f m"`, `"<joint>: midpoint established"` (INFO) and `"Calibration stopped: <reason>"` (ERROR) [VERIFIED: calibration_controller.cpp]. Also the controller holds the last targets after failure until reactivated, and `Missing interface` messages come from configure/activate.
**How to avoid:** activate calibration (`switch_controllers([calibration_controller], [])`), then wait on `/<pendulum joint>/valid == 1` from telemetry and/or `get_parameters('calibration_controller', ['result.<m>.valid', ...])` for enabled motors only (non-enabled axes stay `false` forever); fail fast on any ERROR-level `calibration_controller` log; then deactivate calibration. Per-axis phase limit is 180 s sim time in the controller; set UI `homing_s` >= 600 s wall (RTF-dependent) [ASSUMED estimate from speeds 0.045 m/s and 0.56 m spans].

### Pitfall 7: Parameter mutation rules (ankle_wrench vs pendulum)
`ankle_wrench`: every parameter except `subject_mass_kg` is rejected while active ("Deactivate and reconfigure before editing parameters"), `subject_mass_kg` is read-only except via `measure_mass`; `configure` clears mass/tares [VERIFIED: wrench_aggregation_controller.cpp]. `inverted_pendulum`: `hard_lower/upper_angle_rad` are ALWAYS rejected ("Set hard angles in the startup parameters"); `mode`/`read_time_interface` rejected while active; model parameters validated by `prepare()` and applied live through a lock-free triple buffer [VERIFIED: inverted_pendulum_controller.cpp]. A rejected `set_parameters` returns `successful=false` with `reason` - show verbatim.
**Subtle:** the plain `/set_parameters` service applies each parameter independently; changing both soft limits in a way that is only valid together can be rejected on the first. Use `/<node>/set_parameters_atomically` for pendulum model edits (the callback validates the whole list via `model_parameters(current, changes)`).

### Pitfall 8: `max_backboard_rate_rad_s` no longer exists
Setting an undeclared parameter fails. Phase 6 `STOCK_PENDULUM_FALLBACKS` has it; dev declares `max_rate_rad_s` (declared default 0.1; stock yaml sets 0.0 = "use model cap"). Rename in schema, `config_export`, restore tables; add loader migration (see Runtime State Inventory).

### Pitfall 9: Activation does not move to vertical
`on_activate` holds zero velocity at the current angle and declares VERTICAL; the plate may be several degrees off zero (e.g. after a backend exit). The pendulum model then starts from a non-zero angle. Always compare `|angle|` with 0.002 rad after activation and run `return_to_vertical` before reporting ARMED-ready. Also `on_activate` returns FAILURE if `<joint>/valid != 1` (not calibrated) and ERROR if wrench interfaces are missing (ankle_wrench not active).

### Pitfall 10: Update-error deactivation leaves robot at zero velocity, not vertical
When `update()` returns ERROR (invalid/NaN wrench, invalid angle, command write failure) controller_manager deactivates the controller; `on_deactivate` sends 0 velocity [CITED: ros2_control controller_manager.cpp; VERIFIED: pendulum `on_deactivate`]. The UI cannot call `return_to_vertical` on an INACTIVE controller (set_state returns false). Recovery = re-ARM (activate -> VERTICAL) then return to vertical (Pitfall 9). D-04 handling must not wait for a return that cannot happen.

### Pitfall 11: CSV path must be visible to the controller host
`ankle_wrench` loads `perturbation.csv_path` in `on_configure` (absolute path required). Gazebo/mock launched in the same WSL: fine. Real robot attach from a laptop: the file written in the UI's WSL cache is not on riserms. See Open Question 2.

### Pitfall 12: Dev repo is a moving target with no git history
`riser-control-development` has no commits; the WSL copy equals it as of 2026-12-04. Record the source tree hash (e.g. hash of `src/`) in the research evidence and in the Gazebo e2e test header so drift is detectable; re-verify service/interface names in Wave 0 against the built workspace.

### Pitfall 13: Uncommitted WIP baseline and a red full suite
The working tree has uncommitted myRIO/ICM/Models-tab/Robot-tab changes. `python -m pytest tests -k "riser or architecture or robot"` is green (about 285 tests, ~17 s) but the **full suite currently has ~33 failures/errors** (`test_perturbations_sample_library`, `test_schedule_sample_library`, `test_generator_*`, `test_library_run_lock`, `test_shared_working_library`, ... e.g. "missing QPushButton #openLibraryButton") caused by the WIP replacing `SetupTab`/`PerturbationsTab` with `ModelsTab` in `main_window.py`. Plan a Wave 0 task: commit/triage the WIP so Phase 7 has a deterministic baseline, and record the pre-existing failures so they are not attributed to Phase 7.

## Code Examples

### Dev service/interface contract (verified from source)
```text
inverted_pendulum (Trigger): ~/activate_pendulum, ~/return_to_vertical   -> /inverted_pendulum/<name>; response.message is never set
ankle_wrench: /ankle_wrench/tare (SetBool; true=empty, false=standing), /measure_mass (Trigger),
              /set_multisine (SetBool), /play_perturbation (Trigger; needs active + csv configured; "CSV playback is already busy" if playing)
params: ankle_wrench perturbation.{multisine_peak_nm,multisine_low_hz,multisine_high_hz,csv_path,csv_sample_period_s}, subject_mass_kg (RO), right_plate_enabled, fixed_flat_footplate
        inverted_pendulum {mode,read_time_interface,lower_pendulum_angle_rad,upper_pendulum_angle_rad,viscosity,gravity,mass,height,max_rate_rad_s,is_male,hard_lower_angle_rad,hard_upper_angle_rad}
        calibration_controller result.<top|torso|hip|bottom>_motor.{valid,negative_travel_m,positive_travel_m}
state interfaces (in /g5_plot/dynamic_joint_states): <x>_motor/{position,velocity,ready,reverse_limit,forward_limit,digital_inputs,feedback_valid,statusword,controlword,
   operating_mode,fault_code,torque_raw,torque_nm,brake_release_request,brake_output_feedback,physical_brake,discovered,host_fault}   (real; Gazebo exports a subset: ready, feedback_valid, limits)
   foot_plate_pitch|backboard_pitch/{position,velocity,valid,reverse_limit,forward_limit}; ml_angle/{...,separation_limit}; ankle_wrench/{force.*,torque.*,sample_time,valid,subject_mass_kg,torque.x_before_perturbation}
   RiserSystem/read_time
```
Source: `inverted_pendulum_controller.{hpp,cpp}`, `wrench_aggregation_controller.cpp`, `calibration_controller.cpp`, `riser_system.cpp`, `g5_axis.hpp`, `riser_gazebo/src/riser_system.cpp`.

### Observer sketch (pure Python)
```python
SETTLE_ANGLE_RAD, SETTLE_RATE_RAD_S = 0.002, 0.001   # mirror of return_to_vertical() constants

class PendulumObserver:
    def on_lifecycle(self, state: str): ...          # "active" -> VERTICAL (if was INACTIVE); else -> INACTIVE
    def on_request_result(self, name: str, success: bool): ...   # activate_pendulum/return_to_vertical
    def on_angle(self, position: float, velocity: float, stamp: float): ...  # settles RETURN_TO_VERTICAL -> VERTICAL after hold
    def on_backend_signals(self, *, separation_limit: bool, valid: bool): ...
    def state(self) -> PendulumState: ...            # INACTIVE|VERTICAL|PENDULUM_ACTIVE|RETURN_TO_VERTICAL|UNKNOWN
```

### Hardware snapshot parse (DynamicJointState)
```python
# msg.joint_names[i] pairs with msg.interface_values[i].interface_names / .values
snapshot = {j: dict(zip(iv.interface_names, iv.values)) for j, iv in zip(msg.joint_names, msg.interface_values)}
drives = {j: v for j, v in snapshot.items() if j.endswith("_motor") and "ready" in v}   # excluded axes expose only "discovered"
```

## Change Table: Phase 6 adapter (riser-control-main) -> dev (item 3)

| # | Phase 6 location / string | main | dev | Action |
|---|---------------------------|------|-----|--------|
| 1 | `commands.launch_argv`: `command_mode:=actuator_position calibrate:=true` | needed for auto-calibration | `calibrate`, `command_mode` accepted but irrelevant in Gazebo (`motion` default true loads calibration inactive) | Drop both; add `pendulum_mode:=<mode>` and `enabled_axes:=<csv>` from settings; keep `backend:=gazebo human:=true plot:=false plot_telemetry:=true wrench_input:=false headless:=` |
| 2 | `controllers_file:=<merged>` | consumed as-is | still exists; launch reads it, mutates (adds calibration/profiles/g5_plot) and rewrites a temp file; with `human:=true` it then **overrides** `inverted_pendulum` mass 70/height 1.7/viscosity 250 from `riser_human_balance/config/pendulum.yaml` | Keep; UI-set values for those keys are re-applied at prepare via `set_parameters` (already how Phase 6 works) |
| 3 | `merge_controller_config` stock inputs | `calibration_controller` block + no pendulum block in `controllers.yaml` | dev `controllers.yaml` has `inverted_pendulum` block (mode footplate, soft +-0.06, hard +-0.18); calibration block removed (launch generates) | Works unchanged (needs `controller_manager.ros__parameters.inverted_pendulum.type` - present); update tests/fixtures |
| 4 | `STOCK_PENDULUM_FALLBACKS` (`max_backboard_rate_rad_s`) | declared | removed | Replace with dev declared defaults: `mass 70, height 1.65, viscosity 0, gravity 9.81, max_rate_rad_s 0.1, is_male True, soft +-0.02, hard +-0.18, mode footplate` |
| 5 | `spawner_argv` (pendulum `--inactive --param-file merged`) | pendulum not loaded by launch | launch loads it inactive (Gazebo, when its axis is enabled); real loads only with `commissioning_disabled:=0` or `load_motion_inactive` AND `force_plates:=true` | Do not spawn; if missing -> actionable error (relaunch with the right args) |
| 6 | `LAUNCH_READY_CONTROLLERS` all ACTIVE | incl. `calibration_controller` | calibration + pendulum are inactive; Gazebo adds active `g5_plot`; real has no `ankle_wrench_state_broadcaster` | Per-kind sets (Backend kinds table) |
| 7 | `bringup.wait_homed` / `HOME_DONE_TEXT` / `SETTLE_GATES` on `/riser/physical_joint_states` | auto-home log | explicit activation; success = `<joint>/valid==1`, logs per above; `/riser/physical_joint_states` exists only in Gazebo | New `calibration.py` (Pitfall 6) |
| 8 | `trial.prepare_trial` DEACTIVATE_ORDER / ANKLE_CONSUMERS | JSB, state bcast, plot bcast | + `g5_plot`; set varies by kind | Dynamic consumers (Pitfall 5) |
| 9 | `trial.prepare_trial` last step `switch([PENDULUM],[CALIBRATION])` | calibration active until engage | calibration should already be deactivated | Plain `switch([PENDULUM], [])`; refuse if calibration still active |
| 10 | `trial.start_playback` (play CSV, then multisine) | pendulum already balancing | pendulum VERTICAL until `activate_pendulum` | Call `/inverted_pendulum/activate_pendulum` first and require success |
| 11 | `abort.abort_motion` (multisine off, deactivate pendulum, restore params, reconfigure, reactivate wrench) | hold pose | D-02: return_to_vertical, stay active | Rewrite; restore-params step is no longer needed (params are re-set at each prepare; `ankle_wrench` signals start disabled on activation [CITED: perturbation tutorial]) |
| 12 | `abort.return_home` (activate `calibration_controller`) | go home | calibration = re-calibrate, moves drives to switches | Remove from default UI path; replaced by `return_to_vertical`; recalibration only via explicit "Calibrate" |
| 13 | `participant.first_engage` | single STRICT switch | n/a | Replace by ARM sequence |
| 14 | `participant.spawn_participant` (ros_gz_sim create, plate flat <=0.01 rad) | ok | backboard path unchanged; footplate-only variant differs | Keep for Gazebo/backboard; Gazebo-only action |
| 15 | `ros_port`: `/riser/physical_joint_states`, `/clock`, `/rosout` subs | ok | `/clock` Gazebo only; physical states Gazebo only | Telemetry from `/g5_plot/dynamic_joint_states`; time source per kind |
| 16 | `ros_port.switch_controllers` returns `CallResult(ok,message)` | - | `SwitchController.srv` has `message`; claim conflicts return ok=false [VERIFIED srv file] | Surface message verbatim; do not retry |
| 17 | `settings.DEFAULT_BAG_TOPICS` | main topics | see kind table | Per-kind topic lists; `--use-sim-time` only for Gazebo |
| 18 | `settings.workspace_setup` default | main install | dev workspace install (not built yet) | Update default; document build |
| 19 | `ANKLE_WRENCH` service/param names, CSV format (one float per line, zero first/last, abs path) | - | unchanged | none |
| 20 | `RiserSettings.homing_s=300`, `settle_hold_sim_s` | - | four-axis calibration may exceed 300 s wall at low RTF | Raise default; per-kind |
| 21 | Parameter schema: `max_backboard_rate_rad_s`, `mass default 0.0 (0=measured)` | - | renamed; mass>0 | See Parameters |
| 22 | `RobotSession` steps/actions (`HOMING/HOMED/ENGAGED/HOLDING/RETURNING_HOME`, `return_home`, `engage`) | - | new flow | Extend: add `calibrate`, `arm_check`; map ENGAGED=pendulum active in VERTICAL; remove/retarget `HOLDING`/`return_home` (see Open Question 4) |

## Launch Arguments (item 4)

**`control.launch.py`** (dev) [VERIFIED: source]: `backend:=mock|gazebo|ethercat` (default mock), `enabled_axes` (comma list of top,torso,hip,bottom; Gazebo default all four), `pendulum_mode:=""|footplate|backboard|ml`, `motion:=true` (Gazebo loads calibration + profiles inactive), `calibrate:=false` (no effect in Gazebo besides forcing motion; errors for mock), `human:=false` (requires gazebo), `command_mode` (default position; irrelevant when motion true), `plot:=true`, `plot_telemetry:=false`, `wrench_input:=true`, `headless`, `force_plate_rate:=1000`, `coordinates_file`, **`controllers_file`** (still exists, default bringup `controllers.yaml`), **`g5_controllers_file`** (default riser_motion `controllers.yaml`). `backend:=ethercat` simply includes `ethercat.launch.py` with `drive_backend:=real` (note: it does NOT forward `force_plates` or `commissioning_disabled`, so it cannot enable force plates or motion - use `ethercat.launch.py` directly for the real robot).

**`ethercat.launch.py`** (dev) [VERIFIED: source]: `drive_backend:=real|mock`, `enabled_axes` (default from `axes.yaml`: `[bottom]`), `commissioning_disabled:=0|1` (default **1** = inhibited; with 1 no motion controllers are spawned at all and `RiserSystem` refuses command claims), `force_plates:=true|false` (real only), `pendulum_mode`, `feedback:=true` (spawns `joint_state_broadcaster` + `g5_plot`), `load_motion_inactive:=true|false`, `controllers_file` (default `riser_motion/config/controllers.yaml`), `coordinates_file`, `footplate_position_gain_s_inv`, `master_index/position/alias/product_code/sync0_shift_ns`. With `force_plates:=true` it spawns `ankle_wrench` + `ankle_wrench_plot_broadcaster` ACTIVE and (when motion is loaded) `inverted_pendulum` INACTIVE; wrench uses `right_plate_enabled=false, fixed_flat_footplate=true`.

Real-robot controller names (when motion loaded): `calibration_controller`, `motor_profile` (bottom), `<axis>_profile` (hip/torso/top), `angle_profile`, `angle_position_profile` (only if position gain > 0), `ml_profile` (ML commissioned), `inverted_pendulum`, `ankle_wrench`, `ankle_wrench_plot_broadcaster`, `joint_state_broadcaster`, `g5_plot`. Gazebo adds per available joint `motor_profile|top_profile|torso_profile|hip_profile|angle_profile|backboard_profile|ml_profile` and `*_position_profile` variants (`riser_bringup/launch/control.launch.py`), `ankle_wrench_state_broadcaster`.

## Backend kinds (recommended capability table)

| Aspect | GAZEBO (`control.launch.py backend:=gazebo`) | MOCK_BENCH (`ethercat.launch.py drive_backend:=mock`) | REAL (`ethercat.launch.py drive_backend:=real force_plates:=true commissioning_disabled:=0`) |
|---|---|---|---|
| UI launches? | yes (local WSL, Phase 6 style) | yes or attach (local) | **attach only** (default) |
| Pendulum / ankle_wrench | yes | **no** | yes (needs force_plates, motion loaded) |
| Active at ready | JSB, g5_plot, ankle_wrench, ankle_wrench_state_broadcaster, ankle_wrench_plot_broadcaster | JSB, g5_plot | JSB, g5_plot, ankle_wrench, ankle_wrench_plot_broadcaster |
| Loaded inactive | calibration_controller, inverted_pendulum, *_profile | calibration_controller, *_profile (if commissioning_disabled 0) | same (if commissioning_disabled 0 / load_motion_inactive) |
| Time source | `/clock` (sim) | wall | wall |
| Telemetry | `/g5_plot/dynamic_joint_states` (+ `/riser/physical_joint_states`) | `/g5_plot/...` | `/g5_plot/...` |
| `host_fault`/`fault_code` interfaces | absent in Gazebo (tolerate) | mock returns initial values | present |
| Hardware `ready` | const 2 | initial_value 2 | 0/1/2 (1 = healthy but disabled) |
| Subject | spawn participant (Gazebo) | n/a | human on plates: confirm dialog before weigh |
| CSV path | local | n/a | must exist on riserms (Open Question 2) |
| Bag | `--use-sim-time`, rich topic set | wall, g5_plot | wall, 25 Hz topics only over DDS |

## R-5/R-6 details

**Pendulum parameter callback (R-5)** [VERIFIED: `inverted_pendulum_controller.cpp`]: always-rejected: `hard_lower_angle_rad`, `hard_upper_angle_rad` ("Set hard angles in the startup parameters"). Rejected while active: `mode`, `read_time_interface` ("Deactivate and reconfigure to change interfaces"). Live-editable (inactive or active): `lower_pendulum_angle_rad`, `upper_pendulum_angle_rad`, `viscosity`, `gravity`, `mass`, `height`, `max_rate_rad_s`, `is_male`. Validation (`prepare()`): height finite >0; viscosity finite; gravity finite >=0; max_rate finite >=0 (0 = model cap, effective `min(max_rate, model_rate)`); lower <0< upper and finite; hard lower < soft lower and hard upper > soft upper; mass finite >0; derived inertia positive. Rejected sets return `successful=false` + `reason` (strings above) and change nothing. Edits publish through a triple buffer and take effect on the next update, no reconfigure. Hard bounds must be READ (get_parameters) to pre-validate soft limits in the UI. Edit while RUNNING is already forbidden by Parameters lock levels (D-08).

**Claim conflicts (R-6):** the backend refuses in two layers: controller_manager STRICT switch (`SwitchController.srv` returns `ok=false` + `message`) and `RiserSystem::prepare_command_mode_switch` which returns ERROR when a second bottom-axis command is claimed while one remains, when `commissioning_disabled` and any command is incoming, ML + non-ML lateral mix, or footplate velocity requested while pitch invalid [VERIFIED: `riser_system.cpp`]. The exact `message` text for a hardware refusal is generic ros2_control wording [ASSUMED] - always show verbatim, never parse. UI pre-check (`MovementGuard`): before ARM/START, call `list_controllers`; refuse if any active controller other than {pendulum, ankle_wrench, broadcasters} has non-empty `claimed_interfaces` or is one of the profile names; name it in the error. The UI never activates profile controllers in this phase, so the vice-versa direction is "do not offer jog" (out of scope) and "refuse ARM when something else moves".

## Hardware-state monitor and gate (item 2)

Per enabled drive (`*_motor` with `ready`): `ready` (0 unavailable/faulted, 1 healthy-but-disabled, 2 operation enabled), `feedback_valid`, `host_fault` (0 clear; 1 I/O, sync or command; 2 cycle interval; 3 feedback lost/acquisition timeout; 4 unexpected drive disable; 5 drive fault; 6 invalid feedback; 7 travel limit (report text says "former session displacement guard"); 8 speed limit; 9 mode mismatch [CITED: g5_console label table + reports/g5-motion-bringup.md]), `fault_code` (drive 0x603F, NaN if unknown), `discovered`, `reverse_limit/forward_limit`. Per angle joint: `valid` (= calibrated; the interface the pendulum calls CALIBRATED), `ml_angle/separation_limit`. `ankle_wrench/valid`, `ankle_wrench/subject_mass_kg`. Commissioning inhibit: parse `<param name="commissioning_disabled">` from the transient-local `/robot_description` (`ethercat.launch.py` writes it into the hardware params) [VERIFIED: launch source; g5_console subscribes the same topic]; fallback inference: all drives `ready==1` and no motion controllers loaded.
**Gate (ARM and START):** every enabled drive `ready==2`, `feedback_valid==1`, `host_fault==0`; pendulum joint `valid==1`; `ankle_wrench/valid==1` when force plates used; no stale telemetry (> 1 s); commissioning not inhibited; observer not UNKNOWN; MovementGuard ok; mass > 0. Gazebo lacks `host_fault` - treat missing as "not applicable" for GAZEBO only, never for REAL (missing on REAL = fail closed). Show each blocking reason as text.
**WIP fold-in:** reuse `RobotSnapshot` shape ideas but move into `RobotSessionSnapshot`; drop the second rclpy node; update subscriptions (old `/joint_states` public joints and `/ankle_wrench_state_broadcaster/dynamic_joint_states` do not exist on real); `robot_tab.py` content becomes a panel inside `RiserTab`.

## Parameters (items 5, D-06, D-08, placeholders)

- Schema changes in `parameter_schema.yaml`: rename `inverted_pendulum.max_backboard_rate_rad_s` -> `max_rate_rad_s` (key must equal `{ros_node}.{ros_param}` per `parameters.py`); mass: default `70.0`, `min` > 0 (e.g. 1.0), note "must be > 0"; add soft limits `lower_pendulum_angle_rad` / `upper_pendulum_angle_rad` (category `before`, live-editable while not RUNNING), `gravity`; show hard bounds read-only (use `read_only: true`, values read from the controller). Add unmapped UI key `use_measured_mass` (default true) so "measured vs override" no longer relies on 0.
- `config_export.pendulum_mass_for_trial`: new rule: if `use_measured_mass` and a measured/carried mass exists -> measured; else researcher value; any non-finite or <= 0 -> validation error, never sent (D-06).
- Add commented-out (disabled) entries: `delay_ap_max_s` (default 1.0), `delay_ap_s` (0), `torque_damping_time_constant` (note "default equals backend constant 15 1/s; not yet supported by backend"), same pattern as existing `delay_ap/ml` comments; UI shows them disabled with label "not yet supported by backend" (RISER2-09). Do not send them.
- Existing user values file migration: key rename alias in the loader (otherwise "unknown parameter" issue); mass 0.0 in an old file -> issue "mass must be > 0; enable 'use measured mass'".
- Live edit path: new `RobotSession` action (e.g. `apply_pendulum_parameters(values)`) usable when state is READY/ARMED and pendulum INACTIVE/VERTICAL, never RUNNING; uses `set_parameters_atomically`; returns per-parameter `ParamResult` with backend `reason` surfaced in the error panel.

## State of the Art

| Old (Phase 6 / main) | Current (dev) | Impact |
|----------------------|---------------|--------|
| Pendulum balances on activation; deactivate to stop | Activate = VERTICAL; `activate_pendulum` starts; `return_to_vertical` ramps back | New flow D-01..D-04 |
| `*_actuator` joints | `*_motor` joints + `foot_plate_pitch`/`backboard_pitch`/`ml_angle` public joints | Names from config |
| `max_backboard_rate_rad_s`, mass 0 = measured | `max_rate_rad_s`, mass > 0 | Schema/migration |
| Launch auto-calibrates | Explicit `calibration_controller` activation; params + `valid` interface signal completion | New calibration module |
| Gazebo only | + mock G5 bench + real EtherCAT (`RiserSystem`) | BackendKind |
| `/riser/physical_joint_states`, `/ankle_wrench_state_broadcaster/...` | `/g5_plot/dynamic_joint_states` (25 Hz, all states) | Telemetry source |

**Deprecated/outdated in the adapter:** `calibrate:=true`, `command_mode:=actuator_position`, `HOME_DONE_TEXT`, `spawner_argv`, abort "deactivate+restore", `return_home` via calibration.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Four-axis Gazebo calibration needs roughly 100 s sim time; UI `homing_s` >= 600 s wall is adequate | Pitfall 6 | Homing timeout false failures at low real-time factor; tune after first Gazebo run |
| A2 | Hardware-refused `switch_controller` produces a generic ros2_control `message`; text not parseable | R-6 | Only affects wording; verbatim display avoids dependence |
| A3 | `/controller_manager/activity` also fires when a controller is dropped by an update error (the fetched source shows `publish_activity()` is called after the deactivate path) and is delivered with transient_local on rclpy default subscription settings | R-1 | If not, the 1 s `list_controllers` safety poll still detects INACTIVE (slower); verify with `ros2 topic echo --once /controller_manager/activity` in Gazebo Wave 0 spike |
| A4 | Gazebo `/g5_plot/dynamic_joint_states` includes `foot_plate_pitch`/`backboard_pitch` position+velocity and `ankle_wrench/*` interfaces (g5_plot is a no-`joints` broadcaster with `use_urdf_to_filter:false`) | Hardware section | If a needed interface is missing, add `/riser/physical_joint_states` (Gazebo) or `/dynamic_joint_states` fallback; verify in Wave 0 |
| A5 | WSL (mirrored/NAT) can reach riserms DDS; backend team lists laptop discovery as pending | Real attach | Real attach may need `ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET`/unicast config or running UI on riserms; gate real behind human checkpoint |
| A6 | Default recommendation Gazebo `pendulum_mode:=backboard` (Phase 6 participant) is acceptable to the user | Pitfall 2 | If the lab wants footplate parity in Gazebo, a footplate-only SDF + tilt-start step is extra scope |
| A7 | Stopping the bag after the return settles (rather than at playback end) is desired | Flow | Minor: change one call order |

## Open Questions (RESOLVED)

1. **Gazebo pendulum mode (footplate vs backboard)** - Real AP uses `footplate`; the Phase 6 participant is a backboard model; dev's footplate-only participant needs a tilted-plate start (0.015-0.06 rad), guide joint and plugin tag. Recommendation: default Gazebo to `backboard`, make `pendulum_mode` a setting, defer footplate-only SDF; flag in plan as explicit scope decision (user confirmation advisable, A6). **RESOLVED: D-09 (setting; Gazebo default backboard, real default footplate) - plans 07-03/07-07.**
2. **CSV on the real robot** - `ankle_wrench` reads the absolute path on the controller host. Recommendation: `FileTransferPort` (paramiko SFTP, existing dependency, strict host-key checking like `icm_ssh`) to a configured remote dir, or require UI on riserms/shared mount. Needs user choice of the robot host alias and remote dir; until chosen REAL arm is refused with "CSV not visible to controller host". **RESOLVED: D-10 (SFTP upload with host-key pinning) - plans 07-10/07-17/07-19.**
3. **Who calibrates on the real robot** - Recommendation: UI provides an explicit, confirmed "Calibrate" action for GAZEBO; on REAL the default is operator-run via `g5_console` (UI only requires `valid==1`), with an optional confirmed UI action behind the same gate as motion enable. User to confirm. **RESOLVED: D-11 (UI calibrates on Gazebo AND real, confirmed + gated) - plans 07-14/07-16.**
4. **Session step model** - Recommend keeping `SessionStep` names where meaning survives (HOMED = calibrated, ENGAGED = pendulum active in VERTICAL) and adding `pendulum_state` as a separate field rather than multiplying steps; retire `HOLDING`/`return_home` (replaced by VERTICAL + `return_to_vertical`). Planner decides exact enum migration with `test_riser_contracts.py`. **RESOLVED: planner discretion - plans 07-03/07-13/07-18 (CONNECTED added, HOLDING/RETURNING_HOME retired, separate pendulum_state field).**
5. **Bag duration** - stop at settle (A7) or at playback end? Recommend at settle. **RESOLVED: D-12 (stop after return settles) - plans 07-11/07-15/07-17.**
6. **Upstream request** - ask backend owners for a published pendulum state (and a CSV-cancel service). Not blocking; document in plan as a follow-up. **RESOLVED: documented non-blocking follow-up (07-20 docs); no plan depends on it.**

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| WSL2 Ubuntu-24.04 | Gazebo/mock launch, rclpy, bag | yes | WSL2, Python 3.12.3 | - |
| ROS 2 Jazzy + controller_manager | everything | yes | ros2_control 4.50.0 | - |
| ros_gz_sim, ros_gz_bridge, gz_ros2_control, xacro, mock_components, control_msgs, controller_manager_msgs | Gazebo/mock | yes (all present under /opt/ros/jazzy/share) | - | - |
| plotjuggler, rosbag2 (+mcap storage) | live plot / recording | yes | - | PlotJuggler absence already handled |
| colcon | build dev workspace | yes | colcon-argcomplete 0.3.3 | - |
| **Dev workspace build (`install/`)** | all runtime tests | **no** (neither Windows tree nor WSL copy `~/riser-control-development` is built; copy equals Windows src as of 2026-12-04) | - | Build in WSL; this is a Wave 0/precondition task. Phase 6 `riser-control-main` install remains for regression only |
| IgH EtherCAT stack | real hardware plugin build | not needed for Gazebo/mock (`RISER_WITH_IGH` OFF default); required only on riserms | - | Real build is the backend team's job on riserms |
| Real robot / riserms network | REAL | not tested; DDS from laptop "pending" per backend report | - | Gate behind human checkpoint |
| expmaster venv in WSL (`~/expmaster-venv`), `~/perturbation-ui` | running the UI in WSL | yes (exists) | - | - |
| Windows Python + pytest | all fake-based tests | yes (riser subset green, ~17 s) | - | - |

**Missing dependencies with no fallback:** built dev workspace (build it). Real robot access (human).
**Missing with fallback:** none.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest >=8 + pytest-qt (pyproject `[tool.pytest.ini_options]`: `testpaths=tests`, `pythonpath=src`, markers `ros`, `gazebo`) |
| Config file | `pyproject.toml` |
| Quick run command | `python -m pytest tests -k "riser or architecture or robot" -q -p no:cacheprovider` (~17 s, green today) |
| Full suite command | `python -m pytest tests -q -p no:cacheprovider` (~60 s; **currently ~33 failures/errors from uncommitted WIP unrelated to Phase 7** - triage in Wave 0, compare against recorded baseline) |
| Integration (opt-in) | `pytest -m gazebo tests/test_riser_gazebo_e2e.py` inside WSL with sourced dev workspace (existing file, to be retargeted); `-m ros` for rclpy port smoke |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| RISER2-01 | `launch_argv` dev args (no calibrate/command_mode; pendulum_mode, enabled_axes); per-kind ready sets; workspace default | unit | `pytest tests/test_riser_commands.py tests/test_riser_bringup.py -q` | exists, update |
| RISER2-02 | calibration activate -> valid wait -> deactivate; `Calibration stopped` failure; non-enabled axes ignored | unit (fakes) | `pytest tests/test_riser_calibration_flow.py -q` | Wave 0 |
| RISER2-03 | observer transitions (lifecycle, request results incl. false, settle thresholds/hold, UNKNOWN on stale, ML separation) | unit | `pytest tests/test_riser_pendulum_observer.py -q` | Wave 0 |
| RISER2-04 | ARM/START/ABORT/auto-return/backend-exit sequences; refusal handling; `ExecutorAbort -> ABORTED` with reason | unit | `pytest tests/test_riser_service_trial.py tests/test_riser_trial.py tests/test_riser_abort.py tests/test_riser_executor.py tests/test_experiment_controller.py -q` | exist, rewrite/extend |
| RISER2-05 | DynamicJointState parse; gate reasons (each condition); REAL fail-closed on missing `host_fault`; fault text table; snapshot fields; tab rendering | unit + pytest-qt | `pytest tests/test_riser_hardware_state.py tests/test_riser_tab.py -q` | Wave 0 / extend |
| RISER2-06 | mass>0 error; use_measured_mass; key migration; soft-limit pre-validation; atomic set; rejected reason surfaced; schema parses with disabled placeholders | unit | `pytest tests/test_riser_config_export.py tests/test_parameters_model.py tests/test_parameters_tab.py -q` | exist, extend |
| RISER2-07 | MovementGuard over claimed_interfaces; switch refusal surfaced and not retried | unit | `pytest tests/test_riser_movement_guard.py -q` | Wave 0 |
| RISER2-08 | time source per kind; bag argv w/o `--use-sim-time` for wall; per-kind topics; CSV transfer port refusal when not visible | unit | `pytest tests/test_riser_commands.py tests/test_riser_service.py tests/test_riser_csv_export.py -q` | extend |
| RISER2-09 | placeholders disabled, not sent | unit | `pytest tests/test_parameters_model.py -q` | extend |
| RISER2-10 | commissioning gate; confirmation required; REAL arm refused without evidence flags | unit + manual | `pytest tests/test_riser_service.py -q` + human checkpoints | extend + manual |
| RISER2-11 | rclpy only in ros_port; widgets never import backend.riser; no `shell=True`; fakes satisfy Protocols | architecture | `pytest tests/test_architecture.py tests/test_riser_contracts.py -q` | exist, update allow-list (remove `riser_ros.py` if folded) |
| RISER2-12 | docs present | manual review | - | manual |
| Live (Gazebo) | pendulum state timing vs observer; activity topic QoS; g5_plot contents; end-to-end trial with return | integration | `pytest -m gazebo tests/test_riser_gazebo_e2e.py` (WSL) | exists, retarget |

### Sampling Rate
- **Per task commit:** `python -m pytest tests -k "riser or architecture or robot" -q -p no:cacheprovider`
- **Per wave merge:** same plus `tests/test_parameters_*`, `tests/test_experiment_controller.py`
- **Phase gate:** quick set green + full suite no worse than the recorded Wave 0 baseline + Gazebo e2e evidence file + checkpoint sign-offs before `/gsd:verify-work`

### Wave 0 Gaps
- [ ] Triage/commit the uncommitted WIP (myRIO/ICM/Models/Robot tab) and record the red-full-suite baseline
- [ ] Build the dev workspace in WSL and record the source-tree hash used (Pitfall 12)
- [ ] Wave 0 live spike in Gazebo (read-only): `ros2 topic echo --once /controller_manager/activity`, `ros2 topic info -v` (QoS), `ros2 topic echo --once /g5_plot/dynamic_joint_states`, `ros2 service call` list of pendulum services, confirm A3/A4
- [ ] New test files: `test_riser_pendulum_observer.py`, `test_riser_hardware_state.py`, `test_riser_calibration_flow.py`, `test_riser_movement_guard.py`; extend `tests/fakes_riser.py` (pendulum service results with refusal semantics mirrored from `set_state`, `claimed_interfaces`, activity events, wall/sim time, DynamicJointState dicts)
- [ ] Update fixtures for dev `controllers.yaml`/`pendulum.yaml` content in `test_riser_config_export.py`

### What can be validated where
| Behaviour | Fakes (Windows) | Gazebo (WSL) | Mock bench | Real |
|---|---|---|---|---|
| Observer rules, gate, guard, flow ordering, ABORTED path | yes | confirm timing | - | - |
| Pendulum activate/return/settle, calibration, tare/weigh, CSV, bag | fake semantics only | **yes (only place)** | no (no pendulum) | after Gazebo |
| Hardware state panel, commissioning inhibit display, fail-closed gating | fakes | partial (no host_fault) | **yes** (initial values; `commissioning_disabled:=0` required for motion controllers) | yes |
| DDS reachability, CSV transfer, 25 Hz topics over network | - | - | - | human |

### Human checkpoints (before any real-hardware behaviour)
1. Gazebo evidence file showing full trial: ARM -> START -> auto-return -> COMPLETE, an ABORT mid-trial, and a forced backend exit (simulated by deactivating `inverted_pendulum` externally) ending ABORTED with reason.
2. Mock-bench evidence: hardware panel values, commissioning inhibit banner, REAL-kind gate refusals with each cause.
3. Researcher/operator confirms real attach prerequisites: robot launched by operator with `ethercat.launch.py ... force_plates:=true` and, only when they decide, `commissioning_disabled:=0`; domain/DDS acceptance done; `g5_console` ready for fault reset; emergency stop reachable.
4. First real session is attended: attach read-only (no ARM) -> verify telemetry/gates -> operator-confirmed calibration state -> low-amplitude CSV with the lab's torque cap -> ABORT rehearsal. UI never writes `commissioning_disabled`.

## Security Domain

`security_enforcement` is absent in config (treated as enabled).

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no (desktop app; SSH only if remote CSV transfer is added) | If SFTP: key auth, no password storage, as in `icm_ssh` |
| V3 Session Management | no | - |
| V4 Access Control | yes (operational) | Real-robot motion enable is operator-owned; UI blocks, never enables; confirmation dialog + persistent banner |
| V5 Input Validation | yes | existing `require_safe_abs_path`, regex-validated topic names/package names, `csv_export` strict validation, `parameter_value_fields`; new: validate backend kind, remote dir, host alias; no `shell=True` (guard test exists) |
| V6 Cryptography | no (SSH host-key verification only if SFTP) | paramiko with `RejectPolicy`/known_hosts - never `AutoAddPolicy` |

### Known Threat Patterns for this stack
| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Command/argv injection via launch args, paths, topic lists | Tampering | argv lists only, regex/absolute-path validation (existing); validate new args (`enabled_axes` against `{top,torso,hip,bottom}`, `pendulum_mode` against the choices) |
| Unintended physical motion (bypassing inhibit, stale state, wrong mode) | Elevation/Safety | fail-closed gate (missing REAL telemetry blocks), commissioning inhibit respected, no auto-calibration on REAL, mass>0, hard bounds read from backend, `activate_pendulum` result consumed |
| Rogue ROS graph participant on shared domain (laptop + robot) | Spoofing | distinct `ROS_DOMAIN_ID` (backend uses a dedicated test domain 63 in reports), `ROS_AUTOMATIC_DISCOVERY_RANGE` per backend report; show domain in the banner |
| CSV path traversal / world-writable remote dir | Tampering | session-private dir (mode 0700 exists), remote dir fixed by settings, file name generated by UI |
| SSH MITM on CSV transfer | Spoofing | host-key pinning as in `icm_ssh` |

## Sources

### Primary (HIGH confidence) - read directly from source, 2026-12-04
- `C:/Users/owner/Documents/riser-control-development/src/riser_inverted_pendulum/{src/inverted_pendulum_controller.cpp, include/.../inverted_pendulum_controller.hpp, include/.../inverted_pendulum_logic.hpp}` - services, state machine, params, callbacks, interfaces
- `.../riser_bringup/launch/{control.launch.py, ethercat.launch.py}`, `config/{controllers.yaml, axes.yaml, README.md, perturbation-tutorial.md}`
- `.../riser_calibration/{src/calibration_controller.cpp, include/...hpp}`, `.../riser_wrench_aggregation/src/wrench_aggregation_controller.cpp`
- `.../riser_hardware/{src/riser_system.cpp, src/g5_axis.hpp, include/riser_hardware/csv_logic.hpp}`, `.../riser_gazebo/{src/riser_system.cpp, README.md}`
- `.../riser_motion/{README.md, scripts/g5_console, srv/Jog.srv, config/controllers.yaml}`, `.../riser_human_balance/{config/pendulum.yaml, scripts/spawn_participant.py}`
- `.../reports/g5-motion-bringup.md` (host fault codes, DDS/laptop acceptance pending), `README.md`, `Balance_robot.md`, `AGENTS.md`
- Diff of `riser-control-main/riser-control-main/src` vs dev `src` (file-level + controller/launch/yaml diffs)
- WSL Jazzy install: `controller_manager_msgs` `ControllerState.msg`, `SwitchController.srv`, `ControllerManagerActivity.msg`, `control_msgs/DynamicJointState.msg`; `ros-jazzy-controller-manager 4.50.0`
- https://raw.githubusercontent.com/ros-controls/ros2_control/jazzy/controller_manager/src/controller_manager.cpp - `~/activity` QoS (reliable, transient_local, depth 1), update-ERROR -> deactivate behaviour
- perturbation-ui source: `backend/riser/*`, `backend/robot_session.py`, `backend/experiment/{controller,executor}.py`, `backend/parameters.py`, `parameter_schema.yaml`, `tests/fakes_riser.py`, `tests/test_architecture.py`, git status/diffs of WIP

### Secondary (MEDIUM)
- Local pytest runs (riser subset green; full suite red from WIP)

### Tertiary (LOW)
- Calibration duration estimate (A1); DDS behaviour from WSL to riserms (A5)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - no new packages; ROS message fields verified on installed Jazzy
- Architecture / change table: HIGH for names/args/semantics read from source; MEDIUM for runtime timing (workspace not built, nothing executed)
- Pitfalls: HIGH (each traced to source lines), A1/A3/A4/A5 flagged
- Real-robot network/CSV transfer: LOW until the user picks Open Question 2 and DDS acceptance is done

**Research date:** 2026-12-04
**Valid until:** 2026-12-11 (dev repo has no commits and is changing daily; re-diff before planning/execution)
