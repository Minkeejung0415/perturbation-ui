---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 02
subsystem: backend
tags: [riser, csv-export, tdd, safety]
requires: [06-01]
provides:
  - export_ap_torque_csv, write_csv_atomic, channel_roles, normalize_unit, ApTorqueMapping, CsvExport, CsvExportError
affects: [06-03, 06-04]
key-files:
  created:
    - src/perturbation_ui/backend/riser/csv_export.py
    - tests/test_riser_csv_export.py
metrics:
  tasks: 2
  completed: 2026-11-27
---

# Phase 6 Plan 02: AP-torque CSV export Summary

Strict, never-repairing export of one compiled TrialPlan's mapped N·m variable to a RISER CSV (one `.9g` value per line, period = 1/library sample rate), plus per-variable AP-torque / preview-only roles.

## TDD
- RED: a590132 test(06-02) failing tests (ImportError at collection)
- GREEN: 97f79aa feat(06-02) implementation; all tests + test_architecture pass
- REFACTOR: not needed

## Behavior
Refusals collect all issues (unit not N·m, non-finite index, first/last not exactly 0, <2 samples, |value| above cap, bad rate/cap, unmapped/unknown variable); nothing is clipped. write_csv_atomic requires an absolute directory and writes `trialNN_ap_torque.csv` atomically.

## Deviations from Plan
None.

## Uncommitted pre-existing changes (untouched)
All modifications in the pre-start status snapshot remain uncommitted and unedited.

## Known Stubs
None.

## Self-Check: PASSED
