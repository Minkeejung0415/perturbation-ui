---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
plan: 06
subsystem: researcher-ui
tags: [schedule-tab, running-presentation, badge, step-markers, pyside6, tdd]
requires:
  - 05-03 ScheduleTab.refresh_run_state / refresh_run_progress, ScheduleRunStrip.armed, RunController
  - 05-01 RunProgress (1-based trial_index and step_index)
  - Phase 3.1 ScheduleTrialList / ScheduleTableModel / ScheduleDelegate
provides:
  - ScheduleTrialSection.run_badge / set_run_state and the scheduleTrialRunBadge label
  - ScheduleTrialList.set_run_trial(trial 1-based, state)
  - ScheduleTableModel.set_run_markers(trial 0-based, playing_step 1-based) and the marker constants
  - ScheduleTab badge/marker presentation and one-time auto-expand of the armed trial
affects:
  - 05-07 (Disarm / Abort / Acknowledge leave ARMED/RUNNING; the badge and markers clear through the same refresh path)
tech-stack:
  added: []
  patterns:
    - "Run presentation is display-only: the tab reads RunProgress and never calls a backend mutator"
    - "Two change-only layers: the tab skips set_run_markers unless the step or state changed, and the model emits nothing for an unchanged pair"
    - "Markers are matched against the open trial on read, so switching the open trial needs no extra update"
key-files:
  created:
    - tests/test_run_presentation.py
  modified:
    - src/perturbation_ui/widgets/tabs/schedule_trials.py
    - src/perturbation_ui/widgets/tabs/schedule_table.py
    - src/perturbation_ui/widgets/tabs/schedule_tab.py
decisions:
  - "05-06: An extra stylesheet rule keeps the 3px expanded left border on an armed/running header; the UI-SPEC's run border rule alone would shrink it to 1px on the auto-expanded trial"
  - "05-06: The delegate paints the playing Step cell without the selected state (then adds the 3px selected bar), because the ::item:selected stylesheet background otherwise hides the inverse fill"
  - "05-06: set_run_markers emits dataChanged only when the open trial is the old or new run trial; the range is STEP_COLUMN only"
metrics:
  duration: 25min
  completed: 2026-10-09
  tasks: 2
  files: 4
---

# Phase 5 Plan 06: Running Presentation in the Schedule List Summary

While a trial is armed or running, the schedule list shows which trial it is and which step is playing. The trial's header gets an `ARMED` (amber) or `RUNNING` (inverse) badge and a dark border. While RUNNING, the open trial's Step cells read `✓ n` for done steps, `▶ n` on an inverse cell for the playing step (tooltip `Step n is playing`) and the plain number for upcoming steps. The table updates only when the step changes, never on every tick. The armed trial is expanded and scrolled into view once, when it is armed, and the researcher can open any other trial afterwards.

## What was built

- **`schedule_trials.py`**:
  - `ScheduleTrialSection` has a hidden `scheduleTrialRunBadge` label between the summary and the stretch, with a `trial` property kept in sync, and a `run_badge` accessor.
  - `set_run_state(state | None)` sets the badge text from `str(state)` (no state literals), the badge `state` property, the header `run` property and the accessible name `Trial {t} {state}`. `None` hides the badge and clears both properties. Properties go through `_set_property`, so styles re-polish.
  - `ScheduleTrialList.set_run_trial(trial, state)` stores the 1-based trial and state and maps the trial to section `trial - 1`. `set_trials` reapplies the stored pair, so a reused section never keeps a stale badge.
  - `TRIAL_STYLESHEET` has the four UI-SPEC rules plus one rule that keeps the expanded 3px left border on a running header.
- **`schedule_table.py`**:
  - Constants `DONE_STEP_TEXT_COLOR`, `PLAYING_STEP_BG`, `PLAYING_STEP_FG`, `DONE_MARK`, `PLAYING_MARK` and `PLAYING_TOOLTIP`.
  - `ScheduleTableModel.set_run_markers(trial, playing_step)` returns early when nothing changed. Otherwise it emits one `dataChanged` over the Step column with the Display, Foreground, Background and ToolTip roles.
  - `data()` checks the marker first for Step cells of the open running trial. The playing tooltip wins over the locked tooltip for that cell only. The existing display, including the `✕` issue marker, is unchanged otherwise. `set_trial` leaves the markers alone.
  - `ScheduleDelegate.paint` paints a playing cell without the selected state, then draws the 3px selected-step bar.
- **`schedule_tab.py`**:
  - `refresh_run_state()` ends with `_present_run(get_run_progress())`, which sets the run trial on the list (only when the trial/state pair changed) and then calls `_present_markers`.
  - `refresh_run_progress()` re-presents everything on a state change and otherwise calls `_present_markers` only when `step_index` changed.
  - States are compared with `ExperimentState` members.
  - `run_strip.armed` also connects to `_on_trial_armed`, which expands the armed trial through the existing toggle path if it is not already open, then calls `ensure_expanded_visible()`. The 05-03 `_sync_feedback` connection is kept.
  - Construction presents the current run once.
- **`tests/test_run_presentation.py`** (17 tests): badge defaults, the armed-then-running cycle and clearing, the badge surviving `set_trials` and a shrink and regrow, stylesheet rules, marker roles, playing tooltip over the lock tooltip, markers only on the open trial, change-only `dataChanged`, a render check that a selected playing cell stays dark, one-time auto-expand and reveal, the badge following state, markers following steps, a state change first seen by the progress refresh, no churn within a step (zero `dataChanged` and zero `set_run_markers` calls over ten ticks), markers hidden when another trial is open, and a MainWindow run with no manual refresh. An autouse fixture makes any unexpected modal dialog fail the test instead of blocking it.

## TDD Gate Compliance

| Gate | Commit | Evidence |
|------|--------|----------|
| RED (Task 1) | `9101260` test(05-06): add failing tests for run badge and step markers | 8 failed: no `run_badge` / `set_run_trial` / `set_run_markers`, and the stylesheet was missing the run rules |
| GREEN (Task 1) | `5290272` feat(05-06): add run badge and step markers | 111 passed across the run-presentation and schedule test files |
| RED (Task 2) | `e37ba26` test(05-06): add failing tests for schedule tab run presentation | 7 failed (no badge, markers or auto-expand from the tab). 10 passed: the Task 1 tests, plus one regression guard showing that arming does not collapse an already-open armed trial |
| GREEN (Task 2) | `2869fd6` feat(05-06): show armed/running trial and playing step in the schedule list | targeted files: 72 passed; full suite 1251 passed |
| REFACTOR | none | Not needed |

## Verification

- `python -m pytest -q`: exit 0, **1251 passed**, 0 failed (was 1234 after 05-05). Run with `-o addopts=""` to see the summary line.
- Grep gates:
  - `scheduleTrialRunBadge` appears on 4 lines of `schedule_trials.py`: the object name and three stylesheet rules.
  - There is one `def set_run_markers`, plus one `def set_run_trial` and one `def set_run_state`.
  - There is no `"ARMED"` or `"RUNNING"` literal in `schedule_trials.py` or `schedule_tab.py`.
  - `schedule_tab.py` has two `armed.connect` lines: `_sync_feedback` and `_on_trial_armed`.
  - `test_run_presentation.py` has 17 `def test_` lines (at least 12 required).
- T-05-28: the new tab code reads only `get_run_progress()`. It calls no `arm_trial`, `disarm`, `abort` or other backend mutator.
- Each RED commit precedes its GREEN commit.

## Deviations from Plan

1. **[Rule 1 - Bug] The expanded header would lose its 3px left border while running.** The UI-SPEC rule `QFrame#scheduleTrialHeader[run=...] { border: 1px solid #1a1a1a; }` comes after the expanded rule and has the same specificity. Its `border` shorthand would reset the expanded header's 3px left bar to 1px. The armed trial is always auto-expanded, so this would hit every run and shift the header by 2px. I kept the four UI-SPEC rules verbatim and added `[expanded="true"][run=...] { border-left: 3px solid #1a1a1a; }`.
2. **[Rule 1 - Bug] Selection hid the playing cell's inverse fill.** The plan said to check this. A render test showed that a selected playing cell painted `#e8e8e8` from the `::item:selected` stylesheet. The delegate now paints that cell without the selected state and then draws the 3px bar. The test fails with the change disabled.
3. **`refresh_run_progress` also handles a state change.** The plan asked for markers on a step or state change. I also refresh the badge when the progress refresh is the first to see a new state, so a missed `state_changed` cannot leave a stale badge. This is covered by `test_markers_follow_steps_through_progress_refresh_only`.
4. **Extra tests:** the playing tooltip winning over the locked tooltip, the selected-cell render check, keeping an already-open armed trial open, the progress-refresh-only path, and a MainWindow end-to-end run.

## Known Stubs

None.

## Self-Check: PASSED

- All 4 key files exist on disk.
- Commits 9101260, 5290272, e37ba26 and 2869fd6 exist on the phase branch.
