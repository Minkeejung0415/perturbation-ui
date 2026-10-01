---
phase: 03-perturbation-selection-extraction-preview
plan: 02
subsystem: backend
tags: [preview, formatting, pure-helpers, tdd]
requires: []
provides:
  - "perturbation_ui.backend.preview: time_axis, compute_y_range, waveform_stats, format_value, format_rate, format_duration, format_header_parts, format_header, format_stats, format_limit_label"
affects: [03-04, 03-05]
tech-stack:
  added: []
  patterns: [pure Qt-free helpers in backend/]
key-files:
  created:
    - src/perturbation_ui/backend/preview.py
    - tests/test_preview_helpers.py
  modified: []
key-decisions:
  - "preview.py lives directly in backend/ (not backend/library/) so the library banned-name guard is unaffected"
requirements-completed: [PERT-04, PERT-05]
duration: 10min
completed: 2026-10-01
---

# Phase 3 Plan 02: Preview Helpers Summary

Pure, Qt-free helpers for y-range (with declared-limit widening and flat-waveform handling), derived time axis, stats, and UI-SPEC header/stats/limit copy using U+2212 minus and no "-0.00".

## TDD
- RED: c1bca3d `test(03-02)` - failed with ModuleNotFoundError as expected.
- GREEN: 7cd8440 `feat(03-02)` - all tests pass; full suite green.
- REFACTOR: not needed.

## Deviations from Plan
None - plan executed exactly as written.

## Known Stubs
None.

## Self-Check: PASSED
