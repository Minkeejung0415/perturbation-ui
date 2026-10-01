---
phase: 03-perturbation-selection-extraction-preview
plan: 03
subsystem: ui
tags: [pyside6, signal, setup-tab, tdd]
requires: []
provides:
  - "SetupTab.library_changed = Signal(str) carrying VALID / INVALID / NOT LOADED"
affects: [03-06]
key-files:
  modified:
    - src/perturbation_ui/widgets/tabs/setup_tab.py
    - tests/test_setup_tab.py
decisions:
  - "Signal emitted before the unexpected-error modal and before the replace file dialog, so no stale rows are visible behind them"
metrics:
  completed: 2026-10-01
---

# Phase 3 Plan 03: SetupTab library_changed Summary

SetupTab now emits `library_changed(str)` exactly once at the end of each load or replace outcome (VALID, INVALID, exception -> INVALID, replace -> NOT LOADED), so the Perturbations tab can reset on any library change.

## TDD

- RED: `a98cb14` test(03-03) — 8 `library_changed` tests, all failing with AttributeError; existing tests unchanged and passing.
- GREEN: `3d8d3af` feat(03-03) — signal declared, 3 emit sites. Full suite passes.

## Deviations from Plan

None - plan executed exactly as written.

## Known Stubs

None.

## Self-Check: PASSED
