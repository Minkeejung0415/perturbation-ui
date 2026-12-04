---
phase: 7
slug: riser-dev-backend-alignment-real-robot-and-gazebo-through-on
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-12-04
---

# Phase 7 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: 07-RESEARCH.md "Validation Architecture". User decisions D-09..D-12 in 07-CONTEXT.md override research recommendations (notably D-11: the UI calibrates on the real robot too, behind confirmation + hardware gate).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest >=8 + pytest-qt (markers `ros`, `gazebo`) |
| **Config file** | `pyproject.toml` |
| **Quick run command** | `python -m pytest tests -k "riser or architecture or robot" -q -p no:cacheprovider` |
| **Full suite command** | `python -m pytest tests -q -p no:cacheprovider` (compare against Wave 0 recorded baseline — ~33 pre-existing failures from uncommitted WIP) |
| **Integration (opt-in, WSL)** | `pytest -m gazebo tests/test_riser_gazebo_e2e.py` with the sourced, built dev workspace |
| **Estimated runtime** | ~17 s quick, ~60 s full |

---

## Sampling Rate

- **After every task commit:** quick run command
- **After every plan wave:** quick + `tests/test_parameters_*` + `tests/test_experiment_controller.py`
- **Before `/gsd:verify-work`:** quick set green, full suite no worse than Wave 0 baseline, Gazebo e2e evidence file, human checkpoint sign-offs
- **Max feedback latency:** 20 seconds

---

## Per-Requirement Verification Map

| Req | Behavior | Test Type | Automated Command | File Exists | Status |
|-----|----------|-----------|-------------------|-------------|--------|
| RISER2-01 | dev launch argv (pendulum_mode explicit per D-09, enabled_axes), per-kind ready sets | unit | `pytest tests/test_riser_commands.py tests/test_riser_bringup.py -q` | update | ⬜ |
| RISER2-02 | calibration flow (activate → valid wait → deactivate); REAL requires confirmation + gate OK (D-11) | unit (fakes) | `pytest tests/test_riser_calibration_flow.py -q` | ❌ W0 | ⬜ |
| RISER2-03 | PendulumObserver transitions, refusals, settle thresholds, stale → UNKNOWN | unit | `pytest tests/test_riser_pendulum_observer.py -q` | ❌ W0 | ⬜ |
| RISER2-04 | ARM/START/ABORT/auto-return/backend-exit → ABORTED with reason; bag stops after settle (D-12) | unit | `pytest tests/test_riser_service_trial.py tests/test_riser_trial.py tests/test_riser_abort.py tests/test_riser_executor.py tests/test_experiment_controller.py -q` | rewrite/extend | ⬜ |
| RISER2-05 | hardware-state parse + gate reasons, REAL fail-closed, fault text, tab rendering | unit + pytest-qt | `pytest tests/test_riser_hardware_state.py tests/test_riser_tab.py -q` | ❌ W0 / extend | ⬜ |
| RISER2-06 | mass>0, key migration max_rate_rad_s, soft-limit validation, rejected reason surfaced | unit | `pytest tests/test_riser_config_export.py tests/test_parameters_model.py tests/test_parameters_tab.py -q` | extend | ⬜ |
| RISER2-07 | MovementGuard (one movement at a time), refusal not retried | unit | `pytest tests/test_riser_movement_guard.py -q` | ❌ W0 | ⬜ |
| RISER2-08 | time source per kind, bag argv/topics per kind, SFTP CSV upload (D-10) with host-key pinning, refusal when unconfigured | unit | `pytest tests/test_riser_commands.py tests/test_riser_service.py tests/test_riser_csv_export.py tests/test_riser_csv_transfer.py -q` | extend / ❌ W0 | ⬜ |
| RISER2-09 | delay/damping placeholders disabled, never sent | unit | `pytest tests/test_parameters_model.py -q` | extend | ⬜ |
| RISER2-10 | commissioning inhibit respected; confirmation required; UI never writes commissioning_disabled | unit + manual | `pytest tests/test_riser_service.py -q` | extend | ⬜ |
| RISER2-11 | architecture: rclpy only in ros_port, widgets never import backend.riser, no shell=True | architecture | `pytest tests/test_architecture.py tests/test_riser_contracts.py -q` | update | ⬜ |
| RISER2-12 | docs (WSL Gazebo + real-robot attach procedure) | manual | — | — | ⬜ |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] Record full-suite baseline (pre-existing WIP failures) — user decides whether to commit the WIP first
- [ ] Build dev workspace in WSL, record source hash; re-diff dev vs research assumptions
- [ ] Read-only Gazebo spike: `/controller_manager/activity` QoS, `/g5_plot/dynamic_joint_states`, pendulum service list
- [ ] New test files: `test_riser_pendulum_observer.py`, `test_riser_hardware_state.py`, `test_riser_calibration_flow.py`, `test_riser_movement_guard.py`, `test_riser_csv_transfer.py`
- [ ] Extend `tests/fakes_riser.py`: pendulum services with `set_state` refusal semantics, claimed_interfaces, activity events, wall/sim time, DynamicJointState dicts, fake SFTP
- [ ] Update dev `controllers.yaml` / `pendulum.yaml` fixtures

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Full Gazebo trial: ARM → START → auto-return → COMPLETE; mid-trial ABORT; external deactivate → ABORTED with reason | RISER2-04 | needs live sim | WSL, `pytest -m gazebo`, save evidence file |
| Mock bench hardware panel, inhibit banner, REAL gate refusals | RISER2-05/10 | needs bench launch | `ethercat.launch.py drive_backend:=mock`, screenshot + log |
| Real attach prerequisites (operator launch, DDS domain, g5_console ready, e-stop) | RISER2-10 | physical hardware | operator sign-off |
| First attended real session: read-only attach → gates → confirmed calibration → low-amplitude CSV → ABORT rehearsal | RISER2-02/04/08 | physical hardware | attended, lab torque cap |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 20s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
