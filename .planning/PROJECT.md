# Perturbation Experiment Control Platform

## What This Is

A researcher-facing desktop application (Python + PySide6 + pyqtgraph) that lets
a lab group load a perturbation library, independently choose a perturbation
profile (A-F or None) for each experimental variable, preview the resulting
waveforms, and — eventually — run and monitor experiments through ROS 2 and
ros2_control. It replaces the lab's current LabVIEW-based workflow. Early
phases work entirely against mock perturbation data and mock hardware; ROS 2
integration and physical hardware come later, behind an abstract backend
interface.

## Core Value

A researcher can independently select, preview, and trust the exact
perturbation waveform assigned to every experimental variable, before it is
ever applied to hardware.

## Requirements

### Validated

- [x] Researcher can load a perturbation library package (a `.zip` containing manifest.yaml + one CSV per variable) from disk — Validated in Phase 2: Setup Tab — Library Loading & Validation
- [x] Library is validated at load time against explicit structural, consistency, and value rules; invalid libraries are rejected with specific per-variable/profile/file errors — never silently repaired — Validated in Phase 2: Setup Tab — Library Loading & Validation
- [x] Application dynamically discovers variables and available profiles from the manifest (no hardcoded variable count or profile count) — Validated in Phase 2: Setup Tab — Library Loading & Validation
- [x] Setup tab supports experiment/session configuration and shows connection status — Validated in Phase 2: Setup Tab — Library Loading & Validation
- [x] Desktop UI shell has top-level tabs: Setup, Perturbations, Live Monitor, Safety, Results — Validated in Phase 1: Desktop Shell & Persistent Status Bar
- [x] Persistent status area is visible across all tabs (hardware state, controller state, recording state, experiment state, trial number, ABORT) — stubbed until backend is connected — Validated in Phase 1: Desktop Shell & Persistent Status Bar
- [x] UI is built against an abstract backend interface so the mock backend can later be swapped for a ROS 2/rclpy backend without rewriting the UI — Validated in Phase 1: Desktop Shell & Persistent Status Bar
- [x] Researcher can independently select a perturbation profile (A-F or None) for each variable — Validated in Phase 3: Perturbation Selection, Extraction & Preview
- [x] Application extracts the correct full time-series waveform for each (variable, profile) selection — Validated in Phase 3: Perturbation Selection, Extraction & Preview
- [x] Researcher can preview a selected waveform (small per-row preview + larger detail view) with metadata (unit, sample rate, duration) — Validated in Phase 3: Perturbation Selection, Extraction & Preview

- [x] A valid Experiment Schedule compiles into an immutable, in-memory prepared buffer ready for later real-time execution (no execution yet) — Validated in Phase 4: Schedule Compilation → Prepared Execution Plan

### Active

- [ ] Experiment state machine exists (IDLE, READY, ARMED, RUNNING, COMPLETE, ABORTED, ERROR); Phase 1 only needs IDLE/READY to reflect library-load status

### Out of Scope

- Real hardware connection / motor commands — safety: mock hardware only until behavior is validated on mock data
- ROS 2 / ros2_control integration — deferred until the mock-backed UI and abstract interface are proven; first milestone is load→discover→select→extract→preview only
- Real-time control loop logic inside the UI — architecture rule: the UI must never become the real-time control loop
- Inferring "physically plausible" value ranges from a variable's unit — explicitly rejected; only validate against limits declared explicitly in the manifest (e.g. min_value/max_value), kept separate from generic format validation
- Multi-user accounts / authentication / networked remote access — users are a lab group sharing lab workstations, not a networked service
- CSV parsing, filesystem access, or other blocking I/O inside the ros2_control real-time loop — architecture rule

## Context

- **Current workaround**: the lab uses LabVIEW today. Pain points: clumsy to configure perturbations independently per variable, no easy waveform preview before a trial, poor experiment/session tracking. The core ask is to apply perturbations "very specifically and easily" to get better research data.
- **Users**: a lab group of multiple researchers, each running the app on lab workstations. Not a solo tool, not a networked/remote service.
- **Perturbation data model**: a perturbation is uniquely identified by `(variable, profile_id)`. Profile C for `force_x` is an independent waveform from profile C for `force_y`. Architecture must not hardcode a fixed number of variables or a fixed set of profile letters.
- **Library format (revised 2026-09-28)**: a single `.zip` package:
  ```
  perturbation_library.zip
  ├── manifest.yaml
  ├── force_x.csv
  ├── force_y.csv
  ├── torque_z.csv
  └── position_x.csv
  ```
  Each CSV holds one variable and contains **only** profile columns, headed by letter symbols (e.g. `A,B,C,D,E,F`) — there is **no time column**. An entire column is one complete waveform, one row per sample; the time axis is derived as `i / sample_rate_hz`. `manifest.yaml` declares `library_version`, `sample_rate_hz`, `duration_s`, per-variable `file`/`unit` (and optional `min_value`/`max_value`), and the list of `profiles`. Variable and profile sets are discovered from the manifest at runtime, never hardcoded. The app extracts and parses the ZIP in the backend library service, never in the UI.
- **Validation rules (decided, load-time, strict — reject don't repair)**:
  - Structural: file is a readable ZIP; manifest present and well-formed; required fields present; referenced CSV files exist in the archive
  - Consistency: CSV row count matches `sample_rate_hz` × `duration_s`; every profile column listed in the manifest exists in the CSV; all profile columns have equal sample counts; no duplicate CSV column names; variable names and profile IDs are unique
  - Values: reject non-numeric or non-finite values (NaN, ±Infinity); `sample_rate_hz > 0`; `duration_s > 0` (no time-column checks — CSVs have no time column)
  - Safety limits: only validated if a variable declares explicit `min_value`/`max_value` (or similar) in the manifest — never inferred from unit; kept as a separate check from generic format validation
  - Path safety: archive entries and referenced files must stay inside the library root (reject zip-slip: absolute paths, `..`, drive letters); archives exceeding size/entry-count limits are rejected
  - Errors must identify the specific variable, profile, file, and reason whenever possible
- **Long-term target architecture** (post-Phase-1): UI → Experiment Manager → Perturbation Library/Selection/Validation → prepared perturbation buffer → [real-time boundary] → ros2_control controller (C++) → hardware. See project `CLAUDE.md` for the full architecture and real-time rules.
- **Orchestration**: this project uses GSD (get-shit-done) — roadmap and phase boundaries are defined before implementation starts.

## Constraints

- **Tech stack**: Python + PySide6 + pyqtgraph for the researcher UI — required by the team; UI/backend boundary is an abstract interface first, with an `rclpy` adapter added later
- **Architecture boundary**: UI code must never depend on ROS 2 directly in Phase 1 — the abstract backend interface is what makes the later mock→ROS2 swap possible without a UI rewrite
- **Real-time safety**: CSV parsing, filesystem access, blocking I/O, GUI operations, dynamic configuration, and unnecessary allocation are forbidden inside any future `ros2_control` update loop — waveforms must be fully prepared before real-time execution begins
- **Hardware safety**: no physical hardware interaction, motor commands, or destructive system operations without explicit approval — mock data and mock hardware only until the corresponding behavior is tested
- **Data model extensibility**: variable count and profile count/names must be discovered from library metadata at runtime, never hardcoded
- **Validation strictness**: invalid libraries must be rejected with specific, actionable errors — never silently repaired
- **Testing**: pytest for Python components; gtest/ament for the future ROS 2/C++ controller

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Library = `.zip` package (manifest.yaml + one CSV per variable, columns = lettered profiles, no time column) | Revised 2026-09-28: the lab distributes libraries as ZIPs; the time axis is derived from `sample_rate_hz` | — Pending |
| Users are a lab group on shared lab workstations, not solo or networked | Shapes session/config needs; rules out auth/multi-tenant networked design | — Pending |
| Validation only checks declared limits, never infers "plausible" ranges from unit | User explicitly rejected unit-based inference — safety limits must be explicit in the manifest | — Pending |
| First implementation milestone = load → discover → select → extract → preview only | User explicit: no ROS 2/hardware work until this core loop is proven | — Pending |
| Phase 2 human checkpoint (02-07, 12 steps with Explorer-made ZIPs) approved as-is | User verified the running Setup tab on 2026-10-01 and replied "approved" | ✓ Recorded in 02-07-SUMMARY.md |
| Fix code-review findings before closing Phase 2, rather than closing and tracking them as follow-up | 2026-10-01: verification had passed, but CR-01 (a nested-YAML-alias manifest hangs the loader) was a confirmed defect in the strict validator Phase 3 builds on. User chose "Fix first" | ✓ CR-01 + WR-01..05 fixed (02-REVIEW-FIX.md); re-verified 8/8; Phase 2 closed 2026-10-01 |
| Unknown manifest keys are rejected, with a did-you-mean hint, not ignored | WR-01 fix: a misspelled `min_value`/`max_value` was silently dropping a declared safety limit. Follows "never silently repair". Reversed the earlier test `test_structural_unknown_keys_ignored` | ✓ Phase 2 (98e5b36) |
| Whitespace-padded numeric CSV cells are rejected, not trimmed | WR-05 fix: trimming is normalization, which breaks strict validation. Reversed the earlier test `test_values_surrounding_spaces_accepted` | ✓ Phase 2 (40efdf1) |
| Library loading stays on the GUI thread for now; moving it to a worker thread is deferred | WR-04: per-entry (64 MiB) and N+1-row caps bound the work; threading is out of scope for the fix pass | — Deferred |
| Discuss Phase 3 (CONTEXT.md) before planning it, and write its UI-SPEC before planning | 2026-10-01: user chose "Run discuss-phase first" over planning without context; the same path Phase 2 took | ✓ 03-CONTEXT.md (bca2ad7) + 03-UI-SPEC.md committed |
| Produce Phase 3's UI-SPEC by running the ui-phase workflow inline in Claude Code | 2026-10-01: `/gsd:ui-phase` isn't registered for Claude Code, and the gsd-ui-researcher/checker agents exist only under `.cursor/agents/`. User chose inline (general-purpose agents loaded with the Cursor role files) over running it in Cursor or planning with `--skip-ui`. Phase 2's UI-SPEC tokens are carried forward as locked | ✓ 03-UI-SPEC.md approved by checker (6/6) and committed |
| Research Phase 3 before planning it | 2026-10-01: user chose "Research first" (pyqtgraph embedding, the waveform accessor, library-change notification; also enables the Nyquist VALIDATION.md) over planning from CONTEXT + UI-SPEC alone. The user briefly stopped the researcher, then resumed it | ✓ 03-RESEARCH.md (7b25ec3), 03-VALIDATION.md (f9a898f) |
| Fix plan-checker issues for Phase 3 with orchestrator edits, not a full Opus replan | 2026-10-01: checker round 1 found 1 blocker (research Open Questions not marked resolved) + 3 warnings, all mechanical text fixes | ✓ 4eb2945; checker round 2 PASSED (0 blockers/0 warnings) |
| Run same-wave plans in parallel git worktrees (`workflow.use_worktrees: true`) | 2026-10-01: user asked to run plans in parallel, then said "turn it on". Phase 3 plans depend on each other across waves, so the most that run at once is 3 in Wave 1, then 2 in Wave 2; Waves 3–4 run one plan each. Same-wave plans share no files | ✓ config.json updated |
| Phase 3 branch stacked on the unmerged Phase 2 branch | 2026-10-01: Phase 2 (57 commits) is not merged into main, and the Phase 3 plans live on its branch. The workflow default (fork from origin/main) would have lost both. User chose to stack `gsd/phase-03-…` on `gsd/phase-02-…`, with nothing merged or pushed; merge order later is Phase 2, then Phase 3 | ✓ branch created |
| Fix the Phase 3 human-check defect within 03-07 now, rather than through a gap-closure cycle | 2026-10-02: in the 03-07 hands-on check the user reported the empty-state text clipped top and bottom (step 2). The cause was the word-wrapped QLabel being added with `AlignHCenter`, which sizes it to its minimum height (168×12 px instead of ~82 px tall). The user chose "Fix it now" (a TDD continuation agent) over gap closure, and confirmed steps 3–12 were fine. Their "Reset View does nothing" report was explained, not changed: Reset View restores the full range only after zoom/pan (verified programmatically) | ✓ fixed (9f97ea5 → 602311c); step 2 re-check approved 2026-10-02 |
| Fix Phase 3 review warnings WR-01 + WR-02 before closing; keep WR-03 as designed; leave info items | 2026-10-02: verification passed 12/12. The review found WR-01 (clicking the already-focused row resets zoom/pan) and WR-02 (model updated before the waveform fetch). The user chose "Fix WR-01 + WR-02 first" over fixing everything or completing now. WR-03 (Replace → cancel empties the tab) stays, because the user approved it in step 11 | ✓ fixed (7e96b61, bd742d3); 402 tests; re-verified; Phase 3 closed 2026-10-02 |
| Add an Experiment Protocol Scheduler as the single execution mechanism; no separate Quick Test mode | 2026-10-02: user requirement. A quick test is just a short schedule. One Schedule Executor, one validation/safety/recording pipeline. Terminology: Perturbation Library / Profile / Configuration (one selection across all variables) / Schedule Step (configuration + duration) / Experiment Schedule (protocol, an ordered list of steps) | ✓ Accepted; roadmap updated (Phase 3.1 inserted, Phases 4–5 re-scoped, SCHED-01..07 + PERT-07 added) |
| New top-level Schedule tab between Perturbations and Live Monitor; manual step editing only | 2026-10-02: Add / Delete / Duplicate / Move Up / Move Down / edit duration / edit profile per variable. Variable columns and profile choices come only from library metadata. No randomization, blocks, repeats or trial generation yet | ✓ Accepted |
| Step duration vs. waveform length: play the waveform once, zero-pad when the step is longer, truncate when the step is shorter | 2026-10-02: user chose option (c) over requiring durations to match the library, zero-pad with shorter steps rejected, or looping | ✓ Decided |
| Step-boundary discontinuities (ramps, blending, warnings) are out of scope | 2026-10-02: keep out of scope until user feedback; jumps between steps are allowed as-is | — Deferred |
| Perturbations tab becomes purely a library browser/previewer; the Schedule is the only thing that executes | 2026-10-02: user choice, so there is one execution path. Its selections are for preview only and never feed execution | ✓ Decided |
| No schedule save/load files: schedules are built on the spot in the Schedule tab, per session | 2026-10-02: user choice. Persisting protocols (e.g. YAML) is out of scope | — Out of scope |
| Schedule is invalidated, not reset, when the library changes | 2026-10-02 (proposal accepted with the scheduler plan): steps are kept and unresolved profile references are flagged with step/variable-specific issues, never silently set to None. This differs from the Perturbations tab, which resets to None (D-09) | ✓ Accepted |
| Keep the scheduler as Phase 3.1 (no renumbering); generate its CONTEXT.md from the scheduler spec | 2026-10-02: offered renumbering to Phase 4; the user ran `/gsd:plan-phase 03.1` instead, keeping 3.1. For CONTEXT, the user chose "Use the scheduler spec" (PRD express path) over discuss-phase | ✓ 03.1-CONTEXT.md |
| Research Phase 3.1 first and produce its UI-SPEC inline (as in Phase 3) | 2026-10-02: user chose "Research first" and "Yes, inline" for the UI design contract (the `/gsd:ui-phase` command is not installed for Claude Code) | ✓ 03.1-RESEARCH.md (22a808c), 03.1-UI-SPEC.md approved (88fd12d) |
| Schedule tab UI details (S-01..S-05) | 2026-10-02: the user answered the UI researcher's open questions. New step = library waveform duration; Delete Step without confirmation; a step referencing a removed variable is flagged only (no extra column); Add Step gets the accent fill; **no** preview-only note on the Perturbations tab (only empty-state and tooltip copy change) | ✓ Recorded in 03.1-UI-SPEC.md |
| Schedule table built as QTableView + model + one delegate with always-visible persistent editors | 2026-10-02 (Claude's discretion per 03.1-CONTEXT, following the UI checker's recommendation): keeps the UI-SPEC's always-visible editors while the Qt-free model stays the single source of truth; duration uses QLineEdit, never a spin box (no silent rounding) | ✓ Recorded in 03.1-UI-SPEC.md |
| Fix Phase 3.1 plan-checker warnings with orchestrator edits, not a full Opus replan | 2026-10-02: checker round 1 found 0 blockers and 4 warnings (an overflow crash for huge durations, an over-broad `round(` ban, a thin profile-removal manual check, focus-test flakiness), all mechanical text fixes; 2 info notes folded in afterwards | ✓ 258df62; round 2 PASSED (0/0) |
| Phase 3.1 branch stacked on the unmerged Phase 3 branch | 2026-10-02: the same reasoning as the Phase 3 stacking decision (forking from origin/main would lose Phases 2–3 and the 3.1 plans), and the user ran `/gsd:execute-phase 03.1` after being told the branch would be stacked. Merge order later is Phase 2, then 3, then 3.1 | ✓ branch created |
| Add a Trial level to the Experiment Schedule (SCHED-08 in 3.1, SCHED-09 in Phase 5) | 2026-10-02, decided at the 03.1-07 human checkpoint (03.1-CONTEXT D-21..D-26, 03.1-HUMAN-UAT). Model: a Trial is an ordered list of Schedule Steps plus a per-trial rest time, run and recorded as one unit; the Experiment Schedule becomes an ordered list of Trials. UI: collapsible trial sections, with Add/Delete/Duplicate/Move Trial and rest editing. Validation: per trial (rest is finite, ≥ 0 and a whole number of samples, never rounded). Execution (Phase 5): arm before every trial; the rest countdown runs, then the trial auto-starts; one recording per trial. Still banned: randomization, blocks and repeats | ◆ Gap closure plans 03.1-08..14 executing |
| Add a Signal Generator as Phase 3.2 (after 3.1, before Phase 4) | 2026-10-05: user request, so quick perturbations need no hand-made CSV. The user chose to insert it before Phase 4 rather than append it as Phase 6 | ✓ Roadmap updated; 03.2-CONTEXT.md |
| The generator creates a new library ZIP (Phase 2 format) and loads it through the normal validator. It never adds profiles to the loaded library in memory | 2026-10-05: user correction ("we are creating the new csv file which can be used as a new library"). Generated and hand-made libraries are trusted identically. "Add to Schedule" became Save & Load, then the Schedule as usual | ✓ 03.2 D-01..D-04 |
| Signal behavior follows generateSignal.m (primary) and MVS_SignalGenerator.m (legacy), kept in docs/reference/matlab/ | 2026-10-05: user-provided references. Overrides: MATLAB time axis t = dt..duration kept; amplitude per signal as peak/RMS; periodic Square (amplitude/frequency/duty/offset); off-bin MVS frequencies rejected; optional seeds; SciPy added for Butterworth/filtfilt; syncMS included | ✓ 03.2 D-12..D-20 |
| Phase 4 design decisions delegated to Claude, following the existing code | 2026-10-07: the user said "you do it corresponding to the current structure". Outcome: each Trial compiles to its own TrialPlan, the whole schedule compiles all or nothing, and rest is metadata only. Arrays are read-only copies in manifest order. A zero from None or padding outside the declared limits is rejected. The compiler is backend-only, with no UI or BackendInterface change | ✓ 04-CONTEXT D-01..D-13 |
| Phase 5 run model: ARM lives on the Schedule tab run strip; Disarm returns to READY; compile at every ARM; ABORT ends the current trial only; ABORTED/ERROR latch until Acknowledge; real-time mock with an injectable clock; in-memory recordings only | 2026-10-09: the user picked the Arm/run options one at a time, then said "auto run the discuss phase as the recommandation for all the choices" for the rest. This answers the ABORT-across-trials question that 3.1 D-25 left open | ✓ 05-CONTEXT D-01..D-19 |
| Phase 4 branch stacked on the unmerged Phase 3.2 branch | 2026-10-07: main is 242 commits behind and lacks Phases 2–3.2, so forking from origin/main would lose `schedule.py` and the library code. The user chose a new branch off the current HEAD | ✓ gsd/phase-04-schedule-compilation-prepared-execution-plan |
| D-20: a library change while ABORTED/ERROR is allowed, resets the session and keeps the latch; Acknowledge then goes to READY with a valid library and to IDLE without one | 2026-10-09: reconciles D-02 (library changes reset the session) with D-15 (ABORTED/ERROR latch until Acknowledge), so a latched fault is never cleared as a side effect of loading a library | ✓ Implemented in Phase 5 (05-04 controller, 05-07 run strip) |
| D-22: Reset Session is allowed only in READY and COMPLETE, and always asks first ("Reset session?", Keep Session is the default) | 2026-10-09: ABORTED/ERROR must be acknowledged before the session can be cleared, and wiping the session record is never a one-click accident | ✓ Implemented in Phase 5 (05-04 controller, 05-07 dialog) |
| D-24: every draft-mutating Generator control and the Setup library controls are disabled while ARMED/RUNNING; only a real library change (Setup load/replace/clear, Generator Save & Load) resets the session, a Generator draft publish does not | 2026-10-09 (UI-check follow-up): the Generator publishes on every edit and would otherwise hit the backend lock mid-trial; the lock is driven only by `RunControls.can_change_library` | ✓ Implemented in Phase 5 (05-02 backend guard, 05-05 UI lock) |
| D-24 clarification: emptying the library from the Generator (New Library, or Delete Variable on the last variable) is a real library change and resets the session, like Setup Replace | 2026-10-09: user-confirmed. Both paths reach `backend.clear_library()` through `MainWindow._on_working_library_changed` when the draft has no variables; a draft publish that keeps at least one variable never resets the session | ✓ Implemented in Phase 5 (05-05) |
| D-08 hold: COMPLETE (including "All trials complete") persists until the next arm or a session reset, so a Generator draft publish leaves COMPLETE and its record unchanged | 2026-10-09: user-confirmed decision. The completed trial's summary stays on screen while the researcher keeps editing profiles | ✓ Implemented in Phase 5 (05-02 backend, 05-05 window test) |
| D-21: known limitation — session progress is keyed by trial index, so reordering or deleting trials between runs can make an index refer to a different trial | 2026-10-09: the user accepted this for this milestone; Arm still validates that the index exists. Listed in the Phase 5 summary | ✓ Accepted as a known limitation in Phase 5 (05-04 session, recorded in 05-08) |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd:complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-10-07 after Phase 4 completion*
