---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 07
status: complete
requirements-completed: [RISER-01, RISER-10]
---
# Plan 06-07: Process and ROS ports

Implemented owned process groups, bounded output reader, shutdown escalation, environment caching, and a lazy-import ROS adapter with private context, a single spin thread, bounded service waits, typed scalar parameters, and cached telemetry. Original riser_ros.py is untouched.

TDD RED e3cbad3 / GREEN 84af512 for processes; RED 1e7b503 / GREEN ROS adapter. Missing-module failures observed before implementation. Verification: **32 passed, 1 skipped** (ROS smoke needs sourced WSL and RISER_WS). No ROS/Gazebo launches or hardware. Source-level ROS adapter behavior still requires the planned real-target checkpoint. No deviations or existing user changes committed. STATE/ROADMAP untouched. Full-suite verification follows the remaining implementation plans.
