---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
plan: 05
subsystem: researcher-ui
tags: [library-lock, setup-tab, generator-tab, pyside6, safety, tdd]
requires:
  - 05-02 MockBackend library guard (LibraryLockedError) and RunControls.can_change_library
  - 05-03 RunController.state_changed (no arguments) and MainWindow._on_run_state_changed()
provides:
  - SetupTab.set_library_locked + setupRunLockedNote + LIBRARY_LOCKED_TOOLTIP / RUN_LOCKED_NOTE_STYLESHEET constants
  - GeneratorTab.set_library_locked + generatorRunLockedNote + eight handler guards
  - MainWindow lock propagation from RunControls and defensive early returns on draft publish / saved-library load
affects:
  - 05-07 (Disarm / Acknowledge flows release the lock through the same state_changed path)
  - future rclpy adapter (must report can_change_library correctly; the UI relies on it alone)
tech-stack:
  added: []
  patterns:
    - "Lock input is RunControls.can_change_library only; widgets never compare state strings"
    - "Three layers: disabled controls, handler early returns, MainWindow early returns; backend guard stays last"
    - "_apply_library_lock() at the end of every Generator enablement writer, so a selection change cannot re-enable a locked control"
key-files:
  created:
    - tests/test_library_run_lock.py
  modified:
    - src/perturbation_ui/widgets/tabs/setup_tab.py
    - src/perturbation_ui/widgets/tabs/generator_tab.py
    - src/perturbation_ui/main_window.py
decisions:
  - "05-05: Run-locked note copy follows the UI-SPEC (Setup: 'Loading or replacing the library is disabled while a trial is armed or running.'; Generator: 'The library cannot be edited while a trial is armed or running.'); the lock tooltip is one constant in setup_tab.py imported by the Generator"
  - "05-05: generatorRunLockedNote sits directly above the footer row (UI-SPEC layout) rather than at the top of the tab"
  - "05-05: SetupTab.load_path also returns early while locked, so a refused programmatic load never rewrites the path field"
metrics:
  duration: 10min
  completed: 2026-10-09
  tasks: 1
  files: 4
---

# Phase 5 Plan 05: Library Lock While Armed or Running Summary

While a trial is armed or running, the researcher can no longer change the library from the Setup or Generator tab. The controls are disabled, each carries the tooltip "The library cannot be changed while a trial is armed or running.", a run-locked note explains why, and no UI path reaches `load_library`, `clear_library` or `set_working_library`. The lock comes only from `RunControls.can_change_library`, and every control returns to its normal rule the moment the state leaves ARMED/RUNNING.

## What was built

- **`setup_tab.py`**:
  - Module constants `LIBRARY_LOCKED_TOOLTIP`, `SETUP_RUN_LOCKED_NOTE` and `RUN_LOCKED_NOTE_STYLESHEET`, plus a hidden, word-wrapped `setupRunLockedNote` label at the top of the content layout.
  - `set_library_locked(locked)` stores the flag, toggles the note and calls `_update_controls()`. That method ANDs `not locked` into the Open/Load/Replace enablement and swaps their tooltips, restoring the ones captured at construction on unlock.
  - `_on_open_clicked`, `_on_load_clicked`, `load_path`, `load_path_replacing` (returns False) and `_on_replace_clicked` return early while locked.
- **`generator_tab.py`**:
  - `generatorRunLockedNote` sits above the footer. The lock covers 13 widgets: New Library, Open to Extend, sample rate, duration, the four variable fields, Add Variable, Delete Variable, Delete Profile, Generate and Save & Load.
  - `set_library_locked(locked)` saves tooltips on lock and restores them on unlock. On unlock it also re-runs the normal enablement rules: Save & Load follows busy, the Delete buttons follow the selection, and Generate goes through `_update_target`.
  - `_apply_library_lock()` re-asserts the lock at the end of `_refresh_views`, `_retarget`, `_update_target` (both exits), `_on_profile_selected` and `_end_work`.
  - The eight publishing handlers start with `if self._library_locked: return`. The signal-parameter form stays editable because it does not touch the draft until Generate.
- **`main_window.py`**:
  - `_on_run_state_changed()` reads `get_run_controls()` once and locks both tabs before the banner and Schedule refreshes. It is also called once at construction.
  - `_library_change_allowed()` guards `_on_working_library_changed` and `_on_generated_library_saved`. The empty-draft branch, where an empty draft calls `clear_library()`, is unchanged, so emptying the library from the Generator still resets the session (D-24 clarification).
- **`tests/test_library_run_lock.py`** (19 cases):
  - Setup lock while ARMED and RUNNING, and restore after COMPLETE.
  - Setup handlers make no library call while locked.
  - All 13 Generator controls are locked with the tooltip, a selection change cannot unlock them, and they restore after COMPLETE.
  - Each of the eight Generator handlers, called directly while RUNNING, emits nothing, calls no library method and leaves the draft alone.
  - MainWindow ignores hand-emitted publishes and saved-library loads.
  - New Library and deleting the last variable from COMPLETE reset the session. Earlier deletions and a Generate keep COMPLETE, its record and the "Trial 1 complete" heading.
  - The lock follows a `StubBackend` whose `can_change_library` is False while its state is READY.
  - An autouse fixture makes any unexpected modal dialog fail the test instead of blocking it.

## TDD Gate Compliance

| Gate | Commit | Evidence |
|------|--------|----------|
| RED | `79fa0d7` test(05-05): add failing tests for library lock while armed or running | 16 failed: missing `setupRunLockedNote` / `generatorRunLockedNote`, unlocked controls, and handlers that published, with `LibraryLockedError` reaching the UI. 3 passed as intended: the D-24 reset guards and the D-08 COMPLETE hold, which already worked from 05-02/05-03. |
| GREEN | `08fa007` feat(05-05): lock library changes in Setup and Generator while armed or running | test_library_run_lock: 19 passed; full suite 1234 passed |
| REFACTOR | none | Not needed |

## Verification

- `python -m pytest -q`: exit 0, **1234 passed**, 0 failed, 0 errors (was 1215 after 05-04).
- Grep gates:
  - Two `def set_library_locked` lines, one in each tab.
  - 8 `if self._library_locked` lines in `generator_tab.py`.
  - No `"ARMED"` or `"RUNNING"` literal in the three touched source files.
  - The lock copy is defined once, in `setup_tab.py:83`.
  - 3 lines mention `setupRunLockedNote|generatorRunLockedNote`.
  - `_on_run_state_changed(` appears only in its no-argument form.
- The `-k "new_library_resets_session or delete_last_variable_resets_session or publish_while_complete_keeps_complete"` run selects 3 tests and passes.
- The RED commit `79fa0d7` precedes the GREEN commit `08fa007`.

## Deviations from Plan

1. **Note copy and placement follow the UI-SPEC.** The plan's action gives the Generator note the tooltip copy and puts it "at the top of the tab". The UI-SPEC, the design contract, gives each note its own text and puts `generatorRunLockedNote` directly above the footer row. I followed the UI-SPEC. The tooltip text is still a single constant, so the "at most two definitions" gate holds.
2. **[Rule 2 - Correctness] `SetupTab.load_path` also returns early while locked.** Without this, `load_path` would write the new path into the field before `_on_load_clicked` refused, leaving a path that disagrees with the loaded library.
3. **Generator tooltips while locked.** The UI-SPEC requires each disabled Generator control to carry the lock tooltip, which the plan's action does not mention for the Generator. I implemented it with restore on unlock.
4. **Two extra tests:** `test_setup_handlers_do_not_change_library_while_locked` and `test_generator_selection_change_does_not_unlock`. The `_on_settings_committed` handler case patches `_settings_locked` to False. Otherwise the sample draft's fixed timing would return early on its own and the case would pass without the lock.

## Known Stubs

None.

## Self-Check: PASSED

- All 4 key files exist on disk.
- Commits 79fa0d7 and 08fa007 exist on the phase branch.
