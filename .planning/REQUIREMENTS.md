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
- [x] **PERT-06**: A valid Experiment Schedule compiles into an immutable prepared execution plan containing: a common time axis, deterministic (manifest) variable ordering, one concatenated sample array per variable (each step contributes exactly `duration_s × sample_rate_hz` samples; a selected waveform plays once, zero-padded when the step is longer and truncated when shorter; "None" is an all-zero segment, never omitted), recorded step boundaries, and per-step `(variable, profile)` metadata. Recompiling produces a new object rather than mutating the existing one.
- [x] **PERT-07**: The Perturbations tab is a library browser/previewer only — its selections never feed execution (the Experiment Schedule is the single execution mechanism)

### UI Shell

- [x] **UISH-01**: Desktop app has top-level tabs: Setup, Generator, Perturbations, Schedule, Live Monitor, Safety, Results (Schedule added 2026-10-02; the original 5-tab shell shipped in Phase 1)
- [x] **UISH-02**: A persistent status area is visible across all tabs, showing hardware state, controller state, recording state, experiment state, trial number, and an ABORT control (stubbed/disabled until a real backend is connected)
- [x] **UISH-03**: UI is built entirely against an abstract backend interface, with zero direct ROS 2/rclpy dependencies, so the mock backend can later be swapped for a real backend without rewriting the UI

### Experiment State

- [x] **STATE-01**: An explicit experiment state machine exists with states IDLE, READY, ARMED, RUNNING, COMPLETE, ABORTED, ERROR
- [x] **STATE-02**: v1 functionally exercises the full mock workflow IDLE → READY → ARMED → RUNNING → COMPLETE, plus ABORTED and ERROR transitions, driven by a mock experiment runner (no real hardware/ROS 2 — RUNNING is simulated, e.g. on a timer, by one mock Schedule Executor running the Phase 4 execution plan step by step)
- [x] **STATE-03**: An invalid or not-yet-loaded library keeps the state at IDLE (or moves it to ERROR) — it can never reach READY
- [x] **STATE-04**: Starting a run is impossible before the state is ARMED — there is no path that skips ARMED
- [x] **STATE-05**: The Experiment Schedule (and the armed execution plan) is locked/immutable while RUNNING — attempts to edit the schedule mid-run are blocked
- [x] **STATE-06**: ABORT remains available and functional at any point while RUNNING, and transitions the state to ABORTED

### Experiment Schedule

Terminology: **Perturbation Configuration** = one selection (None or a profile) for every variable; **Schedule Step** = one configuration + a duration; **Trial** = an ordered list of steps plus a rest time (the countdown before it starts), run and recorded as one unit; **Experiment Schedule / Protocol** = an ordered list of trials. A quick test is simply a one-trial, one-step schedule — there is no separate quick-test mode. (Trial level added 2026-10-02 at the 03.1-07 human checkpoint.)

- [x] **SCHED-01**: Researcher can build an ordered Experiment Schedule on the spot in a Schedule tab; each step has a duration (seconds) and, for every discovered variable, None or one of that variable's profiles (new steps default to None everywhere). No schedule save/load files.
- [x] **SCHED-02**: Researcher can Add, Delete, Duplicate, Move Up and Move Down steps, and edit a step's duration and each variable's profile; no randomization, blocks, repeats or trial generation
- [x] **SCHED-03**: Schedule variable columns and per-cell profile choices are generated only from the loaded library's metadata — no hardcoded variable names, variable count or profile letters
- [x] **SCHED-04**: A schedule is validated before it can run — at least one step; every duration finite, > 0 and a whole number of samples (`duration_s × sample_rate_hz` integral; rejected, never rounded); every step covers every variable; every non-None profile exists for that variable in the currently loaded valid library — with step-/variable-specific issues and no auto-repair
- [x] **SCHED-05**: When the loaded library changes (or becomes invalid/unloaded), the schedule is re-validated: steps are kept and unresolved profile references are flagged INVALID, never silently reset
- [x] **SCHED-06**: The schedule model is Qt-free and separate from the UI (UI holds and replaces an immutable schedule; widgets never store selections)
- [x] **SCHED-07**: One Schedule Executor runs every schedule — a 1-step quick check and a 50-step protocol use the same validation, compilation, execution and safety pipeline (no separate quick-test executor)
- [ ] **SCHED-08**: The Schedule tab holds an ordered list of trials; each trial is a collapsible section containing its own step table (all SCHED-01..06 behaviour per trial) and its own rest time (seconds; counted down after arming, before that trial starts). Researcher can Add, Delete, Duplicate, Move Up and Move Down trials and edit each trial's rest time. Each trial shows its own VALID/INVALID state; the schedule is valid only if every trial is valid. Library changes re-validate every trial and never reset any of them
- [x] **SCHED-09**: Trials execute one at a time: the researcher arms before every trial; once armed, that trial's rest countdown runs and the trial then starts automatically; each trial has its own recording; the status banner's trial number counts trials

### Signal Generator

- [x] **GEN-01**: A Generator tab (next to Setup) lets a researcher build a new perturbation library, or open a valid library ZIP and extend it. They define variables (name, unit, optional min/max) and one library-level sample rate and duration (defaults 1000 Hz / 2.0 s; inherited and locked when extending; non-integral sample counts rejected, never rounded)
- [x] **GEN-02**: Sine, SVS (stochastic filtered noise), MVS (multisine), Square and syncMS signals generate from typed per-type parameters, following `docs/reference/matlab/generateSignal.m` (primary) and `MVS_SignalGenerator.m` (legacy) except where 03.2-CONTEXT overrides them
- [x] **GEN-03**: Amplitude is set per signal as a target peak or target RMS. Random types (SVS, MVS, syncMS) accept an optional seed, and the same seed and parameters reproduce the identical waveform
- [x] **GEN-04**: Invalid parameters, and waveforms exceeding the variable's declared min/max, are rejected at Generate with specific messages. Nothing is clipped, snapped or clamped
- [x] **GEN-05**: Each generated waveform is previewed and stored as that variable's next free profile letter (A–Z). Profiles are immutable and deleted only by explicit researcher action
- [x] **GEN-06**: Save & Load writes a library ZIP in the exact Phase 2 format to a path chosen in a save-as dialog (confirming overwrite), then loads it through the standard loader and validator (Replace confirmation if a library is loaded). Downstream tabs react via `library_changed`. *Amended 2026-10-07 (03.2-11 human review): Generator and Setup share one session library, so Save & Load does not ask for a second Replace confirmation*
- [x] **GEN-07**: Signal generation and library writing are Qt-free backend code covered by the architecture guard. A generated library round-trips through `load_library` as VALID with matching waveforms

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
| UISH-01 | Phase 1 (5 tabs), Phase 3.1 (Schedule tab), Phase 3.2 (Generator tab) | Complete |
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
| PERT-06 | Phase 4 | Complete |
| PERT-07 | Phase 3.1 | Complete |
| SCHED-01 | Phase 3.1 | Complete |
| SCHED-02 | Phase 3.1 | Complete |
| SCHED-03 | Phase 3.1 | Complete |
| SCHED-04 | Phase 3.1 | Complete |
| SCHED-05 | Phase 3.1 | Complete |
| SCHED-06 | Phase 3.1 | Complete |
| SCHED-07 | Phase 5 | Complete |
| SCHED-08 | Phase 3.1 | Pending |
| SCHED-09 | Phase 5 | Complete |
| GEN-01 | Phase 3.2 | Complete |
| GEN-02 | Phase 3.2 | Complete |
| GEN-03 | Phase 3.2 | Complete |
| GEN-04 | Phase 3.2 | Complete |
| GEN-05 | Phase 3.2 | Complete |
| GEN-06 | Phase 3.2 | Complete |
| GEN-07 | Phase 3.2 | Complete |
| STATE-01 | Phase 5 | Complete |
| STATE-02 | Phase 5 | Complete |
| STATE-03 | Phase 5 | Complete |
| STATE-04 | Phase 5 | Complete |
| STATE-05 | Phase 5 | Complete |
| STATE-06 | Phase 5 | Complete |

**Coverage:**
- v1 requirements: 35 total
- Mapped to phases: 35
- Unmapped: 0 ✓

---
*Requirements defined: 2026-09-24*
*Last updated: 2026-10-05 after adding the Signal Generator (GEN-01..07, Phase 3.2)*
