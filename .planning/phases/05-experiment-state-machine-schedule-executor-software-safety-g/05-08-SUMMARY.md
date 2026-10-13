---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
plan: 08
subsystem: dev-tooling
tags: [human-verify, uat, dev-script, phase-close]
requires:
  - 05-04 MockBackend.inject_fault test hook
  - 05-05 Setup / Generator library lock
  - 05-06 run presentation (badge, step markers)
  - 05-07 ABORT, Disarm, Acknowledge, Reset Session
provides:
  - scripts/human_check_phase5.py manual-check launcher with optional timed fault (--fault-after)
  - tests/test_human_check_script.py smoke tests
  - PROJECT.md Key Decisions rows for D-20, D-22, D-24 (+ user-confirmed clarification), D-08 hold, D-21 limitation
affects:
  - Phase 5 verification (manual-only behaviors in 05-VALIDATION.md are now human-approved)
tech-stack:
  added: []
  patterns:
    - "Developer-only fault injection lives in scripts/, outside src/, driven by a QTimer only while RUNNING"
key-files:
  created:
    - scripts/human_check_phase5.py
    - tests/test_human_check_script.py
  modified:
    - .planning/PROJECT.md
key-decisions:
  - "05-08: The manual-check launcher zips the shipped sample library into a temp directory; its only write is that ZIP"
requirements-completed: [STATE-01, STATE-02, STATE-03, STATE-04, STATE-05, STATE-06, SCHED-07, SCHED-09]
coverage:
  - deliverable: "Manual-check launcher with timed fault injection"
    human_judgment: false
    verification:
      - kind: test
        ref: tests/test_human_check_script.py
        status: pass
  - deliverable: "Hands-on run workflow: state colours, countdown, running highlight, ABORT from another tab, ERROR with reason, Disarm, Acknowledge, Reset Session, library lock"
    human_judgment: true
    verification:
      - kind: human
        ref: "User reply 2026-10-13: \"approved\""
        status: pass
metrics:
  completed: 2026-10-13
  tasks: 2
  files: 3
---

# Phase 5 Plan 08: Manual-Check Launcher and Human Verification Summary

The Phase 5 run workflow was checked by hand on the mock backend and approved. The launcher `scripts/human_check_phase5.py` opens the real app with the sample library loaded, and `--fault-after SECONDS` injects a fault once a trial has run that long, so ERROR can be seen without any fault control in the researcher UI (D-18).

## What was built

- **`scripts/human_check_phase5.py`**: `zip_sample_library`, `build_window`, `maybe_inject_fault` (acts only in RUNNING once `elapsed_s >= after_s`, one shot per run), `parse_args` (`--fault-after`), `main`. Nothing under `src/perturbation_ui` references it.
- **`tests/test_human_check_script.py`**: window build with the sample library VALID, the fault helper acting only in RUNNING, and argument parsing.
- **`.planning/PROJECT.md`**: Key Decisions rows for D-20, D-22, D-24, the user-confirmed D-24 empty-library clarification, the user-confirmed D-08 COMPLETE hold, and the D-21 known limitation.

## Human verification (Task 2)

User reply, 2026-10-13: **"approved"**

Two quick tasks were made during the checkpoint at the user's request and were part of what the user approved:

- `20261013-schedule-reset-on-library-change` (`1973bf5`): a loaded, replaced or cleared library starts an empty schedule (supersedes 03.1 D-14). Generator edits keep it unless the variable names change, and a locked schedule is never cleared. Checklist steps 10 and 11 now also show an empty schedule after the reload.
- `20261013-schedule-page-scroll` (`71e5e4f`): the run strip, trial toolbar, notes, trials and issue list scroll as one page. The strip moves to the empty page without a library, so D-23 still holds. The user accepted that arming a trial far down the list can scroll the strip out of view; the banner keeps the state and ABORT visible.

## Known limitation (D-21)

Session progress is keyed by trial index. Reordering or deleting trials between runs can re-point an index at a different trial. The user accepted this for this milestone.

## Verification

- `python -m pytest -q`: exit 0, full suite passes (rerun after both quick tasks).
- `python scripts/human_check_phase5.py --help` mentions `--fault-after`.
- `grep -rn "human_check_phase5" src/perturbation_ui` returns nothing.

## Deviations from Plan

None in the plan's own scope. The two quick tasks above are tracked separately under `.planning/quick/`.

## Known Stubs

None.

## Self-Check: PASSED

- Key files exist: `scripts/human_check_phase5.py`, `tests/test_human_check_script.py`, `.planning/PROJECT.md`.
- Commits `522bb0c`, `0196f76` and `36c589e` exist on the phase branch.
