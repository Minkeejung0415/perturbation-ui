# Phase 6: RISER Gazebo backend - Context

**Gathered:** 2026-11-27
**Status:** Ready for planning (discussion done in chat; user skipped discuss-phase)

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

## Defaults chosen for former open questions (Claude's discretion, user approved going straight to plan)
- **Rosbag default topics:** /joint_states, /riser/physical_joint_states, /ankle_wrench_state_broadcaster/dynamic_joint_states, /riser/force_plates/left/wrench, /riser/force_plates/right/wrench, /tf, /tf_static, /clock, plus a UI trial/event marker topic. Topic list editable in config.
- **Process ownership:** UI starts `ros2 launch riser_bringup control.launch.py ...` as a managed subprocess (one click, owns lifecycle, captures logs); can also attach to an already-running launch.
- **Position-perturbation mode** (riser_position_controller, no pendulum): DEFERRED to a later phase.

## Canonical references (read-only)
- riser-control-main/README.md (bringup, homing, participant, tare/weigh sequence)
- riser-control-main/src/riser_bringup/config/perturbation-tutorial.md (trial sequence, services)
- riser-control-main/src/riser_bringup/config/README.md (ankle_wrench params, tare and weigh, controller registration)
- riser-control-main/src/riser_bringup/config/controllers.yaml, src/riser_human_balance/config/pendulum.yaml
- riser-control-main/src/riser_human_balance/models/participant.sdf, src/human_balance_system.cpp (links body/feet, joint ankle)
- perturbation-ui: backend/interface.py, backend/riser_ros.py, backend/parameters.py (from quick 261127-f3r)

## Plotting decision (user-confirmed 2026-11-27)
- **PlotJuggler for live monitoring only.** During RISER/Gazebo runs the UI launches PlotJuggler (external app, ROS 2 topic streaming) with a saved layout (joint states, ankle wrench, torque.x before/after perturbation, subject_mass_kg). RISER already ships `src/riser_bringup/config/ap_perturbation_plot.xml` and `control.launch.py plot:=true`; prefer launching with plot:=false and having the UI own the PlotJuggler process with an ExpMaster layout (may reuse/adapt RISER's layout by copying, not editing).
- **pyqtgraph stays** for embedded in-app waveform previews (Perturbations, Schedule, Generator tabs).
- Opening recorded rosbags in PlotJuggler from Results is NOT in scope (user chose live-only).

## Post-research decisions (user-confirmed 2026-11-27) — supersede earlier ABORT wording
- **ABORT** = stop multisine/CSV, deactivate inverted_pendulum (robot holds CURRENT pose via Gazebo servos), reset controller params to stock defaults. It does NOT return home. A separate explicit **"Return to home"** action re-activates calibration_controller (≈12+ sim s).
- **Mass across trials:** first trial weighs the subject via measure_mass; the UI then writes the measured mass into `inverted_pendulum.mass` as the override for later trials (reconfiguring ankle_wrench wipes tares and measured mass). Only the standing tare is re-taken before each trial.
- **Claude's discretion (research recommendations adopted):** CSV period comes from the library sample rate (overrides Parameters csv_sample_period_s for exported trials); the AP-torque channel is an explicit UI mapping (which library variable → ankle_wrench torque.x) with an N·m unit check; rest/trial timing uses sim time (/clock).
- **Parameters tab trimmed for testing:** schema entries Gazebo/RISER does not consume are commented out (not deleted) in parameter_schema.yaml; re-enable when used (e.g. segment lengths for participant SDF visuals).
