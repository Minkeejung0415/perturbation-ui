# Phase 07 test baseline

## Pre-triage baseline

Date: 2026-12-05 (America/Vancouver)

HEAD: 79eeb07d438812d7385b30bbd0b55d5d41a6d307

Working tree before tests (verbatim porcelain):

```text
 M docs/myrio-icm-stream.md
 M docs/riser-gazebo.md
 M src/perturbation_ui/backend/experiment/controller.py
 M src/perturbation_ui/backend/icm_device_log.py
 M src/perturbation_ui/backend/icm_ssh.py
 M src/perturbation_ui/backend/icm_stream.py
 M src/perturbation_ui/backend/mock_backend.py
 M src/perturbation_ui/backend/riser/process_port.py
 M src/perturbation_ui/backend/riser/settings.py
 M src/perturbation_ui/main.py
 M src/perturbation_ui/main_window.py
 M src/perturbation_ui/widgets/tabs/live_monitor_tab.py
 M src/perturbation_ui/widgets/tabs/parameters_tab.py
 M src/perturbation_ui/widgets/tabs/schedule_run_strip.py
 M tests/test_icm_device_log.py
 M tests/test_icm_ssh.py
 M tests/test_icm_stream.py
 M tests/test_parameters_tab.py
 M tests/test_riser_process_port.py
 M tests/test_riser_wiring.py
 M tests/test_setup_tab.py
 M tests/test_tabs.py
?? .planning/phases/06-riser-gazebo-backend-run-full-experiment-through-the-ui/.gitkeep
?? .planning/phases/07-riser-dev-backend-alignment-real-robot-and-gazebo-through-on/.gitkeep
?? device/
?? docs/riser-meeting-brief.html
?? docs/riser-meeting-brief.md
?? log/
?? output/
?? src/perturbation_ui/backend/icm_calibration.py
?? src/perturbation_ui/backend/myrio_executor.py
?? src/perturbation_ui/backend/myrio_link.py
?? src/perturbation_ui/backend/myrio_playback.py
?? src/perturbation_ui/backend/riser_ros.py
?? src/perturbation_ui/backend/robot_interface.py
?? src/perturbation_ui/widgets/tabs/models_tab.py
?? src/perturbation_ui/widgets/tabs/robot_tab.py
?? tests/test_icm_calibration.py
?? tests/test_myrio_device.py
?? tests/test_myrio_playback.py
?? tmp/
```

Quick command: `python -m pytest tests -k "riser or architecture or robot" -q -p no:cacheprovider`

Quick-suite summary: 275 passed, 0 failed, 0 errors, 2 skipped; exit 0.

Full command: `python -m pytest tests -q -p no:cacheprovider -rfE`

Full-suite summary: 1742 passed, 18 failed, 15 errors, 4 skipped; exit 1.

The project adds `-q` through pyproject.toml, suppressing the numeric summary at this verbosity. Counts above are computed from pytest progress outcome characters; the quick collection check independently confirms 277 selected tests. Full progress accounts for 1779 tests.

### Failing tests

- `tests/test_abort_flow.py::test_abort_from_setup_tab_while_running`
- `tests/test_experiment_ui_flow.py::test_no_start_control`
- `tests/test_generator_sample_library.py::test_four_perturbation_types_save_load_and_downstream_choices`
- `tests/test_generator_sample_library.py::test_sample_extend_save_over_original`
- `tests/test_generator_sample_library.py::test_empty_generator_does_not_change_loaded_library`
- `tests/test_generator_tab.py::test_labels_are_plain_text`
- `tests/test_generator_tab.py::test_end_to_end_save_and_load_without_library`
- `tests/test_generator_tab.py::test_save_shared_library_needs_no_replace_confirmation`
- `tests/test_generator_tab.py::test_accepted_replace_loads_new_library`
- `tests/test_library_run_lock.py::test_setup_controls_locked_while_armed_and_running`
- `tests/test_library_run_lock.py::test_setup_controls_restore_after_complete`
- `tests/test_library_run_lock.py::test_lock_follows_run_controls_not_state_strings`
- `tests/test_perturbations_tab.py::test_integration_load_select_replace_end_to_end`
- `tests/test_perturbations_tab.py::test_integration_exception_after_valid_load_shows_empty_page`
- `tests/test_schedule_integration.py::test_e2e_cleared`
- `tests/test_schedule_integration.py::test_browser_never_feeds_schedule`
- `tests/test_shared_working_library.py::test_shared_library_updates_without_writing[setup]`
- `tests/test_shared_working_library.py::test_shared_library_updates_without_writing[generator]`
- `tests/test_perturbations_sample_library.py::test_every_offered_pair_matches_csv_exactly`
- `tests/test_perturbations_sample_library.py::test_combo_offers_manifest_profiles_per_variable`
- `tests/test_perturbations_sample_library.py::test_limit_lines_follow_declared_limits`
- `tests/test_perturbations_sample_library.py::test_header_metadata_for_force_x_profile_c`
- `tests/test_perturbations_sample_library.py::test_profile_a_flat_trace_distinct_from_none`
- `tests/test_perturbations_sample_library.py::test_reload_resets_selections_and_focus`
- `tests/test_schedule_sample_library.py::test_columns_and_choices_follow_manifest`
- `tests/test_schedule_sample_library.py::test_quick_check_is_a_one_step_schedule`
- `tests/test_schedule_sample_library.py::test_four_step_example_is_valid`
- `tests/test_schedule_sample_library.py::test_invalid_duration_flagged_not_rounded`
- `tests/test_schedule_sample_library.py::test_replace_with_different_library_starts_empty_schedule`
- `tests/test_schedule_sample_library.py::test_multi_trial_schedule_is_valid`
- `tests/test_schedule_sample_library.py::test_multi_trial_library_replacement_clears_every_trial`
- `tests/test_schedule_sample_library.py::test_rest_time_off_the_sample_grid_is_flagged`
- `tests/test_schedule_sample_library.py::test_clearing_library_clears_the_trials`

## Post-triage baseline

Date: 2026-12-05 (America/Vancouver)

HEAD: f88f552bb04fa0c2378f84e76fe777c90de53d0c

```text
?? .planning/phases/06-riser-gazebo-backend-run-full-experiment-through-the-ui/.gitkeep
?? .planning/phases/07-riser-dev-backend-alignment-real-robot-and-gazebo-through-on/.gitkeep
?? log/
?? output/
?? tmp/
```

Quick-suite summary: 275 passed, 0 failed, 0 errors, 2 skipped; exit 0.

Full-suite summary: 1742 passed, 18 failed, 15 errors, 4 skipped; exit 1.

Commands and outcome-count method are identical to the pre-triage run.

### Failing tests

- `tests/test_abort_flow.py::test_abort_from_setup_tab_while_running`
- `tests/test_experiment_ui_flow.py::test_no_start_control`
- `tests/test_generator_sample_library.py::test_four_perturbation_types_save_load_and_downstream_choices`
- `tests/test_generator_sample_library.py::test_sample_extend_save_over_original`
- `tests/test_generator_sample_library.py::test_empty_generator_does_not_change_loaded_library`
- `tests/test_generator_tab.py::test_labels_are_plain_text`
- `tests/test_generator_tab.py::test_end_to_end_save_and_load_without_library`
- `tests/test_generator_tab.py::test_save_shared_library_needs_no_replace_confirmation`
- `tests/test_generator_tab.py::test_accepted_replace_loads_new_library`
- `tests/test_library_run_lock.py::test_setup_controls_locked_while_armed_and_running`
- `tests/test_library_run_lock.py::test_setup_controls_restore_after_complete`
- `tests/test_library_run_lock.py::test_lock_follows_run_controls_not_state_strings`
- `tests/test_perturbations_tab.py::test_integration_load_select_replace_end_to_end`
- `tests/test_perturbations_tab.py::test_integration_exception_after_valid_load_shows_empty_page`
- `tests/test_schedule_integration.py::test_e2e_cleared`
- `tests/test_schedule_integration.py::test_browser_never_feeds_schedule`
- `tests/test_shared_working_library.py::test_shared_library_updates_without_writing[setup]`
- `tests/test_shared_working_library.py::test_shared_library_updates_without_writing[generator]`
- `tests/test_perturbations_sample_library.py::test_every_offered_pair_matches_csv_exactly`
- `tests/test_perturbations_sample_library.py::test_combo_offers_manifest_profiles_per_variable`
- `tests/test_perturbations_sample_library.py::test_limit_lines_follow_declared_limits`
- `tests/test_perturbations_sample_library.py::test_header_metadata_for_force_x_profile_c`
- `tests/test_perturbations_sample_library.py::test_profile_a_flat_trace_distinct_from_none`
- `tests/test_perturbations_sample_library.py::test_reload_resets_selections_and_focus`
- `tests/test_schedule_sample_library.py::test_columns_and_choices_follow_manifest`
- `tests/test_schedule_sample_library.py::test_quick_check_is_a_one_step_schedule`
- `tests/test_schedule_sample_library.py::test_four_step_example_is_valid`
- `tests/test_schedule_sample_library.py::test_invalid_duration_flagged_not_rounded`
- `tests/test_schedule_sample_library.py::test_replace_with_different_library_starts_empty_schedule`
- `tests/test_schedule_sample_library.py::test_multi_trial_schedule_is_valid`
- `tests/test_schedule_sample_library.py::test_multi_trial_library_replacement_clears_every_trial`
- `tests/test_schedule_sample_library.py::test_rest_time_off_the_sample_grid_is_flagged`
- `tests/test_schedule_sample_library.py::test_clearing_library_clears_the_trials`

## Robot monitor fold-in

fold-in: approve

## User authorization and WIP triage

Exact user answer: "commit it approve". This explicitly overrides the plan restriction that the user perform the WIP commit personally. Agent committed source, tests, device code, and docs as f88f552, without editing their contents. ModelsTab replacement is retained. Generated log/output/tmp and .gitkeep entries remain untracked and untouched. Robot monitor may be folded into RISER and superseded files removed by 07-19 after integration.

## Notes for later plans

Phase 7 plans compare full-suite runs against this list; any failure not listed here is a Phase 7 regression.

All 33 pre-triage failing node IDs match the post-triage list.
