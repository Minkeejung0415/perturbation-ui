---
phase: 01-desktop-shell-persistent-status-bar
plan: 01
subsystem: ui
tags: [pyside6, pyqtgraph, pytest, pytest-qt, qt-protocol, walking-skeleton]

# Dependency graph
requires: []
provides:
  - "Installable perturbation-ui package (pyproject.toml, hatchling, src/ layout)"
  - "BackendInterface Protocol — the sole UI-facing backend contract"
  - "MockBackend — honest stub implementation of BackendInterface"
  - "MainWindow shell: StatusBanner above QTabWidget, Setup tab active on launch"
  - "StatusBanner with backend-sourced experiment field and disabled ABORT control"
  - "TAB_SPECS module-level tab registry for later plans to append to"
  - "tests/conftest.py StubBackend + stub_backend fixture, offscreen Qt default"
  - "tests/test_shell_smoke.py — 7-test end-to-end shell contract, pytest-qt based"
affects: [01-02, 01-03, phase-02, phase-05]

# Tech tracking
tech-stack:
  added: [PySide6>=6.7, pyqtgraph>=0.13, pytest>=8, pytest-qt>=4.4, hatchling]
  patterns:
    - "BackendInterface as @runtime_checkable typing.Protocol; widgets receive it via constructor injection, never import a concrete backend"
    - "main.py is the sole composition root permitted to import MockBackend"
    - "Module-level TAB_SPECS: list[tuple[type[QWidget], str]] registry consumed by MainWindow._build_tabs()"
    - "One QWidget subclass per tab module under widgets/tabs/, even for placeholders"
    - "Status banner as a sibling of QTabWidget in the central QVBoxLayout, never a child of it"
    - "tests/conftest.py sets QT_QPA_PLATFORM=offscreen before any PySide6 import for headless CI"

key-files:
  created:
    - pyproject.toml
    - .gitignore
    - tests/conftest.py
    - tests/test_shell_smoke.py
    - src/perturbation_ui/__init__.py
    - src/perturbation_ui/__main__.py
    - src/perturbation_ui/main.py
    - src/perturbation_ui/main_window.py
    - src/perturbation_ui/backend/__init__.py
    - src/perturbation_ui/backend/interface.py
    - src/perturbation_ui/backend/mock_backend.py
    - src/perturbation_ui/widgets/__init__.py
    - src/perturbation_ui/widgets/status_banner.py
    - src/perturbation_ui/widgets/tabs/__init__.py
    - src/perturbation_ui/widgets/tabs/placeholder.py
    - src/perturbation_ui/widgets/tabs/setup_tab.py
  modified:
    - README.md

key-decisions:
  - "Package legitimacy checkpoint (PySide6, pyqtgraph, pytest, pytest-qt) approved by human in a prior session; carried forward without re-asking"
  - "widgets/__init__.py docstring reworded to avoid the literal substring 'rclpy' (documentation mention, not an import) after the literal source-grep purity check flagged it — see Deviations"

requirements-completed: [UISH-02, UISH-03]

# Metrics
duration: ~35min (this resumed session; Task 1 approval and initial file scaffolding occurred in a prior interrupted session)
completed: 2026-09-25
---

# Phase 1 Plan 01: ExpMaster Walking Skeleton Summary

**Runnable PySide6 desktop shell (`python -m perturbation_ui`) with a BackendInterface-driven status strip above a Setup-active QTabWidget, backed by a 7-test pytest-qt smoke suite (RED then GREEN).**

## Performance

- **Duration:** ~35 min (this resumed session)
- **Completed:** 2026-09-25T17:19:34Z
- **Tasks:** 3 (Task 1 checkpoint approved in prior session; Tasks 2-3 executed this session)
- **Files modified:** 17 (4 from Task 2, 13 from Task 3)

## Accomplishments
- Verified and confirmed the pre-existing Task 2 scaffold (`pyproject.toml`, `.gitignore`, `tests/conftest.py`, `tests/test_shell_smoke.py`) matched the plan's `<interfaces>` spec exactly, installed the dev environment, and confirmed genuine RED (`ModuleNotFoundError: No module named 'perturbation_ui'`) before committing.
- Implemented the full walking skeleton: `BackendInterface` Protocol, `MockBackend`, `MainWindow`, `StatusBanner`, `SetupTab`, placeholder helper, and the `main.py` composition root — all seven smoke tests pass (GREEN).
- Confirmed architectural purity: no widget module imports `MockBackend` or a ROS 2 client library; `main.py` is the only module that imports `MockBackend`; `MockBackend` satisfies `BackendInterface` at runtime via `isinstance`.
- Documented the run/test commands in `README.md`, including the headless `QT_QPA_PLATFORM=offscreen` note.

## Task Commits

Each task was committed atomically:

1. **Task 1: Package legitimacy gate** — no commit (approval-only checkpoint; approved in a prior session, see Checkpoint History below).
2. **Task 2: Scaffold package + test harness, failing RED smoke test** — `d929c51` (test)
3. **Task 3: Implement walking skeleton (GREEN)** — `b4aed90` (feat)

**Plan metadata:** commit pending below (docs: complete plan)

_TDD gate sequence confirmed: `test(01-01)` commit precedes `feat(01-01)` commit in `git log`._

## Checkpoint History

**Task 1 (checkpoint:human-verify, gate="blocking-human"):** Human approved all four packages (PySide6, pyqtgraph, pytest, pytest-qt) in a prior session before this run resumed. No `pip install` or dependency-file writes occurred before that approval. This checkpoint is not re-asked in this session per the resume instructions.

## Files Created/Modified
- `pyproject.toml` - hatchling build, `perturbation-ui` package metadata, PySide6/pyqtgraph deps, pytest/pytest-qt dev deps, `expmaster` console script, `[tool.pytest.ini_options]` (`testpaths=tests`, `pythonpath=src`, `qt_api=pyside6`)
- `.gitignore` - standard Python ignores (`__pycache__/`, `.pytest_cache/`, `build/`, `dist/`, `*.egg-info/`, `.venv/`, `venv/`)
- `tests/conftest.py` - sets `QT_QPA_PLATFORM=offscreen` before any PySide6 import; `StubBackend` dataclass + `stub_backend` fixture with distinctive non-mock values
- `tests/test_shell_smoke.py` - 7 pytest-qt tests covering window title/size, resizability, initial Setup tab, banner-above-tabs structure, backend-sourced experiment state (two backends), ABORT presence/disabled state, and `main` callability
- `src/perturbation_ui/backend/interface.py` - `BackendInterface`, `@runtime_checkable typing.Protocol` with six getters
- `src/perturbation_ui/backend/mock_backend.py` - `MockBackend` returning honest stub literals (`"N/A (mock)"`, `"NOT RECORDING"`, `"IDLE"`, `None`, `False`)
- `src/perturbation_ui/main_window.py` - `TAB_SPECS` registry (`[(SetupTab, "Setup")]`), `MainWindow` assembling `StatusBanner` + `QTabWidget` in a `QVBoxLayout`
- `src/perturbation_ui/widgets/status_banner.py` - `StatusBanner` with `experiment` field, `_add_field` helper, disabled/tooltipped `abort_button`, `refresh_from_backend()`
- `src/perturbation_ui/widgets/tabs/placeholder.py` - `apply_placeholder(widget, message)` centered word-wrapped label helper
- `src/perturbation_ui/widgets/tabs/setup_tab.py` - `SetupTab` using the placeholder helper with phase-number-free descriptive copy
- `src/perturbation_ui/main.py` - composition root: `QApplication`, `MockBackend()`, `MainWindow`, `app.exec()`
- `src/perturbation_ui/__main__.py` - `python -m perturbation_ui` entry point
- `README.md` - added `## Running` section documenting install/launch/test commands and the offscreen note

## Decisions Made
- Carried forward Task 1's prior-session human approval rather than re-prompting, per explicit resume instructions.
- Kept `StatusBanner` limited to only the `experiment` field plus ABORT in this plan (per plan scope) — the remaining four fields (hardware, controller, recording, trial) are explicitly deferred to Plan 01-03, using the same `_add_field` helper already in place.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Reinstalled editable package after src/ was created**
- **Found during:** Task 3 (GREEN verification)
- **Issue:** The Task 2 `pip install -e ".[dev]"` ran before `src/perturbation_ui/` existed. Hatchling's editable-install build silently produced no import-path registration (no `.pth`/finder for the package), so after Task 3 created `src/`, `python -c "from perturbation_ui.main import main"` failed with `ModuleNotFoundError: No module named 'perturbation_ui'` even though pytest (which sets `pythonpath=src` via ini options) still worked.
- **Fix:** Ran `pip install -e ".[dev]" --force-reinstall --no-deps` after `src/perturbation_ui` was populated, which correctly registered the editable import path.
- **Files modified:** none (environment-only fix)
- **Verification:** `python -c "from perturbation_ui.main import main; ..."` and the `isinstance(MockBackend(), BackendInterface)` check both pass after reinstall.
- **Committed in:** N/A (environment state, not a tracked file change)

**2. [Rule 1 - Bug] Reworded `widgets/__init__.py` docstring to avoid the literal substring "rclpy"**
- **Found during:** Task 3 (GREEN verification, UI-purity automated check)
- **Issue:** The plan's automated purity check (`'mock_backend' in text or 'rclpy' in text`) is a literal source-grep with no comment/docstring awareness. The original `widgets/__init__.py` docstring documented the architectural rule using the word `` `rclpy` `` as prose, which tripped the same literal check meant to catch real imports.
- **Fix:** Reworded the docstring to describe the rule ("a ROS 2 client library") without using the literal token, preserving the same documented constraint.
- **Files modified:** `src/perturbation_ui/widgets/__init__.py`
- **Verification:** Purity check script re-run — prints `UI purity OK`.
- **Committed in:** `b4aed90` (Task 3 commit)

### Plan Wording Clarification (not a code change)

The plan's Task 2 `<verify>` automated command chains `pytest --collect-only -q` (expecting 7+ collected tests) before the RED run. In a genuine greenfield state (no `src/perturbation_ui` package at all), a module-level `from perturbation_ui... import ...` failure in `tests/test_shell_smoke.py` causes pytest to report a **collection error** ("Interrupted: 1 error during collection"), not "7 tests collected, then failing" — this is standard pytest behavior for any import failure at module scope, and cannot be otherwise given the plan's own instruction not to write `src/` code in Task 2. The actual RED run (`python -m pytest tests/test_shell_smoke.py -q`) exits non-zero with exactly the expected signal described in the plan's `<behavior>` section: `ModuleNotFoundError: No module named 'perturbation_ui'` (the plan's example path was `perturbation_ui.main_window`; the actual top-level package is what's missing, which is the same class of failure). This was treated as RED_CONFIRMED and committed — no code change was needed, only this clarification.

---

**Total deviations:** 2 auto-fixed (2 Rule 1 bugs), plus 1 documented plan-wording clarification.
**Impact on plan:** Both auto-fixes were required to make the plan's own verification commands pass as intended; neither changed scope or behavior. No scope creep.

## Issues Encountered
None beyond the two auto-fixed items above.

## Known Stubs

These are intentional, plan-scoped stubs, not defects:
- `StatusBanner` only wires the `experiment` field in this plan; `hardware`, `controller`, `recording`, and `trial` fields are deliberately not built here — Plan 01-03 adds them via the same `_add_field` helper.
- `MainWindow.TAB_SPECS` contains only `(SetupTab, "Setup")`; Plan 01-02 appends Perturbations, Live Monitor, Safety, and Results.
- `SetupTab` renders only a placeholder message; real session configuration and library loading are Phase 2 scope.
- ABORT button is present and disabled by design (D-02); it becomes functional in Phase 5.

## User Setup Required

None - no external service configuration required. Local dev setup is `pip install -e ".[dev]"`.

## Next Phase Readiness
- `TAB_SPECS` registry and `_add_field` helper are in place for Plan 01-02 (remaining tabs) and Plan 01-03 (remaining status fields) to extend without touching shell structure.
- `BackendInterface` + `MockBackend` are the proven, sole data path for UI state — ready for Phase 5 to add a real state machine behind the same Protocol.
- No blockers identified.

---
*Phase: 01-desktop-shell-persistent-status-bar*
*Completed: 2026-09-25*

## Self-Check: PASSED

All 16 claimed created/modified source files verified present on disk. Both task commit hashes (`d929c51` test, `b4aed90` feat) verified present in `git log --oneline --all`. No missing items.
