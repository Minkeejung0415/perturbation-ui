---
phase: 02-setup-tab-library-loading-validation
plan: 06
subsystem: setup-ui
tags: [pyside6, setup-tab, replace-library, reload, lib-08, ast-guard, tdd]

# Dependency graph
requires:
  - phase: 02-setup-tab-library-loading-validation
    provides: "02-02 SetupTab (loadValidateButton, hidden replaceLibraryButton, StubBackend); 02-01/03/04/05 in-memory loader with inline issues"
provides:
  - Reload / Validate Again label swap (same loadValidateButton) re-validating the same ZIP through the backend
  - Open Library ZIP… disabled while VALID or VALIDATING
  - Replace Library (visible/enabled only in VALID) with confirmation, backend clear, and reopened *.zip dialog
  - Module-level build_replace_confirmation / confirm_replace_library
  - LIB-08 end-to-end no_repair regression tests over valid, corrupt, zip-slip, duplicate-YAML-key, and NaN archives
  - Permanent AST guard banning extraction, temp dirs, and non-strict YAML under backend/library
affects: [phase-03 selection/preview (Setup library lifecycle), phase-04 prepared buffer]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Setup control enablement and primary-CTA label are derived in one place (_update_controls) from the current Library Status and the validating flag"
    - "Modal confirmations are split into a build_* constructor (inspectable, never exec'd in tests) and a thin exec wrapper looked up as a module global so tests can monkeypatch it"

key-files:
  created: []
  modified:
    - src/perturbation_ui/widgets/tabs/setup_tab.py
    - tests/test_setup_tab.py
    - tests/test_library_loader.py
    - tests/test_architecture.py

key-decisions:
  - "Reload / Validate Again shows exactly while Library Status is VALID (after INVALID the label is Load & Validate, per the plan's stricter reading of the UI-SPEC enablement table)"
  - "During VALIDATING the chip is not VALID, so Replace is hidden+disabled and the label reverts for the (synchronous) duration of the call"
  - "Keep Current Library is both the default and the escape button of the Replace confirmation (non-destructive default, T-02-22)"
  - "Results are rendered before _finish_validating so control state is recomputed against the final status"

patterns-established:
  - "no_repair tests: snapshot SHA-256 + tmp_path tree, forbid tempfile/ZipFile.extract* via monkeypatch, os.remove immediately after load"

requirements-completed: [SETUP-01, LIB-01, LIB-08]

# Metrics
duration: 8min
completed: 2026-09-28
---

# Phase 2 Plan 06: Replace / Reload and LIB-08 No-Repair Guards Summary

**After a VALID load the Setup tab's primary button becomes "Reload / Validate Again", Open Library ZIP… locks, and a neutral "Replace Library" button asks "Replace library?" before clearing the backend library, path, and results (session fields kept) and reopening the *.zip dialog — while parametrized `no_repair` tests and a permanent AST guard prove the loader never alters, extracts, or holds the archive.**

## Performance

- **Duration:** ~8 min
- **Started:** 2026-09-28T12:02:00-07:00
- **Completed:** 2026-09-28T12:10:00-07:00
- **Tasks:** 2
- **Files modified:** 4

## Accomplishments

- D-07 / UI-SPEC enablement table complete: Open enabled only in NOT LOADED/INVALID and not VALIDATING; Load/Reload enabled with a path and not VALIDATING; Replace visible+enabled only in VALID; everything disabled during VALIDATING.
- Replace flow: confirm → `backend.clear_library()` → empty path, NOT LOADED chip, empty-state shown, label restored, Open re-enabled → file dialog opened once; cancel leaves NOT LOADED with an empty path; choosing a file sets the path without auto-loading (D-05). Dismiss changes nothing.
- LIB-08 proven across every validator stage (archive, zip-slip entry, manifest YAML, CSV values): ZIP bytes and directory tree unchanged, no temp/extract API called, archive deletable immediately, invalid → `metadata is None` and `loaded is None`; MockBackend drops a prior valid library on an invalid load.
- `test_library_service_never_extracts_or_loads_unsafe_yaml` guards `backend/library` (7 modules discovered) against `extract*`, temp-dir APIs, `safe_load`/`full_load`/`unsafe_load`/`load_all`, and `yaml.load` without `Loader=`; verified it fires on a synthetic offender.

## Task Commits

1. **Task 1 RED: failing reload/replace tests** - `b1c5690` (test)
2. **Task 1 GREEN: Replace Library + Reload / Validate Again** - `f4a7f44` (feat)
3. **Task 2: LIB-08 no_repair guards + library AST guard** - `7efdd94` (test; regression guards, no RED gate per plan)

## Files Created/Modified

- `src/perturbation_ui/widgets/tabs/setup_tab.py` - status tracking, label swap, enablement, Replace handler, confirmation helpers
- `tests/test_setup_tab.py` - 10 reload/replace tests (confirm and file dialog monkeypatched)
- `tests/test_library_loader.py` - 20 parametrized `no_repair` tests + MockBackend invalid-after-valid test
- `tests/test_architecture.py` - new library AST guard (existing guards unchanged)

## Decisions Made

See key-decisions in frontmatter.

## Deviations from Plan

None - plan executed exactly as written.

## TDD Gate Compliance

Task 1: `test(02-06)` RED commit `b1c5690` (8 of 10 new tests failing; the 2 passing asserted already-true NOT LOADED/INVALID behavior) followed by `feat(02-06)` GREEN commit `f4a7f44`. Task 2 is explicitly non-TDD regression guards (passed on first run, no library fix needed).

## Verification

- `python -m pytest tests/test_setup_tab.py tests/test_tabs.py tests/test_architecture.py -q` → 43 passed
- `python -m pytest tests/test_library_loader.py tests/test_architecture.py -q` → 35 passed
- `python -m pytest -q` → 283 passed

## Issues Encountered

None.

## Next Phase Readiness

Setup tab interaction contract and LIB-08 are complete; ready for 02-07.

## Self-Check: PASSED

- FOUND: src/perturbation_ui/widgets/tabs/setup_tab.py, tests/test_setup_tab.py, tests/test_library_loader.py, tests/test_architecture.py
- FOUND commits: b1c5690, f4a7f44, 7efdd94
