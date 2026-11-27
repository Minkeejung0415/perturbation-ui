---
status: complete
---
# Quick 261127-g1j: Pendulum mass default 0 + trim Parameters schema to RISER-supported entries

- `inverted_pendulum.mass` default 70.0 → 0.0 (0 = use force-plate measured mass; >0 overrides). User-confirmed 2026-11-27.
- `parameter_schema.yaml`: 24 entries RISER/Gazebo does not consume (LabVIEW subject lengths incl. arm length, g, safety limits, delays, passive stiffness, motor scaling, torque addition) commented out as `# - {...}`, not deleted. 14 RISER-mapped entries remain enabled.
- `parameters.SCHEMA_PATH` module constant added; tests use `tests/fixtures/parameter_schema_full.yaml` (all entries enabled) so unsupported/read-only/expmaster_ui behaviour stays covered.
- New tests: `test_pendulum_mass_defaults_to_measured`, `test_bundled_schema_only_enables_riser_supported_parameters`.
- Verification: focused parameter/tab/shell/architecture suites 162 passed; full suite only the 2 pre-existing failures (test_no_start_control, test_labels_are_plain_text).
