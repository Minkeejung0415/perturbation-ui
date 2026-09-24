# Requirements: Perturbation Experiment Control Platform

**Defined:** 2026-09-24
**Core Value:** A researcher can independently select, preview, and trust the exact perturbation waveform assigned to every experimental variable, before it is ever applied to hardware.

## v1 Requirements

Requirements for the initial milestone (mock-data-only researcher UI). Each maps to roadmap phases.

### Library

- [ ] **LIB-01**: Researcher can load a perturbation library package (a directory containing `manifest.yaml` + one CSV per variable) from disk
- [ ] **LIB-02**: App validates library structure at load time — manifest is well-formed, required fields present, referenced CSV files exist — and rejects invalid libraries with a specific, actionable error
- [ ] **LIB-03**: App validates data consistency — CSV row count matches `sample_rate_hz` × `duration_s`, every profile column listed in the manifest exists in its CSV, all profile columns have equal sample counts, variable names and profile IDs are unique, no duplicate CSV column names
- [ ] **LIB-04**: App validates values — rejects non-finite waveform values (NaN, ±Infinity); requires `sample_rate_hz > 0`, `duration_s > 0`, time values numeric/finite/strictly increasing, and CSV time spacing consistent with the declared sample rate within a small floating-point tolerance
- [ ] **LIB-05**: App validates variable-specific safety limits only when explicitly declared in the manifest (e.g. `min_value`/`max_value`) — never inferred from a variable's unit — and keeps this check separate from generic format validation
- [ ] **LIB-06**: App rejects any library where referenced files resolve outside the library directory
- [ ] **LIB-07**: App dynamically discovers the variable set and profile set from the manifest at runtime — variable count and profile names are never hardcoded
- [ ] **LIB-08**: Invalid libraries are rejected outright and never silently repaired

### Perturbation Selection

- [ ] **PERT-01**: Researcher can independently select a perturbation profile (A–F or None) for each discovered variable
- [ ] **PERT-02**: App extracts the correct full time-series waveform for each `(variable, profile)` selection
- [ ] **PERT-03**: Researcher sees a small waveform preview per variable row reflecting its current selection
- [ ] **PERT-04**: Researcher sees a larger detail waveform preview for the currently selected variable/profile
- [ ] **PERT-05**: Waveform preview displays metadata — unit, sample rate, duration
- [ ] **PERT-06**: Selected waveforms across all variables are prepared into a buffer ready for later real-time execution (no execution in v1)

### UI Shell

- [ ] **UISH-01**: Desktop app has top-level tabs: Setup, Perturbations, Live Monitor, Safety, Results
- [ ] **UISH-02**: A persistent status area is visible across all tabs, showing hardware state, controller state, recording state, experiment state, trial number, and an ABORT control (stubbed/disabled until a real backend is connected)
- [ ] **UISH-03**: UI is built entirely against an abstract backend interface, with zero direct ROS 2/rclpy dependencies, so the mock backend can later be swapped for a real backend without rewriting the UI

### Experiment State

- [ ] **STATE-01**: An explicit experiment state machine exists with states IDLE, READY, ARMED, RUNNING, COMPLETE, ABORTED, ERROR
- [ ] **STATE-02**: v1 drives the state machine only as far as IDLE → READY, based on whether a valid library is loaded

### Setup

- [ ] **SETUP-01**: Setup tab lets the researcher configure an experiment/session
- [ ] **SETUP-02**: Setup tab shows current backend connection status

## v2 Requirements

Deferred to future milestones. Tracked but not in the current roadmap.

### Live Execution

- **EXEC-01**: ROS 2 / rclpy backend adapter implementing the abstract backend interface
- **EXEC-02**: ros2_control C++ real-time controller that consumes prepared perturbation buffers
- **EXEC-03**: ARMED/RUNNING/COMPLETE/ABORTED states wired to a live backend, with ABORT functional during RUNNING
- **EXEC-04**: Connection to real (or simulated) experimental hardware

### Live Monitor

- **MON-01**: Small-multiple graphs for many simultaneous variables
- **MON-02**: Signal categories / sub-tabs within Live Monitor
- **MON-03**: Researcher can pin important signals
- **MON-04**: Live Monitor compares commanded perturbation against measured response

### Safety

- **SAFE-01**: Safety tab shows live hardware state, controller state, and configured limits
- **SAFE-02**: Safety tab shows watchdog status
- **SAFE-03**: Safety tab reflects emergency/abort state in real time

### Results

- **RES-01**: Results tab lists completed trials with selected perturbations, recorded signals, and metadata
- **RES-02**: Researcher can export trial results

## Out of Scope

Explicitly excluded. Documented to prevent scope creep.

| Feature | Reason |
|---------|--------|
| Physical hardware connection / motor commands | Safety — mock hardware only until behavior is validated on mock data |
| Inferring "physically plausible" value ranges from a variable's unit | Explicitly rejected by researcher — only validate against limits declared in the manifest |
| Real-time control loop logic inside the UI | Architecture rule — the UI must never become the real-time control loop |
| Multi-user accounts / authentication / networked remote access | Users are a lab group on shared lab workstations, not a networked service |
| CSV parsing, filesystem access, or other blocking I/O inside the ros2_control real-time loop | Architecture rule — waveforms must be fully prepared before real-time execution |

## Traceability

Which phases cover which requirements. Populated during roadmap creation.

| Requirement | Phase | Status |
|-------------|-------|--------|
| LIB-01 through LIB-08 | TBD | Pending |
| PERT-01 through PERT-06 | TBD | Pending |
| UISH-01 through UISH-03 | TBD | Pending |
| STATE-01, STATE-02 | TBD | Pending |
| SETUP-01, SETUP-02 | TBD | Pending |

**Coverage:**
- v1 requirements: 22 total
- Mapped to phases: 0 (pending roadmap)
- Unmapped: 22 ⚠️ (will be resolved by roadmap creation)

---
*Requirements defined: 2026-09-24*
*Last updated: 2026-09-24 after initial definition*
