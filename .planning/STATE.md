---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: milestone
status: planning
stopped_at: Phase 2 replanned for ZIP library format (7 plans, plan-check passed)
last_updated: "2026-09-28T18:35:49.589Z"
last_activity: 2026-09-25
progress:
  total_phases: 5
  completed_phases: 0
  total_plans: 11
  completed_plans: 3
  percent: 0
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-09-24)

**Core value:** A researcher can independently select, preview, and trust the exact perturbation waveform assigned to every experimental variable, before it is ever applied to hardware.
**Current focus:** Phase 2 — setup tab — library loading & validation

## Current Position

Phase: 2
Plan: Not started
Status: Ready to plan
Last activity: 2026-09-25

## Roadmap Status

| # | Phase | Status | Plans | Progress |
|---|-------|--------|-------|----------|
| 1 | Desktop Shell & Persistent Status Bar | ◐ In progress | 3/4 | 75% |
| 2 | Setup Tab — Library Loading & Validation | ○ Not started | 0/? | 0% |
| 3 | Perturbation Selection, Extraction & Preview | ○ Not started | 0/? | 0% |
| 4 | Perturbation Buffer Preparation | ○ Not started | 0/? | 0% |
| 5 | Experiment State Machine & Software Safety Gating | ○ Not started | 0/? | 0% |

## Performance Metrics

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| Phase 01 P01 | 35min | 3 tasks | 17 files |
| Phase 01 P02 | 20min | 2 tasks | 7 files |
| Phase 01 P03 | 20min | 3 tasks | 3 files |

## Decisions

- Package legitimacy checkpoint (PySide6, pyqtgraph, pytest, pytest-qt) approved by human before installation.
- BackendInterface as a `@runtime_checkable typing.Protocol`, constructor-injected into widgets; `main.py` is the sole composition root permitted to import `MockBackend`.
- Status banner is a sibling of the QTabWidget in the central layout (never a child), keeping ABORT structurally unhideable by tab navigation.
- [Phase 01]: Five-tab TAB_SPECS registry completed; all tab modules follow the same apply_placeholder() pattern as SetupTab, no duplicated label-construction code
- [Phase 01]: Added bannerSeparator QFrame (HLine) between the status banner and tab workspace, and enabled QTabWidget.setDocumentMode(True), so the safety strip visually reads as a distinct strip
- [Phase 01]: StatusBanner Task 1/Task 2 commits kept separate so each task's own test file passes standalone at the exact count the plan's acceptance criteria specify (6 then 10).
- [Phase 01]: Added a permanent AST-based architecture guard (tests/test_architecture.py) that fails the build on any ROS2 or concrete-backend import into UI code, enforcing UISH-03 mechanically for all future phases.

## Session

**Stopped at:** Phase 2 replanned for ZIP library format (7 plans, plan-check passed)
**Resume file:** .planning/phases/02-setup-tab-library-loading-validation/02-01-PLAN.md
**Next step:** Execute Plan 01-04

## Notes

- GSD required agents (gsd-project-researcher, gsd-research-synthesizer, gsd-roadmapper) were not installed at project init time, so domain research (Steps 6-7) was skipped and this roadmap was generated inline instead of via the roadmapper agent. Run `npx get-shit-done-cc@latest --global` to install agents before planning phases if richer per-phase research is wanted.
- This roadmap covers only the v1 (mock-data, no-hardware) milestone. ROS 2/ros2_control integration and live hardware are deferred — see "Deferred (v2)" in ROADMAP.md.

---
*State initialized: 2026-09-24*
