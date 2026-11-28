---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 05
status: complete
requirements-completed: [RISER-01, RISER-08, RISER-12]
---
# Plan 06-05: Paths and command builders

Implemented pure Windows/WSL path conversion, control-character rejection, session-directory validation, simulation-only launch/spawn argv, bag command/unique destinations/finalization checks, quoted environment probes and ROS package/env helpers.

TDD: RED 6b432a6 then GREEN 2b7a0c0 (paths); RED 3982712 then GREEN 953c080 (commands). Each RED run failed on its missing module. Combined path/command/architecture verification: **48 passed**. No external processes launched by these pure tests. No deviations, user changes touched, or STATE/ROADMAP edits. Full-suite verification follows the remaining implementation plans.
