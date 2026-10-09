---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
plan: 04
subsystem: experiment-engine
tags: [abort, disarm, acknowledge, error, reset-session, safety, tdd]
requires:
  - 05-01 ExperimentController / ScheduleExecutor.stop / Session / TrialRecord
  - 05-02 BackendInterface run contract and MockBackend delegation
provides:
  - ExperimentController.disarm / abort / acknowledge / reset_session / fault
  - Fail-safe advance() (executor exception → latched ERROR) and start-time library identity check
  - BackendInterface members disarm, abort, acknowledge, reset_session
  - MockBackend.inject_fault and MockBackend.commanded_output test hooks (not in the Protocol)
  - StubBackend intent counters and intent_result
affects:
  - 05-07 (banner ABORT and strip buttons call the four Protocol intents)
  - future rclpy adapter (must implement the four intents)
tech-stack:
  added: []
  patterns:
    - "Stop first (zero output) → record → transition → notify, for every trial end"
    - "Intents check legal source states first and return False with no change otherwise"
key-files:
  created:
    - tests/test_experiment_controller.py
  modified:
    - src/perturbation_ui/backend/experiment/controller.py
    - src/perturbation_ui/backend/interface.py
    - src/perturbation_ui/backend/mock_backend.py
    - tests/conftest.py
    - tests/test_architecture.py
decisions:
  - "05-04: every trial end (COMPLETE, ABORTED, ERROR) goes through one _stop_and_record path that stops the executor before recording"
  - "05-04: a plan/library mismatch at start records ERROR with started_at None and 0 samples (the trial never reached RUNNING)"
  - "05-04: advance() fail-safe re-raises when the exception happens after the state already left ARMED/RUNNING, so it never attempts an illegal ERROR transition"
metrics:
  duration: 15min
  completed: 2026-10-09
  tasks: 2
  files: 6
---

# Phase 5 Plan 04: Safe Stopping Engine Summary

The experiment controller can now be stopped safely at any point: Disarm, ABORT (at rest, first sample, mid-step, last sample, or past the end with no tick), ERROR from a fault, an executor exception or a library swap at start, the ABORTED/ERROR latch with Acknowledge, and Reset Session — all reachable through `BackendInterface`, with a MockBackend-only fault hook to demonstrate ERROR.

## What was built

- `controller.py`: `disarm()` (ARMED → READY, no record, D-05); `abort()` (ARMED/RUNNING → ABORTED, never settles completion first, so ABORT wins past the end with samples clamped to the trial length); `acknowledge()` (ABORTED/ERROR → READY with a library, IDLE without); `reset_session()` (READY/COMPLETE with attempts → cleared records, READY); `fault(reason)` backing the mock hook; private `_enter_error(reason, started=True)` and `_stop_and_record(...)`. `advance()` wraps the tick in an intentional `except Exception` fail-safe producing `ERROR` with reason `"ExceptionType: message"`; `KeyboardInterrupt`/`SystemExit` propagate. `arm_trial` stores `_armed_library`; the STARTED branch checks `get_library() is self._armed_library` before ARMED → RUNNING and otherwise enters ERROR with "The loaded library no longer matches the armed plan".
- `interface.py`: four Protocol members with one-line docstrings stating legal source states; no `inject_fault`, no `commanded_output`.
- `mock_backend.py`: delegates for the four intents, `inject_fault(reason="simulated fault")` and `commanded_output()` test hooks.
- `tests/test_experiment_controller.py`: 24 test functions (44 cases) covering every stop path, latch, acknowledge, ERROR source, reset rule, run controls in latched states, MockBackend delegation, Protocol membership and the commanded-output hook.
- `tests/test_architecture.py`: `test_fault_hook_never_referenced_by_ui` (AST walk over widgets/, main_window.py, main.py for `inject_fault` / `commanded_output`).
- `tests/conftest.py`: `StubBackend` gains `disarm_calls`, `abort_calls`, `acknowledge_calls`, `reset_calls`, `intent_result` and the four methods.

## TDD Gate Compliance

| Gate | Commit | Evidence |
|------|--------|----------|
| RED | `e505130` test(05-04): add failing tests for abort, disarm, acknowledge, error and reset | 43 of 44 cases failed with `AttributeError` (no `abort`/`disarm`/`fault`/`reset_session` on the controller, no intents on MockBackend) or the Protocol `hasattr` assertion. `test_keyboard_interrupt_is_not_swallowed` passed because nothing caught exceptions yet — it guards the GREEN fail-safe. Rest of the suite passed. |
| GREEN | `ed9d2ec` feat(05-04): add abort, disarm, acknowledge, error and reset intents | Targeted files pass; full suite passes |
| REFACTOR | `9280351` refactor(05-04): share one stop-and-record path for complete, abort and error | Completion now also stops the executor before recording; full suite 1215 passed |

## Verification

- `python -m pytest tests/test_experiment_controller.py tests/test_experiment_workflow.py tests/test_mock_backend_run.py tests/test_architecture.py -q` — all pass
- `python -m pytest -q` — 1215 passed
- Greps: two `except Exception` in controller.py (advance fail-safe, listener isolation), no `except BaseException`; no `inject_fault`/`commanded_output` in interface.py or in widgets/, main_window.py, main.py; four intent defs in interface.py; one `def inject_fault` and one `def commanded_output` in mock_backend.py; 24 `def test_` in the new test file.
- Observed during the refactor: a stale-file race made one run execute the old call site, and the new fail-safe turned the resulting `AttributeError` into a latched ERROR instead of a crash — a live demonstration of T-05-18. A re-run on the current source passed.

## Deviations from Plan

1. **[Rule 2 - Correctness] Mismatch ERROR records the trial as never started.** The executor sets `started_at` on the STARTED tick, before the controller's library check. Recording that timestamp would claim the trial started even though it never reached RUNNING, so the mismatch path records `started_at=None` and `samples_played=0` (asserted in `test_library_mismatch_at_start_enters_error`).
2. **[Rule 2 - Correctness] Fail-safe re-raises outside ARMED/RUNNING.** If an exception ever escaped after the state had already moved on, `ERROR` would be an illegal transition; the handler re-raises in that case rather than masking the error with an `IllegalTransitionError`.
3. Extra test `test_fault_in_ready_is_refused` split out from the fault test for clarity; the abort/fault tests also assert `armed_at` and that later `advance()` calls change nothing and notify no one.

## Known Stubs

None.

## Self-Check: PASSED

- All 6 key files exist on disk.
- Commits e505130, ed9d2ec and 9280351 exist on the phase branch.
