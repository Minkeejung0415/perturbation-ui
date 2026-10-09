---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
plan: 01
subsystem: experiment-engine
tags: [state-machine, executor, session, tdd, qt-free]
requires:
  - Phase 4 compile_schedule / ExecutionPlan / TrialPlan
  - Phase 3.1 ExperimentSchedule / Trial / ScheduleStep
provides:
  - perturbation_ui.backend.experiment (state, executor, session, dto, controller)
  - ExperimentController public API used by 05-02 (Protocol) and 05-03 (UI tracer)
  - conftest fixtures FakeClock, fake_clock, sample_library_zip, sample_library, schedule_factory, run_until
affects:
  - 05-02 (backend Protocol exposes the controller)
  - 05-03 (run strip reads RunControls / RunProgress)
  - 05-04 (start check uses _armed_metadata)
tech-stack:
  added: []
  patterns:
    - "(str, Enum) with __str__ for Python 3.10-compatible string enums"
    - "MappingProxyType transition table as the single authority for legality"
    - "Injected clock; sample index from elapsed time with a 1e-9 floor guard"
key-files:
  created:
    - src/perturbation_ui/backend/experiment/__init__.py
    - src/perturbation_ui/backend/experiment/state.py
    - src/perturbation_ui/backend/experiment/executor.py
    - src/perturbation_ui/backend/experiment/session.py
    - src/perturbation_ui/backend/experiment/dto.py
    - src/perturbation_ui/backend/experiment/controller.py
    - tests/test_experiment_state.py
    - tests/test_executor.py
    - tests/test_session.py
    - tests/test_experiment_workflow.py
  modified:
    - tests/conftest.py
decisions:
  - "05-01: ExperimentController is the only caller of ExperimentStateMachine.transition; RUNNING is reachable only via the executor's rest-deadline tick while ARMED (no start/force API)"
  - "05-01: arm_trial gate order is state, library, trial count, index (default next incomplete), then a full compile; every refusal leaves state, session and listeners untouched"
  - "05-01: on_library_changed(reset_session=False) with a library present keeps COMPLETE and its record (draft publish); reset_session=True drops the session and raises library_reset_notice only if attempts existed"
  - "05-01: conftest run_until compares states as strings so conftest imports nothing from the experiment package"
metrics:
  duration: 25min
  completed: 2026-10-09
  tasks: 3
  files: 11
---

# Phase 5 Plan 01: Experiment Engine Tracer Summary

Qt-free `backend/experiment/` package: a 7-state / 16-edge state machine, a clock-injected executor that derives the sample index from elapsed time, per-attempt session records, run DTOs, and an `ExperimentController` that compiles the whole schedule at arm, counts down rest, starts by itself and completes with one `TrialRecord` — proven end to end on the shipped sample library with a fake clock for 1-step and 50-step trials.

## What was built

- `state.py`: `ExperimentState` (`str, Enum`, `__str__` returns the value), immutable `TRANSITIONS` (`MappingProxyType`, 16 edges), `ACTIVE_STATES`, `LATCHED_STATES`, `IllegalTransitionError("{src} -> {dst} is not allowed")`, `ExperimentStateMachine` with read-only `state`, `can`, `transition`.
- `executor.py`: `samples_elapsed` (`min(total, max(0, int(elapsed * rate + 1e-9)))`), `TickEvent`, `ScheduleExecutor(clock)` with `arm`, `tick`, `rest_remaining_s`, `samples_played`, `step_index` (`bisect_right` over step ends precomputed at arm), `elapsed_s`, `completion_time`, `commanded_output`, `stop`. No time/os/pathlib/Qt imports.
- `session.py`: `Outcome`, frozen `TrialRecord` (keeps the `TrialPlan` reference), `next_incomplete_trial`, `Session`.
- `dto.py`: `ARM_REFUSED_*` constants, `ArmResult`, `RunControls`, `RunProgress`, `compute_run_controls` (matches the UI-SPEC per-state matrix).
- `controller.py`: `LibraryLockedError(ValueError)`, `ExperimentController` with `state`, `trial_number`, `records`, `session`, `add_listener` (returns unsubscribe), `library_change_allowed`, `assert_library_change_allowed`, `on_library_changed(reset_session=...)`, `arm_trial`, `advance`, `get_run_progress`, `get_run_controls`, `commanded_output`. Listener errors are logged with `logger.exception`; `BaseException` is never caught.

## TDD Gate Compliance

| Gate | Commit | Evidence |
|------|--------|----------|
| RED | `1028d51` test(05-01): add failing tests for experiment engine tracer | All four new files failed at collection with `ModuleNotFoundError: No module named 'perturbation_ui.backend.experiment'`; the existing suite passed with the conftest additions |
| GREEN (Task 2) | `70d7dae` feat(05-01): add experiment state machine, executor, session and DTOs | state/executor/session tests pass |
| GREEN (Task 3) | `0196df3` feat(05-01): add experiment controller tracer | all 117 new tests pass; full suite 1078 passed |
| REFACTOR | none | No refactor needed; completion recording is already a single helper (`_record_completion`) |

## Verification

- `python -m pytest tests/test_experiment_state.py tests/test_executor.py tests/test_session.py tests/test_experiment_workflow.py -q` — 117 passed
- `python -m pytest -q` — 1078 passed
- Grep acceptance checks: one `compile_schedule(` call in the controller; `class LibraryLockedError(ValueError)` present; no `start`/`start_trial`/`set_state`/`force_state` definitions, no `except BaseException`, no `time`/PySide6 imports anywhere in `backend/experiment/`; `bisect_right` and a single `1e-9` line in `executor.py`; two `__str__` definitions (state, session).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Test files get FakeClock through a fixture, not an import**
- **Found during:** Task 1
- **Issue:** `tests/` is not a package, so `from tests.conftest import FakeClock` is not reliably importable.
- **Fix:** `test_executor.py` defines a local `FakeClock` fixture returning `type(fake_clock)` for tests that need more than one clock.
- **Files modified:** tests/test_executor.py
- **Commit:** 1028d51

**2. [Rule 1 - Acceptance check] `1e-9` appears on exactly one line**
- **Found during:** Task 2
- **Issue:** The explanatory comment also contained `1e-9`, making the grep acceptance check return two lines.
- **Fix:** Comment reworded to "epsilon guard"; the code line is unchanged.
- **Files modified:** src/perturbation_ui/backend/experiment/executor.py
- **Commit:** 70d7dae

### Additions beyond the listed tests

A few small tests were added alongside the listed ones: `test_illegal_message_names_both_states`, `test_tick_without_arm_is_none`, `test_compute_run_controls_without_library`, `test_controller_run_controls_follow_state`, and a `no_library` case in `test_arm_refusals_change_nothing` (READY with the library removed without notification → `ARM_REFUSED_NO_LIBRARY`). They exercise behavior the plan already specifies.

## Known Stubs

None. ABORTED/ERROR outcomes and Disarm/Abort/Acknowledge/Reset Session actions are defined in the DTOs and table but driven by later plans in this phase, as planned.

## Self-Check: PASSED

- All 11 key files exist on disk.
- Commits 1028d51, 70d7dae, 0196df3 exist on the phase branch.
