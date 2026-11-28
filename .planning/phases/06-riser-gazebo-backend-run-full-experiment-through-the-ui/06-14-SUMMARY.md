---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 14
status: complete
requirements-completed: [RISER-01, RISER-02, RISER-03, RISER-04, RISER-05, RISER-06, RISER-09, RISER-11, RISER-12]
---
# Plan 06-14: Session service

Implemented queued protocol actions, immutable locked snapshots, stock/config file resolution, full launch-to-engage sequence, attach ownership, carried-mass reengagement, abort/return-home, owned live plotting, errors and shutdown.

RED b581ac3 failed on missing module; GREEN session service. Session/contracts/architecture verification: **42 passed**. Existing user files and original RISER tree untouched; STATE/ROADMAP unchanged.

Deviation: reengagement from HOLDING uses its own guarded strict pendulum activation when calibration is inactive; first_engage intentionally requires calibration active and therefore cannot serve that path. Test command-path expectation accounts for Windows-to-WSL conversion. Full suite follows remaining plans; real ROS behavior remains pending 06-17.
