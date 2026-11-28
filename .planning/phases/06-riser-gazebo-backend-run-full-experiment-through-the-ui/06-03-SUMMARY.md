---
phase: 06-riser-gazebo-backend-run-full-experiment-through-the-ui
plan: 03
subsystem: backend
tags: [riser, configuration, yaml, tdd]
requires: [06-01]
provides:
  - Merged launch/spawner configuration with stock controller declarations preserved
  - Typed scalar trial changes, carried/override mass selection, stock restore values
affects: [06-06, 06-11, 06-13, 06-14]
key-files:
  created:
    - src/perturbation_ui/backend/riser/config_export.py
    - tests/test_riser_config_export.py
requirements-completed: [RISER-01, RISER-06, RISER-09]
completed: 2026-11-28
status: complete
---

# Phase 06 Plan 03: RISER configuration export

Pure Qt/ROS-free configuration translation merges stock controller and pendulum YAML with the Parameters document, exports typed per-trial changes, carries measured mass, and looks up stock restore values.

## Interrupted-run recovery

The prior run committed both tasks before its network interruption. This resume inspected the plan, earlier summaries, context, research, STATE, project rules, implementation, tests, and commit history. Neither task was duplicated or rewritten. The missing summary and final verification were completed directly on the existing main working tree and current branch.

## Task commits and TDD

- RED: `b23d705` - `test(06-03): add failing tests for RISER config export`; contains only the test file. Git history confirms the implementation module was absent at this commit. The original RED execution output was not available on resume, so a historical failing run is not claimed as newly observed.
- GREEN: `76e21da` - `feat(06-03): implement RISER config export`; contains only the implementation module. The resumed focused verification passed.
- REFACTOR: unnecessary; no production changes were made on resume.

## Behavior

- Preserves stock controller types, update rate, and array parameters; merges pendulum defaults and researcher RISER parameters; drops the UI-only node and rejects unknown nodes and researcher arrays.
- Writes controllers.merged.yaml atomically to an absolute directory with a generated-file header.
- Exports scalar trial parameters with float numeric values and bool flags, validates the absolute POSIX CSV path and positive finite sample period, and gives the library CSV period priority.
- Selects a positive explicit mass override or a valid carried measured mass; refuses unknown subject mass.
- Restores stock values and documented pendulum fallbacks, always including mass and perturbation safety keys, and reports unrestorable keys separately.

## Verification

- `python -m pytest -p no:cacheprovider -o addopts="" tests/test_riser_config_export.py tests/test_architecture.py -x -q`: **38 passed** in 5.90 s.
- Full suite: `python -m pytest -p no:cacheprovider -o addopts="" -q 2>&1 | Select-Object -Last 15`: **1569 passed, 2 skipped, 2 failed** in 175.34 s; 1573 total outcomes. PowerShell Select-Object is the available equivalent of the requested tail -15; the pytest exit code was preserved.
- Only failures: `tests/test_experiment_ui_flow.py::test_no_start_control` and `tests/test_generator_tab.py::test_labels_are_plain_text` (explicitly allowed pre-existing failures).
- Source checks: 16 test functions (minimum 12); one yaml.load call and one explicit Loader=yaml.SafeLoader; explicit UI_NODE drop present. Scoped git diff --check passed.
- No C/C++ targets changed, so no rebuild was applicable. No sudo, ROS/Gazebo launches, hardware interaction, branch changes, or background shells left running.

## Existing uncommitted files

No pre-existing file was edited or committed during this resume. The status snapshot at `C:/Users/owner/AppData/Local/Temp/claude/4f7abb82cfcc8af5/c685de51-5236-47ad-af8e-308e3536b4e3/scratchpad/pre-06-03-status.txt` was preserved; status matched it before summary creation.

Tracked modifications left untouched:
- docs/myrio-icm-stream.md
- src/perturbation_ui/backend/experiment/controller.py
- src/perturbation_ui/backend/icm_device_log.py
- src/perturbation_ui/backend/icm_ssh.py
- src/perturbation_ui/backend/icm_stream.py
- src/perturbation_ui/backend/mock_backend.py
- src/perturbation_ui/main.py
- src/perturbation_ui/widgets/tabs/live_monitor_tab.py
- tests/test_icm_device_log.py
- tests/test_icm_ssh.py
- tests/test_icm_stream.py

Existing untracked entries left untouched:
- .planning/phases/06-riser-gazebo-backend-run-full-experiment-through-the-ui/.gitkeep
- device/
- docs/riser-meeting-brief.html
- docs/riser-meeting-brief.md
- output/
- src/perturbation_ui/backend/icm_calibration.py
- src/perturbation_ui/backend/myrio_executor.py
- src/perturbation_ui/backend/myrio_link.py
- src/perturbation_ui/backend/myrio_playback.py
- src/perturbation_ui/backend/riser_ros.py
- src/perturbation_ui/backend/robot_interface.py
- src/perturbation_ui/widgets/tabs/robot_tab.py
- tests/test_icm_calibration.py
- tests/test_myrio_device.py
- tests/test_myrio_playback.py
- tmp/

## Deviations and scope

Recovery completed existing RED/GREEN commits rather than re-executing or recreating them. The full-suite output tail used the PowerShell equivalent. ROADMAP.md and STATE.md were not edited, as explicitly requested. The read-only riser-control-main tree was untouched. This completes plan 06-03 only; later Phase 06 plans remain outside this execution.

## Known stubs

None introduced in this plan.
