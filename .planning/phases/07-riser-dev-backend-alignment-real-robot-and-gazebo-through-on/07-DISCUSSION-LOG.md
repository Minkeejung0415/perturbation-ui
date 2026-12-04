# Phase 7: RISER dev backend alignment - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-12-04
**Phase:** 07-riser-dev-backend-alignment-real-robot-and-gazebo-through-on
**Areas discussed:** Pendulum flow & ABORT

---

## Pendulum flow & ABORT

### ARM / START mapping

| Option | Description | Selected |
|--------|-------------|----------|
| ARM=VERTICAL, START=balance | ARM activates controller (VERTICAL); START calls activate_pendulum then perturbation | ✓ |
| Separate buttons | Manual Activate / Start balancing / Return buttons; ARM/START only perturbation + recording | |
| Both | Automatic mapping plus manual buttons outside RUNNING | |

### ABORT

| Option | Description | Selected |
|--------|-------------|----------|
| Stop pert + return_to_vertical | Stop multisine/CSV, ~/return_to_vertical, end in VERTICAL | ✓ |
| Stop pert + deactivate | Phase 6 behaviour, hold current pose | |
| Two-level abort | ABORT returns; separate emergency deactivate | |

### Trial end

| Option | Description | Selected |
|--------|-------------|----------|
| Auto return_to_vertical | Return and wait for VERTICAL before COMPLETE / next arm | ✓ |
| Keep balancing | Researcher presses Return manually | |
| Configurable per step | Post-perturbation balance duration then return | |

### Backend-initiated exit from PENDULUM_ACTIVE

| Option | Description | Selected |
|--------|-------------|----------|
| Treat as ABORT + show reason | Stop pert/recording, ABORTED with backend reason, keep bag | ✓ |
| ERROR state | Requires explicit reset | |
| Log and continue | Event marker, schedule continues | |

**Notes:** After these four questions the user chose to move straight to GSD planning instead of discussing more areas.

---

## Post-research questions (2026-12-04)

| Question | Options | Selected |
|----------|---------|----------|
| Gazebo pendulum_mode | Setting, Gazebo default backboard / Footplate everywhere | Setting, Gazebo default backboard |
| CSV on real robot | SFTP upload / Shared folder mount / Multisine only | SFTP upload |
| Calibration | UI on Gazebo, g5_console on real / UI on both | **UI on both** (user chose against recommendation) |
| Bag stop | After return settles / At perturbation end | After return settles |

---

## Claude's Discretion

Not discussed (user moved to planning): Real-robot safety gating, Launch & connection setup, Delay/damping & params placeholders, tab consolidation. Safety-first defaults recorded in CONTEXT.md.

Earlier in the session (2026-12-04): real robot confirmed IN scope alongside Gazebo; Balance_robot.md may be edited, dev repo code read-only; V11 VIs decoded with pylabview (user approved).

## Deferred Ideas

Delay buffer / damping as working features (need backend), V11 model extras, SSH remote launch, g5_console feature parity, ML perturbations.
