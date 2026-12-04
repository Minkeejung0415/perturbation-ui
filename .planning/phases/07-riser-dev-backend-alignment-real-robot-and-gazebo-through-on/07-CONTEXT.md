# Phase 7: RISER dev backend alignment — real robot and Gazebo through one interface - Context

**Gathered:** 2026-12-04
**Status:** Ready for planning

<domain>
## Phase Boundary

Retarget the Phase 6 RISER adapter (written against riser-control-main) to
`C:\Users\owner\Documents\riser-control-development` so the same UI drives
**Gazebo**, the **mock G5 bench** (`ethercat.launch.py drive_backend:=mock`) and
the **real EtherCAT/G5 robot** through the existing `RobotSession` /
`BackendInterface` boundary. The UI follows the dev pendulum state machine
(INACTIVE → VERTICAL → PENDULUM_ACTIVE → RETURN_TO_VERTICAL), surfaces hardware
state, and enforces one-movement-at-a-time. Real robot is IN scope (user,
2026-12-04), but every real-hardware behaviour must first pass against mock /
Gazebo (CLAUDE.md safety).

The backend repo's code is read-only. Features the backend does not have yet
(AP delay buffer, torque-damping time constant) appear only as disabled UI
placeholders — no backend changes.

</domain>

<decisions>
## Implementation Decisions

### Pendulum flow & experiment states (discussed)
- **D-01:** **ARM = controller switch to `inverted_pendulum` → VERTICAL** (holds zero velocity; this is where a future delay buffer fills). **START = `~/activate_pendulum` (PENDULUM_ACTIVE) then start the AP perturbation** (multisine / CSV as in Phase 6). "Activate is not start."
- **D-02:** **ABORT = stop perturbation (multisine/CSV) + `~/return_to_vertical`**, controller stays active and ends in VERTICAL; experiment state → ABORTED. Replaces Phase 6 "deactivate → hold current pose". ABORT must stay available in every RUNNING sub-state.
- **D-03:** **Normal trial end = automatic `return_to_vertical`**; the UI waits until the pendulum reports VERTICAL (settled) before COMPLETE / arming the next trial. Backend refuses state requests while RETURN_TO_VERTICAL — the UI must not send them and must show "returning…".
- **D-04:** **Backend-initiated exit from PENDULUM_ACTIVE** (separation limit forcing RETURN_TO_VERTICAL, controller deactivated/errored, hardware fault) **= treated as ABORT with the backend reason** shown in the error panel; perturbation and recording stop, the bag is kept, the trial is marked ABORTED and must be re-armed.
- **D-05:** The pendulum state (INACTIVE / VERTICAL / PENDULUM_ACTIVE / RETURN_TO_VERTICAL) is shown live in the UI (status strip / RISER tab). Planner decides how it is read (the dev controller has no state topic — see research item R-1).

### Carried forward from Phase 6 (still valid)
- Only AP ankle torque perturbs (`ankle_wrench` multisine + CSV, `torque.x`); one library variable mapped, others preview-only.
- RECORD = `ros2 bag record` to a user-chosen folder, one bag per trial; PlotJuggler for live monitoring; pyqtgraph for in-app previews.
- UI owns launch as a managed subprocess, can also attach; rclpy only inside the ROS port, lazily imported; all logic tested behind fakes.
- Measured mass is carried forward between trials (reconfiguring `ankle_wrench` wipes tares/mass).

### Phase 6 decisions REVISED by the dev backend
- **D-06:** Pendulum `mass` must be **> 0** (dev `prepare()` rejects ≤ 0, default 70). The Phase 6 rule "0 = use measured" is replaced: the UI writes the measured mass (from `/ankle_wrench/measure_mass` → `subject_mass_kg`) or the researcher's value; a non-positive value is a validation error, never sent. Parameters schema default changes accordingly.
- **D-07:** Joint/actuator names are `*_motor` (e.g. `bottom_motor`); launch is `control.launch.py backend:=mock|gazebo|ethercat enabled_axes:=… pendulum_mode:=footplate|backboard|ml wrench_input:=…`; real robot via `ethercat.launch.py drive_backend:=real|mock force_plates:=… commissioning_disabled:=…`. All names/args come from config, not hard-coded.
- **D-08:** Pendulum model params (mass, height, viscosity, gravity, max_rate, soft limits) are **live-editable within the startup hard bounds**; `mode` change requires deactivate → unconfigure → set → configure → activate (between trials only). "Fixed/Before" lock levels from the Parameters tab still apply: no edits while RUNNING.

### Decided after research (2026-12-04, user)
- **D-09:** `pendulum_mode` is a per-backend setting: **Gazebo defaults to `backboard`** (existing participant SDF works), **real robot defaults to `footplate`**. Always passed explicitly at launch.
- **D-10:** Real-robot CSV perturbations: the UI **uploads the exported CSV over SFTP** (paramiko, existing dependency) to a configured remote folder on the robot PC before ARM, and passes that remote absolute path to `ankle_wrench`. Host alias + remote folder are settings; until configured, REAL arm with a CSV perturbation is refused with an actionable error.
- **D-11:** **Calibration is a UI action on both Gazebo and the real robot** (activate `calibration_controller` with motion controllers inactive, wait for `<joint>/valid==1` / `result.<axis>_motor.valid`, then deactivate). On the real robot it requires an explicit confirmation dialog and is only allowed when the hardware-state gate is OK. This overrides the discretion default below for calibration only.
- **D-12:** The per-trial rosbag **stops after the return to vertical has settled** (VERTICAL reached), for normal end, ABORT and backend-initiated exits.

### Claude's Discretion (user moved to planning without discussing these; defaults chosen safety-first)
- **Real-robot safety gating:** the UI never sets `commissioning_disabled:=0` silently — enabling motion on the real robot is an explicit, confirmed researcher action shown persistently. ARM/START are blocked unless every enabled drive reports operation-enabled (`ready=2`), `feedback_valid`, no guard/host fault, calibration valid, and force plates valid (when used). Faults are shown with the host fault code and text. Fault reset / brake / shutdown operations are NOT reimplemented — the operator uses `g5_console` for commissioning and fault reset.
- **Launch & connection:** Gazebo and mock bench are launched locally in WSL as in Phase 6. For the real robot the UI **attaches** to an already-running `ethercat.launch.py` on the robot PC (riserms, same ROS_DOMAIN_ID) by default; remote launch over SSH is optional/out of scope unless trivial. Coexist with `g5_console` (do not replace it).
- **Tabs:** fold the uncommitted read-only Robot tab monitor (`robot_interface.py`, `riser_ros.py`, `robot_tab.py`) into the Phase 6 RISER tab/session as the hardware-state + telemetry view, updated to `*_motor` names and `/dynamic_joint_states`. Researcher should commit or confirm that WIP before execution touches it.
- **Delay / damping placeholders:** show "AP delay (max, active)" and "Torque damping" as disabled entries (commented-out schema entries, same pattern as the Phase 6 LabVIEW-only parameters), labelled "not yet supported by backend", defaults taken from V11 reference (damping 15 1/s; max delay 1 s).
- **One movement at a time:** the UI will not activate a jog/CSV profile controller while the pendulum claims the axis, and vice versa; claim conflicts from controller_manager are surfaced as errors, not retried.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Dev backend (read-only)
- `C:/Users/owner/Documents/riser-control-development/README.md` — launch examples, footplate-only participant flow
- `C:/Users/owner/Documents/riser-control-development/Balance_robot.md` — lab TODOs, pendulum state machine notes (updated 2026-12-04)
- `C:/Users/owner/Documents/riser-control-development/src/riser_motion/README.md` — calibrate-and-balance sequence, one-claim rule, mode change sequence, jog/CSV profiles, topics
- `C:/Users/owner/Documents/riser-control-development/src/riser_inverted_pendulum/include/riser_inverted_pendulum/inverted_pendulum_logic.hpp` — PendulumState, set_state rules, return_to_vertical, mass > 0
- `C:/Users/owner/Documents/riser-control-development/src/riser_inverted_pendulum/src/inverted_pendulum_controller.cpp` — services, parameter callbacks, interfaces (incl. SEPARATION_LIMIT, CALIBRATED, subject_mass_kg)
- `C:/Users/owner/Documents/riser-control-development/src/riser_bringup/launch/control.launch.py`, `.../ethercat.launch.py` — launch args
- `C:/Users/owner/Documents/riser-control-development/src/riser_bringup/config/controllers.yaml`, `axes.yaml`, `README.md` (tare & weigh) — controller params, axis limits
- `C:/Users/owner/Documents/riser-control-development/src/riser_hardware/src/riser_system.cpp` — ready / feedback_valid / commissioning_disabled / brake semantics
- `C:/Users/owner/Documents/riser-control-development/reports/g5-motion-bringup.md` — commissioning checklist, host fault codes 1–9, DDS/ROS_DOMAIN_ID

### Legacy reference
- `.planning/phases/07-riser-dev-backend-alignment-real-robot-and-gazebo-through-on/07-V11-REFERENCE.md` — decoded V11 LabVIEW logic (delay buffer, boundary damping −15, model extras)
- `.planning/phases/07-riser-dev-backend-alignment-real-robot-and-gazebo-through-on/07-V11-VI-DUMP.txt` — raw decode

### Prior phase
- `.planning/phases/06-riser-gazebo-backend-run-full-experiment-through-the-ui/06-CONTEXT.md`, `06-RESEARCH.md` — Phase 6 decisions and ports design being retargeted
- `docs/riser-gazebo.md` — current WSL/Gazebo procedure
- `CLAUDE.md` — real-time and hardware safety rules

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `src/perturbation_ui/backend/riser/` (ports, ros_port, process_port, bringup, executor, abort, trial, config_export, csv_export, commands, plotjuggler, worker, settings): Phase 6 ports-and-fakes adapter — retarget, don't rewrite.
- `src/perturbation_ui/backend/robot_session.py`: `RobotSession` protocol + `SessionStep`; extend for pendulum state and hardware state.
- `tests/fakes_riser.py`: fake RosPort/ProcessPort — extend with pendulum services and hardware-state fakes.
- Uncommitted WIP `backend/robot_interface.py` + `backend/riser_ros.py` + `widgets/tabs/robot_tab.py`: read-only ROS monitor on a worker thread (old joint names).

### Established Patterns
- rclpy imported lazily only in the ROS port; Qt-free backend; AST guard test enforces the UI/backend boundary.
- ExperimentController state machine (IDLE…ERROR) unchanged; RISER executor plugs in underneath.
- Parameters: schema YAML with commented-out (disabled) entries preserved; values file in ros__parameters format.

### Integration Points
- `main.py` / `main_window.py` wiring of the RISER session and tabs; status strip shows hardware/controller state.

</code_context>

<specifics>
## Specific Ideas

- User notes (2026-12-04): "pendulum bring back to the vertical – state; torque dampening time constant – how long it takes to give control; AP delay – buffer, configure length and maximum delay e.g. 1 s; activate controller = vertical, not real-time yet, so we can fill the buffer and use the past buffer at start; activate is not start pendulum; only one movement at a time; watching hardware state."
- Research item R-1: how to observe the pendulum state (no state topic in dev controller) — e.g. infer from service results + controller state + joint velocity, or note the gap.

</specifics>

<deferred>
## Deferred Ideas

- AP/ML delay buffer and torque-damping time constant as working features — need backend support first.
- V11 model extras: inertia gain, b scaling, load stiffness, stability polynomial, Loram passive torque, `moveTowards` (go to start angle), min-jerk position perturbations, button control, cyclic stability.
- Remote launch of the real robot over SSH; reimplementing g5_console commissioning / fault reset in the UI.
- ML pendulum mode perturbations (only AP torque perturbs).

</deferred>

---

*Phase: 07-riser-dev-backend-alignment-real-robot-and-gazebo-through-on*
*Context gathered: 2026-12-04*
