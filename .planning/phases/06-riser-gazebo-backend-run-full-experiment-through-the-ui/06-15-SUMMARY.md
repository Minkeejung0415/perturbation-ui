---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 15
status: complete
requirements-completed: [RISER-05, RISER-07, RISER-08, RISER-09, RISER-13]
---
# Plan 06-15: Trial driver

Added synchronous export/mass/session refusals, per-trial CSV preparation, typed configuration, recorder lifecycle, playback acknowledgement, trial status, abort finalization and executor-over-service integration. Active recordings are also finalized on shutdown.

RED a3713f8 failed on missing begin_trial. GREEN service trial driver. Service/trial/executor/architecture verification: **58 passed**. Added a two-trial deferred-worker regression: the next trial prepares behind the preceding recording's finalization without stale completion overwriting the new trial status. Windows fixture paths are converted before use as ROS CSV paths.

No real ROS/process/hardware operations, user changes or STATE/ROADMAP edits. Full suite follows composition. No scope deviations; extra lifecycle guards cover cancellation and shutdown.
