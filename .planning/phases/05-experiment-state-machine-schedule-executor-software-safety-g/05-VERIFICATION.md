---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
verified: 2026-10-13T22:40:00Z
status: passed
score: 13/13 must-haves verified (5 roadmap success criteria + 8 requirements)
overrides_applied: 0
requirements: [STATE-01, STATE-02, STATE-03, STATE-04, STATE-05, STATE-06, SCHED-07, SCHED-09]
human_verification_completed:
  - source: 05-08 Task 2 (blocking human-verify checkpoint, scripts/human_check_phase5.py, 11-step checklist)
    result: "approved"
    date: 2026-10-13
    covers: "All Manual-Only Verifications in 05-VALIDATION.md (state colours, countdown, running trial/step highlight, ABORT from another tab, ERROR with reason, Disarm, Acknowledge, Reset Session, library lock)"
---

# Phase 5: Experiment State Machine, Schedule Executor & Software Safety Gating — Verification Report

**Phase Goal:** A functional mock experiment workflow exercises the entire state machine — IDLE → READY → ARMED → RUNNING → COMPLETE, plus ABORTED and ERROR — driven by one mock Schedule Executor (no real hardware/ROS 2; RUNNING is simulated, e.g. on a timer) that runs the Phase 4 execution plan step by step. The same executor handles a 1-step quick check and a 50-step protocol. Software safety gates are enforced even though physical hardware safety is deferred.
**Verified:** 2026-10-13T22:40:00Z
**Status:** passed
**Re-verification:** No (initial verification)
**Mode note:** ROADMAP marks the phase `mvp`, but the goal is outcome-shaped, not a user story (every 05-0N-PLAN.md says the same: "outcome-shaped, so no user story is invented"). This is the same as Phase 4. The phase was verified goal-backward against the 5 roadmap success criteria and the 8 requirements.

## Evidence summary

- `python -m pytest -q` exits 0. `pyproject.toml` has `addopts = "-q"`, so the doubled quiet flag hides the summary line. Rerun with `-o addopts="" -q`: **1315 passed in 31.61s**.
- Phase 5 test files only (17 files: state, executor, session, workflow, controller, mock backend run, architecture, UI flow, abort flow, library lock, run strip ×3, presentation, run controller, banner, human-check script): **377 passed in 13.74s**.
- An independent headless spot-check, run by the verifier through the `BackendInterface` Protocol on a fresh `MockBackend` with an injected clock, confirmed every safety rule (results below).
- Human checkpoint (05-08 Task 2) approved by the user on 2026-10-13 and recorded in 05-08-SUMMARY.md.

## Goal Achievement

### Observable Truths (roadmap success criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | The app starts in IDLE; an invalid or not-yet-loaded library keeps it at IDLE/ERROR and can never reach READY; a valid library moves it to READY | ✓ VERIFIED | `ExperimentStateMachine.__init__` sets IDLE (`state.py:60`). `MockBackend.load_library` sets `_library = None` before loading and keeps the result only if `result.ok`, inside a `finally` that calls `on_library_changed`, so a loader exception still leaves IDLE (`mock_backend.py:77-87`). `on_library_changed` targets READY only when `_get_library()` is not None (`controller.py:125-129`). Tests: `test_invalid_library_stays_idle`, `test_invalid_library_after_valid_returns_to_idle`, `test_loader_exception_leaves_idle`, `test_library_gate_idle_ready`. Spot-check: invalid ZIP → `IDLE`; valid ZIP → `READY`. |
| 2 | From READY, ARM is possible only with the compiled plan of a VALID schedule; there is no path to RUNNING that skips ARMED | ✓ VERIFIED | `arm_trial` calls `compile_schedule` for the whole schedule before any transition and returns its issues without a state change when `not result.ok` (`controller.py:163-165`). `TRANSITIONS` admits RUNNING only from ARMED (`state.py:32-42`). The controller has no start, force or set-state API, and RUNNING is entered only on `TickEvent.STARTED` (`controller.py:196-202`). Tests: the 49-pair `test_edge` matrix, `test_exactly_sixteen_edges`, `test_no_start_api`, `test_controller_has_no_start_api`, `test_rest_zero_passes_through_armed`, `test_arm_refusals_change_nothing`, `test_arm_refused_shows_compile_issues`, `test_no_start_control`. Spot-check: an invalid schedule returns `ok=False` with 1 issue and the state stays `READY`; no `*start*` attribute exists on the backend. |
| 3 | Once RUNNING, the schedule and the armed plan are locked and mid-run schedule edits are blocked | ✓ VERIFIED | `compute_run_controls` sets `schedule_locked = state in {ARMED, RUNNING}` (`dto.py:77`). `ScheduleTab.refresh_run_state` applies it through `set_locked`, so the model blocks every edit (`ScheduleEditor._apply` raises `ScheduleLockedError`, `schedule.py:235-237`). The armed `TrialPlan` is held by the executor, and Phase 4 made it immutable (frozen dataclasses, read-only arrays). Library mutations are refused before `_library` is touched (`mock_backend.py:72-75`), and the Setup and Generator controls are disabled. Tests: `test_lock_blocks_model_edits_while_running`, `test_schedule_locked_only_while_active`, `test_library_mutations_refused_while_active` (3 mutators × ARMED/RUNNING), `test_library_run_lock.py` (12 tests). Spot-check: in RUNNING, `load_library` raises `LibraryLockedError` and `schedule_locked=True`. |
| 4 | ABORT is available and works at any point during RUNNING and transitions to ABORTED | ✓ VERIFIED | `abort()` accepts ARMED and RUNNING, stops the executor (output zeroed) before recording, and transitions to ABORTED (`controller.py:218-229`). Completion is never settled first, so ABORT wins past the end. The banner ABORT is enabled from `RunControls.can_abort` and calls `backend.abort()` with no confirmation (`status_banner.py:127-160`). The banner is a sibling of the tab widget (`main_window.py:58-69`). Tests: `test_abort_during_rest`, `_at_first_sample`, `_mid_step`, `_at_last_sample`, `_after_end_without_tick_wins`, `test_abort_illegal_elsewhere`, `test_abort_ends_current_trial_only`, `test_abort_from_setup_tab_while_running`, `test_abort_after_end_without_tick`. Spot-check: ABORT in RUNNING returns True, the state is `ABORTED`, and the commanded output is `{0.0}`. |
| 5 | One mock Schedule Executor runs every step in order and goes to COMPLETE after the last step; ERROR is reachable on failure; the status bar shows the current state live through every transition | ✓ VERIFIED | `ScheduleExecutor` uses an injected clock, computes `samples_elapsed` from elapsed time, and looks up steps with `bisect_right` (`executor.py`). ERROR is reached through `fault()` (the dev hook), an executor exception (`except Exception` → `_enter_error`), or a plan/library mismatch at start. `RunController` bridges `add_state_listener` to `state_changed`, which drives `StatusBanner.refresh_from_backend`, and the 50 ms QTimer drives `ticked`. Tests: `test_same_pipeline_1_and_50_steps[1/50]`, `test_happy_path_listener_sequence`, `test_fault_in_running_enters_error`, `test_executor_exception_enters_error`, `test_library_mismatch_at_start_enters_error`, `test_error_via_dev_hook`, `test_banner_displays_live_states`, `test_setup_load_updates_banner_without_manual_refresh`. Spot-check: the 1-step and 50-step trials both go ARMED→RUNNING→COMPLETE, step indices go 1..N in order, and `samples_played == sample_count`; `inject_fault` → `ERROR` with the reason recorded. Visual liveness was approved by a human (05-08). |

**Score:** 5/5 success criteria verified.

### Requirements Coverage

| Requirement | Source Plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| STATE-01 | 05-01, 05-08 | Explicit state machine with 7 states | ✓ SATISFIED | `ExperimentState` (str Enum, 7 members), immutable `TRANSITIONS` (16 edges), `IllegalTransitionError` leaves the state unchanged; `test_experiment_state.py` 49-pair matrix |
| STATE-02 | 05-01, 05-03, 05-04, 05-06, 05-07, 05-08 | Full mock workflow incl. ABORTED and ERROR, one mock executor running the Phase 4 plan step by step | ✓ SATISFIED | Truths 4 and 5; `test_tracer_two_trials_to_all_complete`, `test_abort_flow.py`; human-approved |
| STATE-03 | 05-02, 05-04, 05-05, 05-08 | Invalid or absent library can never reach READY | ✓ SATISFIED | Truth 1; `acknowledge()` without a library → IDLE (`test_acknowledge_to_idle_without_library`) |
| STATE-04 | 05-01, 05-03, 05-08 | No path to RUNNING that skips ARMED | ✓ SATISFIED | Truth 2; `advance()` outside ARMED/RUNNING is a no-op (`test_advance_outside_armed_running_is_noop`) |
| STATE-05 | 05-02, 05-03, 05-05, 05-08 | Schedule and armed plan locked while RUNNING | ✓ SATISFIED | Truth 3 |
| STATE-06 | 05-04, 05-07, 05-08 | ABORT available and works at any point while RUNNING → ABORTED | ✓ SATISFIED | Truth 4 |
| SCHED-07 | 05-01, 05-03, 05-08 | One executor for a 1-step quick check and a 50-step protocol | ✓ SATISFIED | Both go through `arm_trial` → `compile_schedule` → `ScheduleExecutor`; `test_same_pipeline_1_and_50_steps`, `test_quick_check_one_step_rest_zero` |
| SCHED-09 | 05-01, 05-02, 05-03, 05-06, 05-07, 05-08 | Arm before every trial; rest countdown; auto start; one recording per trial; banner trial number | ✓ SATISFIED | `TrialRecord` per attempt (`_stop_and_record`); `trial_number` only while ARMED/RUNNING; `test_rest_countdown_then_auto_start`, `test_default_targets_next_incomplete_and_redo_is_new_attempt`, `test_trial_number_only_while_armed_or_running`, run presentation tests |

No orphaned requirements: REQUIREMENTS.md maps exactly STATE-01..06, SCHED-07 and SCHED-09 to Phase 5, and every plan's `requirements` field draws only from that set.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `backend/experiment/state.py` | ExperimentState, TRANSITIONS, machine | ✓ VERIFIED | 74 lines, no Qt or time import; used by the controller, dto, interface and widgets (enum only) |
| `backend/experiment/executor.py` | Clock-injected executor, `samples_elapsed`, `bisect_right` | ✓ VERIFIED | No `time` import (AST guard `test_experiment_engine_is_clock_injected_and_io_free`) |
| `backend/experiment/session.py` | Outcome, TrialRecord, Session | ✓ VERIFIED | Used by the controller and run strip |
| `backend/experiment/dto.py` | ArmResult, RunControls, RunProgress, `compute_run_controls` | ✓ VERIFIED | Single authority for control enablement; full matrix test |
| `backend/experiment/controller.py` | Library gate, compile-at-arm, intents, fail-safe ERROR | ✓ VERIFIED | Imported in `src` only by `mock_backend.py` (AST guard) |
| `backend/interface.py` | Run contract on the Protocol, no start or fault members | ✓ VERIFIED | `test_protocol_has_intents_but_not_inject_fault` |
| `backend/mock_backend.py` | Guard-first library mutations, delegates, `inject_fault` | ✓ VERIFIED | `_assert_library_change_allowed()` runs before `_library` is modified |
| `widgets/run_controller.py` | QTimer adapter, listener bridge | ✓ VERIFIED | Timer runs only while `timer_needed`; wired in `main_window.py:76-79` |
| `widgets/tabs/schedule_run_strip.py` | Picker, Arm, Disarm, Acknowledge, Reset Session, countdown, progress, latched copy | ✓ VERIFIED | Every enable comes from `get_run_controls()`; there is no Start control |
| `widgets/status_banner.py` | Live ABORT, state tint | ✓ VERIFIED | `can_abort` → enabled; `_on_abort_clicked` → `backend.abort()` |
| `widgets/tabs/setup_tab.py`, `generator_tab.py` | `set_library_locked` and handler guards | ✓ VERIFIED | Driven from `MainWindow._on_run_state_changed` via `can_change_library` |
| `widgets/tabs/schedule_trials.py`, `schedule_table.py` | Run badge, step markers | ✓ VERIFIED | `set_run_trial`, `set_run_markers`; markers update only when the step changes |
| `scripts/human_check_phase5.py` | Manual launcher with timed fault | ✓ VERIFIED | Lives outside `src/`; `inject_fault` is only called while RUNNING |

### Key Link Verification

| From | To | Via | Status |
|------|----|-----|--------|
| `controller.arm_trial` | `compile_schedule` | Called on every arm, before any transition | ✓ WIRED (`controller.py:163`) |
| `controller` | `ExperimentStateMachine.transition` | Only mutator | ✓ WIRED |
| `controller.abort` | `ScheduleExecutor.stop` | Stop (zero output) → record → transition | ✓ WIRED (`_stop_and_record`) |
| `controller.advance` | `_enter_error` | `except Exception` fail-safe | ✓ WIRED (`controller.py:185-192`) |
| `mock_backend` | `on_library_changed(reset_session=...)` | After every library mutation | ✓ WIRED |
| `RunController` | `add_state_listener` / `advance()` | Listener → `state_changed`; QTimer → `tick()` | ✓ WIRED |
| `MainWindow` | Banner and ScheduleTab refresh | `run_controller.state_changed/ticked.connect` | ✓ WIRED (`main_window.py:77-78`) |
| Run strip Arm | `backend.arm_trial` | Arm button with the editor snapshot | ✓ WIRED (`schedule_run_strip.py:772`) |
| Banner ABORT | `backend.abort()` | `_on_abort_clicked` | ✓ WIRED |
| Run strip Reset | `confirm_reset_session` → `backend.reset_session` | Module-level helper | ✓ WIRED |
| `MainWindow._on_run_state_changed` | `set_library_locked` (Setup and Generator) | `not can_change_library` | ✓ WIRED |
| `ScheduleTab.refresh_run_progress` | `set_run_markers` | Only on a step-index change | ✓ WIRED |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| StatusBanner experiment/trial/ABORT | `get_experiment_state`, `get_trial_number`, `get_run_controls` | ExperimentController state machine | Yes (spot-check traced through every state) | ✓ FLOWING |
| Run strip progress/countdown | `get_run_progress()` | Executor elapsed time from the injected clock | Yes (step indices 1..50 observed) | ✓ FLOWING |
| Run strip session line / latched copy | `get_session_records()` | Session `TrialRecord`s added by `_stop_and_record` | Yes (ERROR record carries the reason) | ✓ FLOWING |
| Executor plan | `TrialPlan` | `compile_schedule(schedule, library)` at arm | Yes (`samples_played == sample_count`) | ✓ FLOWING |

### Behavioral Spot-Checks

Run by the verifier through the `BackendInterface` Protocol on a fresh `MockBackend` with an injected clock and the shipped sample library, zipped into a temp directory.

| Behavior | Result | Status |
|----------|--------|--------|
| Starts IDLE; MockBackend satisfies the Protocol | `('start','IDLE')`, `('protocol', True)` | ✓ PASS |
| Invalid library ZIP | `IDLE` | ✓ PASS |
| Arm in IDLE | `ok=False, reason='state'` | ✓ PASS |
| Valid library | `READY` | ✓ PASS |
| Arm an invalid schedule | `ok=False`, 1 issue, still `READY` | ✓ PASS |
| Any public start API | `[]` | ✓ PASS |
| 1-step trial | `['ARMED','RUNNING','COMPLETE']`, steps in order, full samples | ✓ PASS |
| 50-step trial | `['ARMED','RUNNING','COMPLETE']`, steps 1..50 in order, full samples | ✓ PASS |
| Library change while RUNNING | `LibraryLockedError` (refused); `schedule_locked=True`; `can_abort=True` | ✓ PASS |
| ABORT while RUNNING | `True`, `ABORTED`, output `{0.0}` | ✓ PASS |
| Arm while ABORTED (latch) | `False` | ✓ PASS |
| Acknowledge | `READY` | ✓ PASS |
| `inject_fault` while RUNNING | `ERROR`, reason recorded | ✓ PASS |

### Probe Execution

Step 7c: SKIPPED. This phase declares no `probe-*.sh` scripts, and none exist under `scripts/`.

### Quick tasks made during the checkpoint (user-requested and approved): safety-rule check

| Quick task | Change | Safety rules still hold? | Evidence |
|------------|--------|--------------------------|----------|
| `20261013-schedule-reset-on-library-change` (`1973bf5`) | A loaded, replaced or cleared library empties the schedule; a Generator edit keeps it unless variable names change | ✓ Yes. Library changes are refused by the backend and disabled in the UI while ARMED/RUNNING, so the reset cannot happen mid-run. `ScheduleTableModel.set_metadata` and `ScheduleTab.refresh_from_backend` also skip the clear when `editor.locked`. A cleared schedule cannot arm (`ARM_REFUSED_NO_TRIALS`), and an invalid library still keeps IDLE. | `schedule_table.py:440-454`, `schedule_tab.py:492-511`; `test_library_change_never_clears_a_locked_schedule`, `test_working_library_edit_keeps_schedule_unless_variables_change` |
| `20261013-schedule-page-scroll` (`71e5e4f`) | The run strip, trial toolbar, notes, trials and issue panel scroll as one page; without a valid library the strip moves to the empty page | ✓ Yes. ABORT lives in the banner, a sibling of the tabs, so scrolling the strip out of view never hides it (the user accepted this trade-off). D-23 holds: the strip is on the empty page without a library, so Acknowledge stays reachable. Strip enablement still comes only from `RunControls`. | `schedule_tab.py:513-521`; `test_strip_scrolls_with_schedule_and_stays_on_empty_page`, `test_strip_precedes_schedule_in_tab_order` |

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| (phase-modified files) | — | No TBD/FIXME/XXX/TODO/HACK markers | — | None |
| `status_banner.py`, `setup_tab.py`, `generator_tab.py` | various | `*_PLACEHOLDER` constants | ℹ️ Info | UI placeholder text (input hints, the "—" trial value); not stubs |
| `widgets/tabs/placeholder.py` | 1 | "not yet implemented" helper | ℹ️ Info | Used only for the Live Monitor, Safety and Results tabs, which are deferred to v2 (MON-*, SAFE-*, RES-*) and are outside Phase 5 scope |
| `controller.py` | 185, 352 | `except Exception` | ℹ️ Info | Intentional fail-safe (ends in a latched, zeroed ERROR) and listener isolation; KeyboardInterrupt and SystemExit still propagate (`test_keyboard_interrupt_is_not_swallowed`) |

### Human Verification

All Manual-Only Verifications in 05-VALIDATION.md were covered by the 05-08 Task 2 blocking checkpoint: `scripts/human_check_phase5.py`, the 11-step checklist, and `--fault-after` for ERROR. The user replied **"approved"** on 2026-10-13 (recorded in 05-08-SUMMARY.md). No human items remain.

### Known accepted limitation

- **D-21:** session progress is keyed by trial index, so reordering or deleting trials between runs can re-point an index at a different trial. The user accepted this, and it is recorded in PROJECT.md Key Decisions and 05-08-SUMMARY.md. Arm still validates that the index exists (`ARM_REFUSED_BAD_INDEX`).

### Advisory (non-blocking)

- `05-VALIDATION.md` frontmatter still reads `status: planned`, `wave_0_complete: false`, `Approval: pending`, and every per-task row is "⬜ pending". This is documentation hygiene only; the tests behind every row exist and pass.
- `pyproject.toml` has `addopts = "-q"`, so `python -m pytest -q` runs at `-qq` and prints no "N passed" line. Exit code 0 is the reliable signal; use `-o addopts=""` to see the count.
- The working tree has an untracked `examples/sample_library.zip`, likely a by-product of manual checking. It is not part of the phase deliverables, and the orchestrator may want to remove or ignore it.

### Gaps Summary

None. All 5 roadmap success criteria and all 8 requirements are backed by substantive, wired code, passing tests, and an independent behavioral spot-check, and the human checkpoint is approved. The two user-requested quick tasks keep every Phase 5 safety rule intact: START is impossible before ARMED, configuration cannot change while RUNNING, ABORT is always available while RUNNING, and an invalid library cannot reach READY.

---

_Verified: 2026-10-13T22:40:00Z_
_Verifier: Claude (gsd-verifier)_
