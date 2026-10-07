---
phase: 04-schedule-compilation-prepared-execution-plan
plan: 02
subsystem: backend
tags: [compiler, validation, limits, safety, architecture-guard]
requires: [compile_schedule]
provides: [ISSUE_ZERO_OUTSIDE_LIMITS, ISSUE_LIBRARY_INCONSISTENT, ISSUE_PLAN_TOO_LARGE, MAX_PLAN_BYTES]
key-files:
  created:
    - tests/test_compiler_rejections.py
  modified:
    - src/perturbation_ui/backend/compiler.py
    - src/perturbation_ui/backend/library/limits.py
    - tests/test_architecture.py
decisions:
  - "Compile stages: validate -> library consistency -> size cap -> D-09 zero-vs-limits -> build; per-step counts computed once and passed down"
requirements-completed: [PERT-06]
completed: 2026-10-07
---

# Phase 4 Plan 02: Compile-time Rejections Summary

compile_schedule now refuses, with specific ScheduleIssues and no plan, schedules whose None/padding zeros fall outside declared limits (D-09, strict min > 0 / max < 0, no clamping), libraries missing or mis-shaped waveforms, and plans over limits.MAX_PLAN_BYTES (1 GiB, checked before any allocation). An AST guard keeps compiler.py I/O-free.

## Commits
- RED: 27c6765 `test(04-02): add failing tests for compile-time rejections` (rejection tests failed with ImportError on ISSUE_LIBRARY_INCONSISTENT; test_compiler_is_io_free passed immediately, as expected for a guard since 04-01 already complies)
- GREEN: `feat(04-02): reject zero-outside-limits, inconsistent libraries and oversized plans`
- No separate refactor commit (counts-passing cleanup folded into GREEN).

## Acceptance results
- `pytest tests/test_compiler.py tests/test_compiler_sample_library.py tests/test_compiler_rejections.py tests/test_architecture.py -q`: pass (exit 0)
- Full suite `python -m pytest -q`: 961 passed, 0 failed
- `grep -c "def test_" tests/test_compiler_rejections.py`: 13 (>= 12)
- MAX_PLAN_BYTES in rejection tests: yes; `def test_compiler_is_io_free` in test_architecture.py: yes
- `^MAX_PLAN_BYTES = 1024 * 1024 * 1024` in limits.py: line 42
- `limits.MAX_PLAN_BYTES` in compiler.py: line 157
- `ISSUE_ZERO_OUTSIDE_LIMITS = "zero_outside_limits"` in compiler.py: line 29
- `grep -nE "np\.clip|clip\("` compiler.py: no output
- `git diff --stat 1fbc43e` on schedule.py, interface.py, mock_backend.py, widgets, main_window.py: empty (plan cites 43bb1be; used the wave-1 base 1fbc43e, which is the relevant baseline in this worktree)
- test(04-02) commit precedes feat(04-02) commit: yes

## Deviations from Plan
- Worktree HEAD was not at the expected base at start; `git reset --hard 1fbc43e` per the startup check.
- Scope-gate diff baseline 1fbc43e instead of 43bb1be (see above).
- Otherwise none.

## Known Stubs
None.

## Self-Check: PASSED
