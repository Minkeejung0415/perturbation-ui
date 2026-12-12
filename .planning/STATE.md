---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: milestone
status: executing
stopped_at: Phase 07.1 plans 01-18 complete; plan 19 attended hardware checkpoint pending
last_updated: "2026-12-10T07:37:18.4300348Z"
last_activity: 2026-12-11 -- Phase 07.1 stand-in bringup passed (batch 2); plans 17-18 complete
progress:
  total_phases: 10
  completed_phases: 6
  total_plans: 111
  completed_plans: 88
  percent: 60
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-09-24)

**Core value:** A researcher can independently select, preview, and trust the exact perturbation waveform assigned to every experimental variable, before it is ever applied to hardware.
**Current focus:** Phase 07.1 attended hardware session (plan 19)

## Current Position

Phase: 07.1
Plan: 19
Status: Awaiting attended real-robot checkpoint (plan 19, human)
Last activity: 2026-12-11 -- Phase 07.1 stand-in bringup passed (batch 2); plans 17-18 complete

## Roadmap Status

| # | Phase | Status | Plans | Progress |
|---|-------|--------|-------|----------|
| 1 | Desktop Shell & Persistent Status Bar | ◐ In progress | 3/4 | 75% |
| 2 | Setup Tab — Library Loading & Validation | ○ Not started | 0/? | 0% |
| 3 | Perturbation Selection, Extraction & Preview | ○ Not started | 0/? | 0% |
| 4 | Perturbation Buffer Preparation | ○ Not started | 0/? | 0% |
| 5 | Experiment State Machine & Software Safety Gating | ○ Not started | 0/? | 0% |

## Performance Metrics

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| Phase 01 P01 | 35min | 3 tasks | 17 files |
| Phase 01 P02 | 20min | 2 tasks | 7 files |
| Phase 01 P03 | 20min | 3 tasks | 3 files |
| Phase 02 P01 | 3min | 3 tasks | 11 files |
| Phase 02 P02 | 5min | 3 tasks | 8 files |
| Phase 02 P03 | 6min | 2 tasks | 2 files |
| Phase 02 P04 | 12min | 2 tasks | 2 files |
| Phase 02 P05 | 4min | 2 tasks | 2 files |
| Phase 02 P06 | 8min | 2 tasks | 4 files |
| Phase 03.1 P04 | short | 2 tasks | 2 files |
| Phase 03.1 P03 | short | 3 tasks | 2 files |
| Phase 03.1 P05 | 9 min | 3 tasks | 2 files |
| Phase 03.1 P06 | 6 min | 2 tasks | 3 files |
| Phase 05 P01 | 25min | 3 tasks | 11 files |
| Phase 05 P02 | 15min | 2 tasks | 5 files |
| Phase 05 P03 | 10min | 3 tasks | 7 files |
| Phase 05 P04 | 15min | 2 tasks | 6 files |
| Phase 05 P05 | 10min | 1 tasks | 4 files |
| Phase 05 P06 | 25min | 2 tasks | 4 files |
| Phase 05 P07 | 9min | 3 tasks | 8 files |

## Decisions

- Package legitimacy checkpoint (PySide6, pyqtgraph, pytest, pytest-qt) approved by human before installation.
- BackendInterface as a `@runtime_checkable typing.Protocol`, constructor-injected into widgets; `main.py` is the sole composition root permitted to import `MockBackend`.
- Status banner is a sibling of the QTabWidget in the central layout (never a child), keeping ABORT structurally unhideable by tab navigation.
- [Phase 01]: Five-tab TAB_SPECS registry completed; all tab modules follow the same apply_placeholder() pattern as SetupTab, no duplicated label-construction code
- [Phase 01]: Added bannerSeparator QFrame (HLine) between the status banner and tab workspace, and enabled QTabWidget.setDocumentMode(True), so the safety strip visually reads as a distinct strip
- [Phase 01]: StatusBanner Task 1/Task 2 commits kept separate so each task's own test file passes standalone at the exact count the plan's acceptance criteria specify (6 then 10).
- [Phase 01]: Added a permanent AST-based architecture guard (tests/test_architecture.py) that fails the build on any ROS2 or concrete-backend import into UI code, enforcing UISH-03 mechanically for all future phases.
- [Phase 02-01]: Walking-slice library parsers turn every malformed input into inline ValidationIssues (no exceptions); precise rule messages deferred to 02-03/02-04/02-05 placeholder sections
- [Phase 02-01]: LoadedLibrary.waveforms is a MappingProxyType of read-only float64 arrays; LibraryLoadResult carries only ok/issues/metadata
- [Phase 02]: 02-02: SetupTab subclasses QScrollArea; Load button text escaped as 'Load && Validate' so Qt shows a literal '&'
- [Phase 02]: 02-02: MockBackend drops any retained library on an INVALID load (LIB-08); unexpected exceptions show the D-11 modal with chip INVALID
- [Phase 02]: Misnamed-manifest hint matches manifest.yaml and manifest.yml case-insensitively, only among direct children of the candidate location
- [Phase 02]: Symlink check applies S_ISLNK(external_attr >> 16) regardless of create_system
- [Phase 02]: 02-04: variables in a duplicate name/file pair are all excluded from spec.variables; case-mismatched file refs count their near-miss member as declared (no duplicate unreferenced-CSV issue)
- [Phase 02]: 02-05: CSV cells containing '_' or any non-ASCII character are non-numeric (float() would silently accept them)
- [Phase 02]: 02-05: Declared min/max checked in a separate pass over fully finite columns only; undeclared bounds never checked or inferred from units
- [Phase 02]: 02-06: Reload / Validate Again shows only while VALID; Replace Library confirmation defaults to Keep Current Library; AST guard bans extraction/temp dirs/non-strict YAML under backend/library
- [Phase 03.1]: 03.1-04: every Schedule feedback label is built via _plain_label (PlainText); FEEDBACK_STYLESHEET is composed into the tab by 03.1-05
- [Phase 03.1]: 03.1-03: ScheduleTableModel is a live view over ScheduleEditor; structural ops reset only after a successful editor call; delete_step returns the same index clamped to the last step
- [Phase 03.1]: 03.1-03: one ScheduleDelegate with persistent editors (QLineEdit duration, QComboBox committing on activated); variable columns share remaining width with a 136px floor
- [Phase 03.1]: Plan 03.1-05: ScheduleTab reuses one ScheduleEditor for its lifetime; library changes re-validate, never reset (D-14)
- [Phase 03.1]: Plan 03.1-05: every Schedule toolbar action requires a valid library and no lock; an editor injected already locked is presented locked
- [Phase 03.1]: Plan 03.1-06: one Setup library_changed signal drives both Perturbations (reset, D-09) and Schedule (re-validate, never reset, D-14); six tabs in D-06 order
- [Phase 03.1]: 03.1-07 human checkpoint: Schedule becomes an ordered list of Trials (collapsible sections, each with the existing step table and a per-trial rest time); folded into 03.1 as gap closure (SCHED-08, D-21..D-26)
- [Phase 03.2]: 03.2-11 human review: Generator and Setup share one in-memory session library (no separate draft, no second Replace confirmation after Save & Load); editing a selected variable name starts a new variable
- [Phase 03.1]: 03.1-14 human verification approved 2026-10-13; trial-level UAT gap resolved, phase complete
- [Phase 03.1]: Execution recorded for Phase 4/5 (SCHED-09): arm before every trial, then the trial's rest countdown, then auto-start; one recording per trial
- [Phase 05]: 05-01: ExperimentController is the only caller of ExperimentStateMachine.transition; RUNNING only via the executor rest-deadline tick while ARMED (no start/force API)
- [Phase 05]: 05-01: arm_trial gates state, library, trial count, index (default next incomplete), then a full compile; refusals change nothing
- [Phase 05]: 05-01: on_library_changed(reset_session=False) with a library keeps COMPLETE and its record; reset_session=True drops the session and sets library_reset_notice only if attempts existed
- [Phase 05]: 05-02: MockBackend guards every library mutation with LibraryLockedError before touching the library (read through get_experiment_state); load/clear reset the session, set_working_library (draft publish) does not
- [Phase 05]: 05-02: BackendInterface has no start method; advance() is a status poll for real backends, never a real-time loop
- [Phase 05]: 05-03: ScheduleTab.refresh_run_state calls set_locked only when the lock changes (the model emits changed on every set_locked, which would clear an arm refusal)
- [Phase 05]: 05-03: Arm refusals without compile issues show 'Trial {n} was not armed' with a reason-specific detail (no_trials / bad_index / other state)
- [Phase 05]: 05-03: RunController (MainWindow-owned) is the only run QTimer; the strip owns no clock and Arm takes focus before the schedule snapshot so pending cell edits commit first
- [Phase 05]: 05-04: every trial end (COMPLETE, ABORTED, ERROR) goes through one stop-and-record path that zeroes the executor output before recording; a plan/library mismatch at start records ERROR with started_at None and 0 samples
- [Phase 05]: 05-04: inject_fault and commanded_output are MockBackend-only test hooks, absent from BackendInterface and AST-guarded out of UI code
- [Phase 05]: 05-05: Library lock is driven only by RunControls.can_change_library; Setup and Generator disable controls, handlers return early, and MainWindow drops publishes while locked
- [Phase 05]: 05-05: Run-locked note copy and Generator note placement follow the UI-SPEC; the lock tooltip is one constant in setup_tab.py
- [Phase 05]: 05-06: Run presentation is display-only and change-only: the tab re-presents markers only on a step or state change, the model emits only for a changed pair, and markers are matched against the open trial on read
- [Phase 05]: 05-06: The armed trial is expanded and revealed once from ScheduleRunStrip.armed; an extra stylesheet rule keeps the 3px expanded border on a running header, and the delegate keeps the playing cell's inverse fill when selected
- [Phase 05]: 05-07: The run strip applies enable states disable-first so the Qt focus hand-off from a newly disabled control never lands on Acknowledge (T-05-31)
- [Phase 05]: 05-07: The abort e2e schedule uses force_x profile B because profile A is all zeros in the sample library
- [Quick 20261013]: Supersedes D-14: a loaded/replaced/cleared library starts an empty schedule; Generator edits keep it unless variable names change; a locked schedule is never cleared. The issue panel scrolls with the trials.

### Quick Tasks Completed

MVS preset follow-up (2026-10-14): added explicit linear/log frequency-list helpers under `.planning/quick/261014-iye-add-mvs-linear-and-logarithmic-frequency/`. User request supersedes the Phase 03.2 deferral for these two presets only. Focused verification: 91 passed; final defaults/form rerun: 33 passed. Uncommitted alongside existing work.

| # | Description | Date | Commit | Status | Directory |
| --- | ------------- | ------ | -------- | -------- | ----------- |
| 1 | schedule-reset-on-library-change · Reset schedule on library change; issue panel scrolls with trials | 2026-10-13 | — | — | — |
| 2 | schedule-page-scroll · Run strip, toolbar and notes scroll with the trials; strip moves to the empty page without a library | 2026-10-13 | — | — | — |
| 261127-f3r | Parameters tab (first tab): Fixed/Before lock levels, ros__parameters YAML persisted by backend, staged Update + unapplied warning, error panel, custom params | 2026-11-27 | e1c72f8 | Verified (targeted 144 passed; full suite 2 pre-existing failures) — mock_backend.py edits left uncommitted with user's WIP | [261127-f3r-add-parameters-tab-with-staged-update-an](./quick/261127-f3r-add-parameters-tab-with-staged-update-an/) |
| 261127-g1j | Pendulum mass default 0 (use measured); Parameters schema trimmed to RISER-supported entries (others commented out, kept) | 2026-11-27 | (this commit) | Verified (162 focused passed; full suite 2 pre-existing failures) | [261127-g1j-default-inverted-pendulum-mass-to-0-use-](./quick/261127-g1j-default-inverted-pendulum-mass-to-0-use-/) |
| 20261206 | RISER recorder marker delivery and UI warnings | 2026-12-06 | 0bcfeb7 | Verified in pytest, live ROS, and a filmed two-trial Gazebo run | [Recorder marker delivery](./quick/20261206-riser-recorder-marker-delivery/) |
| 20261207 | RISER soft angle tooltips and controller label | 2026-12-07 | (this commit) | 122 focused tests passed | [RISER UI wording](./quick/20261207-riser-angle-tooltips-controller-label/) |
| 261209-2dx | Retarget RISER adapter to dev backend a6e1541 (return_to_home, real readiness, launch docs) | 2026-12-09 | 90297fe | Verified: riser/architecture tests; Gazebo UI run 09 | [261209-2dx](./quick/261209-2dx-retarget-riser-adapter-to-dev-backend-a6/) |
| fast | Sweep launch process group after the leader exits (orphaned gz sim) | 2026-12-09 | 2be9df5 | Unit tests; Gazebo UI run 09 | — |
| 261209-37m | Retarget RISER controller and bag-topic names to a6e1541 (g5_plot) | 2026-12-09 | cfb8e9e | 388 passed, 6 skipped; Gazebo UI run 09 PASS | [261209-37m](./quick/261209-37m-retarget-riser-controller-names-a6e1541/) |
| fast | RISER tab pendulum labels HOLDING / RETURN_TO_HOME | 2026-12-09 | 483c578 | Riser tests pass | — |
| fast | README rewrite for future repo users; real riserms tested by user up to attaching to the robot ROS backend | 2026-12-11 | 36b8c34 | Cited paths checked | — |

## Session

**Last session:** 2026-12-10T07:37:18.4588054Z
**Stopped at:** Phase 07.1 plan 19 (attended hardware checkpoint)
**Resume file:** .planning/phases/07.1-ui-driven-riser-robot-connection-connect-to-riserms-over-ssh/07.1-19-PLAN.md

## Notes

- GSD required agents (gsd-project-researcher, gsd-research-synthesizer, gsd-roadmapper) were not installed at project init time, so domain research (Steps 6-7) was skipped and this roadmap was generated inline instead of via the roadmapper agent. Run `npx get-shit-done-cc@latest --global` to install agents before planning phases if richer per-phase research is wanted.
- This roadmap covers only the v1 (mock-data, no-hardware) milestone. ROS 2/ros2_control integration and live hardware are deferred — see "Deferred (v2)" in ROADMAP.md.

---
*State initialized: 2026-09-24*

## Accumulated Context

### Roadmap Evolution

- Phase 03.1 inserted after Phase 3: Experiment Schedule & Schedule Tab (scheduler is the single execution mechanism; no Quick Test mode)
- Phase 4 edited: re-scoped around the Experiment Schedule (goal, requirements, success criteria)
- Phase 5 edited: re-scoped around the Experiment Schedule (goal, requirements, success criteria)
- Phase 3.2 inserted after Phase 3: Signal Generator: generate Sine/SVS/MVS/Square waveforms in-app and add them to the schedule for quick tests without authoring a CSV library
- Phase 6 added: RISER Gazebo backend: run full experiment through the UI against unmodified riser-control-main in WSL
- Phase 7 added: RISER dev backend alignment — retarget to riser-control-development (real robot + Gazebo via one interface, pendulum state machine, abort = return_to_vertical, hardware-state monitor)
- Phase 07.1 inserted after Phase 7: UI-driven RISER robot connection (SSH, remote bringup, attach) - user request 2026-12-09 (URGENT)
