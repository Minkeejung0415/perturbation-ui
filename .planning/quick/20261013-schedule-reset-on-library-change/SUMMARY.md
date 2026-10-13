---
type: quick
slug: schedule-reset-on-library-change
status: complete
completed: 2026-10-13
---

# Summary

- `ScheduleEditor.clear()` and `ScheduleTableModel.set_metadata(..., clear_schedule=True)`
  empty the schedule (skipped while locked).
- `ScheduleTab.on_library_changed` always clears; new
  `ScheduleTab.on_working_library_changed` clears only when variable names change.
  `MainWindow` routes dirty Generator publishes to it.
- `ScheduleTrialList.set_trailer` hosts the issue panel below the last trial,
  inside the scroll area.
- Removed `format_kept_trials` and the `scheduleEmptyKeptSteps` label.

## Verification

- `python -m pytest -q tests`: full suite passes.
- Offscreen render: with 4 trials the trial area reaches the footer and the issue
  list scrolls below the last trial; after reloading the library the tab shows
  "No trials yet" with no issue panel.
