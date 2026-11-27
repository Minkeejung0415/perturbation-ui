# Phase 6: RISER Gazebo backend - Research

**Researched:** 2026-11-27
**Domain:** rclpy adapter + subprocess orchestration of an unmodified ROS 2 Jazzy / Gazebo Harmonic / ros2_control stack (riser-control-main), driven from a PySide6 UI that runs inside WSL Ubuntu-24.04
**Confidence:** HIGH on RISER controller behaviour (read from source), HIGH on controller_manager semantics (read from jazzy source), MEDIUM on process/rosbag/PlotJuggler operational behaviour (not executable here), LOW on the few items tagged [ASSUMED]

<user_constraints>
## User Constraints (from 06-CONTEXT.md)

### Locked Decisions
- Backend = `C:\Users\owner\Documents\riser-control-main\riser-control-main` (ROS 2 Jazzy, Gazebo Harmonic, ros2_control). **Do not modify it.**
- UI runs **inside WSL Ubuntu-24.04** (WSLg) next to ROS; rclpy native. Existing `backend/riser_ros.py` (read-only monitor) is the starting point.
- Parameters YAML (ros__parameters format) from the Parameters tab is passed as `controllers_file:=` / `--param-file`. Unmapped LabVIEW extras live under `expmaster_ui` and are never sent.
- Participant: UI **generates a participant SDF** from Fixed subject params (height, segment lengths) - **visual/convenience only**. Must keep links `body`, `feet`, joint `ankle`, plugin `riser_human_balance::HumanBalanceSystem` with `pulse_nm`.
- Subject **mass is measured by force plates** (`/ankle_wrench/measure_mass`, `subject_mass_kg`). `inverted_pendulum.mass` stays editable (0 = use measured). All non-mass body dimensions editable.
- **Perturbation:** only AP ankle torque (`torque.x`) via `ankle_wrench` multisine (`/ankle_wrench/set_multisine`) and one CSV (`/ankle_wrench/play_perturbation`). CSV: absolute path, one N·m value per line, zero first/last, `csv_sample_period_s`; loaded at configure -> reconfigure between trials.
- **RECORD** = `ros2 bag record` of experiment topics to a user-chosen folder.
- **ABORT** = stop perturbation + reset RISER controllers to stock defaults only (mass 0, perturbation peak 0, robot holds home). Saved Parameters YAML and subject lengths are kept.
- **Plotting (user-confirmed 2026-11-27):** PlotJuggler for LIVE monitoring only. UI launches PlotJuggler (external app, ROS 2 topic streaming) with a saved ExpMaster layout (joint states, ankle wrench, torque.x before/after perturbation, subject_mass_kg); prefer `plot:=false` on the RISER launch and have the UI own the PlotJuggler process; may reuse/adapt RISER's layout by copying, not editing. pyqtgraph stays for embedded in-app waveform previews. Opening recorded rosbags in PlotJuggler is NOT in scope.

### Claude's Discretion (defaults already approved)
- Rosbag default topics: /joint_states, /riser/physical_joint_states, /ankle_wrench_state_broadcaster/dynamic_joint_states, /riser/force_plates/left/wrench, /riser/force_plates/right/wrench, /tf, /tf_static, /clock, plus a UI trial/event marker topic. Topic list editable in config.
- Process ownership: UI starts `ros2 launch riser_bringup control.launch.py ...` as a managed subprocess (one click, owns lifecycle, captures logs); can also attach to an already-running launch.

### Deferred Ideas (OUT OF SCOPE)
- Position-perturbation mode (riser_position_controller, no pendulum): DEFERRED.
- Rosbag review in PlotJuggler (Results tab).
- Accepted limitations: one perturbation channel (others preview-only, flagged); parameter edits only between trials; LabVIEW-only params saved but unused; no ML balance in participant; no hardware; sim time != wall time; repeating from an empty platform needs relaunch.
</user_constraints>

## Summary

RISER exposes everything the lab sequence needs through stock services (`/ankle_wrench/{tare,measure_mass,set_multisine,play_perturbation}`, `/controller_manager/*`) and one Gazebo spawn CLI (`ros_gz_sim create`). A pure-Python, Qt-free, ROS-free **session state machine** driven through two thin ports (ROS port, process port) can implement the full sequence and be tested on Windows with fakes; only a small `rclpy` port and a `subprocess` port touch the real world. The existing `myrio_executor.DeviceExecutor` + `executor_factory` seam in `MockBackend` is the exact precedent for plugging a real executor under the unchanged `ExperimentController`.

Source reading surfaced **six findings that change or constrain the draft plan** (details in Pitfalls):
1. `controllers_file` must be a **full merged file** (stock `controllers.yaml` + the Parameters YAML's RISER sections), not the Parameters YAML alone - the Gazebo ros2_control plugin reads `controller_manager.ros__parameters` (controller types, update_rate) from it.
   - RESOLVED: user-confirmed 2026-11-27 — ABORT holds current pose + restores stock params; separate "Return to home" (06-CONTEXT Post-research decisions; plans 06-13/06-14).
2. **Reconfiguring `ankle_wrench` wipes the empty tare, standing tare and measured mass** (`WrenchAggregationLogic::configure`). Per-trial CSV reload therefore forces a re-tare with the subject on the plates; mass cannot be re-measured without an empty tare (`NeedsEmptyTare`), so the UI must carry the measured mass into `inverted_pendulum.mass` as the override.
   - RESOLVED: user-confirmed — measured mass carried forward as inverted_pendulum.mass override (06-03, 06-11, 06-14).
3. **No RISER controller "holds home".** With no motion controller active, the Gazebo servo holds the *measured pose at the switch*, not home. Returning home = re-activating `calibration_controller` (restarts calibration). The ABORT wording "robot holds home" needs a user decision (Open Question 1).
   - RESOLVED: library sample rate owns the CSV period (Claude's discretion, recorded in 06-CONTEXT; 06-02).
4. Homing completion has **no state interface/topic**; "home commanded" is only a `RCLCPP_INFO` log (observable on `/rosout`) and the README says it does not certify settling. Use `/rosout` + `/riser/physical_joint_states` settle check.
   - RESOLVED: standing tare re-taken before each trial (06-CONTEXT; 06-12/06-14).
5. The before/after-perturbation torque and `subject_mass_kg` are only published when the launch is run with **`plot_telemetry:=true`** (or `plot:=true`), which spawns `ankle_wrench_plot_broadcaster`. Launch with `plot:=false plot_telemetry:=true`.
   - RESOLVED: trial/rest timing uses sim time (/clock) (06-CONTEXT; 06-08).
6. PlotJuggler is **not installed in WSL** (no `plotjuggler`, no ROS 2 plugin package); layout auto-start of streaming is only partly automatic (modal prompt / topic dialog) - see PlotJuggler section.
   - RESOLVED: explicit AP-torque mapping in the RISER tab, unset → run refused with actionable error, N·m unit check (06-02, 06-09).

**Primary recommendation:** Build `RiserSession` (pure state machine) + `RiserRosPort` (rclpy worker thread, private Context, one executor, job queue) + `ProcessPort` (Popen in own session/process group), expose them as a Qt-free `RobotSession` protocol next to `RobotMonitor`, plug a `RiserExecutor` into `MockBackend(executor_factory=...)` selected by `--riser`/`EXPMASTER_BACKEND=riser` in `main.py`, and keep every ROS import lazy inside the port.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Library select/preview/validate, schedule compile | UI-side backend (existing Qt-free modules) | - | Unchanged; prepared buffer is `TrialPlan.samples` |
| Export AP-torque CSV, merged controller YAML, participant SDF | UI-side backend (new pure modules) | filesystem (WSL ext4) | Preparation happens before the real-time boundary, never in a controller |
| Launch/own RISER processes, rosbag, PlotJuggler | UI-side backend process port | OS (WSL) | Process lifecycle is non-RT orchestration |
| Service calls, controller switching, param setting | rclpy worker thread (ROS port) | ros2_control controller_manager | Blocking calls forbidden on Qt thread |
| Perturbation synthesis (torque.x = tared + csv + multisine) | ros2_control `ankle_wrench` controller | Gazebo | Real-time side; UI only configures + triggers |
| Balance control / pendulum | ros2_control `inverted_pendulum` | Gazebo participant plugin | Untouched backend |
| Homing | ros2_control `calibration_controller` | - | UI only observes |
| Live plots | PlotJuggler (external process) | ROS 2 topics | User-confirmed; no ROS in Qt process |
| Waveform preview | pyqtgraph in UI | - | Existing |
| State machine (IDLE..ERROR) | `ExperimentController` (existing) | RiserExecutor drives STARTED/COMPLETED | Keeps CLAUDE.md state rules |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| rclpy (Jazzy) | system apt, py3.12 | Services, subscriptions, parameter calls | Already used in `riser_ros.py`; native in WSL [VERIFIED: WSL probe `import rclpy` OK at /opt/ros/jazzy] |
| controller_manager_msgs | ros-jazzy-controller-manager 4.50.0 | list/switch/configure/cleanup services | [VERIFIED: WSL `ros2 interface show`] |
| std_srvs, rcl_interfaces, rosgraph_msgs, control_msgs | Jazzy | Trigger/SetBool, SetParameters/GetParameters, /clock, DynamicJointState | Types used by RISER services |
| ros_gz_sim `create` | Jazzy | Spawn generated SDF (`-world -name -x/-z/-P -string`) | Exactly what `spawn_participant.py` uses [VERIFIED: source + `create --help` in WSL] |
| rosbag2 + mcap storage | Jazzy | `ros2 bag record` subprocess | `ros-jazzy-rosbag2`, `rosbag2_storage_mcap` installed; default storage is `mcap` [VERIFIED: WSL `ros2 bag record --help`] |
| PySide6 / pyqtgraph / PyYAML / numpy | per pyproject | UI | Existing |
| stdlib `subprocess`, `os.killpg`, `signal`, `threading`, `queue`, `xml.etree` | py3.12 | Process groups, SIGINT, SDF generation | No new dependency |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pytest, pytest-qt | existing | Tests | pytest already apt-installed in WSL; pytest-qt must come from pip/venv |
| PlotJuggler + ROS 2 plugins | apt `ros-jazzy-plotjuggler-ros` (pulls `ros-jazzy-plotjuggler`) [ASSUMED package name; docs.ros.org lists plotjuggler 3.17.x and plotjuggler_ros for Jazzy] | Live plots | Required for the live-monitor decision; user-run `sudo apt install` |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Services + `set_parameters` on loaded controller | `ros2 run controller_manager spawner --param-file` per trial | Spawner is the README's documented path but costs a process spawn on slow /mnt/c Python; services are typed/testable. See Pattern 3 for why NOT unload/reload with defaults |
| `ros_gz_sim create` | `gz service -s /world/riser_world/create` | Same effect; `create` is what the stock script uses [CITED: riser_human_balance/scripts/spawn_participant.py] |
| Parse launch stdout for homing | `/rosout` subscription | stdout of nodes inside the Gazebo process is not guaranteed to reach the launch pipe; `/rosout` is structured [ASSUMED: controller logger name == controller instance name] |

**Installation (user-run prerequisites in WSL, do not automate silently):**
```bash
sudo apt install python3-pip python3-venv libxcb-cursor0 ros-jazzy-plotjuggler-ros
python3 -m venv --system-site-packages ~/expmaster-venv   # keeps rclpy visible
~/expmaster-venv/bin/pip install -e /mnt/c/Users/owner/Documents/perturbation-ui[dev]
```
**Version verification (WSL probe, 2026-11-27):** Python 3.12.3; ROS Jazzy; rosbag2 + mcap, ros_gz_sim, controller_manager 4.50.0 installed; `libegl1`, `libxkbcommon-x11-0`, `python3-pytest` installed. **MISSING:** PySide6/pyqtgraph, `python3-pip`, `python3-venv` (no `ensurepip`), `libxcb-cursor0` (Qt6 xcb plugin dependency), `python3-paramiko`, `plotjuggler`. The RISER workspace is already built and sourceable from WSL (`source .../riser-control-main/install/setup.bash` -> `ros2 pkg prefix riser_bringup` OK; `spawn_participant` executable found). WSLg env present (`DISPLAY=:0`, `WAYLAND_DISPLAY=wayland-0`). `ROS_DOMAIN_ID`/`RMW_IMPLEMENTATION` unset.

## Package Legitimacy Audit

No new Python/npm packages are introduced by this phase (stdlib + already-declared dependencies + apt ROS packages). slopcheck was not run because nothing is pip-installed that the project does not already depend on.

| Package | Registry | Age | Downloads | Source Repo | slopcheck | Disposition |
|---------|----------|-----|-----------|-------------|-----------|-------------|
| ros-jazzy-plotjuggler-ros | apt (packages.ros.org) | n/a | n/a | github.com/PlotJuggler/plotjuggler-ros-plugins | not run | [ASSUMED] name - planner must gate behind `checkpoint:human-verify` (user runs apt) |
| python3-pip / python3-venv / libxcb-cursor0 | Ubuntu apt | n/a | n/a | Ubuntu archive | n/a | Approved (distro packages), user-run sudo |

**Packages removed:** none. **Flagged [SUS]:** none.

## Architecture Patterns

### System Architecture Diagram

```
 Researcher UI (PySide6, in WSL)  ── never imports rclpy (tests/test_architecture.py) ──
   RobotTab/"RISER" panel          Schedule/Run tabs            Parameters tab
        │ RobotSession protocol          │ BackendInterface           │ values YAML
        ▼                                ▼                            ▼
 ┌───────────────────────── RiserBackend (composition root: main.py --riser) ─────────────────────────┐
 │ MockBackend(executor_factory=RiserExecutor)  ── ExperimentController (state machine, unchanged) │
 │                                                                                                  │
 │ RiserSession (pure state machine; steps = LAUNCH→HOMING→EMPTY_TARE→SPAWN→WEIGH→ENGAGE→READY)    │
 │   ├─ config_export:  merged controllers YAML, per-trial CSV, participant SDF   (pure functions)   │
 │   ├─ RosPort  ───────► rclpy worker thread (private Context, 1 executor, job queue, call_async)  │
 │   │                      services: ankle_wrench/*, controller_manager/*, <ctrl>/set_parameters     │
 │   │                      subs: /clock, /rosout, /riser/physical_joint_states, dynamic_joint_states│
 │   │                      pub: /expmaster/trial_event (std_msgs/String JSON)                       │
 │   └─ ProcessPort ────► Popen(start_new_session=True): ros2 launch | ros2 bag record |             │
 │                          ros2 run ros_gz_sim create | plotjuggler                                 │
 └──────────────────────────────────────────────────────────────────────────────────────────────────┘
        │ files on WSL ext4 (~/.cache/expmaster/riser/<session>/...)        │ DDS (same distro)
        ▼                                                                   ▼
 riser_bringup control.launch.py (gazebo, headless opt.) ── Gazebo (riser_world) ── ros2_control (CM in gz plugin)
   calibration_controller | ankle_wrench | inverted_pendulum | joint_state_broadcaster |
   ankle_wrench_state_broadcaster | ankle_wrench_plot_broadcaster      participant (spawned SDF)
```
Real-time boundary: everything right of DDS. The UI only configures and triggers; waveform is prepared as a CSV before `play_perturbation`.

### Recommended Project Structure
```
src/perturbation_ui/backend/riser/
├── __init__.py
├── config_export.py   # merge stock controllers.yaml + Parameters ros nodes -> launch/trial YAML (Qt/ROS-free)
├── csv_export.py      # TrialPlan variable -> RISER CSV with strict validation (never repair)
├── participant_sdf.py # generate SDF string from subject params; validates required links/joint/plugin
├── session.py         # RiserSession state machine + RobotSession dataclasses (Qt/ROS-free)
├── ports.py           # RosPort / ProcessPort Protocols + typed results
├── ros_port.py        # rclpy implementation (lazy imports), worker thread + job queue
├── process_port.py    # subprocess/process-group implementation (Linux only)
├── executor.py        # RiserExecutor (same interface as DeviceExecutor)
├── paths.py           # WSL path helpers (wslpath logic in pure python)
└── plotjuggler.py     # layout write + process launch
src/perturbation_ui/backend/robot_interface.py   # extend: RobotSession protocol (keep RobotMonitor)
src/perturbation_ui/widgets/tabs/robot_tab.py    # becomes session workflow panel (button per step)
```
(`riser_ros.py` stays as the read-only monitor or is folded into `ros_port.py`; do not break its tests.)

### Pattern 1: Worker-thread rclpy with a job queue (extends `riser_ros.py`)
**What:** One thread owns a private `Context`, one node, one `SingleThreadedExecutor`. Qt side only enqueues jobs and reads an immutable snapshot (lock-protected `dataclasses.replace`, exactly like `RiserRosMonitor`). Inside a job, blocking on a service is fine because the worker is the only spinner:
```python
def call(self, client, request, timeout_s):
    if not client.wait_for_service(timeout_sec=min(timeout_s, 5.0)):  # worker thread; executor not spinning here
        raise RosCallError(f"service {client.srv_name} not available")
    future = client.call_async(request)
    self._executor.spin_until_future_complete(future, timeout_sec=timeout_s)  # subs keep running
    if not future.done():
        client.remove_pending_request(future); future.cancel()
        raise RosCallError(f"{client.srv_name} timed out after {timeout_s}s")
    return future.result()
```
`wait_for_service` must not be used while another thread spins the same node; with this design the worker is the sole spinner, so poll `client.service_is_ready()` inside the spin loop instead (as `riser_ros.py` does) if `wait_for_service` misbehaves. Timeouts are **wall** seconds; weighing/tare capture needs >=1 sim-second so allow 30 s+ (Gazebo RTF may be <1). Never run service calls from `advance()`/Qt slots. [CITED: rclpy executor docs; pattern from existing riser_ros.py]

### Pattern 2: RiserExecutor under the unchanged ExperimentController
Mirror `DeviceExecutor` (same members: `arm/tick/plan/armed_at/started_at/is_running/rest_remaining_s/startup_remaining_s/samples_played/step_index/elapsed_s/completion_time/commanded_output/stop/synchronization_output`). `arm()` (UI thread) only validates + enqueues the per-trial *prepare* job and records a fault string on failure; `tick()` raises `RuntimeError(fault)` -> controller latches ERROR (same as myRIO). Flow: prepare job = export CSV -> deactivate chain -> set params -> configure -> activate -> standing tare -> engage pendulum (Pattern 3). `STARTED` is emitted at `max(rest deadline, prepare done)` after `play_perturbation` returns `success`; `COMPLETED` when **sim time** (from `/clock`) has advanced `(N-1)*csv_sample_period_s` since start (+ margin). There is no "playback finished" topic [VERIFIED: wrench_aggregation sources]. Sample progress for the UI = sim-time elapsed * rate (display only). On abort/stop: Pattern 5.

### Pattern 3: Between-trial reconfigure of `ankle_wrench` + `inverted_pendulum` (keep controllers LOADED)
Verified in jazzy `controller_manager.cpp`: `configure_controller` on an INACTIVE controller **cleans it up first, then configures**; it errors only from ACTIVE/FINALIZED [VERIFIED: ros2_control jazzy source]. Parameter callbacks of both controllers reject `set_parameters` only while active (`ankle_wrench`: also always rejects writes to `subject_mass_kg` except same value). So:
1. `switch_controller` STRICT: deactivate `[inverted_pendulum, ankle_wrench_plot_broadcaster, ankle_wrench_state_broadcaster, joint_state_broadcaster, ankle_wrench]` in ONE request (README: provider's consumers - including the all-states `joint_state_broadcaster` - must stop before the provider is deactivated/reconfigured). Include `ankle_wrench_plot_broadcaster` because launch plot_telemetry spawns it.
2. `<ctrl>/set_parameters` (rcl_interfaces/SetParameters, correctly typed `ParameterValue`) for **only the scalars that change**: `perturbation.csv_path` (string, absolute Linux path), `perturbation.csv_sample_period_s`, `perturbation.multisine_*`, gains; `inverted_pendulum`: `mass`, `height`, `viscosity`, `max_backboard_rate_rad_s`, `is_male`. Array params (plate origins, transforms) are left untouched and keep their launch-time values.
3. `configure_controller` for `ankle_wrench` then `inverted_pendulum` (`ok` must be true; else ERROR with the controller's log lines from `/rosout`).
4. `switch_controller` STRICT activate `[ankle_wrench, joint_state_broadcaster, ankle_wrench_state_broadcaster, ankle_wrench_plot_broadcaster]` (order inside one request is not guaranteed, so use two requests: provider first, then consumers).
5. `/ankle_wrench/tare` `data:false` (standing tare; needs no empty tare; requires pendulum inactive - guaranteed).
6. Pendulum `mass` = carried measured mass (or the user's manual override). Then `switch_controller` STRICT activate `[inverted_pendulum]` (it snapshots `subject_mass_kg` once on activation; if both are 0 activation errors).
Do **not** `unload_controller` + `load_controller`: a bare load re-declares defaults and loses array params unless a full `--param-file` spawner is used.

### Pattern 4: Initial sequence (all strict, each step awaited with timeout and success-checked)
launch (`calibrate:=true human:=true`) -> wait controllers active -> homing done + settled -> `tare(true)` -> spawn participant -> wait contact settle -> `measure_mass` -> read `subject_mass_kg` (`/ankle_wrench/get_parameters`) -> `tare(false)` -> spawner/`load`? **`inverted_pendulum` is not spawned by launch**: first engagement needs `ros2 run controller_manager spawner inverted_pendulum --inactive --param-file <merged>` (README step) or `load_controller` + `set_parameters` + `configure_controller`. Use the spawner CLI once (its param file carries all keys) via ProcessPort, then Pattern 3 steps 5-6 style `switch_controller --deactivate calibration_controller --activate inverted_pendulum` in **one strict request** (README: "Keep calibration active until making this switch"). After this the pendulum is a loaded controller and Pattern 3 applies for later trials.
Note Pattern 3 step 4 must also account that on the *first* trial calibration is the active motion controller; after the first pendulum deactivation nothing holds home (Pitfall 4).

### Pattern 5: ABORT semantics achievable with stock controllers
Order of operations (all best-effort, each independent, errors collected not raised):
1. `set_multisine(false)` (cheap) and **one strict `switch_controller` deactivating `inverted_pendulum`** - this stops all motion commands immediately; the Gazebo servo then holds the measured pose captured at the switch [CITED: riser_gazebo/README.md "Runtime switching"]; participant ankle torque goes to 0 (angular_velocity_active false) but the virtual strap (4500 N m/rad) keeps the body upright relative to the board [VERIFIED: human_balance_system.cpp / ankle_balance.hpp].
2. Deactivating `ankle_wrench` cancels playback and clears multisine [VERIFIED: `reset()` in controller]; follow Pattern 3 steps 1-4 to restore **stock defaults** (`multisine_peak_nm: 0`, `csv_path: ""`, pendulum `mass: 0`) - this is the "reset to stock defaults" the user asked for. Stock values come from the merged stock `controllers.yaml`/`pendulum.yaml` (read once at export time), not hardcoded.
3. **"Holds home" is not available**: the robot holds its current pose. Optional "Return to home" action = `switch_controller` activate `calibration_controller` (it restarts calibration: lower switch, upper switch, home; >=12 sim-s; 180 sim-s per-phase timeout) - only run on explicit user request. See Open Question 1.
ABORT must be callable from the Qt thread and must **preempt** the job queue (priority queue / `abort_event` checked between steps, and first action is submitted on a second connection if a long call is in flight - simplest: a dedicated abort worker with its own node, or cancel pending futures then run abort jobs first).

### Pattern 6: Detect homing completion + settled
- Completion of the sequence: `/rosout` (`rcl_interfaces/msg/Log`, QoS reliable/transient-local depth 1000 as rosout publishes) message from logger `calibration_controller` containing `bottom_actuator: home commanded` (order is top, torso, hip, bottom, each logs `<joint>: home commanded`) [VERIFIED: calibration_controller.cpp log strings; logger-name matching is ASSUMED]. Failure: ERROR-level `Calibration stopped: ...` or `Missing interface` -> session ERROR with that text. No state interface or topic reports it [VERIFIED by grep of the controller].
- Settled (README: command completion does not certify motion settled): require `/riser/physical_joint_states` `foot_plate_pitch` |pos|<=0.01 rad and |vel|<=0.005 rad/s (the same gate `spawn_participant.py` and the tare use) held continuously for e.g. 2 sim-seconds, plus `backboard_pitch` near zero. Subscribe with `qos_profile_sensor_data`.
- Cross-check `list_controllers`: `calibration_controller` stays `active` after completion (it holds targets), so state alone is not a completion signal.

### Pattern 7: Launch subprocess ownership (ProcessPort)
```python
proc = subprocess.Popen(cmd, env=ros_env, stdout=PIPE, stderr=STDOUT, text=True, bufsize=1,
                        start_new_session=True)          # own process group + session
# stop:
os.killpg(proc.pid, signal.SIGINT)      # launch forwards SIGINT to children
try: proc.wait(20)
except TimeoutExpired:
    os.killpg(proc.pid, signal.SIGTERM); try: proc.wait(10)
    except TimeoutExpired: os.killpg(proc.pid, signal.SIGKILL)
```
- `ros_env`: run once `bash -c 'source /opt/ros/jazzy/setup.bash && source <ws>/install/setup.bash && env -0'` and parse; set `RCUTILS_COLORIZED_OUTPUT=0`, `PYTHONUNBUFFERED=1`; workspace path is a setting (default under `/mnt/c/Users/owner/Documents/riser-control-main/riser-control-main/install`), validated by `ros2 pkg prefix riser_bringup`.
- Readiness = `/clock` ticking + `list_controllers` shows `joint_state_broadcaster`, `calibration_controller`, `ankle_wrench`, `ankle_wrench_state_broadcaster` (and plot broadcaster) `active` (spawner timeout is 120 s). Show a progress/log tail; surface launch exit code and last N lines in the error panel.
- Reader thread drains stdout into a bounded ring buffer + log file (avoid pipe-full deadlock).
- Attach mode: if `/controller_manager/list_controllers` is already served (or `ros2 node list` contains `controller_manager`), do not launch; README says run one launch at a time. The adapter never kills a launch it did not start.
- Launch command (one place, tested as a pure function):
  `ros2 launch riser_bringup control.launch.py backend:=gazebo command_mode:=actuator_position calibrate:=true human:=true controllers_file:=<merged.yaml> plot:=false plot_telemetry:=true wrench_input:=false headless:=<bool>` (`plot` and `wrench_input` default **true** in the launch file - must be overridden) [VERIFIED: control.launch.py].
- Orphan check after stop: read-only `pgrep -f "gz sim"` / `ruby` warnings; never auto-`kill -9` outside the owned group.

### Pattern 8: Spawn participant without editing riser-control
`spawn_participant.py` hard-loads the stock `models/participant.sdf` and cannot take a file, so the UI replicates its ~10 lines [VERIFIED: source]: wait for `/riser/physical_joint_states` (5 s), require `foot_plate_pitch` within 0.01 rad and |vel|<=0.005, then
`ros2 run ros_gz_sim create -world riser_world -name riser_participant -z 0.6477 -P <pitch> -string "<sdf>"` (world name `riser_world`, ankle pivot height 0.6477 m from kinematics.yaml). Generate the SDF by `xml.etree` templating of a **copy of the stock model text** (read from `ros2 pkg prefix --share riser_human_balance`/models, not vendored): modify only `<visual>` poses/sizes (leg_length, trunk_length, pelvis/stance width, head) and **leave `<inertial>`, joint `ankle` limits and the plugin block untouched** with `<pulse_nm>0</pulse_nm>`. The `<inertial>` mass/inertia (68 kg body + 2 kg feet, CoM 0.87 m) is what the force plates actually weigh and what the HumanBalance ankle PD (1250 N m/rad) was tuned for - changing it risks instability; this is consistent with the "visual only" decision. Validate generated SDF (links `body`,`feet`, joint `ankle`, plugin name/filename, finite positive sizes) and refuse otherwise. A second spawn with the same name fails (no remove flow) -> relaunch limitation. Check `returncode == 0`, then confirm success implicitly via `measure_mass` (NoLoad -> error).

### Pattern 9: Per-trial rosbag recorder
`ros2 bag record -o <dir>/<name> --use-sim-time <topics...>` [flags verified in WSL `--help`: `-o`, `-s {mcap,sqlite3}` default mcap, `--use-sim-time`, `--no-discovery`, `--include-hidden-topics`, `--custom-data`, `--storage-preset-profile`]. `-o` target must not pre-exist: UI creates a unique child name `<user-folder>/<session>_trial<NN>_<yyyymmdd-HHMMSS>`. One bag per trial (SCHED-09 "each trial has its own recording"). Start recorder during READY/rest and wait for its "Subscribed to topic"/"Listening" lines (timeout -> error) **before** `play_perturbation`; stop with SIGINT to its process group and require `metadata.yaml` in the folder before reporting COMPLETE (a SIGKILLed mcap may be unfinalized). Use mcap (default, indexed, crash-friendlier than sqlite3 [ASSUMED]). `--use-sim-time` keeps recorder timestamps on sim clock; requires `/clock` bridged (it is, by launch). Recorder auto-matches publisher QoS (sensor best-effort, `/tf_static` transient-local) [ASSUMED for Jazzy default behaviour]. The UI's own `/expmaster/trial_event` publisher (std_msgs/String JSON: trial, state, wall time, library hash, csv path) must exist **before** recorder start so it is discovered. Add to the approved topic list (extension, flagged for user): `/ankle_wrench_plot_broadcaster/dynamic_joint_states` and `/riser/plot/ankle_before_perturbation`, `/riser/plot/ankle_exported` - the only places `torque.x_before_perturbation` and `subject_mass_kg` appear.

### Pattern 10: Parameters YAML -> launch YAML (`config_export.py`)
Read stock `controllers.yaml` from `<share>/riser_bringup/config/` (resolved at run time via the sourced workspace, never copied), deep-merge the Parameters file's `inverted_pendulum` and `ankle_wrench` `ros__parameters` over it, **drop `expmaster_ui`**, write to `~/.cache/expmaster/riser/<session>/controllers.merged.yaml` atomically, and pass it as `controllers_file:=` AND as `--param-file` for the later `inverted_pendulum` spawner. Parameter-name caveat: dotted names are nested (`perturbation: {csv_path:...}`) - same shape `serialize_values` already produces. The Parameters schema's `csv_sample_period_s` conflicts with the library-driven period (Open Question 3): per-trial export overrides it; the tab value is then unused for RISER.

### Pattern 11: Perturbation CSV export (`csv_export.py`)
From `TrialPlan.samples[<mapped variable>]` (whole trial concatenated, steps already zero-padded) write one `%.9g`-style float per line, `\n`, no header, absolute Linux path on ext4 (not `/mnt/c`, whose 9P latency is irrelevant at configure time but path must be readable by the Gazebo process: same distro, so any absolute path works). `csv_sample_period_s = 1/sample_rate_hz`. Hard validation, refuse and report (never repair): library variable unit is N·m (explicit mapping, never guessed), all finite, `len>=2`, first and last exactly `0.0` [VERIFIED: `torque_perturbation.hpp` requires `csv.size()>=2`, finite, front/back == 0, period finite>0], `(len-1)*period` finite, and |value| <= a configurable UI safety cap (suggest 50 N·m, matching RISER pulse/peak bounds [ASSUMED cap value]). The controller computes `torque.x = measured_and_tared_x + multisine + csv`; positive `torque.x` drives positive backboard pitch [CITED: perturbation-tutorial.md]. `Trial duration = (N-1)*period` (playback ends at the last sample interval).

### Anti-Patterns to Avoid
- **Passing the Parameters YAML alone as `controllers_file`** - controller types/update_rate missing, gz plugin fails.
- **Calling services from the Qt thread or from `advance()`.**
- **Using `unload_controller`/bare `load_controller` for reconfigure** - drops array params.
- **Treating "home commanded" as "settled".**
- **Re-measuring mass after reconfigure** (impossible with the subject on the plates).
- **Killing by process name**; always kill the owned process group.
- **Importing rclpy outside `backend/riser/ros_port.py`** (lazy import inside functions) - `test_architecture.py` bans it for UI-facing code.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Waveform synthesis during run | A UI-side playback loop sending torque | `ankle_wrench` CSV/multisine services | Real-time boundary: UI never in the loop |
| Controller lifecycle | Custom lifecycle calls | controller_manager `switch/configure/cleanup` services | Strict atomic switching, claim checks |
| Spawn | Custom Gazebo transport code | `ros_gz_sim create` | Stock, used by RISER script |
| Recording | rclpy subscription writer | `ros2 bag record` subprocess | Locked decision; handles QoS/finalization |
| Live plotting | pyqtgraph ROS plots | PlotJuggler subprocess | Locked decision |
| Windows/WSL path conversion | Regex everywhere | Single `paths.py` (`/mnt/<d>/` <-> `D:\`, plus `wslpath` fallback) | UI runs inside WSL so most paths are native Linux |
| Experiment state rules | New state machine | Existing `ExperimentController` | Phase 5 rules (START only from ARMED, etc.) |
| YAML round trip | Hand-written YAML | PyYAML `safe_dump` (as in parameters.py) | Consistency |

**Key insight:** The only novel logic is *orchestration order and error handling*; every physical behaviour already exists in RISER.

## Runtime State Inventory
Not a rename/refactor phase. Omitted. (Note for the planner: runtime state that DOES matter is controller state - tare, mass, loaded params - covered in Pitfall 2.)

## Common Pitfalls

### Pitfall 1: Launch config is not the Parameters file
**What goes wrong:** `controllers_file:=<Parameters YAML>` -> missing `controller_manager.ros__parameters`, `update_rate`, controller types.
**Why:** Same file is consumed by the Gazebo ros2_control plugin via xacro (`<parameters>${controllers_file}</parameters>`) and by every spawner `--param-file`.
**Avoid:** Pattern 10 merge; unit-test that merged doc contains `controller_manager.ros__parameters.inverted_pendulum.type` and no `expmaster_ui`.
**Warning signs:** spawner timeouts, "type not specified".

### Pitfall 2: Reconfigure clears tare and mass
**What goes wrong:** Changing the CSV between trials (configure) resets `empty_tare_`, `offset_`, `has_empty_tare_`, `subject_mass_kg_` [VERIFIED: wrench_aggregation_logic.hpp configure()]. `measure_mass` then returns NeedsEmptyTare; pendulum activation with mass 0 and provider 0 errors.
**Avoid:** Carry measured mass in UI session state -> write to `inverted_pendulum.mass` for subsequent trials; recapture only the *standing tare* (`tare(false)`), which works without an empty tare. Display clearly that mass for trials>1 is the carried value. Consequence: standing tare is retaken with the subject standing in the strap-held posture - confirm acceptable (Open Question 4).
**Warning signs:** `success:false` message strings: "needs empty tare", plate not flat, no load.

### Pitfall 3: Provider/consumer deactivation order
Deactivating/reconfiguring `ankle_wrench` while `joint_state_broadcaster` (selects all states) or the plot broadcaster is active fails under STRICT. Always deactivate the full consumer set in one request (Pattern 3).

### Pitfall 4: "Hold home" does not exist
Deactivating the pendulum leaves the servo holding the measured pose, not home; the pendulum drove the backboard during the trial. Returning home requires re-running calibration (restart, >=12 sim-s). The participant is then held only by the strap.

### Pitfall 5: Sim time vs wall time
Gazebo RTF may be <1; all captures/homing/playback durations are sim seconds. Use `/clock` for trial timing/completion, wall timeouts generous and RTF-aware (e.g. timeout = sim_duration / max(RTF,0.1) + margin; measure RTF from `/clock` vs `time.monotonic`). The countdown "rest" in `ExperimentController` is wall-clock - for RISER the rest should be driven by sim time or documented as wall time (Open Question 5). Rosbag `--use-sim-time`; marker messages carry both clocks. Nodes the UI creates: set `use_sim_time` false for its own node but record sim time from `/clock` explicitly.

### Pitfall 6: Plot broadcaster only with plot_telemetry
`ankle_wrench_plot_broadcaster` (25 Hz; `torque.x_before_perturbation`, `subject_mass_kg`) and `/riser/plot/*` exist only if launch has `plot:=true` or `plot_telemetry:=true`. Missing -> live plot and bag lack the "before" curve. Use `plot:=false plot_telemetry:=true`.

### Pitfall 7: DDS domain / duplicate launches
Launch inside the same WSL distro: DDS works over shared-memory/loopback. Leave `ROS_DOMAIN_ID` unset (0) unless an existing lab network shares the domain; allow a setting and pass the same env to all subprocesses and to the adapter's Context (`rclpy.init(context=...)`). A second launch while one runs causes duplicate nodes - check before launching. `ROS_LOCALHOST_ONLY`/`ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` recommended for lab Wi-Fi safety [ASSUMED]. Do not run the UI from Windows (WSL<->Windows DDS discovery fails by default).

### Pitfall 8: Service availability and blocking
Services exist only after controllers are active (`/ankle_wrench/*` appear on configure; calls require active, else `success:false` with message). Poll `service_is_ready()` with a deadline; map `success:false` + `message` to error-panel lines verbatim. `wait_for_service` / spin_until_future_complete from the wrong thread deadlocks - one spinner only.

### Pitfall 9: Controller switch failure modes
STRICT returns `ok:false` with `message`; also the Gazebo adapter accepts one command family at a time - activating `inverted_pendulum` (angular velocity claims) while `calibration_controller` (actuator position) is not deactivated in the same request fails [CITED: riser_gazebo README]. First engagement must be a single request deactivate calibration + activate pendulum; do not activate ankle consumers alone expecting motion.

### Pitfall 10: Pendulum re-activation re-releases the participant
`HumanBalanceSystem` restarts its release timer when `angular_velocity_active` goes true; `pulse_nm` (spawn-time) is applied again for 0.65 s each activation. Spawn with `pulse_nm=0` (do so; UI never exposes it) [VERIFIED: human_balance_system.cpp, ankle_balance.hpp].

### Pitfall 11: rosbag lifecycle
`-o` existing dir -> recorder exits. SIGKILL -> missing `metadata.yaml`. Recording to `/mnt/c` is slow on 9P; default to WSL ext4 and offer a "copy to Windows folder" after stop (or accept `/mnt/c` with a warning). Start recorder before `play_perturbation`; stop after COMPLETE/ABORT.

### Pitfall 12: PlotJuggler streaming is not fully auto (see section)
A layout with `<previouslyLoaded_Streamer>` raises a modal "Start Streaming?" question; the ROS 2 Topic Subscriber then opens its topic-selection dialog.

### Pitfall 13: WSLg Qt packaging
No PySide6, no pip, no venv, no `libxcb-cursor0` in the distro -> first run fails with "Could not load the Qt platform plugin xcb". Prerequisites are user-run `sudo apt` (Wave 0 human checkpoint). Prefer `QT_QPA_PLATFORM=xcb` under WSLg if Wayland plugin misbehaves [ASSUMED]. File dialogs return Linux paths directly; Windows-drive inputs need `paths.py`.

## PlotJuggler (live monitoring decision)

- **Installed in WSL?** No - `plotjuggler` and `ros2 pkg list | grep plotjuggler` are empty; no ROS 2 streaming plugins. Needs `sudo apt install ros-jazzy-plotjuggler-ros` (Jazzy ships plotjuggler 3.17.x per docs.ros.org [CITED: docs.ros.org/en/jazzy/p/plotjuggler]); a human-verify install checkpoint. UI must detect absence (`shutil.which` after sourcing, or `ros2 pkg prefix plotjuggler`) and show an actionable message instead of failing.
- **CLI flags** [VERIFIED: PlotJuggler 3.10.3 `plotjuggler_app/main.cpp`; Jazzy has newer 3.17.x so re-check `--help` on target]: `-l/--layout <file>`, `--nosplash`, `-d/--datafile`, `-p/--publish` (only valid with `--layout`), `--start_streamer <file_name (no extension)>`, `--buffer_size`, `--window_title`, `--enabled_plugins`, `--disabled_plugins`, `--nogl`, `--skin_path`. Launch as `ros2 run plotjuggler plotjuggler --nosplash --layout <layout.xml> --start_streamer <plugin-file-name>` through ProcessPort in its own process group; stop with SIGTERM/SIGINT; never block on it; the user may close it.
- **Does streaming auto-start?** Partially. `--start_streamer` calls `on_buttonStreamingStart_clicked()` for the currently selected streamer combo item (it does not by itself choose the ROS 2 plugin). Loading a layout that contains `<previouslyLoaded_Streamer name="ROS2 Topic Subscriber"/>` shows a **modal "Start Streaming?" QMessageBox** (default Yes) [VERIFIED: mainwindow.cpp 3.10.3]. The ROS 2 Topic Subscriber normally then shows a topic-selection dialog pre-filled from the layout's `<selected_topics>`; one OK click. **Full zero-click auto-start is therefore unverified** (LOW); plan a manual verification checkpoint on the target machine and accept "one or two clicks" as the fallback (document in UI: "PlotJuggler opened - press Start/OK").
- **RISER layout & `plot:=true`:** `src/riser_bringup/config/ap_perturbation_plot.xml` is a one-tab layout (curves `/riser/plot/ankle_before_perturbation/wrench/torque/x` blue and `/riser/plot/ankle_exported/wrench/torque/x` red; `streaming_buffer_size 90`; ROS2 Topic Subscriber plugin with `use_header_stamp true`, `selected_topics` the two plot topics). `control.launch.py plot:=true` just starts a bare `plotjuggler` Node (no layout, no args) and also spawns the plot broadcaster + `ankle_plot_wrenches.py` republisher [VERIFIED]. Our approach: copy the layout into the session dir (never edit RISER's), add tabs, launch with `plot:=false plot_telemetry:=true`.
- **ExpMaster layout content:** tab 1 AP torque before/after (copy of RISER's); tab 2 `/joint_states` or `/riser/physical_joint_states` (`position` of backboard_pitch, foot_plate_pitch, ml_angle); tab 3 `/riser/force_plates/{left,right}/wrench` (`wrench/force/z`); tab 4 `/ankle_wrench_state_broadcaster/dynamic_joint_states` and `/ankle_wrench_plot_broadcaster/dynamic_joint_states` (`subject_mass_kg`). Generate the XML from a template with `xml.etree` and a unit test that selected_topics/curve names match the published topic list.
- **Pitfalls:** (1) `control_msgs/msg/DynamicJointState` is an array-of-structs (`joint_names[]`, `interface_values[].interface_names[]/values[]`); PlotJuggler's ROS 2 parser flattens arrays and `discard_large_arrays`/`max_array_size 100` apply - curve names look like `.../interface_values.0/values.3`-style and **index-dependent**, so prefer the RISER republisher `/riser/plot/*` (WrenchStamped, named fields) for torque, and for `subject_mass_kg` accept the index-based curve or add it from the plot broadcaster's fixed interface order (`force.x..torque.z, torque.x_before_perturbation, subject_mass_kg, sample_time, valid`) [ASSUMED parser naming]. (2) **Sim time:** timestamps are sim time (header stamps from the hardware read time); keep `use_header_stamp true` so the x-axis is sim time; PlotJuggler streaming buffer is wall-time bound (90 s). `use_relative_time_offset enabled` in layout. (3) PlotJuggler is a ROS node on the same DDS domain/env - launch with the same `ros_env`. (4) GUI GL under WSLg: if it renders blank, `--nogl`. (5) `--publish` is irrelevant (layout publishers off). (6) Rosbag review in PlotJuggler is out of scope - do not wire Results.
- **Architecture:** `plotjuggler.py` lives in backend; widget gets a `RobotSession.open_live_plot()` intent only; no ROS in UI.

## Code Examples

### Strict controller switch with correct request fields
```python
# Source: controller_manager_msgs/srv/SwitchController (verified via `ros2 interface show` in WSL)
req = SwitchController.Request()
req.deactivate_controllers = ["calibration_controller"]
req.activate_controllers = ["inverted_pendulum"]
req.strictness = SwitchController.Request.STRICT   # 2
req.activate_asap = False
req.timeout = Duration(sec=10)                    # 0 would mean infinite
resp = port.call(client, req, timeout_s=20)
if not resp.ok: raise SessionError("switch_controller refused: " + resp.message)
```

### Typed parameter set on an inactive controller
```python
# Source: rcl_interfaces/srv/SetParameters
def pv(value):
    from rcl_interfaces.msg import ParameterValue, ParameterType
    if isinstance(value, bool):  return ParameterValue(type=ParameterType.PARAMETER_BOOL, bool_value=value)
    if isinstance(value, int):   return ParameterValue(type=ParameterType.PARAMETER_INTEGER, integer_value=value)
    if isinstance(value, float): return ParameterValue(type=ParameterType.PARAMETER_DOUBLE, double_value=value)
    return ParameterValue(type=ParameterType.PARAMETER_STRING, string_value=str(value))
# every result.successful must be True; surface result.reason verbatim
```
Pass floats as `float` (a Python `int` for a double param is rejected by type).

### Spawn (mirrors stock script)
```python
cmd = ["ros2", "run", "ros_gz_sim", "create", "-world", "riser_world", "-name", "riser_participant",
       "-z", "0.6477", "-P", f"{pitch:.6f}", "-string", sdf_text]
```

## State of the Art

| Old Approach | Current Approach | Impact |
|--------------|------------------|--------|
| `rosbag2` default sqlite3 | Jazzy default `mcap` | Prefer mcap, finalize on SIGINT |
| spawner reload for new params | `configure_controller` on INACTIVE cleans up + reconfigures (Jazzy CM 4.50) | Reconfigure without unloading |
| `ros2 launch` stdout scraping | `/rosout` subscription | Structured log events |

**Deprecated/outdated:** `riser_ros.py` "read-only monitor" status text ("Experiment Arm/Start/Abort ... do not control RISER") in `robot_tab.py` must change once the adapter drives RISER.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Controller logger name == instance name (`calibration_controller`) on `/rosout` | Pattern 6 | Homing detection must fall back to joint-state heuristics or launch stdout |
| A2 | PlotJuggler apt package is `ros-jazzy-plotjuggler-ros` | Stack | User install step fails; check `apt search` |
| A3 | Full zero-click PlotJuggler streaming start via `--layout`+`--start_streamer` is not achievable | PlotJuggler | Better than expected; or worse (needs click) - verify on machine |
| A4 | `ros2 bag record` auto-adapts to publisher QoS in Jazzy | Pattern 9 | Missing messages for best-effort/transient topics; add QoS override file |
| A5 | CSV safety cap 50 N·m | Pattern 11 | Too tight/loose for lab protocols; make configurable |
| A6 | mcap more crash-tolerant than sqlite3 | Pattern 9 | Minor |
| A7 | DynamicJointState curve naming in PlotJuggler | PlotJuggler | Layout curves don't resolve; adjust names after one manual run |
| A8 | `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` is safe in this setup | Pitfall 7 | Could hide nodes the user expects across machines |
| A9 | Strap holds participant upright between trials while no pendulum active | Pitfall 4/10 | Participant slumps; mid-session trials fail - needs a sim run to validate |
| A10 | Gazebo RTF values <1 on the lab laptop | Pitfall 5 | Only affects timeouts |

## Open Questions (RESOLVED)

1. **ABORT "robot holds home" vs reality.** Stock controllers cannot hold home; deactivating the pendulum holds the *current* pose. Recommendation: ABORT = stop multisine + deactivate pendulum (hold current pose) + restore stock params; offer a separate explicit "Return to home" (re-activates `calibration_controller`). **Needs user confirmation** (CONTEXT wording would be false otherwise).
2. **Subject mass for trials after the first.** Carried-over measured mass as `inverted_pendulum.mass` override. Confirm acceptable (alternative: require empty platform + relaunch per trial).
3. **`csv_sample_period_s` ownership.** Library sample rate vs Parameters-tab value. Recommendation: library wins, tab value marked "set by library" for RISER.
4. **Standing tare per trial.** Reconfigure forces a new standing tare; recapture with the subject in strap-held posture. Confirm.
5. **Rest countdown clock.** Wall time (current controller) vs sim time. Recommend documenting wall time and gating STARTED on prepare-complete.
6. **Which variable is the AP torque channel?** Needs an explicit mapping setting (variable name + unit N·m), default unset -> run refused with an actionable error.
7. **PlotJuggler zero-click start** and DynamicJointState curve names need one manual run on the target machine.
   - RESOLVED for planning: plan handles both cases (message fallback when PlotJuggler/plugin missing or start dialog appears). Empirical confirmation scheduled in 06-17.
8. **Does `/rosout` expose calibration logs for a controller living inside the Gazebo process?** Verify in the first integration run.
   - RESOLVED for planning: homing detection uses /rosout with a log-parse timeout plus joint-state settle check fallback. Empirical confirmation scheduled in 06-17.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| WSL Ubuntu-24.04 + WSLg | UI/ROS host | yes | `DISPLAY=:0`, `WAYLAND_DISPLAY=wayland-0` | - |
| ROS 2 Jazzy | rclpy, CLI | yes | /opt/ros/jazzy | - |
| RISER workspace (built) | launch | yes | `install/` ELF, `ros2 pkg prefix riser_bringup` OK | - |
| controller_manager | switching | yes | 4.50.0 | - |
| ros_gz_sim / Gazebo (`gz`) | spawn, sim | yes | `/opt/ros/jazzy/opt/gz_tools_vendor/bin/gz` | - (not launched here) |
| rosbag2 + mcap | recording | yes | installed | sqlite3 storage |
| Python 3.12 | UI | yes | 3.12.3 | - |
| numpy, scipy, PyYAML, pytest | UI/tests | yes (system) | PyYAML 6.0.1 | - |
| PySide6, pyqtgraph | UI | NO | - | apt/pip after installing pip/venv |
| python3-pip, python3-venv | venv | NO | - | `sudo apt install` |
| libxcb-cursor0 | Qt6 xcb | NO | - | `sudo apt install` |
| paramiko | existing myRIO modules | NO | - | pip in venv (only if app imports it at startup - check lazy) |
| PlotJuggler + ROS 2 plugins | live plots | NO | - | `sudo apt install ros-jazzy-plotjuggler-ros`; without it, UI shows install instruction |
| 8 CPUs / 15.7 GB RAM | Gazebo + UI | yes | - | `headless:=true` |

**Missing with no fallback:** PySide6 stack in WSL (blocking for any UI-in-WSL run) - human checkpoint to run the apt/venv commands.
**Missing with fallback:** PlotJuggler (feature degrades to message), paramiko (verify imports are lazy so `--riser` does not need it).

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest >=8 + pytest-qt (pyproject `[tool.pytest.ini_options]`, `pythonpath=["src"]`) |
| Config file | `pyproject.toml` |
| Quick run command | `pytest tests/test_riser_*.py -x` |
| Full suite command | `pytest` |
| Integration marker | `@pytest.mark.ros` (skipped unless `import rclpy` and `RISER_WS` env set); `@pytest.mark.gazebo` (manual, WSL, launches sim) |

### Proposed Requirement IDs (derived from draft success criteria)
| Req ID | Behavior | SC |
|--------|----------|----|
| RISER-01 | UI launches/owns `control.launch.py` (merged config, plot_telemetry), shows progress/logs, clean SIGINT shutdown, attach to existing launch | 1 |
| RISER-02 | Homing completion + settle detected from `/rosout` and joint states; failures reported | 1 |
| RISER-03 | Empty-platform tare via `/ankle_wrench/tare` with success checking | 1 |
| RISER-04 | Participant SDF generated from Fixed subject params, validated (links/joint/plugin), spawned at settled pitch | 2 |
| RISER-05 | Force-plate weighing, `subject_mass_kg` shown, standing tare captured | 2 |
| RISER-06 | `inverted_pendulum` configured from Parameters (mass 0 = measured / carried override) and engaged by one strict switch | 3 |
| RISER-07 | AP-torque CSV export (strict validation), between-trial reconfigure, `play_perturbation`/`set_multisine` at trial start, completion via sim clock | 4 |
| RISER-08 | `ros2 bag record` per trial to user folder with default topics, clean stop, metadata verified | 5 |
| RISER-09 | ABORT: stop perturbation, deactivate pendulum, restore stock defaults, keep saved Parameters; Open Question 1 resolved | 5 |
| RISER-10 | Everything behind BackendInterface/RobotSession; mock backend still default and working; architecture test passes; adapter tested with fakes | 6 |
| RISER-11 | PlotJuggler live monitor launched with ExpMaster layout (no rosbag review) | plotting decision |
| RISER-12 | UI runs under WSLg; documented prerequisites; path handling | UI-in-WSL decision |
| RISER-13 | Non-AP library variables flagged preview-only; invalid export/session errors shown in the error panel, never repaired | 4 |

### Phase Requirements -> Test Map
| Req ID | Test Type | Automated Command | File Exists? |
|--------|-----------|-------------------|-------------|
| RISER-01 | unit (launch cmd builder, merged YAML, fake ProcessPort: SIGINT->TERM->KILL escalation) | `pytest tests/test_riser_process.py` | Wave 0 |
| RISER-02 | unit (fake rosout/joint stream -> session transitions, timeouts, failure log) | `pytest tests/test_riser_session_homing.py` | Wave 0 |
| RISER-03/05 | unit (fake service responses incl. `success:false` messages) | `pytest tests/test_riser_session_tare_weigh.py` | Wave 0 |
| RISER-04 | unit (SDF generator keeps links/joint/plugin; rejects invalid) | `pytest tests/test_riser_participant_sdf.py` | Wave 0 |
| RISER-06/07 | unit (call-order assertions on FakeRosPort: Pattern 3 sequence, strict switch lists, param types) | `pytest tests/test_riser_reconfigure.py` | Wave 0 |
| RISER-07 | unit (CSV: zero endpoints, units, finite, cap, period) | `pytest tests/test_riser_csv_export.py` | Wave 0 |
| RISER-07 | unit (RiserExecutor with FakeClock + fake sim clock: STARTED/COMPLETED, fault->ERROR) | `pytest tests/test_riser_executor.py` | Wave 0 |
| RISER-08 | unit (bag command builder, unique dir, metadata check, fake process) | `pytest tests/test_riser_bag.py` | Wave 0 |
| RISER-09 | unit (abort preempts queue; stock default restore) | `pytest tests/test_riser_abort.py` | Wave 0 |
| RISER-10 | arch/regression | `pytest tests/test_architecture.py tests/test_experiment_controller.py tests/test_mock_backend_run.py` | exists |
| RISER-11 | unit (layout XML generation + topic list) | `pytest tests/test_riser_plotjuggler.py` | Wave 0 |
| RISER-12 | unit (paths helper) ; manual WSLg smoke | `pytest tests/test_riser_paths.py` | Wave 0 |
| RISER-13 | UI test pytest-qt (flag + error panel) | `pytest tests/test_robot_tab.py` | Wave 0 |
| end-to-end | integration (manual, WSL + Gazebo) | `pytest -m gazebo` | Wave 0 |

All unit tests must run on Windows without ROS: ports are Protocols with in-memory fakes; `os.killpg`/`signal.SIGINT`-group logic lives only in `process_port.py` and is tested via an injected `os`/`signal` shim.

### Sampling Rate
- **Per task commit:** `pytest tests/test_riser_*.py tests/test_architecture.py -x`
- **Per wave merge:** `pytest`
- **Phase gate:** full suite green + one recorded manual Gazebo run (launch->home->tare->spawn->weigh->engage->trial->abort->bag) before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/test_riser_*.py` listed above + `tests/fakes_riser.py` (FakeRosPort, FakeProcessPort, FakeSimClock)
- [ ] `conftest` markers `ros`, `gazebo` registered
- [ ] WSL prerequisites checkpoint (apt + venv) - human action

## Security Domain

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2/V3 Auth/Session | no | local desktop app |
| V4 Access Control | no | - |
| V5 Input Validation | yes | Strict validators for CSV, SDF params, YAML merge, user paths; never shell-interpolate - `subprocess` with argv lists, no `shell=True` |
| V6 Cryptography | no | - |
| V12 Files | yes | Write only under owned session dir (0700), atomic writes, bag folder existence check |

### Known Threat Patterns
| Pattern | STRIDE | Mitigation |
|---------|--------|------------|
| Command injection through user folder/subject params into `ros2` argv or SDF string | Tampering | argv lists, numeric validation (finite, ranges), `xml.etree` escaping, reject control chars/newlines in paths |
| Runaway actuation from bad perturbation | Safety | CSV cap + zero-endpoint check + sim only; hardware refused (EtherCAT unimplemented); keep CLAUDE.md "no hardware" rule - guard `backend:=gazebo` hardcoded |
| Orphaned Gazebo/ROS processes after crash | DoS | process groups, `atexit` + window-close shutdown, orphan warning |
| Untrusted env | Tampering | build env from known setup.bash paths, not user text |

## Sources

### Primary (HIGH confidence)
- riser-control-main source read directly: `README.md`, `AGENTS.md`, `control.launch.py`, `controllers.yaml`, `config/README.md`, `perturbation-tutorial.md`, `ap_perturbation_plot.xml`, `pendulum.yaml`, `participant.sdf`, `spawn_participant.py`, `human_balance_system.cpp`, `ankle_balance.hpp`, `wrench_aggregation_controller.cpp`, `wrench_aggregation_logic.hpp`, `torque_perturbation.hpp`, `inverted_pendulum_controller.cpp`, `calibration_controller.cpp`, `riser_gazebo/README.md`, `riser_system.cpp`, `force_plate_frames.py`, `ankle_plot_wrenches.py`
- ros2_control jazzy `controller_manager.cpp` (configure_controller cleans up INACTIVE first): https://raw.githubusercontent.com/ros-controls/ros2_control/jazzy/controller_manager/src/controller_manager.cpp
- PlotJuggler 3.10.3 `main.cpp` / `mainwindow.cpp` (flags, start-streaming prompt): https://raw.githubusercontent.com/facontidavide/PlotJuggler/3.10.3/plotjuggler_app/main.cpp
- WSL probes (read-only): `ros2 bag record --help`, `ros_gz_sim create --help`, `ros2 interface show controller_manager_msgs/srv/*`, dpkg/import checks
- Perturbation-ui source: `interface.py`, `riser_ros.py`, `robot_interface.py`, `robot_tab.py`, `main.py`, `mock_backend.py`, `myrio_executor.py`, `experiment/executor.py`, `experiment/controller.py`, `parameters.py`, `parameter_schema.yaml`, `tests/test_architecture.py`

### Secondary (MEDIUM)
- https://docs.ros.org/en/jazzy/p/plotjuggler (Jazzy version 3.17.x), https://docs.ros.org/en/jazzy/p/plotjuggler_ros

### Tertiary (LOW)
- Training knowledge for QoS adaptation of `ros2 bag record`, mcap robustness, DDS discovery range - tagged [ASSUMED]

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - verified in WSL; only PlotJuggler/PySide6 gaps
- Architecture: HIGH - follows existing myRIO executor seam; controller semantics read from source
- Pitfalls: MEDIUM-HIGH - tare reset, hold-pose, plot_telemetry verified in source; PlotJuggler auto-start and rosout homing detection need one manual run

**Research date:** 2026-11-27
**Valid until:** 2026-12-27 (RISER repo is actively changing; re-read controller sources if it is rebuilt)
