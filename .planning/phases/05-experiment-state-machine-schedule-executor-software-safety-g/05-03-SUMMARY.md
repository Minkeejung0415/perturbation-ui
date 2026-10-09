---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
plan: 03
subsystem: researcher-ui
tags: [ui, pyside6, run-strip, qtimer, schedule-tab, tracer, tdd]
requires:
  - 05-01 ExperimentController / RunControls / RunProgress / ArmResult / TrialRecord
  - 05-02 BackendInterface run contract (arm_trial, advance, get_run_progress, get_run_controls, get_session_records, add_state_listener)
  - Phase 3.1 ScheduleTab / ScheduleTableModel lock (set_locked)
provides:
  - RunController (widgets/run_controller.py), the only owner of the run QTimer
  - ScheduleRunStrip (widgets/tabs/schedule_run_strip.py) with pure format helpers, copy constants and RUN_STRIP_STYLESHEET
  - ScheduleTab.run_strip / show_arm_issues / refresh_run_state / refresh_run_progress
  - MainWindow.run_controller wired to the banner and Schedule tab
affects:
  - 05-07 (Disarm / Acknowledge / Reset Session insert into runControlsRow; ABORTED/ERROR copy)
  - later plans adding trial header badges, step markers and Setup/Generator run locks
tech-stack:
  added: []
  patterns:
    - "Backend listener -> RunController.state_changed -> MainWindow refreshes banner and Schedule tab (no polling outside ARMED/RUNNING)"
    - "Strip owns no clock; refresh() re-renders from DTOs, refresh_progress() only updates countdown/progress and falls back to refresh() on a state change"
    - "Picker manual choice keyed by (record count, trial count)"
key-files:
  created:
    - src/perturbation_ui/widgets/run_controller.py
    - src/perturbation_ui/widgets/tabs/schedule_run_strip.py
    - tests/test_run_controller.py
    - tests/test_run_strip.py
    - tests/test_experiment_ui_flow.py
  modified:
    - src/perturbation_ui/widgets/tabs/schedule_tab.py
    - src/perturbation_ui/main_window.py
decisions:
  - "05-03: Arm refusals with a non-compile reason use heading 'Trial {n} was not armed' and detail 'Add a trial to the schedule to arm it.' (no_trials), 'Trial {n} is not in the schedule.' (bad_index) or 'Arming is not available in the current state.' (state, no_library, all_complete)"
  - "05-03: ScheduleTab.refresh_run_state calls set_locked only when the lock actually changes, because ScheduleTableModel.set_locked always emits changed (which clears an arm refusal and re-syncs the issue panel)"
  - "05-03: Arm takes keyboard focus before reading the schedule snapshot, so a pending cell edit commits first and its model change cannot clear the refusal"
  - "05-03: While ARMED/RUNNING the picker displays the armed trial; otherwise a manual choice is kept until the record count or trial count changes"
metrics:
  duration: 10min
  completed: 2026-10-09
  tasks: 3
  files: 7
---

# Phase 5 Plan 03: UI Tracer (Run Strip + RunController) Summary

A researcher can now, in the real app, load a library, press **Arm Trial 1** on the Schedule tab, watch the rest countdown and `Trial 1 of 2 · Step 1 of 1 · …` progress, see `Trial 1 complete`, arm Trial 2 and reach `All trials complete`. The banner follows every transition live, and the schedule is locked in the model while armed or running. This is proven end to end in `MainWindow` on a `MockBackend` driven by a fake clock.

## What was built

- **`widgets/run_controller.py`**: `RunController(QObject)` with `state_changed` / `ticked` signals. It registers a backend state listener (re-emitted as `state_changed`) and owns one parented `QTimer(self)` (50 ms) that runs only while `RunControls.timer_needed`. `tick()` calls `backend.advance()` then emits `ticked`. It unsubscribes through a `destroyed` closure that captures only the unsubscribe callable. If the backend is already armed when the controller is built, the timer starts at construction.
- **`widgets/tabs/schedule_run_strip.py`**:
  - Pure helpers `format_countdown` (rounds up to the tenth), `format_elapsed` (floors with an epsilon guard), `format_progress_text`, `format_picker_entry`, `format_session_line` and `default_trial`.
  - Every copy string from the UI-SPEC run strip / status block / ARMED page / RUNNING page tables.
  - `RUN_STRIP_STYLESHEET`.
  - `ScheduleRunStrip(QFrame)`: trial picker, `Arm Trial N`, a three-page display stack (message / armed countdown / progress), and the session line, which also shows `Session reset because the library changed.` when the backend sets the flag. The strip is hidden in IDLE and for unknown state text; plain-string states from `StubBackend` are coerced to `ExperimentState`. ABORTED/ERROR render an empty message page until 05-07 adds their copy.
- **`schedule_tab.py`**: the strip sits in the root layout above `scheduleStackContainer` with 16 px spacing. New members: `run_strip`, `show_arm_issues(issues)`, `refresh_run_state()` and `refresh_run_progress()`.
  - Strip wiring: `arm_refused` goes to the issue panel, `acted` calls `refresh_run_state`, and `armed` re-syncs live validation.
  - Model `changed`/`modelReset` and `on_library_changed` clear the refusal and refresh the strip.
  - The strip's focus chain comes first in `_rebuild_tab_order`.
  - Construction only calls `run_strip.refresh()`, so an injected locked editor stays locked.
- **`main_window.py`**: `self.run_controller = RunController(self.backend, parent=self)`. Its `state_changed` refreshes the banner and calls `refresh_run_state`; its `ticked` refreshes the banner and calls `refresh_run_progress`. The constructor signature is unchanged.

## TDD Gate Compliance

| Gate | Commit | Evidence |
|------|--------|----------|
| RED (Task 1) | `a6d0640` test(05-03): add failing tests for RunController timer adapter | Collection failed: `ModuleNotFoundError: perturbation_ui.widgets.run_controller` |
| GREEN (Task 1) | `d7b47f4` feat(05-03): add RunController timer adapter | test_run_controller + test_architecture: 25 passed |
| RED (Task 2) | `0aa8112` test(05-03): add failing tests for schedule run strip | Collection failed: `ModuleNotFoundError: ...schedule_run_strip` |
| GREEN (Task 2) | `8616ee4` feat(05-03): add schedule run strip | test_run_strip: 47 passed |
| RED (Task 3) | `4e29db5` test(05-03): add failing end-to-end UI tracer tests | 8 failed (no `run_strip` / `run_controller`); the 2 regression guards (locked editor stays locked, no Start control) passed as intended |
| GREEN (Task 3) | `9254e8c` feat(05-03): wire run strip and RunController into the app | targeted files pass; full suite 1170 passed |
| REFACTOR | none | Not needed |

## Verification

- `python -m pytest tests/test_experiment_ui_flow.py tests/test_schedule_tab.py tests/test_run_strip.py tests/test_run_controller.py -q`: all pass.
- `python -m pytest -q`: **1170 passed** (was 1103 after 05-02).
- Grep gates:
  - `QTimer(self)` appears once in `run_controller.py`, and that file has no `mock_backend`, `experiment.controller`, `import time` or `rclpy`.
  - `Step {` and exactly one `font-size: 28px` are in the strip, along with `setAutoDefault(False)`. There is no `"start"`, `'start'` or `Start Trial` (case-insensitive).
  - `main_window.py` has the two `run_controller.(state_changed|ticked).connect` lines, and `schedule_tab.py` has the three new `def` lines.
  - Neither `main_window.py` nor `schedule_tab.py` mentions `mock_backend` or `experiment.controller`.
  - Test counts: 10 tests in `test_run_controller.py`, 33 in `test_run_strip.py` and 10 in `test_experiment_ui_flow.py`.
- `test_architecture.py` passes, so the widgets still use only `BackendInterface`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] An arm refusal was wiped immediately by the lock refresh**
- **Found during:** Task 3
- **Issue:** `ScheduleTableModel.set_locked` always emits `changed`. When `refresh_run_state` called `set_locked(False)` unconditionally after a refused arm, it cleared the refusal block and re-synced the issue panel from live validation.
- **Fix:** `refresh_run_state` calls `set_locked` only when `controls.schedule_locked` differs from `editor.locked`.
- **Files modified:** src/perturbation_ui/widgets/tabs/schedule_tab.py
- **Commit:** 9254e8c

**2. [Rule 1 - Bug] Refusal cleared by a focus-out commit from the step cell editor**
- **Found during:** Task 3
- **Issue:** On refusal, the strip moved focus to Arm. The focused duration cell editor then committed its text, and the resulting model `changed` cleared the refusal.
- **Fix:** Arm takes focus before reading the schedule snapshot. Any pending edit now commits before the arm, so the snapshot includes it, and focus still ends on Arm as the UI-SPEC requires.
- **Files modified:** src/perturbation_ui/widgets/tabs/schedule_run_strip.py
- **Commit:** 9254e8c

**3. [Rule 3 - Blocking] Test harness for the strip**
- **Found during:** Task 2
- **Issue:** Showing the strip as a top-level window would defeat the hidden-in-IDLE checks. The parent host widget was also garbage-collected, because pytest-qt's `addWidget` keeps only a weak reference.
- **Fix:** The test helper hosts the strip in a shown parent widget and keeps a reference to it on the strip. The flow-test fixture makes the Schedule tab current so visibility assertions are meaningful.
- **Files modified:** tests/test_run_strip.py, tests/test_experiment_ui_flow.py
- **Commits:** 8616ee4, 9254e8c

### Other notes

- `text-visible: false` from the UI-SPEC stylesheet is not a valid Qt stylesheet property. The progress bar uses `setTextVisible(False)` in code, and that rule is left out of `RUN_STRIP_STYLESHEET`.
- A few tests were added beyond the listed ones: the latest outcome without a completion in the picker entry, the `Ready` detail when the target already ran, the session-reset notice, the refusal clearing on a schedule edit, the strip's position above the page stack and its place in the tab order, and no Start control anywhere in the window.

## Known Stubs

- `schedule_run_strip.py`: ABORTED and ERROR render an empty message page (heading and detail blank). This is intentional per the plan; 05-07 adds the abort and error copy plus the Disarm, Acknowledge and Reset Session buttons.

## Self-Check: PASSED

- All 7 key files exist on disk.
- Commits a6d0640, d7b47f4, 0aa8112, 8616ee4, 4e29db5, 9254e8c exist on the phase branch.
