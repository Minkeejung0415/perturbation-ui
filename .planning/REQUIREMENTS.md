# Requirements: Perturbation Experiment Control Platform

**Defined:** 2026-09-24
**Core Value:** A researcher can independently select, preview, and trust the exact perturbation waveform assigned to every experimental variable, before it is ever applied to hardware.

## v1 Requirements

Requirements for the initial milestone (mock-data-only researcher UI). Each maps to roadmap phases.

### Library

- [x] **LIB-01**: Researcher can load a perturbation library package (a `.zip` file containing `manifest.yaml` + one CSV per variable) from disk; the app extracts and parses it
- [x] **LIB-02**: App validates library structure at load time — file is a readable ZIP, manifest is present and well-formed, required fields present, referenced CSV files exist in the archive — and rejects invalid libraries with a specific, actionable error
- [x] **LIB-03**: App validates data consistency — CSV row count matches `sample_rate_hz` × `duration_s`, every profile column listed in the manifest exists in its CSV, all profile columns have equal sample counts, variable names and profile IDs are unique, no duplicate CSV column names
- [x] **LIB-04**: App validates values — rejects non-numeric or non-finite waveform values (NaN, ±Infinity); requires `sample_rate_hz > 0` and `duration_s > 0`. CSVs contain only profile columns (no time column); the time axis is derived as `i / sample_rate_hz`
- [x] **LIB-05**: App validates variable-specific safety limits only when explicitly declared in the manifest (e.g. `min_value`/`max_value`) — never inferred from a variable's unit — and keeps this check separate from generic format validation
- [x] **LIB-06**: App rejects any library whose archive entries or manifest-referenced files resolve outside the library root (zip-slip: absolute paths, `..`, drive letters), and rejects archives exceeding declared size/entry-count limits
- [x] **LIB-07**: App dynamically discovers the variable set and profile set from the manifest at runtime — variable count and profile names are never hardcoded
- [x] **LIB-08**: Invalid libraries are rejected outright and never silently repaired

### Perturbation Selection

- [x] **PERT-01**: Researcher can independently select a perturbation profile (A–F or None) for each discovered variable
- [x] **PERT-02**: App extracts the correct full time-series waveform for each `(variable, profile)` selection
- [x] **PERT-03**: Researcher sees a small waveform preview per variable row reflecting its current selection
- [x] **PERT-04**: Researcher sees a larger detail waveform preview for the currently selected variable/profile
- [x] **PERT-05**: Waveform preview displays metadata — unit, sample rate, duration
- [ ] **PERT-06**: Selected waveforms across all variables are assembled into an immutable prepared buffer ("experiment snapshot") containing: a common time axis, deterministic variable ordering, the selected waveform per variable (a variable set to "None" is represented as an all-zero waveform of the correct length, not omitted), and metadata describing each selected `(variable, profile)` pair. Rebuilding the snapshot produces a new object rather than mutating the existing one.

### UI Shell

- [x] **UISH-01**: Desktop app has top-level tabs: Setup, Perturbations, Live Monitor, Safety, Results
- [x] **UISH-02**: A persistent status area is visible across all tabs, showing hardware state, controller state, recording state, experiment state, trial number, and an ABORT control (stubbed/disabled until a real backend is connected)
- [x] **UISH-03**: UI is built entirely against an abstract backend interface, with zero direct ROS 2/rclpy dependencies, so the mock backend can later be swapped for a real backend without rewriting the UI

### Experiment State

- [ ] **STATE-01**: An explicit experiment state machine exists with states IDLE, READY, ARMED, RUNNING, COMPLETE, ABORTED, ERROR
- [ ] **STATE-02**: v1 functionally exercises the full mock workflow IDLE → READY → ARMED → RUNNING → COMPLETE, plus ABORTED and ERROR transitions, driven by a mock experiment runner (no real hardware/ROS 2 — RUNNING is simulated, e.g. on a timer, against the Phase 4 prepared snapshot)
- [ ] **STATE-03**: An invalid or not-yet-loaded library keeps the state at IDLE (or moves it to ERROR) — it can never reach READY
- [ ] **STATE-04**: Starting a run is impossible before the state is ARMED — there is no path that skips ARMED
- [ ] **STATE-05**: Perturbation selections (and the prepared snapshot) are locked/immutable while RUNNING — attempts to change a selection mid-run are blocked
- [ ] **STATE-06**: ABORT remains available and functional at any point while RUNNING, and transitions the state to ABORTED

### Setup

- [x] **SETUP-01**: Setup tab lets the researcher configure an experiment/session
- [x] **SETUP-02**: Setup tab shows current backend connection status

## v2 Requirements

Deferred to future milestones. Tracked but not in the current roadmap.

### Live Execution

- **EXEC-01**: ROS 2 / rclpy backend adapter implementing the abstract backend interface
- **EXEC-02**: ros2_control C++ real-time controller that consumes prepared perturbation buffers
- **EXEC-03**: ARMED/RUNNING/COMPLETE/ABORTED states wired to a live ROS 2/hardware backend, replacing the mock runner from v1's STATE-02 (the state transitions and gating themselves are already functionally exercised in v1 against mock data)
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

Which phases cover which requirements.

| Requirement | Phase | Status |
|-------------|-------|--------|
| UISH-01 | Phase 1 | Complete |
| UISH-02 | Phase 1 | Complete |
| UISH-03 | Phase 1 | Complete |
| SETUP-01 | Phase 2 | Complete |
| SETUP-02 | Phase 2 | Complete |
| LIB-01 | Phase 2 | Complete |
| LIB-02 | Phase 2 | Complete |
| LIB-03 | Phase 2 | Complete |
| LIB-04 | Phase 2 | Complete |
| LIB-05 | Phase 2 | Complete |
| LIB-06 | Phase 2 | Complete |
| LIB-07 | Phase 2 | Complete |
| LIB-08 | Phase 2 | Complete |
| PERT-01 | Phase 3 | Complete |
| PERT-02 | Phase 3 | Complete |
| PERT-03 | Phase 3 | Complete |
| PERT-04 | Phase 3 | Complete |
| PERT-05 | Phase 3 | Complete |
| PERT-06 | Phase 4 | Pending |
| STATE-01 | Phase 5 | Pending |
| STATE-02 | Phase 5 | Pending |
| STATE-03 | Phase 5 | Pending |
| STATE-04 | Phase 5 | Pending |
| STATE-05 | Phase 5 | Pending |
| STATE-06 | Phase 5 | Pending |

**Coverage:**
- v1 requirements: 25 total
- Mapped to phases: 25
- Unmapped: 0 ✓

---
*Requirements defined: 2026-09-24*
*Last updated: 2026-09-24 after initial definition*
