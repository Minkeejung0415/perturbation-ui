---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 04
status: complete
requirements-completed: [RISER-04]
---
# Plan 06-04: Participant visuals

Implemented visual-only SDF generation, structure/size validation, defaulted dimension provenance, and enabled Fixed leg/trunk lengths. Dynamics and joint limits remain unchanged; the optional pulse is disabled.

RED: 4a66510 (missing module plus disabled schema tests failed as expected). GREEN: participant generator/schema implementation. Focused SDF, parameter model/tab/backend and architecture suites: **126 passed**.

Deviations: updated the existing disabled-value persistence regression to account for leg/trunk fields now being enabled; aligned the head-pose assertion tolerance with the specified .6g output precision. No ROS launches, hardware, or C/C++ changes. Existing user changes untouched. STATE/ROADMAP unchanged by instruction. Full-suite verification follows the remaining implementation plans.
