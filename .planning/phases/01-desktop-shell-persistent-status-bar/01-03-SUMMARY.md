---
phase: 01-desktop-shell-persistent-status-bar
plan: 03
subsystem: ui
tags: [pyside6, pytest-qt, ast, architecture-guard, walking-skeleton]

# Dependency graph
requires:
  - phase: 01-desktop-shell-persistent-status-bar
    provides: "StatusBanner scaffold (experiment field + disabled ABORT), BackendInterface, MockBackend, StubBackend fixture (Plan 01-01)"
provides:
  - "Complete five-field StatusBanner: hardware, controller, recording, experiment, trial — all read live through BackendInterface"
  - "Finalised ABORT control: fixed size policy, minimum width 120, bold font, distinct stylesheet, honest disabled-with-tooltip contract, no press handler"
  - "tests/test_status_banner.py — 10-test field/ABORT contract suite"
  - "tests/test_architecture.py — permanent 5-test AST guard enforcing the UI-to-backend-interface boundary (UISH-03), persists into all later phases"
affects: [phase-02, phase-03, phase-04, phase-05]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "StatusBanner field order fixed via module-level _FIELD_SPECS list consumed by a loop over the existing _add_field helper — no per-field duplicated code"
    - "Value labels get objectName-scoped neutral chip stylesheets so Phase 5 can colour-code by state without touching layout code"
    - "Trial number uses an explicit `is None` check (never truthiness) so 0 renders as \"0\" and None renders as the em dash placeholder"
    - "ABORT control uses a fixed QSizePolicy + setMinimumWidth so enabling it later cannot reflow the strip"
    - "AST-based architecture guard (ast.parse + ast.walk, not substring search) resolves both absolute and relative imports against each module's own dotted package path, rooted at the test file's location rather than pytest's cwd"

key-files:
  created:
    - tests/test_status_banner.py
    - tests/test_architecture.py
  modified:
    - src/perturbation_ui/widgets/status_banner.py

key-decisions:
  - "Split the plan's Task 1 and Task 2 work into two separate atomic commits even though both touch the same two files, to keep each commit's own test count passing standalone (6 then 10), matching the plan's per-task acceptance criteria"
  - "Reworded an implementation comment from 'No `clicked` handler' to 'No press handler' after it tripped Task 2's own literal-substring verify script (`'clicked' not in s`) — same class of self-referential-comment issue documented as a deviation in Plan 01-01"

requirements-completed: [UISH-02, UISH-03]

# Metrics
duration: ~20min
completed: 2026-09-25
---

# Phase 1 Plan 03: Complete Status Strip & Architecture Guard Summary

**All five status fields (hardware, controller, recording, experiment, trial) render live through `BackendInterface`, ABORT is a layout-stable and honestly-disabled safety control, and a permanent AST-based test now fails the build if any UI module reaches past the backend interface.**

## Performance

- **Duration:** ~20 min
- **Completed:** 2026-09-25
- **Tasks:** 3
- **Files modified:** 3 (2 created, 1 modified)

## Accomplishments
- Extended `StatusBanner` to build all five fields (hardware, controller, recording, experiment, trial) via the existing `_add_field` helper, each backed live by `BackendInterface` getters with no cached/hardcoded state strings in the source.
- Finalised the ABORT control: fixed size policy + `setMinimumWidth(120)`, bold font, distinct stylesheet, disabled with an explanatory tooltip, and proven layout-stable — capturing every widget's geometry, enabling the button, and asserting nothing moved.
- Added `tests/test_status_banner.py` (10 tests) covering caption presence, mock-backend values, stub-backend values (proving two backends produce two different displays), live refresh picking up backend mutations, the trial-zero-vs-None edge case, a no-hardcoded-state-strings source guard, and the four ABORT contract tests.
- Added `tests/test_architecture.py`, a permanent AST-based guard (5 tests) that parses every module under `src/perturbation_ui/` and fails the build if UI code imports ROS 2, if `widgets/` imports a concrete backend directly, if any module other than `main.py` imports `mock_backend`, or if the `backend/` package imports PySide6.
- Manually verified the guard actually catches a violation: temporarily added `import rclpy` to `status_banner.py`, confirmed `test_no_ros2_imports_anywhere_in_ui` failed with a message naming the exact file and import, then reverted with `git checkout --`.
- Full suite (01-01 + 01-02 + 01-03) is green at 35 tests (20 inherited + 10 + 5).

## Task Commits

Each task was committed atomically:

1. **Task 1: All five status fields, driven through the backend interface** — `3423f9a` (feat)
2. **Task 2: ABORT control — honest, prominent, and layout-stable for Phase 5** — `92fafc8` (feat)
3. **Task 3: Permanent architecture guard — UI may only reach the backend interface** — `9a269ed` (test)

**Plan metadata:** commit pending below (docs: complete plan)

## Files Created/Modified
- `src/perturbation_ui/widgets/status_banner.py` - extended to all five fields via `_FIELD_SPECS` + the `_add_field` loop; `refresh_from_backend()` reads all five getters with an explicit `is None` check for trial number; ABORT gets fixed size policy, minimum width, bold font, and a distinct objectName-scoped stylesheet; value labels get neutral objectName-scoped chip stylesheets
- `tests/test_status_banner.py` - 10 tests: 6 field/backend-round-trip tests (Task 1) + 4 ABORT contract tests (Task 2)
- `tests/test_architecture.py` - 5 AST-based architecture guard tests (Task 3): no ROS 2 imports in UI code, no direct backend import in `widgets/`, `mock_backend` imported only by `main.py`, `backend/` package is Qt-free, guard discovers ≥6 modules

## Decisions Made
- Split Task 1 and Task 2 changes to `status_banner.py`/`test_status_banner.py` into two separate commits (rather than one combined edit) so each task's own test file, committed at that point in history, passes standalone at the exact count the plan's acceptance criteria specify (6 tests after Task 1, 10 after Task 2).
- Kept the field order fixed via a module-level `_FIELD_SPECS` list rather than five separate `_add_field` calls, for less duplication while preserving the exact left-to-right order (hardware, controller, recording, experiment, trial) the plan requires.
- Gave value labels a neutral objectName-scoped stylesheet (chip look) with no colour semantics, per the plan's explicit "discretionary, no colour semantics now" instruction — Phase 5 can add colour-coding later using the same `#{key}Value` hook without touching layout code.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Reworded an implementation comment to avoid the literal substring "clicked"**
- **Found during:** Task 2 (ABORT finalisation, GREEN verification)
- **Issue:** Task 2's own automated verify script does a literal source-grep (`assert 'clicked' not in s`) to confirm no click handler was wired. The first implementation pass included an explanatory comment — `"No \`clicked\` handler is wired here"` — that used the literal word "clicked" in prose, which tripped the same literal check meant to catch a real `.clicked.connect(...)` wiring.
- **Fix:** Reworded the comment to `"No press handler is wired here"`, preserving the same documented intent without using the literal token the verify script searches for. This mirrors the identical class of issue documented in Plan 01-01's Deviations (the `widgets/__init__.py` docstring mentioning "rclpy" as prose).
- **Files modified:** `src/perturbation_ui/widgets/status_banner.py`
- **Verification:** Re-ran the plan's exact verify command (`assert 'clicked' not in s`) — passes; `python -m pytest tests/test_status_banner.py -q` still green at 10/10.
- **Committed in:** `92fafc8` (Task 2 commit)

---

**Total deviations:** 1 auto-fixed (1 Rule 1 bug)
**Impact on plan:** Comment wording only — no behavior change, no scope creep. No `clicked` signal connection exists anywhere in `status_banner.py`; the button remains fully inert.

## Issues Encountered
None beyond the one auto-fixed item above.

## Architecture Guard Verification (acceptance criterion)

Per the plan's Task 3 acceptance criteria, the guard's actual failure behavior was verified once locally:

1. Temporarily prepended `import rclpy` to `src/perturbation_ui/widgets/status_banner.py`.
2. Ran `python -m pytest tests/test_architecture.py::test_no_ros2_imports_anywhere_in_ui -q`.
3. Observed failure:
   ```
   AssertionError: ROS 2 imports found in UI code:
   src\perturbation_ui\widgets\status_banner.py imports banned ROS 2 module 'rclpy'
   ```
4. Reverted with `git checkout -- src/perturbation_ui/widgets/status_banner.py` (single-file revert, not a blanket reset).
5. Re-ran the full suite (`python -m pytest -q`) — 35/35 green, confirming the revert was clean.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- `StatusBanner` is fully complete per Phase 1's scope: all five backend-driven fields plus an honest, layout-stable, disabled ABORT control. Phase 5 (STATE-06) can wire a real click handler and call `setEnabled(True)` with zero layout change.
- `tests/test_architecture.py` is a permanent guard — it will run in every subsequent phase's test suite and fail immediately if any future code imports ROS 2 or a concrete backend into UI-facing modules, or lets Qt leak into `backend/`.
- The `_FIELD_SPECS` / `_add_field` pattern and the `#{key}Value` objectName hook are ready for Phase 5 to add live colour-coding without any layout rewrite.
- No blockers identified. This completes Phase 1 (all 3 plans: 01-01, 01-02, 01-03).

---
*Phase: 01-desktop-shell-persistent-status-bar*
*Completed: 2026-09-25*

## Self-Check: PASSED

All 3 claimed created/modified files (`src/perturbation_ui/widgets/status_banner.py`, `tests/test_status_banner.py`, `tests/test_architecture.py`) plus this SUMMARY.md verified present on disk. All three task commit hashes (`3423f9a` feat, `92fafc8` feat, `9a269ed` test) verified present in `git log --oneline --all`. No missing items.
