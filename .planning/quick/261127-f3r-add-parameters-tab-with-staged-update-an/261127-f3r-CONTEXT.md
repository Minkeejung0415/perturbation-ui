# Quick Task 261127-f3r: Parameters tab with staged Update and backend YAML persistence - Context

**Gathered:** 2026-11-27
**Status:** Ready for planning

<domain>
## Task Boundary

Add a researcher-facing **Parameters** tab, modeled on the lab's LabVIEW
`BalanceSimulationControl.vi` front panel (subject panel + Inverted Pendulum /
Motors tabs), where researchers view, edit and add experiment parameters.
Mock/abstract backend only — no myRIO / robot / hardware writes.

</domain>

<decisions>
## Implementation Decisions (user-confirmed 2026-11-27)

### Lock levels (3 categories)
- **Fixed** — set once per subject/session; editable only until the first ARM of the session, then locked (until session reset).
- **Before** — editable while IDLE/READY/COMPLETE/ABORTED; locked while ARMED and RUNNING.
- **During** — editable at any time, including while RUNNING (live-tunable, e.g. FootPlate/ML/Backboard scaling, torque addition).
- Read-only safety limits (AP/ML upper/lower angle limits) are displayed but never editable from the UI (safety rule: never bypass limits).
- Note: CLAUDE.md rule "perturbation configuration cannot change while RUNNING" still holds — parameters are separate from perturbation selection.

### Parameter source
- Definitions live in a **backend-owned YAML file** (name/key, label, unit, type number|bool|choice, value, default, min, max, category fixed|before|during, group, read_only).
- Seeded with a default file built from the LabVIEW panel:
  - Subject (fixed): sex (male/female), g 9.81 m/s², mass 70 kg, height 1.78 m, ankle width 0.2 m, leg length 0.819, trunk length 0.525, pelvis length 0.2, ankle height 0.085, stance width 0.085, torso bracket height/depth 0.819, pelvis bracket height/depth 0.819 (m).
  - Safety limits (read-only): AP upper 6°, AP lower -3°, ML upper 6°, ML lower -6°.
  - Before: Delay-AP 0 ms, Delay-ML 0 ms, passive stiffness compensation (bool off), passive stiffness scaling 0.
  - During: torque addition 0 Nm, FootPlate scaling 1, ML scaling 1, Backboard scaling 1 (1 = natural standing).
- Researchers can **add custom parameters in the UI** (name, unit, value, min/max, category, group) and remove custom ones (built-ins cannot be removed).

### Staged edits + Update
- Edits in the UI are **staged** locally; nothing reaches the backend until the researcher presses **Update**.
- While staged edits exist, show a **visible unapplied-changes warning** (banner on the tab + tab-label indicator). Provide **Revert** to discard staged edits.
- Arming with unapplied parameter edits should surface the warning (Claude's discretion on exact mechanism; must not silently apply).

### Persistence
- On Update, the backend validates and **writes the YAML file itself** (atomic write: temp file + replace). Researchers never upload the file each session; it is loaded automatically on startup. Missing file → seeded from bundled defaults.

### Error panel (added mid-discussion)
- Any failure (validation: non-numeric, out of min/max, duplicate/invalid custom name, locked-category edit attempt; YAML load/parse failure; write failure) is shown in an **error panel styled like the Setup tab's INVALID library violation list** — heading, issue count, per-issue specific actionable messages. Never silently repaired. Update is rejected atomically if any issue exists.

### Placement
- New **Parameters** tab, inserted as the **first tab** and selected on launch.

### Claude's Discretion
- YAML file location (e.g. per-user app data or repo `config/parameters.yaml`) — pick something sensible and documented.
- Exact widget layout (group boxes per group, mirroring LabVIEW grouping).
- Whether parameter snapshot is attached to trial records (nice-to-have, not required).

</decisions>

<specifics>
## Specific Ideas
- LabVIEW reference screenshots provided by user (BalanceSimulationControl front panel, Inverted Pendulum and Motors tabs).
- Reuse Setup tab's violation-list styling (`QLabel#violationList`, INVALID heading, issue count) for the error panel.
</specifics>

<canonical_refs>
## Canonical References
- ./CLAUDE.md (architecture boundary, state machine, safety rules)
- src/perturbation_ui/widgets/tabs/setup_tab.py (error panel pattern)
- src/perturbation_ui/backend/interface.py, mock_backend.py (backend boundary)
- src/perturbation_ui/main_window.py (tab registration)
</canonical_refs>

<revisions>
## Revision 1 (user-confirmed 2026-11-27, after reviewing riser-control-main)

Backend target: `C:\Users\owner\Documents\riser-control-main\riser-control-main` (ROS 2 Jazzy + Gazebo Harmonic, ros2_control). It will be the real backend the UI drives (Gazebo sim first).

These decisions SUPERSEDE conflicting items above:

1. **riser-control-main is read-only.** Do not modify any file in that repo. Changes inside perturbation-ui (including perturbation-ui/backend) are allowed.
2. **Drop the "During" category.** Time-varying inputs during a trial ARE the perturbation library; all other parameters are configure-time. Categories are now **Fixed** and **Before** only, plus read-only safety limits. Former During items (FootPlate/ML/Backboard scaling, torque addition) become **Before**. Rationale: RISER controllers (`inverted_pendulum`, `ankle_wrench`) reject `set_parameters` while active ("Deactivate and reconfigure before editing parameters") and read params only in `on_configure`.
3. **Parameter set = real ROS params + LabVIEW extras.** Each parameter carries its ROS mapping (`ros_node`, `ros_param`) when one exists:
   - `inverted_pendulum`: `height` (m), `mass` (kg; 0 = use measured mass from ankle_wrench), `viscosity` (N m s/rad, default 250.0 per pendulum.yaml), `is_male` (bool), `max_backboard_rate_rad_s` (0 = model limit).
   - `ankle_wrench`: `perturbation.multisine_peak_nm`, `perturbation.multisine_low_hz`, `perturbation.multisine_high_hz`, `perturbation.csv_sample_period_s`, `ankle_wrench_gain`, `left_wrench_gain`, `right_wrench_gain` (and the scaling/same_scaling bools if useful).
   - LabVIEW-only extras (g, ankle width, leg/trunk/pelvis length, ankle height, stance width, bracket heights/depths, delays AP/ML, passive stiffness, footplate/ML/backboard scaling, torque addition) have no ROS mapping and are flagged **"not yet supported by controller"** — visible, editable, saved, but never sent to ROS. (Source: TODO list in riser_inverted_pendulum/include/.../inverted_pendulum_logic.hpp `struct Parameters`.)
   - Subject height/sex/mass in the LabVIEW subject panel map to `inverted_pendulum.height/is_male/mass` — do not duplicate them as separate extras.
4. **YAML format = ros__parameters compatible.** The saved values file is shaped `<node>:\n  ros__parameters:\n    <param>: value` (nested dotted names like `perturbation.multisine_peak_nm` written as nested maps) so it can be passed as `--param-file` to `ros2 run controller_manager spawner`. UI metadata (label, unit, type, min/max, category, group, read_only, supported) lives in a separate schema (bundled defaults/schema file); LabVIEW-only extras go under a UI-only top-level key (e.g. `expmaster_ui: ros__parameters: ...`) that no RISER node reads. Custom researcher-added params also go there.
5. No ROS calls from this task: still mock backend only. A future rclpy adapter will push mapped params via set_parameters on an *inactive* controller.
</revisions>

## Revision 2 (user-confirmed 2026-11-27)

- **Goal clarified:** RISER (riser-control-main) is THE backend; the full experiment must eventually run through the UI against Gazebo. "Not yet supported by controller" means the RISER controllers do not implement that parameter yet (TODO in inverted_pendulum_logic.hpp) — not a UI limitation.
- **Split:** this quick task delivers only the Parameters tab (ros__parameters YAML usable as `control.launch.py controllers_file:=...`). Full RISER integration is a NEW GSD phase ("RISER Gazebo backend": launch, homing, tare, spawn participant, weigh, configure/switch inverted_pendulum, perturbation via ankle_wrench multisine/CSV, record, abort).
- **Runtime:** UI runs inside WSL Ubuntu-24.04 (WSLg) next to ROS 2 Jazzy + Gazebo Harmonic; rclpy native.
- **Participant:** UI generates a custom participant SDF from Fixed subject parameters (height, mass, segment lengths) and spawns it via Gazebo, without editing riser-control; must verify the riser_human_balance plugin accepts the generated model.
- **Known constraint:** RISER currently accepts only one perturbation channel (AP ankle torque.x via multisine/CSV), so only one library variable can drive the sim until riser-control is extended (requires user approval).

## Revision 3 (user-confirmed 2026-11-27) — mostly scope for the RISER Gazebo backend phase

- **Recording:** RECORD button runs `ros2 bag record` on the experiment topics; output goes to a user-chosen destination folder.
- **Abort:** resets RISER controllers to stock defaults only (inverted_pendulum.mass → 0 = use measured, perturbation peak → 0, robot holds home). The saved Parameters YAML and subject lengths are KEPT.
- **Participant model** in Gazebo is for visual effect/convenience only. Actual subject mass is measured by the force plates (`/ankle_wrench/measure_mass` → `subject_mass_kg`).
- **inverted_pendulum.mass** remains editable (0 = use measured).
- **Body measurements:** all non-mass measurable dimensions (leg, trunk, pelvis, arm lengths, ankle height, widths, bracket heights/depths, etc.) are editable; masses are measured, not typed. Follow-up for the Parameters tab: add arm length (and similar segment lengths) to the schema if missing.

## Revision 4 (user-confirmed 2026-11-27)

- Use RISER exactly as it exists today; riser-control-main is NOT modified.
- RISER Gazebo backend phase scope = existing capabilities only: AP ankle torque perturbation in the loop (ankle_wrench multisine + one CSV channel → inverted_pendulum backboard), plus existing services (tare, measure_mass, set_multisine, play_perturbation), controller switching, and position-controller motion. One library variable maps to AP torque; others are preview-only and flagged in the UI.
