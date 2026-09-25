---
phase: 01-desktop-shell-persistent-status-bar
plan: 02
subsystem: ui
tags: [pyside6, pytest-qt, qt-layout, walking-skeleton]

# Dependency graph
requires:
  - phase: 01-desktop-shell-persistent-status-bar
    provides: "MainWindow shell, TAB_SPECS registry, placeholder helper, StatusBanner (Plan 01-01)"
provides:
  - "Full five-tab TAB_SPECS registry: Setup, Perturbations, Live Monitor, Safety, Results"
  - "PerturbationsTab, LiveMonitorTab, SafetyTab, ResultsTab placeholder modules — real modules a later phase fills in"
  - "bannerSeparator QFrame (HLine) between the status banner and tab workspace, QTabWidget.setDocumentMode(True)"
  - "tests/test_tabs.py — 7-test tab-shell contract (count, labels/order, classes, default tab, switchability, placeholder copy)"
  - "tests/test_banner_persistence.py — 6-test cross-tab persistence contract for the status strip, decoupled from Plan 01-03's field additions"
affects: [01-03, phase-02, phase-03, phase-05]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Every new tab module is a QWidget subclass using apply_placeholder(), identical to SetupTab's pattern — zero duplicated label-construction code"
    - "Persistence tests assert on current banner text/label-count generically (findChildren(QLabel)), never hardcoding specific field strings, so concurrent plans extending StatusBanner cannot break this test"

key-files:
  created:
    - src/perturbation_ui/widgets/tabs/perturbations_tab.py
    - src/perturbation_ui/widgets/tabs/live_monitor_tab.py
    - src/perturbation_ui/widgets/tabs/safety_tab.py
    - src/perturbation_ui/widgets/tabs/results_tab.py
    - tests/test_tabs.py
    - tests/test_banner_persistence.py
  modified:
    - src/perturbation_ui/main_window.py

key-decisions:
  - "TAB_SPECS extended to the full five-entry ordered list in one edit; _build_tabs() logic untouched, as required by the interfaces contract"
  - "bannerSeparator QFrame added at central-layout index 1 (banner stays index 0) to give the safety strip visual separation from the tab workspace, per CONTEXT <specifics>"
  - "status_banner.py deliberately left untouched this plan — owned by concurrently-running Plan 01-03"

patterns-established:
  - "Placeholder tab modules always end their message with '(planned)' and name the tab's eventual purpose (D-05), with no phase/version references (D-06), enforced by an automated banned-substring test"

requirements-completed: [UISH-01, UISH-02]

# Metrics
duration: ~20min
completed: 2026-09-25
---

# Phase 1 Plan 02: Five-Tab Shell & Status Strip Persistence Summary

**All five ExpMaster tabs (Setup, Perturbations, Live Monitor, Safety, Results) are navigable with descriptive placeholder copy, and the status strip is proven to be one genuinely persistent widget instance — same identity, same visible text — across every tab switch.**

## Performance

- **Duration:** ~20 min
- **Completed:** 2026-09-25T17:27:11Z
- **Tasks:** 2
- **Files modified:** 7 (5 created, 1 modified in Task 1; 1 created, 1 modified in Task 2 — main_window.py modified in both)

## Accomplishments
- Added `PerturbationsTab`, `LiveMonitorTab`, `SafetyTab`, `ResultsTab` — four real placeholder modules, each using the shared `apply_placeholder()` helper, each ending in "(planned)" with no roadmap/version references.
- Extended `TAB_SPECS` in `main_window.py` to the full ordered five-tab registry without touching `_build_tabs()`.
- Proved the status strip's persistence structurally and behaviorally: single `StatusBanner` instance, sibling (never child) of the tab widget, same object identity and same rendered label text across all five tabs, visible on every tab.
- Added a `bannerSeparator` `QFrame` (HLine) between the banner and the tab workspace, and enabled `QTabWidget.setDocumentMode(True)`, so the safety strip visually reads as a distinct strip rather than a decorative header — without touching `status_banner.py`, which Plan 01-03 owns this wave.
- Verified manually (headless, offscreen) that `MainWindow` launches with title "ExpMaster", five tabs in the exact required order, Setup active by default, and the banner visible after switching to every tab.

## Task Commits

Each task was committed atomically:

1. **Task 1: All five tabs navigable with descriptive placeholder content** — `b72e5e3` (feat)
2. **Task 2: Prove the status strip is persistent and unchanged across all five tabs** — `a90ee87` (test)

**Plan metadata:** commit pending below (docs: complete plan)

## Files Created/Modified
- `src/perturbation_ui/widgets/tabs/perturbations_tab.py` - `PerturbationsTab` placeholder, "per-variable profile selection and waveform preview (planned)"
- `src/perturbation_ui/widgets/tabs/live_monitor_tab.py` - `LiveMonitorTab` placeholder, "real-time signal graphs (planned)"
- `src/perturbation_ui/widgets/tabs/safety_tab.py` - `SafetyTab` placeholder, "hardware, controller, and limit status (planned)"
- `src/perturbation_ui/widgets/tabs/results_tab.py` - `ResultsTab` placeholder, "completed trials and export (planned)"
- `src/perturbation_ui/main_window.py` - `TAB_SPECS` extended to five entries; added `bannerSeparator` `QFrame` at layout index 1; `self.tabs.setDocumentMode(True)`
- `tests/test_tabs.py` - 7 tests: tab count, labels/order, widget classes, default tab, per-tab switchability, descriptive placeholder presence, no banned roadmap substrings
- `tests/test_banner_persistence.py` - 6 tests: single banner instance, sibling-not-child relationship, layout ordering, identity survives tab switches, text identical across tabs (generic, no hardcoded field strings), visible on every tab

## Decisions Made
- Kept `status_banner.py` completely untouched, per the plan's concurrency constraint with Plan 01-03; all persistence assertions were satisfiable purely through `main_window.py` layout changes.
- Wrote `test_banner_text_identical_on_every_tab` against `findChildren(QLabel)` generically rather than any specific field/label count, so it stays correct once Plan 01-03 adds more status fields later (per the orchestrator's concurrency note).

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- The five-tab shell structure is final; Phases 2, 3, and 5 fill `setup_tab.py`, `perturbations_tab.py`, `live_monitor_tab.py`/`safety_tab.py`/`results_tab.py` bodies without touching `main_window.py` or `TAB_SPECS` again.
- `status_banner.py` remains exactly as Plan 01-01 left it, ready for Plan 01-03 (running next, same wave) to add the remaining four status fields via the existing `_add_field` helper.
- No blockers identified.

---
*Phase: 01-desktop-shell-persistent-status-bar*
*Completed: 2026-09-25*

## Self-Check: PASSED

All 8 claimed created/modified files verified present on disk. Both task commit hashes (`b72e5e3` feat, `a90ee87` test) verified present in `git log --oneline --all`. No missing items.
