---
type: quick
slug: schedule-page-scroll
status: complete
completed: 2026-10-13
---

# Summary

- `ScheduleTrialList.set_header` hosts a `scheduleHeader` widget (run strip, trial
  toolbar, notes, no-trials message) above the trials; the old trial stack is gone.
- `ScheduleTab._place_run_strip` moves the strip between the header and the empty
  page, preserving its own visibility (hidden in IDLE).
- Issue panel hidden while there are no trials.

## Verification

- `python -m pytest -q tests`: full suite passes.
- Offscreen render: with 4 trials, opening the last trial scrolls the strip and
  toolbar out of view; after a library reload the strip, toolbar and
  "No trials yet" message show with no issue panel.
