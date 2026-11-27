# Phase 6 seed notes — decisions captured 2026-11-27 (input for /gsd-discuss-phase 6)

Source discussion: quick task 261127-f3r CONTEXT.md, Revisions 1–4.

## Locked decisions
- Backend = `C:\Users\owner\Documents\riser-control-main\riser-control-main` (ROS 2 Jazzy, Gazebo Harmonic, ros2_control). **Do not modify it.**
- UI runs **inside WSL Ubuntu-24.04** (WSLg) next to ROS; rclpy native. Existing `backend/riser_ros.py` (read-only monitor) is the starting point.
- Parameters YAML (ros__parameters format) from the Parameters tab is passed as `controllers_file:=` / `--param-file`. Unmapped LabVIEW extras live under `expmaster_ui` and are never sent.
- Participant: UI **generates a participant SDF** from Fixed subject params (height, segment lengths) — **visual/convenience only**. Must keep links `body`, `feet`, joint `ankle`, plugin `riser_human_balance::HumanBalanceSystem` with `pulse_nm`.
- Subject **mass is measured by force plates** (`/ankle_wrench/measure_mass`, `subject_mass_kg`). `inverted_pendulum.mass` stays editable (0 = use measured). All non-mass body dimensions editable.
- **Perturbation:** only AP ankle torque (`torque.x`) via `ankle_wrench` multisine (`/ankle_wrench/set_multisine`) and one CSV (`/ankle_wrench/play_perturbation`). CSV: absolute path, one N·m value per line, zero first/last, `csv_sample_period_s`; loaded at configure → reconfigure between trials.
- **RECORD** = `ros2 bag record` of experiment topics to a user-chosen folder.
- **ABORT** = stop perturbation + reset RISER controllers to stock defaults only (mass 0, perturbation peak 0, robot holds home). Saved Parameters YAML and subject lengths are kept.

## Known limitations (accepted)
- One perturbation channel; other library variables preview-only (flag in UI).
- Parameter edits only between trials (controllers reject set_parameters while active).
- LabVIEW-only params (delays, scaling, passive stiffness, widths, g, torque addition) saved but unused by RISER.
- No ML balance in the participant; participant ankle gains fixed (fine since model is visual and mass is measured).
- No hardware (EtherCAT boundary unimplemented). Sim time ≠ wall time.
- Repeating from empty platform needs relaunch (homing ≈ 12+ sim s).

## Open questions for discuss-phase
- Which topics go into the rosbag by default?
- How does the UI launch/own the ROS processes (subprocess `ros2 launch` vs. external launch + attach)?
- Optional position-perturbation mode via `riser_position_controller` (existing, no pendulum) — include or defer?
