---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 01
subsystem: backend
tags: [riser, ports, protocols, fakes, pytest-markers]
requires: []
provides:
  - RosPort / ProcessPort / ProcessHandle / TrialDriver Protocols and wait_for helper
  - RiserSettings, DEFAULT_BAG_TOPICS and controller-name constants
  - RobotSession Protocol, RobotSessionSnapshot, SessionStep, ACTION_* constants
  - In-memory fakes (tests/fakes_riser.py) and stock RISER fixtures
affects: [06-02, 06-03, 06-04]
key-files:
  created:
    - src/perturbation_ui/backend/riser/__init__.py
    - src/perturbation_ui/backend/riser/ports.py
    - src/perturbation_ui/backend/riser/settings.py
    - src/perturbation_ui/backend/robot_session.py
    - tests/fakes_riser.py
    - tests/test_riser_contracts.py
    - tests/fixtures/riser/controllers.yaml
    - tests/fixtures/riser/pendulum.yaml
    - tests/fixtures/riser/participant.sdf
    - tests/fixtures/riser/ap_perturbation_plot.xml
  modified:
    - pyproject.toml
metrics:
  tasks: 2
  completed: 2026-11-27
---

# Phase 6 Plan 01: RISER contracts Summary

Interface-first contracts (ROS/process/trial ports, RobotSession), settings, in-memory fakes, copied RISER fixtures and `ros`/`gazebo` pytest markers; all Qt-free and ROS-free.

## Commits
- Task 1: 94b9e01 feat(06-01) contracts, settings, RobotSession 94b9e01
- Task 2: 2303731 test(06-01) fakes, fixtures, markers

## Deviations from Plan
None in behavior. Process note: tests and implementation for Task 1 were written together and committed in a single feat commit, so there is no separate RED `test(...)` commit for Task 1.

## Uncommitted pre-existing changes (untouched)
All user modifications listed in the pre-start git status snapshot remain uncommitted and unedited.

## Known Stubs
None.

## Self-Check: PASSED
riser-control-main source tree unchanged (no files modified in the last 120 min).
