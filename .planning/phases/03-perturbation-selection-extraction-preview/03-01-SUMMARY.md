---
phase: 03-perturbation-selection-extraction-preview
plan: 01
subsystem: backend
tags: [selection, waveform, tdd, qt-free]
requires: []
provides:
  - BackendInterface.get_waveform(variable, profile)
  - SelectionModel (backend/selection.py)
  - sample_metadata / sample_waveforms / loaded_stub_backend fixtures
affects: [03-02, 03-03, phase-04]
key-files:
  created:
    - src/perturbation_ui/backend/selection.py
    - tests/test_backend_waveforms.py
    - tests/test_selection_model.py
  modified:
    - src/perturbation_ui/backend/interface.py
    - src/perturbation_ui/backend/mock_backend.py
    - tests/conftest.py
decisions:
  - "get_waveform returns the stored read-only array with no copy; KeyError when no VALID library or unknown pair"
  - "SelectionModel validates before assigning so failed select leaves state unchanged"
metrics:
  completed: 2026-10-01
---

# Phase 3 Plan 01: get_waveform + SelectionModel Summary

Qt-free walking slice: `BackendInterface.get_waveform` returns the exact read-only float64 `(variable, profile)` column, and `SelectionModel` holds independent per-variable choices (default None, per-variable profile validation, reset).

## TDD
- RED: 293f7dc `test(03-01)` - collection failed with ModuleNotFoundError for backend.selection; existing tests still green.
- GREEN: baff1bc `feat(03-01)` - full suite passes.
- REFACTOR: none needed.

## Deviations from Plan
- Worktree HEAD started at an older base (7291029); reset --hard to the specified base c53cb08 per the worktree branch check before starting.
- No other deviations. No stubs. No new threat surface.

## Self-Check: PASSED
