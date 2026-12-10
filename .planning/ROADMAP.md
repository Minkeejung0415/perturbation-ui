# Roadmap: Perturbation Experiment Control Platform

**Mode:** Vertical MVP
**Granularity:** Standard
**Created:** 2026-09-24
**Revised:** 2026-09-24 (shell-first ordering, immutable snapshot definition, functionally-exercised state machine + software safety gating)

This roadmap covers the v1 milestone only: a mock-data researcher desktop
application that (a) lives inside the real application shell from the start —
no throwaway UI gets built and later moved, (b) proves the full library
load → validate → discover → select → extract → preview → prepare loop, and
(c) functionally exercises the entire experiment state machine, including
software safety gating, against a mock experiment runner. ROS 2/ros2_control
integration, live hardware, and the fuller Live Monitor / Safety / Results
experiences are v2 (see REQUIREMENTS.md) and are not scheduled here.

## Phases

| # | Phase | Goal | Requirements | Success Criteria |
|---|-------|------|--------------|-------------------|
| 1 | Desktop Shell & Persistent Status Bar | 3/4 | Complete    | 2026-09-25 |
| 2 | Setup Tab — Library Loading & Validation | 7/7 | Complete   | 2026-10-01 |
| 3 | Perturbation Selection, Extraction & Preview | 7/7 | Complete   | 2026-10-02 |
| 3.1 | Experiment Schedule & Schedule Tab (INSERTED) | 14/14 | Complete | 2026-10-13 |
| 3.2 | Signal Generator — quick generated perturbations (INSERTED) | 11/11 | Complete | 2026-10-07 |
| 4 | Schedule Compilation → Prepared Execution Plan | 2/2 | Complete   | 2026-10-07 |
| 5 | Experiment State Machine, Schedule Executor & Safety Gating | 8/8 | Complete   | 2026-10-13 |

**Coverage:** 25/25 v1 requirements mapped ✓

---

### Phase 1: Desktop Shell & Persistent Status Bar

**Goal:** The real 5-tab desktop shell exists — Setup, Perturbations, Live Monitor, Safety, Results — with a persistent cross-tab status area, and everything is built against the abstract backend interface from the very first widget. Later phases fill this shell in; nothing here gets thrown away.
**Mode:** mvp
**Requirements:** UISH-01, UISH-02, UISH-03
**Plans:** 3/4 plans complete

Plans:
**Wave 1**

- [x] 01-01-PLAN.md — Walking skeleton: scaffold, backend interface + mock, launchable ExpMaster window with status strip and Setup tab

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 01-02-PLAN.md — All five tabs navigable with descriptive placeholders; status strip proven persistent across tabs
- [x] 01-03-PLAN.md — Complete backend-driven status fields, ABORT control contract, AST guard enforcing the UI/backend boundary

**Wave 3** *(blocked on Wave 2 completion)*

- [ ] 01-04-PLAN.md — Walking skeleton evidence collection and human verification of the shell

**Success Criteria**:

1. App launches into a tab bar with all five tabs present and navigable: Setup, Perturbations, Live Monitor, Safety, Results.
2. A persistent status area (hardware state, controller state, recording state, experiment state, trial number, ABORT control) is visible and identical across every tab.
3. No UI/widget code anywhere imports or calls ROS 2/rclpy directly — every piece of state or data the shell displays comes through the abstract backend interface (mock implementation underneath).
4. Live Monitor, Safety, and Results render as real tabs within this shell (placeholder content is fine — a separate throwaway window is not).

---

### Phase 2: Setup Tab — Library Loading & Validation

**Goal:** Inside the real Setup tab from Phase 1, a researcher configures a session, opens a perturbation library `.zip` (manifest + one CSV per variable), and the app extracts, parses, and strictly validates it through the abstract backend — listing the variables to perturb and the lettered perturbation profiles available for each, all discovered dynamically, never hardcoded.
**Mode:** mvp
**Requirements:** SETUP-01, SETUP-02, LIB-01, LIB-02, LIB-03, LIB-04, LIB-05, LIB-06, LIB-07, LIB-08
**Plans:** 7/7 plans complete

Plans:
**Wave 1**

- [x] 02-01-PLAN.md — Walking slice: Qt-free library service loads a valid ZIP in memory into discovered metadata + read-only arrays; freezes module contracts; PyYAML/numpy; `make_library_zip` fixture

**Wave 2** *(blocked on Wave 1 completion; plans run in parallel — no shared files)*

- [x] 02-02-PLAN.md — First user-visible slice: BackendInterface/MockBackend/StubBackend library methods + real Setup tab (session, Open Library ZIP… → Load & Validate, VALID summary/table, INVALID inline list)
- [x] 02-03-PLAN.md — TDD: archive Stage A safety gate (zip-slip, symlink, duplicate, encrypted, entry/size/manifest caps, unreadable members)
- [x] 02-04-PLAN.md — TDD: strict manifest schema (typed fields, integral N, ^[A-Z]$ profiles, uniqueness, safe/present file refs, unreferenced CSVs)
- [x] 02-05-PLAN.md — TDD: CSV structure/value validation (header set, row count N, NaN/Inf/non-numeric aggregation) + separate declared-limits pass

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 02-06-PLAN.md — Replace Library / Reload / Open-disabled-while-VALID + LIB-08 end-to-end no-repair guards and permanent AST guard

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 02-07-PLAN.md — Sample library (text files) proven VALID in both ZIP layouts + human verification with Explorer-made ZIPs

**Success Criteria**:

1. Setup tab lets the researcher configure a session and choose a library `.zip` file; the persistent status strip keeps showing current (mock) backend connection status.
2. Given a valid library ZIP, the Setup tab extracts and loads it and lists exactly the discovered variables and their lettered profiles (e.g. A–F) — nothing hardcoded.
3. Given a structural or consistency problem (not a readable ZIP, missing/malformed manifest, CSV missing from the archive, row-count mismatch, missing/duplicate profile columns, non-unique names), the app rejects it with an error naming the specific variable/profile/file/reason.
4. Given a value problem (NaN/Infinity or non-numeric sample, non-positive rate/duration) or a declared safety-limit violation, the app rejects it citing the specific violation; a variable with no declared limits gets no range check. CSVs carry no time column — the time axis is derived from `sample_rate_hz`.
5. Given an archive with entries that escape the library root (zip-slip) or that exceed archive size/entry limits, the app rejects it; invalid libraries are never silently repaired.

---

### Phase 3: Perturbation Selection, Extraction & Preview

**Goal:** Inside the real Perturbations tab, a researcher independently chooses a profile (A–F or None) for every variable discovered in Phase 2 and sees the exact corresponding waveform previewed, small per-row and in a larger detail view, with metadata.
**Mode:** mvp
**Requirements:** PERT-01, PERT-02, PERT-03, PERT-04, PERT-05
**Plans:** 7/7 plans complete

Plans:
**Wave 1** *(plans run in parallel — no shared files)*

- [x] 03-01-PLAN.md — TDD walking slice (Qt-free): `BackendInterface.get_waveform` (exact read-only (variable, profile) arrays) + `SelectionModel`; shared Phase 3 fixtures
- [x] 03-02-PLAN.md — TDD: pure preview helpers (explicit y-range incl. declared limits, flat ±1, time axis, header/stats/limit copy)
- [x] 03-03-PLAN.md — TDD: `SetupTab.library_changed(str)` emitted after every load / reload / exception / replace

**Wave 2** *(blocked on Wave 1 completion; plans run in parallel — no shared files)*

- [x] 03-04-PLAN.md — VariableRow: name · unit · metadata-driven profile dropdown · static mini-plot / "No perturbation", click-to-focus
- [x] 03-05-PLAN.md — DetailPanel: header metadata, zoom/pan plot, dashed declared-limit lines, stats, Reset View, None state

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 03-06-PLAN.md — Real Perturbations tab wired into MainWindow: empty/content stack, rows + SelectionModel, focus-synced detail, reset on library change, responsive splitter (e2e first)

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 03-07-PLAN.md — Sample-library end-to-end evidence + human verification against 03-UI-SPEC

**Success Criteria**:

1. Each variable has its own independent A–F/None selector; changing one variable's selection never changes another's.
2. The waveform extracted for a given `(variable, profile)` selection matches exactly that variable's CSV column for that profile.
3. A small per-row preview and a larger detail preview both render and stay in sync with the current selection.
4. The preview displays the variable's unit, sample rate, and duration.
5. Selecting "None" for a variable clears its waveform/preview.

---

### Phase 03.1: Experiment Schedule & Schedule Tab (INSERTED)

**Goal:** In a new Schedule tab (between Perturbations and Live Monitor), a researcher builds an ordered Experiment Schedule on the spot. Each Schedule Step is a Perturbation Configuration (None or one of that variable's library profiles, for every discovered variable) plus a duration. The schedule is validated against the loaded library and held in a Qt-free model separate from the UI. The schedule is the single execution mechanism: there is no separate quick-test mode, no schedule save/load files, and no randomization, blocks or repeats.
**Mode:** mvp
**Requirements:** SCHED-01, SCHED-02, SCHED-03, SCHED-04, SCHED-05, SCHED-06, SCHED-08, PERT-07, UISH-01
**Depends on:** Phase 3
**Success Criteria**:

1. The Schedule tab's variable columns and per-cell choices (None + that variable's own profiles) come only from library metadata; no variable names, variable count or profile letters are hardcoded.
2. Add Step / Delete / Duplicate / Move Up / Move Down / edit duration / edit per-variable profile each produce a new immutable schedule. A 1-step schedule and a many-step schedule use the same model and pipeline.
3. Validation rejects an empty schedule, a non-finite or <= 0 duration, a duration that is not a whole number of samples (`duration_s × sample_rate_hz` non-integral; rejected, never rounded) and an unknown profile, with step- and variable-specific messages and no auto-repair.
4. When the library changes, the schedule is re-validated: steps are kept and unresolved profile references are flagged INVALID, never silently reset to None.
5. The Perturbations tab is a library browser/previewer only; its selections never feed execution.
6. (Gap closure, SCHED-08) The schedule is an ordered list of trials shown as collapsible sections; each trial holds its own step table (criteria 1–4 apply per trial) and its own rest time; trials can be added, deleted, duplicated and moved; each trial shows VALID/INVALID and the schedule is valid only if every trial is valid.

**Plans:** 14/14 plans complete; human verification approved 2026-10-13

Plans:
**Wave 1** *(plans run in parallel — no shared files)*

- [x] 03.1-01-PLAN.md — TDD walking slice (Qt-free): frozen `ScheduleStep`/`ExperimentSchedule`, pure edit helpers, `ScheduleEditor` lock hook (D-15), `validate_schedule` (D-11..D-14)
- [x] 03.1-02-PLAN.md — Perturbations tab becomes a browser/previewer (PERT-07, D-19, S-05) + selection-import architecture guard

**Wave 2** *(blocked on Wave 1 completion; plans run in parallel — no shared files)*

- [x] 03.1-03-PLAN.md — TDD: `QTableView` + `ScheduleTableModel` + one persistent-editor `ScheduleDelegate` (dynamic columns, per-variable choices, strict durations, lock, non-repairing library change)
- [x] 03.1-04-PLAN.md — TDD: feedback widgets — issue panel, VALID/INVALID + LOCKED chips, footer, D-16 semantics / timing / kept-steps copy

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 03.1-05-PLAN.md — Schedule tab: empty / no-steps / content pages, five step controls + enable rules, library re-validation without reset, locked presentation

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 03.1-06-PLAN.md — Six-tab shell + `library_changed` wiring (e2e first): UISH-01, SCHED-05, PERT-07 isolation

**Wave 5** *(blocked on Wave 4 completion)*

- [x] 03.1-07-PLAN.md — Sample-library end-to-end evidence (incl. incompatible variant) + human verification against 03.1-UI-SPEC

**Gap closure — trial level (SCHED-08, D-21..D-26)**

**Wave 6** *(plans run in parallel — no shared files; additive, suite stays green)*

- [x] 03.1-08-PLAN.md — TDD (Qt-free): `Trial(steps, rest_s)`, container-generic step helpers, `validate_trial` with rest-time issues, trial-numbered issue lines
- [x] 03.1-09-PLAN.md — TDD: new `schedule_trials.py` — trial header section (toggle, summary, rest edit, chip) and accordion `ScheduleTrialList` with the shared step body

**Wave 7** *(blocked on Wave 6 completion)*

- [x] 03.1-10-PLAN.md — TDD cut-over walking slice: `ExperimentSchedule(trials)`, trial-targeted table model, trial footer/copy, tab with trial toolbar (Add Trial), trial list and shared step section; existing tests adapted

**Wave 8** *(blocked on Wave 7 completion)*

- [x] 03.1-11-PLAN.md — TDD: delete / duplicate / move trial and rest edits in model, editor (lock-enforced) and table model

**Wave 9** *(blocked on Wave 8 completion)*

- [x] 03.1-12-PLAN.md — TDD: Duplicate / Delete (confirmed) / Move Trial buttons and rest-time editing with feedback in the Schedule tab

**Wave 10** *(blocked on Wave 9 completion)*

- [x] 03.1-13-PLAN.md — TDD: trial lock presentation, explicit tab order, trial scrolling, per-trial step memory, fitted step-table height

**Wave 11** *(blocked on Wave 10 completion)*

- [x] 03.1-14-PLAN.md — Multi-trial sample-library evidence + human verification of the trial-based Schedule tab

### Phase 03.2: Signal Generator — quick generated perturbations (INSERTED)

**Goal:** In a new Generator tab (next to Setup), a researcher builds a new perturbation library without hand-writing CSVs. They define the variables, set the library's sample rate and duration, and generate Sine / SVS (stochastic, filtered noise) / MVS (multisine) / Square / syncMS waveforms from typed parameters. Each waveform is previewed and kept as the variable's next profile letter. Save & Load writes a standard library `.zip` and loads it through the existing Phase 2 loader and validator; the Schedule then uses it like any library. Signal behavior follows `docs/reference/matlab/generateSignal.m` (primary) and `MVS_SignalGenerator.m` (legacy), except where 03.2-CONTEXT overrides them.
**Mode:** mvp
**Requirements:** GEN-01, GEN-02, GEN-03, GEN-04, GEN-05, GEN-06, GEN-07, UISH-01
**Depends on:** Phase 03.1
**Success Criteria**:

1. A researcher can start a new library (with no library loaded) or open a valid library ZIP to extend. They define variables (name, unit, optional min/max) and one library-level sample rate and duration (defaults 1000 Hz, 2.0 s; locked when extending). A non-integral sample count is rejected, never rounded.
2. Sine, SVS, MVS, Square and syncMS each generate from their own parameter set, with amplitude given per signal as a peak or RMS target. SVS, MVS and syncMS take an optional seed: the same seed and parameters give an identical waveform. SVS/MVS/syncMS reproduce the reference algorithms (filter, candidate selection, crest factor, spectrum) as verified by property tests.
3. Invalid parameters (e.g. ≥ Nyquist, off-bin MVS frequency, bad cutoff order or duty cycle) and waveforms exceeding declared limits are rejected at Generate with specific messages. Nothing is clipped, snapped or clamped.
4. Each generated waveform is previewed and becomes the variable's next free profile letter. Profiles are immutable and can only be deleted, by explicit researcher action.
5. Save & Load writes, via a save-as dialog, a library ZIP in the exact Phase 2 format. It loads through `BackendInterface.load_library` (with the Replace confirmation if a library is loaded) and comes back VALID with matching waveforms. The Perturbations and Schedule tabs react through `library_changed` exactly as for any library.

**Plans:** 11/11 plans complete; human verification approved 2026-10-07

Plans:
- [x] 03.2-01-PLAN.md — Sine generation core: strict validation, peak/RMS scaling, limit rejection; SciPy dependency (wave 1)
- [x] 03.2-02-PLAN.md — Draft library model (auto letters, delete-only) and atomic writer self-validated by the real loader (wave 1)
- [x] 03.2-03-PLAN.md — SetupTab load_path / load_path_replacing with the generated-library Replace confirmation (wave 1)
- [x] 03.2-04-PLAN.md — Generator tab walking slice: variables, Sine, preview, Save & Load through Setup; seven-tab order (wave 2)
- [x] 03.2-05-PLAN.md — SVS (SOS zero-phase, best-of-N) and Square backend; generator architecture guards (wave 2)
- [x] 03.2-06-PLAN.md — MVS (on-bin, minimum crest factor) and syncMS backend (wave 3)
- [x] 03.2-07-PLAN.md — Open-to-extend backend and generator.yaml provenance sidecar (wave 2)
- [x] 03.2-08-PLAN.md — Draft management UI: settings validation/lock, delete profile/variable, New Library / discard (wave 3)
- [x] 03.2-09-PLAN.md — Open Library ZIP to Extend UI and save over the original (wave 4)
- [x] 03.2-10-PLAN.md — SVS, MVS, Square, syncMS parameter pages in the signal form (wave 4)
- [x] 03.2-11-PLAN.md — End-to-end sample-library evidence and human verification (wave 5)

### Phase 4: Schedule Compilation → Prepared Execution Plan

**Goal:** A valid Experiment Schedule compiles into one immutable, internally consistent prepared execution plan: a common time axis, per-variable concatenated sample arrays in deterministic (manifest) order, recorded step boundaries, and per-step `(variable, profile)` metadata. This is the object Phase 5's state machine arms and runs. All waveform data comes from memory, with no file I/O.
**Mode:** mvp
**Requirements:** PERT-06
**Depends on:** Phase 03.2
**Success Criteria**:

1. Each schedule step contributes exactly `duration_s × sample_rate_hz` samples for every discovered variable, and the plan holds one concatenated array per variable plus a common time axis.
2. Within a step, a selected profile's waveform plays once from its start: it is zero-padded when the step is longer than the waveform and truncated when shorter. "None" contributes all zeros of the step's length and is never omitted.
3. Step start/end sample indices and per-step `(variable, profile)` metadata are recorded. The plan is immutable: recompiling (e.g. after an edit) produces a new object, never a mutation, and needs no I/O beyond data loaded in Phase 2.

**Plans:** 2/2 plans complete

Plans:
**Wave 1**
- [x] 04-01-PLAN.md — TDD walking slice: Qt-free `backend/compiler.py` `compile_schedule` -> immutable `ExecutionPlan` of `TrialPlan`s (validate first, manifest order, pad/truncate/None, read-only copies, provenance) proven end to end on the sample library

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 04-02-PLAN.md — TDD: reject zero-outside-limits (D-09), inconsistent libraries and oversized plans (`limits.MAX_PLAN_BYTES`); float edge cases, zero-variable library, compiler I/O-free AST guard

---

### Phase 5: Experiment State Machine, Schedule Executor & Software Safety Gating

**Goal:** A functional mock experiment workflow exercises the entire state machine — IDLE → READY → ARMED → RUNNING → COMPLETE, plus ABORTED and ERROR — driven by one mock Schedule Executor (no real hardware/ROS 2; RUNNING is simulated, e.g. on a timer) that runs the Phase 4 execution plan step by step. The same executor handles a 1-step quick check and a 50-step protocol. Software safety gates are enforced even though physical hardware safety is deferred.
**Mode:** mvp
**Requirements:** STATE-01, STATE-02, STATE-03, STATE-04, STATE-05, STATE-06, SCHED-07, SCHED-09
**Success Criteria**:

1. The app starts in IDLE; an invalid or not-yet-loaded library (Phase 2) keeps it at IDLE/ERROR — it can never reach READY. A successfully validated library moves it to READY.
2. From READY, the researcher can ARM only with the compiled plan of a VALID schedule (an invalid schedule blocks arming); there is no path to START/RUNNING that skips ARMED.
3. Once RUNNING (simulated/mock), the schedule and the armed plan are locked — attempts to edit the schedule mid-run are blocked.
4. ABORT is available and functional at any point (any step) during RUNNING and transitions the state to ABORTED.
5. The single mock Schedule Executor runs every step in order and transitions to COMPLETE after the last step; ERROR is reachable on failure; the Phase 1 status bar reflects the current state live throughout every transition.

**Plans:** 8/8 plans complete

Plans:
**Wave 1**
- [x] 05-01-PLAN.md — TDD tracer, engine half: Qt-free `backend/experiment/` (state table, clock-injected executor, session records, DTOs, controller) runs arm → rest countdown → auto start → steps → COMPLETE for 1-step and 50-step trials

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 05-02-PLAN.md — TDD tracer, contract half: BackendInterface run members, MockBackend owns the controller, library guard while ARMED/RUNNING, StubBackend + architecture guards

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 05-03-PLAN.md — Tracer, UI half: RunController (Qt timer adapter), Schedule-tab run strip (picker, Arm, countdown, progress, COMPLETE, arm refusal), schedule lock, live banner refresh

**Wave 4** *(blocked on Wave 3 completion)*
- [x] 05-04-PLAN.md — TDD safety engine: disarm, abort, acknowledge, reset_session, fail-safe ERROR (fault, exception, library mismatch), inject_fault dev hook
- [x] 05-05-PLAN.md — Library lock on the Setup and Generator tabs while ARMED/RUNNING
- [x] 05-06-PLAN.md — Running presentation: trial run badge, step markers, one-time auto-expand

**Wave 5** *(blocked on Wave 4 completion)*
- [x] 05-07-PLAN.md — Safety UI: live banner ABORT + state tint, Disarm, Acknowledge, ABORTED/ERROR copy, Reset Session, session notices, end-to-end abort/error flow

**Wave 6** *(blocked on Wave 5 completion)*
- [x] 05-08-PLAN.md — Manual-check launcher with timed fault, PROJECT.md decisions, human verification

---

## Deferred (v2 — not in this roadmap)

- ROS 2 / rclpy backend adapter (EXEC-01)
- ros2_control C++ real-time controller (EXEC-02)
- ARMED/RUNNING/COMPLETE/ABORTED wired to a *live* ROS 2/hardware backend, replacing the v1 mock runner (EXEC-03)
- Real/simulated hardware connection (EXEC-04)
- Full Live Monitor: small-multiples, sub-tabs, pinning, commanded-vs-measured (MON-01..04)
- Full Safety tab: live hardware/controller/limits, watchdog, live abort state (SAFE-01..03)
- Full Results tab: trial browsing, export (RES-01, RES-02)

### Phase 6: RISER Gazebo backend - run full experiment through the UI

**Goal:** A researcher runs a complete balance experiment from the UI against the RISER ROS 2 / Gazebo simulation (riser-control-main, used unmodified), with the UI running inside WSL Ubuntu 24.04. The UI drives the lab sequence end to end — launch, homing, tare, participant spawn, force-plate weighing, pendulum configuration and switch-on, AP torque perturbation, rosbag recording and abort — through an rclpy adapter behind the existing abstract backend interface.
**Requirements**: RISER-01, RISER-02, RISER-03, RISER-04, RISER-05, RISER-06, RISER-07, RISER-08, RISER-09, RISER-10, RISER-11, RISER-12, RISER-13
**Depends on:** Phase 5, quick task 261127-f3r (Parameters tab / ros__parameters YAML)
**Plans:** 17 plans

**Constraints:**
- riser-control-main is read-only; only capabilities it already exposes are used.
- Only one perturbation channel exists: AP ankle torque (`ankle_wrench` multisine + one CSV → `inverted_pendulum` backboard). One library variable maps to it; others are preview-only and flagged.
- Controller parameters change only while the controller is inactive (deactivate → set/reconfigure → activate), i.e. between trials.
- Gazebo / mock only — the EtherCAT hardware backend is unimplemented.

**Success Criteria**:
1. From the UI, the researcher can launch RISER (`control.launch.py backend:=gazebo calibrate:=true human:=true controllers_file:=<stock controllers.yaml + pendulum.yaml merged with the Parameters YAML> plot:=false plot_telemetry:=true`), see homing complete, and tare the empty platform without using a terminal.
2. The UI spawns a participant SDF it generates from the Fixed subject parameters (visual only; links `body`/`feet`, joint `ankle`), weighs the subject via `/ankle_wrench/measure_mass`, shows `subject_mass_kg`, and captures the standing tare.
3. The UI configures `inverted_pendulum` from the Parameters YAML (mass editable, 0 = measured) and switches calibration → pendulum in one strict switch.
4. The selected AP-torque perturbation is exported as a valid CSV (absolute path, N·m, zero endpoints, period from the library), `ankle_wrench` is reconfigured, and `play_perturbation` / `set_multisine` are triggered at trial start; invalid exports are shown in the error panel, never repaired.
5. RECORD runs `ros2 bag record` on the experiment topics into a user-chosen folder (one bag per trial); ABORT stops the perturbation (multisine/CSV), deactivates `inverted_pendulum` so the robot holds its CURRENT pose (it does not return home), and resets the RISER controller parameters to stock defaults (mass 0, perturbation peak 0), keeping the saved Parameters YAML; a separate explicit "Return to home" action re-activates `calibration_controller`. PlotJuggler is launched for live monitoring.
6. The UI still never depends on ROS directly: everything goes through BackendInterface, with the mock backend still working, and adapter logic tested with pytest (ROS calls behind fakes).

Plans:
**Wave 1**
- [ ] 06-01-PLAN.md — Contracts: RosPort/ProcessPort/TrialDriver ports, RiserSettings, RobotSession, fakes, stock-file fixtures

**Wave 2** *(blocked on Wave 1 completion)*
- [ ] 06-02-PLAN.md — AP-torque CSV export with strict validation + preview-only channel roles (TDD)
- [ ] 06-03-PLAN.md — Merged controllers file, per-trial parameter changes, mass rule, stock restore values (TDD)
- [ ] 06-04-PLAN.md — Participant SDF generator (visual only) + re-enable leg/trunk length parameters (TDD)
- [ ] 06-05-PLAN.md — Command builders (launch, spawner, spawn, rosbag) + WSL path helpers (TDD)
- [ ] 06-08-PLAN.md — RiserExecutor under the unchanged ExperimentController, sim-time timing (TDD)
- [ ] 06-09-PLAN.md — RISER workflow tab against the RobotSession contract
- [ ] 06-13-PLAN.md — ABORT (hold current pose, stock restore), Return to home, preempting worker (TDD)

**Wave 3** *(blocked on Wave 2 completion)*
- [ ] 06-06-PLAN.md — PlotJuggler ExpMaster layout + launch argv (TDD)
- [ ] 06-07-PLAN.md — Real ports: subprocess process-group port + lazy rclpy port
- [ ] 06-10-PLAN.md — Bring-up steps: launch/attach, homing + settle, empty tare (TDD)
- [ ] 06-11-PLAN.md — Participant steps: spawn, weigh, standing tare, first engage (TDD)
- [ ] 06-12-PLAN.md — Per-trial reconfigure, rosbag recorder, playback, finish (TDD)

**Wave 4** *(blocked on Wave 3 completion)*
- [ ] 06-14-PLAN.md — RiserService: RobotSession implementation of the lab sequence (TDD)

**Wave 5** *(blocked on Wave 4 completion)*
- [ ] 06-15-PLAN.md — RiserService TrialDriver: per-trial export, recording, playback, abort (TDD)

**Wave 6** *(blocked on Wave 5 completion)*
- [ ] 06-16-PLAN.md — Composition (--riser), MainWindow RISER tab, architecture guards, WSL guide (main working tree)

**Wave 7** *(blocked on Wave 6 completion)*
- [ ] 06-17-PLAN.md — WSL prerequisites (user-run), opt-in Gazebo e2e test, human end-to-end verification

### Phase 7: RISER dev backend alignment - real robot and Gazebo through one interface

**Goal:** Retarget the Phase 6 RISER adapter from riser-control-main to riser-control-development (read-only) so the same UI drives Gazebo, the mock G5 bench, and — once mock-tested — the real EtherCAT/G5 robot through one `RobotSession` interface, using the dev pendulum state machine instead of the Phase 6 "deactivate to hold pose" workaround.
**Requirements**: RISER2-01, RISER2-02, RISER2-03, RISER2-04, RISER2-05, RISER2-06, RISER2-07, RISER2-08, RISER2-09, RISER2-10, RISER2-11, RISER2-12
**Depends on:** Phase 6
**Plans:** 20/22 plans executed

**Scope seed (from 2026-12-04 inspection of riser-control-development, Balance_robot.md, Position Controller UC - V11):**
- Launch: `control.launch.py backend:=mock|gazebo|ethercat`, `enabled_axes`, `pendulum_mode` (footplate/backboard/ml), `wrench_input`; real robot via `ethercat.launch.py drive_backend:=real|mock`, `force_plates`, `commissioning_disabled` (default 1 = inhibited). Joints renamed `*_motor`.
- Pendulum states INACTIVE → VERTICAL (controller activate, zero velocity) → PENDULUM_ACTIVE (`~/activate_pendulum`) → RETURN_TO_VERTICAL (`~/return_to_vertical`, also forced by ML separation limit). Activate ≠ start balancing; UI shows the live pendulum state.
- ABORT = stop perturbation + `return_to_vertical` (replaces Phase 6 hold-current-pose).
- Hardware-state monitor: per-drive `ready`, `feedback_valid`, guard/host faults (1–9), commissioning-inhibited, calibration valid; gates ARM/START.
- One movement at a time: pendulum vs jog/CSV profile controllers claim the same interfaces; UI enforces exclusive ownership.
- Pendulum `mass` must be > 0 (dev `prepare()` rejects 0) — replace Phase 6 "0 = measured" rule; model params live-editable within startup hard bounds, `mode` needs reconfigure.
- Not yet in backend (UI placeholders only, disabled): AP/ML delay buffer (length, max delay e.g. 1 s, fills while VERTICAL), torque-damping time constant (`damping_gain` is hard-coded 15).
- Real hardware stays behind mock/Gazebo verification (CLAUDE.md safety); no backend code modifications.

**Decisions (2026-12-04, user):**
- Real robot (EtherCAT/G5) IS in Phase 7 scope, alongside Gazebo — both through the same interface.
- Balance_robot.md (dev repo notes file) may be updated; dev repo code stays read-only.
- V11 LabVIEW VIs are unreadable to the team too; converting them (e.g. pylabview) needs user approval to run that tool.

Plans:
**Wave 1**
- [x] 07-01-PLAN.md — Test baseline + user WIP triage checkpoint + Robot-monitor fold-in decision
- [x] 07-02-PLAN.md — Build dev workspace in WSL + read-only Gazebo / mock-bench spike (A3/A4)

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 07-03-PLAN.md — Contracts: BackendKind profiles, DevRosPort/FileTransferPort, RobotSession dev fields, fakes

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 07-04-PLAN.md — PendulumObserver (state inference, settle, backend exits) (TDD)
- [x] 07-05-PLAN.md — Hardware snapshot + fail-closed gate reasons (TDD)
- [x] 07-06-PLAN.md — Movement guard + dynamic ankle_wrench consumers (TDD)
- [x] 07-07-PLAN.md — Dev launch argv, mock-bench argv, per-kind readiness, bag sim-time (TDD)
- [x] 07-08-PLAN.md — Mass > 0 rule, live pendulum values, pre-validation, key migration (TDD)
- [x] 07-09-PLAN.md — Parameters schema migration + disabled delay/damping rows
- [x] 07-10-PLAN.md — Pinned-host SFTP CSV transfer (TDD)
- [x] 07-11-PLAN.md — ExecutorAbort -> ABORTED with reason; return-aware RiserExecutor (TDD)
- [x] 07-12-PLAN.md — rclpy port: telemetry, activity, safety poll, robot_description, atomic params, time mode
- [x] 07-13-PLAN.md — RISER tab: pendulum state, hardware table, gate reasons, real banner, confirmations

**Wave 4** *(blocked on Wave 3 completion)*
- [x] 07-14-PLAN.md — Explicit calibration sequence (TDD)
- [x] 07-15-PLAN.md — Dev trial flow (ARM/START/return/settle) + abort to vertical (TDD)

**Wave 5** *(blocked on Wave 4 completion)*
- [x] 07-16-PLAN.md — RiserService session: kinds, calibrate, confirm motion, apply pendulum params, observation (TDD)

**Wave 6** *(blocked on Wave 5 completion)*
- [x] 07-17-PLAN.md — RiserService trial driver: SFTP hand-off, finish_playback, abort, backend exits (TDD)

**Wave 7** *(blocked on Wave 6 completion)*
- [ ] 07-18-PLAN.md — Remove superseded Phase 6 paths; final RobotSession contract
- [x] 07-19-PLAN.md — Kind-aware composition, Robot-monitor fold-in, architecture guards
- [x] 07-20-PLAN.md — Docs: dev Gazebo guide + real-robot / mock-bench procedure

**Wave 8** *(blocked on Wave 7 completion)*
- [x] 07-21-PLAN.md — Gazebo + mock-bench e2e evidence and researcher sign-off (checkpoint)

**Wave 9** *(blocked on Wave 8 completion)*
- [ ] 07-22-PLAN.md — Real-robot prerequisites and first attended session (checkpoints)

---
*Roadmap created: 2026-09-24*
*Last updated: 2026-10-05 after inserting Phase 3.2 (Signal Generator)*

### Phase 07.1: UI-driven RISER robot connection: connect to riserms over SSH from the UI (pinned host key, key install), start/stop the robot ROS bringup remotely with commissioning inhibited by default, set the laptop ROS environment and attach, like the myRIO flow with no terminal steps; desktop launcher for the app (INSERTED)

**Goal:** A researcher runs ExpMaster against RISER with no terminal steps: a desktop shortcut starts the app in WSL; the Robot connection panel picks the backend, connects to riserms over SSH (explicit host-key fingerprint confirmation, one-time password key install, key-only afterwards), starts/stops the detached robot bringup (always inhibited; motion enabled only by a confirmed relaunch, never while a trial is ARMED/RUNNING), sets the laptop ROS environment and attaches; disconnect and app close leave the robot running and reconnect re-attaches.
**Requirements**: RCON-01, RCON-02, RCON-03, RCON-04, RCON-05, RCON-06, RCON-07, RCON-08, RCON-09, RCON-10 (proposed in 07.1-RESEARCH; decisions D-01..D-04 in 07.1-CONTEXT)
**Depends on:** Phase 7 (and quick task 261209-2dx, merged)
**Plans:** 9/19 plans executed

**Success criteria:**
1. First Connect shows the robot's SHA256 ed25519 fingerprint and pins nothing until the researcher confirms; a changed host key is refused without a prompt; the smplab password is used once, never stored or logged (D-03).
2. Start robot always launches `control.launch.py backend:=ethercat commissioning_disabled:=1 calibrate:=true ...` detached on the robot PC; Enable/Inhibit motion are confirmed relaunches, refused while a trial is ARMED/RUNNING, and the motion state is shown persistently (D-01).
3. Disconnect, Wi-Fi loss and app close leave the bringup running; reconnect reports "Robot already running" and re-attaches without restart; Stop uses SIGINT then SIGTERM, never SIGKILL (D-02).
4. Panel settings persist without secrets (on Connect and on app close), env vars override read-only; one desktop shortcut starts the app in WSL Ubuntu-24.04 (D-04).
5. App-owned local launches use an app-private ROS_HOME, and a held ros2_control spawner lock is reported with a specific error instead of a ~2 minute hang.
6. Recorded, UI-driven runs (Xvfb + ffmpeg, independent oracles) pass for flow (a) Gazebo (complete, mid-trial ABORT, backend exit, spawner lock) and flow (b) the full real-robot flow against an in-process paramiko stand-in running the mock bench, with failures fixed in-phase (cap 5 attempts per flow) and one final full green pass of both flows plus pytest on Windows and WSL.
7. Real riserms / EtherCAT / force-plate behaviour and the desktop shortcut are confirmed in an attended operator session (non-autonomous).

Plans:
**Wave 1**
- [x] 07.1-01-PLAN.md — Contracts (RobotConnection, internal seams), fakes, standin marker, .gitattributes, test baseline
- [x] 07.1-02-PLAN.md — Persisted connection settings with env overrides; CSV transfer uses panel SSH target
- [x] 07.1-03-PLAN.md — Laptop ROS env (discovery range, per-Context spike), app-private ROS_HOME + spawner-lock detection
- [x] 07.1-04-PLAN.md — WSL launcher, desktop-shortcut installer, operator docs

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 07.1-05-PLAN.md — Remote bringup spec/recipe/script rendering; narrowed commissioning guard (TDD)
- [x] 07.1-06-PLAN.md — SSH target resolution, host-key probe and append-only trust store; in-process stand-in server
- [x] 07.1-07-PLAN.md — RiserService.reconfigure and backend-side run lock (TDD)
- [x] 07.1-08-PLAN.md — RobotConnectionService part 1: connect, trust prompt, password-once key install, re-attach, disconnect
- [x] 07.1-09-PLAN.md — Connection copy formatters and dialog builders (safe defaults)

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 07.1-10-PLAN.md — Paramiko SSH connector: pinned key-only connect, key install, bash -s remote host
- [x] 07.1-11-PLAN.md — SshBringupDriver with real-process Linux lifecycle tests
- [x] 07.1-12-PLAN.md — RobotConnectionService part 2: start/stop, D-01 relaunch, close policy
- [x] 07.1-13-PLAN.md — Robot connection panel (UI-SPEC)
- [x] 07.1-14-PLAN.md — Recording harness, oracles, stand-in recipe, capped attempt runner

**Wave 4** *(blocked on Wave 3 completion)*
- [x] 07.1-15-PLAN.md — Composition root, MainWindow close prompt and run lock, RISER tab integration

**Wave 5** *(blocked on Wave 4 completion)*
- [x] 07.1-16-PLAN.md — Recorded flow (a) Gazebo scenarios with fix-and-repeat loop

**Wave 6** *(blocked on Wave 5 completion)*
- [ ] 07.1-17-PLAN.md — Recorded flow (b) stand-in real-robot flow with fix-and-repeat

**Wave 7** *(blocked on Wave 6 completion)*
- [ ] 07.1-18-PLAN.md — Final full green pass of all 7 recorded scenarios + pytest (Windows/WSL); operator docs re-sync

**Wave 8** *(blocked on Wave 7 completion)*
- [ ] 07.1-19-PLAN.md — Attended real riserms session and desktop shortcut (checkpoints, non-autonomous)
