---
phase: 6
slug: riser-gazebo-backend-run-full-experiment-through-the-ui
status: planned
nyquist_compliant: true
wave_0_complete: false
created: 2026-11-27
---

# Phase 6 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution. Derived from the
> Validation Architecture in 06-RESEARCH.md and the `<automated>` commands in the 17 plans.

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest + pytest-qt (`qt_api = "pyside6"`), config in `pyproject.toml` |
| **Quick run command** | `python -m pytest tests/test_riser_*.py tests/test_architecture.py -x -q` |
| **Full suite command** | `python -m pytest -q` |
| **Markers** | `ros` (skipped unless rclpy + `RISER_WS`), `gazebo` (manual, WSL, launches sim) |
| **Constraint** | All unit tests run on Windows without ROS via `tests/fakes_riser.py` |
| **Known pre-existing failures (out of scope)** | `test_experiment_ui_flow.py::test_no_start_control`, `test_generator_tab.py::test_labels_are_plain_text` |

## Sampling Rate

- **After every task commit:** quick command plus the test file of the module touched
- **After every plan wave:** `python -m pytest -q` (only the 2 known failures allowed)
- **Phase gate (before /gsd:verify-work):** full suite green except known failures + one recorded manual Gazebo run (launch → home → tare → spawn → weigh → engage → trial → abort → bag) from 06-17
- **Max feedback latency:** 60 seconds (no watch mode; gazebo e2e is opt-in)

## Per-Task Verification Map

| Plan | Task | Type | Name | Automated command |
|------|------|------|------|-------------------|
| 06-01 | 1 | auto | Task 1: Port contracts, settings and RobotSession contract | `pytest tests/test_riser_contracts.py tests/test_architecture.py -x` |
| 06-01 | 2 | auto | Task 2: In-memory fakes, stock-file fixtures and pytest markers | `pytest tests/test_riser_contracts.py -x` |
| 06-02 | 1 | auto | Task 1: RED — failing tests for AP-torque CSV export and channel roles | `pytest tests/test_riser_csv_export.py -x  (expected to FAIL at this step)` |
| 06-02 | 2 | auto | Task 2: GREEN/REFACTOR — implement csv_export.py | `pytest tests/test_riser_csv_export.py tests/test_architecture.py -x` |
| 06-03 | 1 | auto | Task 1: RED — failing tests for merge, trial changes, mass rule and st | `pytest tests/test_riser_config_export.py -x  (expected to FAIL at this step)` |
| 06-03 | 2 | auto | Task 2: GREEN/REFACTOR — implement config_export.py | `pytest tests/test_riser_config_export.py tests/test_architecture.py -x` |
| 06-04 | 1 | auto | Task 1: RED — failing tests for SDF generation/validation and schema r | `pytest tests/test_riser_participant_sdf.py tests/test_parameters_model.py -x  (expected to FAIL at this step)` |
| 06-04 | 2 | auto | Task 2: GREEN/REFACTOR — implement participant_sdf.py and re-enable th | `pytest tests/test_riser_participant_sdf.py tests/test_parameters_model.py tests/test_parameters_tab.py tests/test_mock_backend_parameters.py tests/test_architec` |
| 06-05 | 1 | auto | Task 1: paths.py (RED then GREEN) | `pytest tests/test_riser_paths.py -x` |
| 06-05 | 2 | auto | Task 2: commands.py (RED then GREEN) | `pytest tests/test_riser_commands.py tests/test_riser_paths.py tests/test_architecture.py -x` |
| 06-06 | 1 | auto | Task 1: RED — failing tests for layout generation and launch argv | `pytest tests/test_riser_plotjuggler.py -x  (expected to FAIL at this step)` |
| 06-06 | 2 | auto | Task 2: GREEN/REFACTOR — implement plotjuggler.py | `pytest tests/test_riser_plotjuggler.py tests/test_architecture.py -x` |
| 06-07 | 1 | auto | Task 1: SubprocessProcessPort with process-group ownership | `pytest tests/test_riser_process_port.py -x` |
| 06-07 | 2 | auto | Task 2: RclpyRosPort (lazy rclpy, private Context, spin thread) | `pytest tests/test_riser_ros_port.py tests/test_riser_process_port.py tests/test_architecture.py -x` |
| 06-08 | 1 | auto | Task 1: RED — failing executor tests with FakeTrialDriver and fake clo | `pytest tests/test_riser_executor.py -x  (expected to FAIL at this step)` |
| 06-08 | 2 | auto | Task 2: GREEN/REFACTOR — implement RiserExecutor | `pytest tests/test_riser_executor.py tests/test_architecture.py tests/test_executor.py -x` |
| 06-09 | 1 | auto | Task 1: RiserTab layout, enable rules and actions | `pytest tests/test_riser_tab.py tests/test_architecture.py -x` |
| 06-09 | 2 | auto | Task 2: AP mapping, preview-only roles, recording folder, error panel  | `pytest tests/test_riser_tab.py tests/test_architecture.py -x` |
| 06-10 | 1 | auto | Task 1: RED — failing bring-up tests | `pytest tests/test_riser_bringup.py -x  (expected to FAIL at this step)` |
| 06-10 | 2 | auto | Task 2: GREEN/REFACTOR — implement bringup.py | `pytest tests/test_riser_bringup.py tests/test_architecture.py -x` |
| 06-11 | 1 | auto | Task 1: RED — failing participant-step tests | `pytest tests/test_riser_participant.py -x  (expected to FAIL at this step)` |
| 06-11 | 2 | auto | Task 2: GREEN/REFACTOR — implement participant.py | `pytest tests/test_riser_participant.py tests/test_architecture.py -x` |
| 06-12 | 1 | auto | Task 1: RED — failing tests for reconfigure, recorder, playback and fi | `pytest tests/test_riser_trial.py -x  (expected to FAIL at this step)` |
| 06-12 | 2 | auto | Task 2: GREEN/REFACTOR — implement trial.py | `pytest tests/test_riser_trial.py tests/test_architecture.py -x` |
| 06-13 | 1 | auto | Task 1: abort.py (RED then GREEN) | `pytest tests/test_riser_abort.py -x` |
| 06-13 | 2 | auto | Task 2: worker.py job worker with abort preemption (RED then GREEN) | `pytest tests/test_riser_worker.py tests/test_riser_abort.py tests/test_architecture.py -x` |
| 06-14 | 1 | auto | Task 1: RED — failing service tests (allowed table, sequence, errors,  | `pytest tests/test_riser_service.py -x  (expected to FAIL at this step)` |
| 06-14 | 2 | auto | Task 2: GREEN/REFACTOR — implement RiserService (RobotSession half) | `pytest tests/test_riser_service.py tests/test_riser_contracts.py tests/test_architecture.py -x` |
| 06-15 | 1 | auto | Task 1: RED — failing TrialDriver and integration tests | `pytest tests/test_riser_service_trial.py -x  (expected to FAIL at this step)` |
| 06-15 | 2 | auto | Task 2: GREEN/REFACTOR — TrialDriver methods on RiserService | `pytest tests/test_riser_service_trial.py tests/test_riser_service.py tests/test_riser_executor.py tests/test_architecture.py -x` |
| 06-16 | 1 | auto | Task 1: Composition module, minimal main.py hook and MainWindow RISER  | `pytest tests/test_riser_wiring.py tests/test_shell_smoke.py tests/test_tabs.py tests/test_architecture.py -x` |
| 06-16 | 2 | auto | Task 2: Architecture guards for the RISER boundary + WSL documentation | `pytest tests/test_architecture.py -x` |
| 06-16 | 3 | auto | Task 3: Opt-in gazebo end-to-end test (run later in 06-17) | `pytest tests/test_riser_gazebo_e2e.py -rs` |
| 06-17 | 1 | checkpoint:human-verify | Task 1: Confirm the PlotJuggler ROS package is legitimate before insta | `MISSING — human legitimacy check (blocking-human); no automated equivalent` |
| 06-17 | 2 | checkpoint:human-action | Task 2: User installs WSL prerequisites (sudo is user-only) | `wsl -d Ubuntu-24.04 -- bash -lc 'source /opt/ros/jazzy/setup.bash && ~/expmaster-venv/bin/python -c "import PySide6, pyqtgraph, rclpy; print(1)" && ros2 pkg pre` |
| 06-17 | 3 | checkpoint:human-verify | Task 3: Gazebo end-to-end run (automated test + UI under WSLg) | `wsl -d Ubuntu-24.04 -- bash -lc 'cd /mnt/c/Users/owner/Documents/perturbation-ui && source /opt/ros/jazzy/setup.bash && source /mnt/c/Users/owner/Documents/rise` |

## Test Architecture (from 06-RESEARCH.md)

#### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest >=8 + pytest-qt (pyproject `[tool.pytest.ini_options]`, `pythonpath=["src"]`) |
| Config file | `pyproject.toml` |
| Quick run command | `pytest tests/test_riser_*.py -x` |
| Full suite command | `pytest` |
| Integration marker | `@pytest.mark.ros` (skipped unless `import rclpy` and `RISER_WS` env set); `@pytest.mark.gazebo` (manual, WSL, launches sim) |

#### Proposed Requirement IDs (derived from draft success criteria)
| Req ID | Behavior | SC |
|--------|----------|----|
| RISER-01 | UI launches/owns `control.launch.py` (merged config, plot_telemetry), shows progress/logs, clean SIGINT shutdown, attach to existing launch | 1 |
| RISER-02 | Homing completion + settle detected from `/rosout` and joint states; failures reported | 1 |
| RISER-03 | Empty-platform tare via `/ankle_wrench/tare` with success checking | 1 |
| RISER-04 | Participant SDF generated from Fixed subject params, validated (links/joint/plugin), spawned at settled pitch | 2 |
| RISER-05 | Force-plate weighing, `subject_mass_kg` shown, standing tare captured | 2 |
| RISER-06 | `inverted_pendulum` configured from Parameters (mass 0 = measured / carried override) and engaged by one strict switch | 3 |
| RISER-07 | AP-torque CSV export (strict validation), between-trial reconfigure, `play_perturbation`/`set_multisine` at trial start, completion via sim clock | 4 |
| RISER-08 | `ros2 bag record` per trial to user folder with default topics, clean stop, metadata verified | 5 |
| RISER-09 | ABORT: stop perturbation, deactivate pendulum, restore stock defaults, keep saved Parameters; Open Question 1 resolved | 5 |
| RISER-10 | Everything behind BackendInterface/RobotSession; mock backend still default and working; architecture test passes; adapter tested with fakes | 6 |
| RISER-11 | PlotJuggler live monitor launched with ExpMaster layout (no rosbag review) | plotting decision |
| RISER-12 | UI runs under WSLg; documented prerequisites; path handling | UI-in-WSL decision |
| RISER-13 | Non-AP library variables flagged preview-only; invalid export/session errors shown in the error panel, never repaired | 4 |

#### Phase Requirements -> Test Map
| Req ID | Test Type | Automated Command | File Exists? |
|--------|-----------|-------------------|-------------|
| RISER-01 | unit (launch cmd builder, merged YAML, fake ProcessPort: SIGINT->TERM->KILL escalation) | `pytest tests/test_riser_process.py` | Wave 0 |
| RISER-02 | unit (fake rosout/joint stream -> session transitions, timeouts, failure log) | `pytest tests/test_riser_session_homing.py` | Wave 0 |
| RISER-03/05 | unit (fake service responses incl. `success:false` messages) | `pytest tests/test_riser_session_tare_weigh.py` | Wave 0 |
| RISER-04 | unit (SDF generator keeps links/joint/plugin; rejects invalid) | `pytest tests/test_riser_participant_sdf.py` | Wave 0 |
| RISER-06/07 | unit (call-order assertions on FakeRosPort: Pattern 3 sequence, strict switch lists, param types) | `pytest tests/test_riser_reconfigure.py` | Wave 0 |
| RISER-07 | unit (CSV: zero endpoints, units, finite, cap, period) | `pytest tests/test_riser_csv_export.py` | Wave 0 |
| RISER-07 | unit (RiserExecutor with FakeClock + fake sim clock: STARTED/COMPLETED, fault->ERROR) | `pytest tests/test_riser_executor.py` | Wave 0 |
| RISER-08 | unit (bag command builder, unique dir, metadata check, fake process) | `pytest tests/test_riser_bag.py` | Wave 0 |
| RISER-09 | unit (abort preempts queue; stock default restore) | `pytest tests/test_riser_abort.py` | Wave 0 |
| RISER-10 | arch/regression | `pytest tests/test_architecture.py tests/test_experiment_controller.py tests/test_mock_backend_run.py` | exists |
| RISER-11 | unit (layout XML generation + topic list) | `pytest tests/test_riser_plotjuggler.py` | Wave 0 |
| RISER-12 | unit (paths helper) ; manual WSLg smoke | `pytest tests/test_riser_paths.py` | Wave 0 |
| RISER-13 | UI test pytest-qt (flag + error panel) | `pytest tests/test_robot_tab.py` | Wave 0 |
| end-to-end | integration (manual, WSL + Gazebo) | `pytest -m gazebo` | Wave 0 |

All unit tests must run on Windows without ROS: ports are Protocols with in-memory fakes; `os.killpg`/`signal.SIGINT`-group logic lives only in `process_port.py` and is tested via an injected `os`/`signal` shim.

#### Sampling Rate
- **Per task commit:** `pytest tests/test_riser_*.py tests/test_architecture.py -x`
- **Per wave merge:** `pytest`
- **Phase gate:** full suite green + one recorded manual Gazebo run (launch->home->tare->spawn->weigh->engage->trial->abort->bag) before `/gsd-verify-work`

#### Wave 0 Gaps
- [ ] `tests/test_riser_*.py` listed above + `tests/fakes_riser.py` (FakeRosPort, FakeProcessPort, FakeSimClock)
- [ ] `conftest` markers `ros`, `gazebo` registered
- [ ] WSL prerequisites checkpoint (apt + venv) - human action


## Manual-Only Verifications (06-17)

| Item | Why manual |
|------|------------|
| WSL prerequisites (PySide6, pyqtgraph, libxcb-cursor0, python3-venv/pip, ros-jazzy-plotjuggler-ros) | requires user-run `sudo apt`; Claude never runs sudo |
| Homing detection via `/rosout` (research assumption) | needs a live Gazebo process |
| PlotJuggler start behaviour / curve names | needs WSLg desktop |
| Participant held by strap between trials | physics behaviour in Gazebo |
