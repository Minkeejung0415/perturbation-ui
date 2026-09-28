---
phase: 02-setup-tab-library-loading-validation
plan: 02
subsystem: backend-interface + setup-ui
tags: [pyside6, pytest-qt, protocol, tdd, setup-tab]

# Dependency graph
requires:
  - phase: 02-setup-tab-library-loading-validation
    provides: 02-01 frozen library DTOs and load_library_zip walking slice
provides:
  - BackendInterface.load_library / get_library_metadata / clear_library
  - MockBackend delegating to load_library_zip with LIB-08 retention semantics
  - StubBackend configurable load_result / load_exception / load_calls / clear_calls / metadata
  - Interactive SetupTab (session fields, Open Library ZIP…, Load & Validate, status chip, VALID summary + table, INVALID inline list)
  - format_profile_ids, build_unexpected_error_box, show_unexpected_error module helpers
affects: [02-03 archive safety, 02-04 manifest schema, 02-05 CSV validation, 02-06 replace/reload flow, phase-03 selection/preview]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Constructor-injected BackendInterface into SetupTab (StatusBanner pattern)"
    - "Mutually exclusive result regions via _show_region(region)"
    - "Modal split into build_* (testable, no exec) + show_* (module-global, monkeypatchable)"
    - "Copy strings as module-level constants; profile display only through format_profile_ids"

key-files:
  created:
    - tests/test_backend_library.py
    - tests/test_setup_tab.py
  modified:
    - src/perturbation_ui/backend/interface.py
    - src/perturbation_ui/backend/mock_backend.py
    - tests/conftest.py
    - src/perturbation_ui/widgets/tabs/setup_tab.py
    - src/perturbation_ui/main_window.py
    - tests/test_tabs.py

key-decisions:
  - "SetupTab subclasses QScrollArea directly (objectName setupTab) with content widget setupContent"
  - "Load & Validate button text is stored as 'Load && Validate' so Qt displays a literal '&' instead of a mnemonic; the copy constant stays 'Load & Validate'"
  - "Unexpected exception path: chip INVALID, all result regions hidden, controls re-enabled, then the D-11 modal"
  - "During VALIDATING all result regions are hidden and only the validating helper shows"

patterns-established:
  - "UI tests locate widgets by objectName and use isVisibleTo(tab) for unshown widgets"
  - "Real dialogs never exec in tests: QFileDialog.getOpenFileName and setup_tab.show_unexpected_error are monkeypatched"

requirements-completed: [SETUP-01, SETUP-02, LIB-01, LIB-07, LIB-08]

# Metrics
duration: 5min
completed: 2026-09-28
---

# Phase 2 Plan 02: Backend Library Protocol + Interactive Setup Tab Summary

**`BackendInterface` gains `load_library`/`get_library_metadata`/`clear_library` (MockBackend delegates to `load_library_zip` and drops the library on any INVALID load), and the Setup placeholder is replaced by a real tab: session fields, Open Library ZIP… → Load & Validate, a NOT LOADED/VALIDATING/VALID/INVALID chip, a D-13 summary + D-14 variable table, or the full inline `✕` issue list.**

## Performance

- **Duration:** ~5 min
- **Started:** 2026-09-28T11:43:00-07:00
- **Completed:** 2026-09-28T11:47:35-07:00
- **Tasks:** 3
- **Files modified:** 8

## Accomplishments

- Protocol extension: three library methods with DTOs imported from the Qt-free `backend.library.models`; module docstring notes waveforms are not exposed until Phase 3.
- `MockBackend`: zero-arg `__init__`, real validation via `load_library_zip`, `self._library = library if result.ok else None` (LIB-08). Status getters byte-for-byte unchanged.
- `StubBackend`: defaulted dataclass fields so the six-keyword fixture is unchanged; default load result is INVALID "stub backend has no load result configured".
- `SetupTab`: all UI-SPEC objectNames, accent `#2f6fed` Load button with a grey-blue `:disabled` rule, semantic chip fills, monospace path/violation list, plain-text violation rendering (T-02-17), Session ID hint that never gates Load, Replace Library created hidden/disabled for 02-06.
- `MainWindow._build_tabs` injects `self.backend` into `SetupTab` only; `TAB_SPECS` unchanged.
- End-to-end tests with `SetupTab(MockBackend())`: valid ZIP → VALID + force_x/force_y rows; corrupt ZIP → `✕ library.zip: not a readable ZIP archive`.

## Task Commits

1. **Task 1: Protocol + MockBackend + StubBackend** — RED `8cb62c4` (test), GREEN `8766cb6` (feat)
2. **Task 2: RED — Setup tab behavior tests** — `982493c` (test)
3. **Task 3: GREEN — SetupTab UI, MainWindow injection, tabs test update** — `dee2e24` (feat)

## Files Created/Modified

- `src/perturbation_ui/backend/interface.py` — three Protocol methods + Phase 2 docstring paragraph
- `src/perturbation_ui/backend/mock_backend.py` — library retention via `load_library_zip`
- `tests/conftest.py` — StubBackend library fields/methods
- `tests/test_backend_library.py` — 10 protocol/load/no_repair/clear tests
- `src/perturbation_ui/widgets/tabs/setup_tab.py` — interactive Setup tab (~440 lines)
- `src/perturbation_ui/main_window.py` — `SetupTab(self.backend)` in `_build_tabs`
- `tests/test_setup_tab.py` — 22 session/connection/open_zip/load/invalid/unexpected/discover tests
- `tests/test_tabs.py` — placeholder tests iterate tabs 1..4; asserts Setup has no `placeholderMessage`

## Decisions Made

See `key-decisions` in frontmatter.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] "&" in "Load & Validate" rendered as a mnemonic**
- **Found during:** Task 3 (offscreen render check)
- **Issue:** `QPushButton` treats a single `&` as a keyboard-mnemonic marker, so the button displayed "Load  Validate" with an underlined space.
- **Fix:** Button text set to `LOAD_LABEL.replace("&", "&&")`; the RED test's exact `text() == "Load & Validate"` assertion was changed to compare the displayed label (`text().replace("&&", "&")`), included in the Task 3 commit.
- **Files modified:** setup_tab.py, tests/test_setup_tab.py
- **Commit:** dee2e24

**2. [Rule 1 - Bug] Horizontal scrollbar from unwrapped labels**
- **Found during:** Task 3 (offscreen render check)
- **Issue:** The Session ID hint label (no word wrap) forced the scroll content wider than the viewport.
- **Fix:** `setWordWrap(True)` on `sessionIdHint` and `libraryEmptyLabel`.
- **Commit:** dee2e24

**Total deviations:** 2 auto-fixed. **Impact:** No contract changes to 02-01 modules; no files outside `files_modified` touched.

## TDD Gate Compliance

- Task 1: RED `8cb62c4` (7 failing on missing StubBackend/MockBackend methods) → GREEN `8766cb6`.
- Tasks 2/3: RED `982493c` (20 failing: `SetupTab` took no backend / helpers missing; the status-strip and source-scan tests already passed against the placeholder) → GREEN `dee2e24`.

## Known Stubs

- `replaceLibraryButton` is created hidden and disabled with no handler — intentional; plan 02-06 wires Replace Library, the Reload / Validate Again label swap, and disabling Open Library ZIP… while VALID.

## Issues Encountered

None.

## Verification

- `python -m pytest tests/test_backend_library.py tests/test_status_banner.py tests/test_shell_smoke.py tests/test_architecture.py -q` → 32 passed
- `python -m pytest tests/test_setup_tab.py tests/test_tabs.py tests/test_banner_persistence.py tests/test_shell_smoke.py tests/test_architecture.py -q` → 47 passed
- `python -m pytest -q` → 107 passed
- setup_tab.py contains `#2f6fed`, `getOpenFileName`, `self.backend.load_library(`, `def show_unexpected_error`, `"Dismiss"`; main_window.py contains `SetupTab(self.backend)`
- Offscreen render of VALID and INVALID states checked: no horizontal overflow, result regions exclusive

## Next Phase Readiness

Every rule added by 02-03/02-04/02-05 surfaces automatically in the Setup tab's inline issue list; 02-06 can wire Replace/Reload on the existing objectNames.

## Self-Check: PASSED
