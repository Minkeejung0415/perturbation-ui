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

<!-- GSD:project-start source:PROJECT.md -->
## Project

**Perturbation Experiment Control Platform**

A researcher-facing desktop application (Python + PySide6 + pyqtgraph) that lets
a lab group load a perturbation library, independently choose a perturbation
profile (A-F or None) for each experimental variable, preview the resulting
waveforms, and — eventually — run and monitor experiments through ROS 2 and
ros2_control. It replaces the lab's current LabVIEW-based workflow. Early
phases work entirely against mock perturbation data and mock hardware; ROS 2
integration and physical hardware come later, behind an abstract backend
interface.

**Core Value:** A researcher can independently select, preview, and trust the exact
perturbation waveform assigned to every experimental variable, before it is
ever applied to hardware.

### Constraints

- **Tech stack**: Python + PySide6 + pyqtgraph for the researcher UI — required by the team; UI/backend boundary is an abstract interface first, with an `rclpy` adapter added later
- **Architecture boundary**: UI code must never depend on ROS 2 directly in Phase 1 — the abstract backend interface is what makes the later mock→ROS2 swap possible without a UI rewrite
- **Real-time safety**: CSV parsing, filesystem access, blocking I/O, GUI operations, dynamic configuration, and unnecessary allocation are forbidden inside any future `ros2_control` update loop — waveforms must be fully prepared before real-time execution begins
- **Hardware safety**: no physical hardware interaction, motor commands, or destructive system operations without explicit approval — mock data and mock hardware only until the corresponding behavior is tested
- **Data model extensibility**: variable count and profile count/names must be discovered from library metadata at runtime, never hardcoded
- **Validation strictness**: invalid libraries must be rejected with specific, actionable errors — never silently repaired
- **Testing**: pytest for Python components; gtest/ament for the future ROS 2/C++ controller
<!-- GSD:project-end -->

<!-- GSD:stack-start source:STACK.md -->
## Technology Stack

Technology stack not yet documented. Will populate after codebase mapping or first phase.
<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->
## Conventions

Conventions not yet established. Will populate as patterns emerge during development.
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->
## Architecture

Architecture not yet mapped. Follow existing patterns found in the codebase.
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->
## Project Skills

No project skills found. Add skills to any of: `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, `.github/skills/`, or `.codex/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->
## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:
- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->

<!-- GSD:profile-start -->
## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
