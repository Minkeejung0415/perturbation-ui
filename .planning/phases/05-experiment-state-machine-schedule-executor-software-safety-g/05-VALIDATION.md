---
phase: 5
slug: experiment-state-machine-schedule-executor-software-safety-g
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-09
---

# Phase 5 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 + pytest-qt 4.5.0 (`qt_api = "pyside6"`) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` |
| **Quick run command** | `python -m pytest tests/test_experiment_state.py tests/test_executor.py tests/test_session.py tests/test_experiment_controller.py tests/test_architecture.py -x -q` |
| **Full suite command** | `python -m pytest -q` |
| **Estimated runtime** | quick ~5 s, full ~40 s (all executor tests use FakeClock; at most one short real-QTimer test) |

---

## Sampling Rate

- **After every task commit:** Run the quick command, plus the test file of the module touched
- **After every plan wave:** Run `python -m pytest -q`
- **Before `/gsd:verify-work`:** Full suite must be green
- **Max feedback latency:** 60 seconds

---

## Per-Task Verification Map

Task IDs are filled in by the planner and checker once the PLAN.md files exist. The requirement-to-test contract is:

| Requirement | Behavior | Test Type | Automated Command | File Exists | Status |
|-------------|----------|-----------|-------------------|-------------|--------|
| STATE-01 | 7 states; the 49-pair matrix has exactly the legal edge set; an illegal request leaves the state unchanged; `str(s) == s.value` | unit | `python -m pytest tests/test_experiment_state.py -x` | ❌ W0 | ⬜ pending |
| STATE-02 | READY→ARMED→RUNNING→COMPLETE; ABORTED; ERROR via fault hook; the listener sees every transition | integration (FakeClock) | `python -m pytest tests/test_experiment_workflow.py -x` | ❌ W0 | ⬜ pending |
| STATE-03 | no or invalid library → IDLE; valid → READY; arm refused in IDLE; load/clear/set_working refused in ARMED/RUNNING without touching the library | unit | `python -m pytest tests/test_experiment_controller.py -k library -x` | ❌ W0 | ⬜ pending |
| STATE-04 | no public start; ARMED→RUNNING only after the rest deadline; rest 0 passes through ARMED; `advance()` in READY/IDLE never reaches RUNNING | unit | `python -m pytest tests/test_executor.py tests/test_experiment_controller.py -k start -x` | ❌ W0 | ⬜ pending |
| STATE-05 | `schedule_locked` only in ARMED/RUNNING; ScheduleTab edits blocked in the model; plan arrays read-only; editable in READY/COMPLETE/ABORTED | unit + pytest-qt | `python -m pytest tests/test_run_strip.py tests/test_experiment_controller.py -k lock -x` | ❌ W0 | ⬜ pending |
| STATE-06 | ABORT enabled only in ARMED and RUNNING; abort at the first sample, mid-step, the last sample and during rest; output zeroed; partial record kept | unit + qt | `python -m pytest tests/test_executor.py tests/test_status_banner.py -k abort -x` | ❌ W0 / banner ✅ | ⬜ pending |
| SCHED-07 | the same pipeline for 1-step and 50-step schedules (parametrized) | integration | `python -m pytest tests/test_experiment_workflow.py -k steps -x` | ❌ W0 | ⬜ pending |
| SCHED-09 | arm per trial; rest countdown; auto start; one record per attempt; banner trial number 1-based and "—" otherwise; next-trial selection; redo after abort | integration + qt | `python -m pytest tests/test_experiment_workflow.py tests/test_session.py -x` | ❌ W0 | ⬜ pending |
| D-19 | the banner and run strip update after every transition with no manual refresh | pytest-qt | `python -m pytest tests/test_run_controller.py -x` | ❌ W0 | ⬜ pending |
| D-14/D-18 | fault, plan/library inconsistency or executor exception → ERROR with a reason; output zeroed; ERROR recorded; latched until Acknowledge | unit | `python -m pytest tests/test_experiment_controller.py -k error -x` | ❌ W0 | ⬜ pending |
| Arch | executor/state modules import no time, threading, Qt or file I/O; widgets import no concrete backend or controller | AST guard | `python -m pytest tests/test_architecture.py -x` | ✅ extend | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/conftest.py`: `FakeClock`, a `run_to_end` helper, `StubBackend` extended with the new Protocol members, and a `schedule_factory` (1-step and N-step schedules)
- [ ] `tests/test_experiment_state.py`, `tests/test_executor.py`, `tests/test_session.py`, `tests/test_experiment_controller.py`: test stubs
- [ ] `tests/test_run_controller.py`, `tests/test_run_strip.py`, `tests/test_experiment_workflow.py`: test stubs
- [ ] Keep the "inactive" wording in the disabled-ABORT tooltip so `test_status_banner` / `test_shell_smoke` stay valid
- No framework install needed

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Visual state colour coding, countdown size, highlight of the running trial and step | STATE-02, SCHED-09 | Visual quality | Run the app, load `examples/sample_library.zip`, build 2 trials, arm and watch them run through |
| ERROR visible in the real UI | D-14, D-18 | The fault hook is not in the researcher UI | Run `scripts/human_check_phase5.py` (fault injected on a timer); check the reason text, then Acknowledge |
| ABORT from another tab mid-run | STATE-06 | Cross-tab interaction feel | Arm, switch to the Setup tab while RUNNING, press ABORT in the banner |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
