---
quick_id: 261209-2dx
status: complete
date: 2026-12-09
commits: [8c1904b, 57c0016, 90297fe]
---

# Quick 261209-2dx: Retarget RISER adapter to riser-control a6e1541

Phase 7 was verified against backend snapshot 73804b1. Backend `development` a6e1541 (2026-12-08) removed `~/return_to_vertical` and no longer loads plotting controllers on the real EtherCAT launch. This task retargets the adapter.

## Changes
- End-of-trial return and ABORT call `/inverted_pendulum/return_to_home` (no alias for the removed service). `prepare_dev_trial` refuses a trial when `home_position_rad` is missing, non-zero, or written by the UI, so the settle check against 0 stays valid.
- REAL profile `active_at_ready` = `{ankle_wrench}`; `calibration_controller` and `inverted_pendulum` stay required as loaded. Gazebo and mock-bench profiles unchanged (asserted).
- `DEV_WORKSPACE_RELATIVE` = `riser-control/install/setup.bash` (WSL build of a6e1541 at `~/riser-control`).
- Fakes mirror a6e1541 (HOLDING / RETURN_TO_HOME, home 0, removed service refused).
- Docs: `docs/riser-real-robot.md`, `docs/riser-gazebo.md`, 07-22 Task 1 now use `control.launch.py backend:=ethercat commissioning_disabled:=1 calibrate:=true enabled_axes:=... force_plates:=true pendulum_mode:=footplate` (calibrate:=true is what loads the calibration and pendulum controllers on ethercat), plus prerequisites 6 (telemetry-loss response) and 7 (`rosbag2_recorder`).

## Verification
- Quick set `pytest -k "riser or architecture or robot"`: all pass (2 skips).
- Full suite: 33 failures, identical set to baseline e316d2d (pre-existing, non-riser files); no new failures.
- Live Gazebo UI re-run against a6e1541: recorded separately (orchestrator).

## Deviations
- Tasks 1 and 2 share one commit (common `settings.py`).
- Readiness hint avoids the literal `commissioning_disabled:=` because the architecture test forbids it in `src`.
- Tests were added with the implementation rather than as separate failing-first commits.
