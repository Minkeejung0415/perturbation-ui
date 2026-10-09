---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
plan: 02
subsystem: backend-contract
tags: [protocol, mock-backend, library-gating, architecture-guard, tdd]
requires:
  - 05-01 ExperimentController / LibraryLockedError / RunControls / RunProgress / ArmResult
  - Phase 2 load_library_zip (LIB-08/WR-02 behavior)
  - Phase 3.2 prepare_working_library (draft publish)
provides:
  - BackendInterface run contract (arm_trial, advance, get_run_progress, get_run_controls, get_session_records, add_state_listener)
  - Clock-injected MockBackend delegating to ExperimentController
  - Guard-first library mutations (LibraryLockedError while ARMED/RUNNING)
  - StubBackend run-contract members for widget tests
  - AST guards for the experiment engine and controller importers
affects:
  - 05-03 (UI tracer reads RunControls / RunProgress and listens via add_state_listener)
  - future rclpy adapter (must implement the extended Protocol)
tech-stack:
  added: []
  patterns:
    - "Guard → mutate → on_library_changed for every library mutator (load in try/finally)"
    - "Injected clock with time.monotonic default; only mock_backend.py and main.py read wall time"
key-files:
  created:
    - tests/test_mock_backend_run.py
  modified:
    - src/perturbation_ui/backend/interface.py
    - src/perturbation_ui/backend/mock_backend.py
    - tests/conftest.py
    - tests/test_architecture.py
decisions:
  - "05-02: MockBackend guards every library mutation with LibraryLockedError before touching the library, reading state through get_experiment_state(); load/clear reset the session, set_working_library (draft publish) does not"
  - "05-02: BackendInterface has no start method; advance() is a status poll for real backends, never a real-time loop"
metrics:
  duration: 15min
  completed: 2026-10-09
  tasks: 2
  files: 5
---

# Phase 5 Plan 02: Backend Run Contract Summary

`BackendInterface` now carries the experiment run contract and `MockBackend` drives the 05-01 `ExperimentController` from an injected clock, so loading a library really moves IDLE → READY, an invalid library or loader exception never reaches READY, and every library change is refused with `LibraryLockedError` before anything is touched while a trial is armed or running.

## What was built

- `interface.py`: `get_experiment_state()` now returns `ExperimentState` (docstring updated); six new Protocol members — `arm_trial`, `advance` (docstring states it is never a real-time control loop), `get_run_progress`, `get_run_controls`, `get_session_records`, `add_state_listener`. No start method. Still `runtime_checkable` and Qt-free.
- `mock_backend.py`: `MockBackend(clock=None)` defaults to `time.monotonic` and owns `ExperimentController(clock, lambda: self._library)`. Experiment state, trial number and recording state (`RECORDING` only while RUNNING) come from the controller. `_assert_library_change_allowed()` runs first in `load_library`, `clear_library` and `set_working_library`; `load_library` keeps the LIB-08/WR-02 body inside `try` with `on_library_changed(reset_session=True)` in `finally`; `clear_library` resets the session; `set_working_library` calls `on_library_changed(reset_session=False)` (D-24). The old string-tuple guard is gone.
- `tests/conftest.py`: `StubBackend` gains `run_controls`, `run_progress`, `session_records`, `arm_result`, `arm_calls`, `advance_calls`, `listeners` and matching methods plus a `notify()` helper. The default `RunControls` allow library changes only, so existing widget tests are unchanged.
- `tests/test_mock_backend_run.py`: 17 test functions (23 cases) covering library gating, the full run through the Protocol, refusal in ARMED/RUNNING for all three mutators (same metadata and waveform object, zero loader calls), session reset rules, `schedule_locked`, listeners, Protocol `isinstance`, and the unchanged `StatusBanner` showing READY/ARMED/RUNNING/COMPLETE with trial `1`/`—`.
- `tests/test_architecture.py`: `test_experiment_engine_is_clock_injected_and_io_free` and `test_experiment_controller_imported_only_by_mock_backend`.

## TDD Gate Compliance

| Gate | Commit | Evidence |
|------|--------|----------|
| RED | `306234f` test(05-02): add failing tests for backend run contract and library gating | `tests/test_mock_backend_run.py`: 21 errors (`TypeError` on `clock=`) and 1 failure (`isinstance('IDLE', ExperimentState)` False); `test_isinstance_protocol` passed because the Protocol was not yet extended. `test_experiment_engine_is_clock_injected_and_io_free` passed immediately (05-01 already complies); `test_experiment_controller_imported_only_by_mock_backend` failed (no importer yet). Rest of the suite passed with the StubBackend extension. |
| GREEN | `9c56f5d` feat(05-02): expose experiment run contract and gate library changes | Targeted files (mock_backend_run, shared_working_library, architecture, status_banner) pass; full suite 1103 passed |
| REFACTOR | none | Not needed |

## Verification

- `python -m pytest tests/test_mock_backend_run.py tests/test_shared_working_library.py tests/test_architecture.py tests/test_status_banner.py -q` — all pass
- `python -m pytest -q` — 1103 passed
- Grep checks: no `in ("ARMED", "RUNNING")` in `mock_backend.py`; two `on_library_changed(reset_session=True)` lines and one `reset_session=False` line; no `start`/`start_trial`/`inject_fault` defs in `interface.py`; six run-member defs; one "never a real-time control loop" line; no changes under `widgets/`, `main_window.py`, `main.py`.

## Deviations from Plan

None in behavior. Two small tests beyond the listed ones: `test_invalid_library_after_valid_returns_to_idle` (READY → INVALID load → IDLE) and `test_invalid_working_library_changes_nothing` (an invalid draft raises `ValueError` and leaves the library and READY state untouched). The lock test also asserts the waveform array object is unchanged.

## Known Stubs

None. `get_hardware_state` / `get_controller_state` stay `"N/A (mock)"` and `is_connected` stays False by design (no hardware in v1).

## Self-Check: PASSED

- All 5 key files exist on disk.
- Commits 306234f and 9c56f5d exist on the phase branch.
