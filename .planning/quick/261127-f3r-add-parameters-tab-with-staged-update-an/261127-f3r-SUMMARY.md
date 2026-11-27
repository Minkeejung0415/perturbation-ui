---
phase: quick-261127-f3r
plan: 01
status: complete
completed: 2026-11-27
---

# Quick 261127-f3r: Parameters tab Summary

Parameters tab (first/default) backed by a Qt-free ros__parameters model: bundled schema + per-user values YAML + custom-schema sidecar, backend-enforced Fixed/Before/read-only locks, staged Update/Revert, Setup-style error panel.

## Commits
- 96a4e52 parameter model + schema + tests
- 97435ec BackendInterface get_parameters/update_parameters, StubBackend, autouse env fixture, mock backend tests
- a4b981c arm_length_m Fixed Subject parameter (Revision 3 addition; only mass field remains inverted_pendulum.mass)
- 1ccbb57 ParametersTab, main_window registration (first tab), tests
- e1c72f8 tests assuming Setup was tab 0 updated (test_shell_smoke, test_setup_tab)

## Files left UNCOMMITTED (pre-existing user changes)
- src/perturbation_ui/backend/mock_backend.py: edited minimally (parameters_path kwarg, ParameterStore, get/update_parameters, fixed latch on successful arm_trial/arm_schedule, unlock on reset_session True / load_library / clear_library). The committed Protocol and tests/test_mock_backend_parameters.py depend on this uncommitted change.
- main.py untouched. Post-work `git status --porcelain` is identical to the pre-work snapshot.

## File locations
- Values: $EXPMASTER_PARAMETERS_PATH, else %APPDATA%/ExpMaster/parameters.yaml (Windows), else ~/.config/expmaster/parameters.yaml
- Custom-parameter sidecar: parameters.custom-schema.yaml next to it
- RISER-mapped params under inverted_pendulum / ankle_wrench; extras and custom under expmaster_ui. Safety limits never written.

## Tests
Full suite: 1515 collected, 1513 passed, 2 failed. Both failures are pre-existing (same two failed in the baseline run before any change; files not touched by me):
- tests/test_experiment_ui_flow.py::test_no_start_control ("start recording" button from user's live_monitor_tab changes)
- tests/test_generator_tab.py::test_labels_are_plain_text

## Deviations
- [Rule 3] test_shell_smoke.py and test_setup_tab.py asserted Setup is the initial tab; updated to match the Parameters-first decision.
- Revision 3 arm_length_m added to schema (via coordinator message).
- Hatch wheel includes the .yaml (whole package dir); no pyproject change.

## Known Stubs
None.

## Self-Check: PASSED
