---
phase: 04-schedule-compilation-prepared-execution-plan
plan: 01
subsystem: backend
tags: [compiler, numpy, backend, schedule]
requires: [validate_schedule, LoadedLibrary]
provides: [compile_schedule, CompileResult, ExecutionPlan, TrialPlan, CompiledStep]
affects: [phase-05-state-machine]
key-files:
  created:
    - src/perturbation_ui/backend/compiler.py
    - tests/test_compiler.py
    - tests/test_compiler_sample_library.py
  modified: []
decisions:
  - "Indices (trial, step) are 1-based, matching ScheduleIssue numbering"
requirements-completed: [PERT-06]
completed: 2026-10-07
---

# Phase 4 Plan 01: Schedule Compiler Summary

Qt-free, I/O-free `compile_schedule` turns a validated ExperimentSchedule plus LoadedLibrary into an immutable ExecutionPlan with read-only float64 per-variable arrays, a common time axis, step boundaries and per-step profile maps.

## Commits
- RED: ae77e61 `test(04-01): add failing tests for schedule compiler` (failed with ModuleNotFoundError for perturbation_ui.backend.compiler)
- GREEN: 2923efb `feat(04-01): compile schedules into immutable execution plans`
- No refactor needed.

## Verification
- Full suite `python -m pytest -q`: 942 passed, 0 failed (test_architecture Qt-free guards included).
- Sample library end to end: 600 force_x samples, boundaries [0,500) and [500,600), None variables all zero.

## Deviations from Plan
- Worktree base was not b2bb0f0 at start; reset --hard to it per the startup check (allowed there).
- Otherwise none. The plan was executed as written.

## Known Stubs
None.

## Self-Check: PASSED
