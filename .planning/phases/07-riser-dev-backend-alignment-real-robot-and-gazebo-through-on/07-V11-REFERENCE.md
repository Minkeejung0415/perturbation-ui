# V11 LabVIEW reference — what the decoded VIs tell us

**Date:** 2026-12-04
**Source:** `Position Controller UC - V11/UBCRobotCode/RTR4_Ongoing/Library` (48 VIs: InvertedPendulum, DelayedAvg, StateSpaceModel, PosPerturbations, button VIs)
**Method:** pylabview (open source VI decoder) on copies; raw output in [07-V11-VI-DUMP.txt](07-V11-VI-DUMP.txt).

## Limits of the decode

- Recovered: front-panel control/indicator names, block-diagram labels, comments, Formula/MathScript node source, sub-VI and class references, shared-variable names, primitive usage counts.
- **Not recovered:** wire connections (which output feeds which input), constant values, front-panel defaults. Primitive IDs are only partly named.
- So the structure and intent below is reliable; exact arithmetic order is inferred and must be confirmed with someone who can open LabVIEW or against recorded V11 data.

## Findings relevant to Phase 7

### 1. AP delay buffer — `bufferedAngleDelay`, `DelayedAvg`, `readDelayedVel`, `flushQueue`

- `bufferedAngleDelay` inputs: **Delay (ms)**, **Control Torque**; output: **Delayed Torque** (also a "Delayed" chart). So V11 delays the **torque input** to the model, not the angle, despite the VI name.
- Uses array/queue primitives plus divide/multiply — consistent with `samples = Delay(ms) × Fs / 1000` indexing into a history buffer.
- `DelayedAvg` class: `initialize(NumPts)` allocates a fixed-length history; `update(Input)` pushes to the array (`pushToArray.vi`) and returns its **mean** ("filtered value"). A fixed-size ring buffer allocated once — matches the real-time rule (no allocation in the loop).
- `readDelayedVel` reads a stored delayed velocity from the pendulum object; `flushQueue` empties the queue (reset between trials).
- **Matches the Balance_robot.md note:** keep a buffer sized for the maximum delay (e.g. 1 s), choose the active delay within it, flush on reset. Filling it while VERTICAL means a non-zero delay has history at start.

### 2. Boundary damping / soft limits — `getBoundaryDampenedTorque(ML)`

- Comment: "Code based off of Boundary_v3.vi". Inputs **Input Torque** → **output Torque**.
- Terms on the diagram: `upper limit`, `lower limit`, `x_ramp`, `scaling`, `comp`, `grav_comp`, `corr_damping`, `CD`; uses moment of inertia, gravity and `mgl scaling`.
- ML variant comment: **"-15 CD for A/P direction"** — the same −15 that is hard-coded as `damping_gain = 15` in the dev `inverted_pendulum_logic.hpp`. So the ROS port mirrors this VI; a configurable "torque damping time constant" would replace that constant.
- Structure matches the dev code: ramp (`x_ramp` ≈ `soft_limit_width`) past the soft limits, attenuate user torque, add gravity-compensation and damping.

### 3. Model — `updateStateSpaceModel`, `updatePos`, `StateSpaceModel/tick`

- Discrete state-space model (continuous → discrete conversion), "based on Luu et al., *Validation of a Robotic Balance Control System…*" and the old R.I.S.E.R. `state_space_withReset_ZOH`.
- Inertia: `I = mL^2 or I = 0.35mH^2` (selectable "DistributedInertia?"), plus **Inertia gain**, **B Scale** (bScaling), **LoadStiffnessGain**, damping (`Damping=0.1066` note), **Model Dynamics** selector.
- Optional **stability polynomial** (Stability Strength / Width / Angle):
  `mglscal = m*g*L*amp*scaling/I; y = (2*mglscal − π²·mglscal·(x−B)²/(2w²) + π⁴…/(24w⁴) − π⁶…/(720w⁶) + π⁸…/(40320w⁸) − π¹⁰…/(3628800w¹⁰))/x` — a Taylor series of a cosine-shaped stabilising stiffness centred on `StabilityLocationAP(deg)`.
- These are the "to add later" items in the dev `Parameters` struct (inertia gain, b scaling, load stiffness gain).

### 4. Passive ankle torque — `loramPassiveTorque`

- Inputs: force-plate data, **PassiveStiffnessScale**; computes "ChordStiffness for two ankles" (Loram) and adds **Passive Torque** to the torque.

### 5. Movement / return / homing — `moveTowards`, `limitMovement`, `deceleration`, `checkVelHoming`

- `moveTowards(Target, Vel, Acc)` → `At Position` flag: the V11 "go to a target angle" move — equivalent of the requested "state that moves them to any starting angle".
- `limitMovement` / `LimitMovementForPosPert_dev` / `deceleration`: velocity and acceleration limits on every update. A 2023 note: during position perturbations the velocity state is taken from the torque-to-position model, not the limiter, "to make it a true perturbation addition".
- `isAngularLimitPast` / `boundaryAngleCheck`: AP/ML hard-limit check → `hitLimit`.

### 6. Position perturbations and button — `generateRamp_minjerkdelay`, `SetUpdateStateSwitch_dev`, `isButtonStateChanged`

- Min-jerk ramp: pre-delay `Tpre`, rise `Trise` (7th-order min-jerk polynomial), hold 4 s, raised-cosine descent 6 s.
- `SetUpdateStateSwitch_dev`: separate **UpdateStateAP / UpdateStateML** switches (enable model update per direction).
- Button: edge detection on a trigger (previous vs current state) — the base for "button control with buffer".

## Implications for the Phase 7 UI

- Delay: expose **max delay (buffer length, startup)** and **active delay (live, ≤ max)**; show buffer fill state while VERTICAL. Disabled until the backend adds `delay_AP`.
- Damping: expose a **torque damping** value (defaults to 15 1/s to match the current constant). Disabled until the backend makes it a parameter.
- Model extras (inertia gain, b scaling, load stiffness, stability polynomial, passive torque): list as "V11 features not yet in backend" in the Parameters schema (commented, as with the Phase 6 LabVIEW-only entries).
- "Move to starting angle" (`moveTowards`) and position perturbations are V11 features with no dev-backend equivalent yet.
