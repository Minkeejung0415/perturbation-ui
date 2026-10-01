---
phase: 03-perturbation-selection-extraction-preview
plan: 04
subsystem: ui
tags: [pyside6, pyqtgraph, variable-row, mini-plot, tdd]
requires: [03-01, 03-02]
provides:
  - "VariableRow / MiniPlot (widgets/tabs/variable_row.py)"
affects: [03-06]
key-files:
  created:
    - src/perturbation_ui/widgets/tabs/variable_row.py
    - tests/test_variable_row.py
key-decisions:
  - "Row never touches the backend; takes VariableInfo and arrays only"
requirements-completed: [PERT-01, PERT-03]
completed: 2026-10-01
---

# Phase 3 Plan 04: VariableRow Summary

Standalone per-variable row: metadata-driven profile dropdown (None first, only that variable's profiles), static axis-less mini-plot showing exactly the given array with explicit y-range, a distinct "No perturbation" page for None vs a flat all-zero curve, and focus_requested/profile_activated signals (activated only, never on programmatic set_selection).

## TDD
- RED: 154a9b3 `test(03-04)` - failed with ModuleNotFoundError as expected.
- GREEN: `feat(03-04)` - tests/test_variable_row.py, tests/test_architecture.py and the full suite pass.
- REFACTOR: none.

## Deviations from Plan
- Worktree reset to base 35f6a79 per the branch check (expected). No pyqtgraph API deviations. No other deviations.

## Known Stubs
None.

## Self-Check: PASSED
