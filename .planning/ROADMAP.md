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
| 3 | Perturbation Selection, Extraction & Preview | Inside the real Perturbations tab, independently select A-F/None per variable and preview correct waveforms | PERT-01..05 | 5 |
| 4 | Perturbation Buffer Preparation | Assemble selections into an immutable experiment snapshot | PERT-06 | 3 |
| 5 | Experiment State Machine & Software Safety Gating | Functionally exercise IDLE→READY→ARMED→RUNNING→COMPLETE (+ ABORTED/ERROR) against a mock runner, with safety gates | STATE-01..06 | 5 |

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
**Plans:** 7 plans

Plans:
**Wave 1** *(plans run in parallel — no shared files)*

- [ ] 03-01-PLAN.md — TDD walking slice (Qt-free): `BackendInterface.get_waveform` (exact read-only (variable, profile) arrays) + `SelectionModel`; shared Phase 3 fixtures
- [ ] 03-02-PLAN.md — TDD: pure preview helpers (explicit y-range incl. declared limits, flat ±1, time axis, header/stats/limit copy)
- [ ] 03-03-PLAN.md — TDD: `SetupTab.library_changed(str)` emitted after every load / reload / exception / replace

**Wave 2** *(blocked on Wave 1 completion; plans run in parallel — no shared files)*

- [ ] 03-04-PLAN.md — VariableRow: name · unit · metadata-driven profile dropdown · static mini-plot / "No perturbation", click-to-focus
- [ ] 03-05-PLAN.md — DetailPanel: header metadata, zoom/pan plot, dashed declared-limit lines, stats, Reset View, None state

**Wave 3** *(blocked on Wave 2 completion)*

- [ ] 03-06-PLAN.md — Real Perturbations tab wired into MainWindow: empty/content stack, rows + SelectionModel, focus-synced detail, reset on library change, responsive splitter (e2e first)

**Wave 4** *(blocked on Wave 3 completion)*

- [ ] 03-07-PLAN.md — Sample-library end-to-end evidence + human verification against 03-UI-SPEC

**Success Criteria**:

1. Each variable has its own independent A–F/None selector; changing one variable's selection never changes another's.
2. The waveform extracted for a given `(variable, profile)` selection matches exactly that variable's CSV column for that profile.
3. A small per-row preview and a larger detail preview both render and stay in sync with the current selection.
4. The preview displays the variable's unit, sample rate, and duration.
5. Selecting "None" for a variable clears its waveform/preview.

---

### Phase 4: Perturbation Buffer Preparation (Immutable Experiment Snapshot)

**Goal:** Every variable's current selection is assembled into one immutable, internally-consistent "experiment snapshot" — the object that Phase 5's state machine will arm and run.
**Mode:** mvp
**Requirements:** PERT-06
**Success Criteria**:

1. The snapshot contains exactly one waveform per discovered variable, in deterministic order (e.g. manifest order), plus a common time axis.
2. A variable with "None" selected is represented in the snapshot as an all-zero waveform of the correct length — not omitted.
3. The snapshot carries metadata describing each selected `(variable, profile)` pair, and is immutable: rebuilding it (e.g. after a selection changes) produces a new snapshot object rather than mutating the existing one, with no blocking I/O beyond data already loaded in Phase 2.

---

### Phase 5: Experiment State Machine & Software Safety Gating

**Goal:** A functional mock experiment workflow exercises the entire state machine — IDLE → READY → ARMED → RUNNING → COMPLETE, plus ABORTED and ERROR — driven by a mock experiment runner (no real hardware/ROS 2; RUNNING is simulated, e.g. on a timer, against the Phase 4 snapshot). Software safety gates are enforced even though physical hardware safety is deferred.
**Mode:** mvp
**Requirements:** STATE-01, STATE-02, STATE-03, STATE-04, STATE-05, STATE-06
**Success Criteria**:

1. The app starts in IDLE; an invalid or not-yet-loaded library (Phase 2) keeps it at IDLE/ERROR — it can never reach READY. A successfully validated library moves it to READY.
2. From READY, the researcher can ARM using the current Phase 4 snapshot; there is no path to START/RUNNING that skips ARMED.
3. Once RUNNING (simulated/mock), perturbation selections and the snapshot are locked — attempts to change a selection mid-run are blocked.
4. ABORT is available and functional at any point during RUNNING and transitions the state to ABORTED.
5. A mock run completes on its own (e.g. after a simulated duration) and transitions to COMPLETE; ERROR is reachable on failure; the Phase 1 status bar reflects the current state live throughout every transition.

---

## Deferred (v2 — not in this roadmap)

- ROS 2 / rclpy backend adapter (EXEC-01)
- ros2_control C++ real-time controller (EXEC-02)
- ARMED/RUNNING/COMPLETE/ABORTED wired to a *live* ROS 2/hardware backend, replacing the v1 mock runner (EXEC-03)
- Real/simulated hardware connection (EXEC-04)
- Full Live Monitor: small-multiples, sub-tabs, pinning, commanded-vs-measured (MON-01..04)
- Full Safety tab: live hardware/controller/limits, watchdog, live abort state (SAFE-01..03)
- Full Results tab: trial browsing, export (RES-01, RES-02)

---
*Roadmap created: 2026-09-24*
*Last updated: 2026-09-28 after Phase 2 replan for the ZIP library format — 7 plans across 4 waves*
