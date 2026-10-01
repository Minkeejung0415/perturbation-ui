---
phase: 03-perturbation-selection-extraction-preview
plan: 06
subsystem: ui
tags: [pyside6, pyqtgraph, perturbations-tab, selection]
requires: [03-01, 03-02, 03-03, 03-04, 03-05]
provides:
  - PerturbationsTab (backend-injected; frozen contract for Phase 4 selection reads)
  - MainWindow wiring SetupTab.library_changed -> PerturbationsTab.on_library_changed
affects: [phase-04]
key-files:
  created: [tests/test_perturbations_tab.py]
  modified:
    - src/perturbation_ui/widgets/tabs/perturbations_tab.py
    - src/perturbation_ui/main_window.py
    - tests/test_tabs.py
requirements-completed: [PERT-01, PERT-02, PERT-03, PERT-04, PERT-05]
duration: n/a
completed: 2026-10-01
---

# Phase 3 Plan 06: Perturbations Tab Summary

Real Perturbations tab (empty/content stack, one VariableRow per variable, new SelectionModel per library change, single detail-refresh path, responsive splitter) wired into the shell via Setup's library_changed signal.

## Commits
- 6863fca test(03-06): failing end-to-end and tab tests (RED; 15 tests, new ones failed with TypeError/AttributeError/AssertionError)
- 31bbebb feat(03-06): real Perturbations tab (GREEN, non-integration tests)
- 0003aaf feat(03-06): wire Perturbations tab to Setup library changes (GREEN, integration tests + full suite green)

## Notes
- `_refresh_detail` is the sole caller of `DetailPanel.show_selection`.
- Content is shown only when metadata is present AND status is None/VALID (D-11 defensive).
- Integration exception test uses StubBackend; confirms tab is already empty when the error modal runs.
- test_tabs.py placeholder loops now start at index 2.

## Deviations from Plan
None. (Removed a stray helper from the test file before the RED commit.)

## Self-Check: PASSED
Full suite `python -m pytest -q` green at final code commit.
