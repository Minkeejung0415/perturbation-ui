# Perturbation Control Platform — Project Rules

## Project Goal

Build a researcher-facing perturbation experiment platform using ROS 2 and
ros2_control.

Researchers must be able to:

- load one perturbation library
- see the variables contained in that library
- independently select perturbation A-F or None for each variable
- visually preview the selected waveform
- configure and run an experiment
- monitor many experimental variables simultaneously
- safely arm, start, abort, and review experiments

Researchers should not need to understand ROS 2 CLI commands.

## Architecture Boundary

Keep these layers separated:

Researcher UI
    ↓
Experiment Manager
    ↓
Perturbation Library / Selection / Validation
    ↓
Prepared perturbation buffer
    ↓
---------------- REAL-TIME BOUNDARY ----------------
    ↓
ros2_control controller
    ↓
Hardware

The UI must NEVER become the real-time control loop.

## Real-Time Rules

Never perform these operations inside a ros2_control update loop:

- CSV parsing
- filesystem access
- blocking I/O
- GUI operations
- dynamic configuration
- unnecessary memory allocation

Perturbation waveforms must be loaded, validated, selected, and prepared
before real-time execution.

## Perturbation Data Model

A perturbation is uniquely identified by:

(variable, perturbation_id)

Example:

(force_x, C)
(force_y, A)
(elbow_torque, F)

C for force_x does NOT imply the same waveform as C for force_y.

Each variable may expose:

A
B
C
D
E
F
None

Do not hard-code a fixed number of variables.

The UI must generate variable controls dynamically from library metadata.

## Experiment State

Use an explicit state machine:

IDLE
READY
ARMED
RUNNING
COMPLETE
ABORTED
ERROR

Rules:

- START is impossible before ARMED.
- Perturbation configuration cannot change while RUNNING.
- ABORT must remain available while RUNNING.
- Invalid perturbation libraries cannot reach READY.

## Safety

Do not connect new code directly to physical experimental hardware until
the corresponding behavior has been tested with mock/simulated hardware.

Never bypass hardware or software safety limits merely to make a test pass.

Do not execute destructive system, hardware, or deployment commands without
explicit user approval.

## Development Workflow

GSD is the primary project workflow/orchestration system.

Follow the current GSD phase plan and acceptance criteria.

Do not silently expand a phase beyond its approved scope.

Every phase must have automated tests where practical and explicit
verification evidence before being declared complete.

## Technology Direction

Research UI:
Python + PySide6 + pyqtgraph

UI/backend boundary:
abstract interface first, rclpy adapter later

ros2_control real-time controller:
C++

Testing:
pytest for Python
gtest/ament tests for ROS/C++

Do not introduce additional frameworks without a concrete need.