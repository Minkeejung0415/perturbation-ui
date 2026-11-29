---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 16
status: complete
requirements-completed: [RISER-10, RISER-12, RISER-13]
---
# Plan 06-16: Composition, boundary guards and WSL guide

Implemented opt-in --riser / EXPMASTER_BACKEND=riser selection, Linux guard, backend/executor/service composition, an optional RISER tab after Schedule, library/run/close wiring, architecture guards, WSL procedure and an opt-in real-target test. Mock remains the default.

## Commits

- ae8f439: RED wiring tests (missing composition module observed).
- 8010398: composition and MainWindow wiring.
- 3da8505: four RISER architecture guards.
- 217d073: WSL setup, workflow, recordings and limitations documentation.
- 5517499: opt-in Gazebo end-to-end test.

## Verification

- Wiring / shell smoke / existing tabs / original architecture: **36 passed**.
- Extended architecture guards: **20 passed**.
- Gazebo integration test on Windows: **1 skipped**, as required; no target run claimed.
- Full suite: `python -m pytest -p no:cacheprovider -o addopts="" -q 2>&1 | Select-Object -Last 15`: **1768 passed, 4 skipped, 2 failed** in 142.89 s (1774 total outcomes).
- Only failures: tests/test_experiment_ui_flow.py::test_no_start_control and tests/test_generator_tab.py::test_labels_are_plain_text, both explicitly allowed pre-existing failures.
- PowerShell Select-Object -Last 15 substitutes for unavailable tail -15; pytest's exit code was retained.
- git diff --check passed. No C/C++ targets changed; rebuild not applicable. No project compiler warnings introduced.

## Files left uncommitted

`src/perturbation_ui/main.py` is **left uncommitted - user to commit**. It already contained user modifications; this plan added one docstring sentence, one import, the RISER selection branch and optional session argument. Existing myRIO selection/functions remain intact. This file is essential for the --riser entry point in the current working tree.

All other pre-existing tracked/untracked changes in pre-06-03-status.txt are untouched, including mock_backend.py, experiment/controller.py, riser_ros.py, robot_tab.py, live_monitor_tab.py and myRIO modules. Final porcelain status matches that snapshot; main.py was already marked modified and intentionally remains so. No worktree/branch changes, broad staging, reset, restore or stash operations were used. STATE.md and ROADMAP.md remain unchanged by user instruction.

## Remaining phase checkpoint

Plans 06-01 through 06-16 now have committed summaries. Plan 06-17 is NOT complete: it requires explicit human package approval, user-run prerequisite installation, and target Gazebo/UI verification. No 06-17 completion summary is created.

Read-only prerequisite evidence: Ubuntu-24.04 apt-cache policy reports ros-jazzy-plotjuggler-ros is not installed; candidate 2.3.1-1noble.20261105.160945 is from packages.ros.org/ros2/ubuntu noble/main. The ROS Index https://index.ros.org/p/plotjuggler_ros/ lists Jazzy version 2.3.1 and https://github.com/PlotJuggler/plotjuggler-ros-plugins.git. These checks do not replace the plan's mandatory human approval. No sudo, ROS/Gazebo launch, hardware operation or package installation occurred.

## Deviations

Used feat(06-16) for the documentation commit to honor the user's allowed commit prefixes. Existing main.py modifications are deliberately uncommitted. Task 1 RED tests were committed separately. Off-target skips and prerequisite evidence are distinguished from target verification; research assumptions A1/A3/A7/A9 remain unverified until 06-17. No implementation stubs were introduced.
