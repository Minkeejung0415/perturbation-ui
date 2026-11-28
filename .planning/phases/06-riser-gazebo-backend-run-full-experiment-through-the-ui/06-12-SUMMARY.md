---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 12
status: complete
requirements-completed: [RISER-06, RISER-07, RISER-08]
---
# Plan 06-12: Trial orchestration

Implemented active-only strict chain deactivation, scalar parameter application with refusal checking, reconfiguration without unloading, provider/consumer activation, standing tare and final pendulum switch. Recorder waits for listening, cleans failed starts, publishes trial events, stops and requires metadata.yaml on finish.

RED c77119a failed on missing module; GREEN trial orchestration. Trial/architecture verification: **31 passed**. Added best-effort recorder finalization even if event publishing or multisine disable fails. No real recording/process launch, hardware, user changes or STATE/ROADMAP edits. No deviations. Full suite follows remaining plans.
