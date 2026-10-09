---
phase: 5
slug: experiment-state-machine-schedule-executor-software-safety-g
status: planned
nyquist_compliant: true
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
| **Quick run command** | `python -m pytest tests/test_experiment_state.py tests/test_executor.py tests/test_session.py tests/test_experiment_workflow.py tests/test_experiment_controller.py tests/test_mock_backend_run.py tests/test_architecture.py -x -q` |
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

Every auto task's `<automated>` command, taken from the PLAN.md files. RED tasks are expected to exit non-zero until their GREEN task lands.

| Task | Wave | Requirements | Automated Command | Test File(s) Created/Extended | Status |
|------|------|--------------|-------------------|-------------------------------|--------|
| 05-01 T1 (RED) | 1 | STATE-01, STATE-02, STATE-04, SCHED-07, SCHED-09 | `python -m pytest tests/test_experiment_state.py tests/test_executor.py tests/test_session.py tests/test_experiment_workflow.py -q` (expected: fail on missing package) | test_experiment_state.py, test_executor.py, test_session.py, test_experiment_workflow.py, conftest.py | ⬜ pending |
| 05-01 T2 (GREEN) | 1 | STATE-01, STATE-04 | `python -m pytest tests/test_experiment_state.py tests/test_executor.py tests/test_session.py -q` | — | ⬜ pending |
| 05-01 T3 (GREEN+REFACTOR) | 1 | STATE-02, SCHED-07, SCHED-09 | `python -m pytest tests/test_experiment_state.py tests/test_executor.py tests/test_session.py tests/test_experiment_workflow.py -q` | — | ⬜ pending |
| 05-02 T1 (RED) | 2 | STATE-03, STATE-05, SCHED-09 | `python -m pytest tests/test_mock_backend_run.py -q` (expected: fail) | test_mock_backend_run.py, test_architecture.py, conftest.py | ⬜ pending |
| 05-02 T2 (GREEN) | 2 | STATE-03, STATE-05 | `python -m pytest tests/test_mock_backend_run.py tests/test_shared_working_library.py tests/test_architecture.py tests/test_status_banner.py -q` | — | ⬜ pending |
| 05-03 T1 | 3 | STATE-02 | `python -m pytest tests/test_run_controller.py tests/test_architecture.py -q` | test_run_controller.py | ⬜ pending |
| 05-03 T2 | 3 | STATE-04, SCHED-09 | `python -m pytest tests/test_run_strip.py -q` | test_run_strip.py | ⬜ pending |
| 05-03 T3 | 3 | STATE-02, STATE-05, SCHED-07, SCHED-09 | `python -m pytest tests/test_experiment_ui_flow.py tests/test_schedule_tab.py tests/test_run_strip.py tests/test_run_controller.py -q` | test_experiment_ui_flow.py | ⬜ pending |
| 05-04 T1 (RED) | 4 | STATE-02, STATE-03, STATE-06, SCHED-09 | `python -m pytest tests/test_experiment_controller.py -q` (expected: fail) | test_experiment_controller.py, test_architecture.py, conftest.py | ⬜ pending |
| 05-04 T2 (GREEN) | 4 | STATE-02, STATE-03, STATE-06 | `python -m pytest tests/test_experiment_controller.py tests/test_experiment_workflow.py tests/test_mock_backend_run.py tests/test_architecture.py -q` | — | ⬜ pending |
| 05-05 T1 | 4 | STATE-03, STATE-05 | `python -m pytest tests/test_library_run_lock.py tests/test_setup_tab.py tests/test_generator_tab.py tests/test_shared_working_library.py tests/test_experiment_ui_flow.py -q` | test_library_run_lock.py | ⬜ pending |
| 05-06 T1 | 4 | SCHED-09, STATE-02 | `python -m pytest tests/test_run_presentation.py tests/test_schedule_trials.py tests/test_schedule_table_model.py tests/test_schedule_tab.py -q` | test_run_presentation.py | ⬜ pending |
| 05-06 T2 | 4 | SCHED-09, STATE-02 | `python -m pytest tests/test_run_presentation.py tests/test_experiment_ui_flow.py tests/test_schedule_tab.py tests/test_schedule_tab_trials.py tests/test_schedule_tab_trial_navigation.py -q` | — | ⬜ pending |
| 05-07 T1 | 5 | STATE-06 | `python -m pytest tests/test_status_banner.py tests/test_banner_persistence.py tests/test_shell_smoke.py -q` | test_status_banner.py | ⬜ pending |
| 05-07 T2 | 5 | STATE-02, STATE-06 | `python -m pytest tests/test_run_strip_safety.py tests/test_run_strip.py tests/test_experiment_ui_flow.py -q` | test_run_strip_safety.py | ⬜ pending |
| 05-07 T3 | 5 | STATE-06, SCHED-09 | `python -m pytest tests/test_run_strip_session.py tests/test_abort_flow.py tests/test_run_strip_safety.py tests/test_status_banner.py -q` | test_run_strip_session.py, test_abort_flow.py | ⬜ pending |
| 05-08 T1 | 6 | all | `python -m pytest tests/test_human_check_script.py -q && python -m pytest -q` | test_human_check_script.py | ⬜ pending |
| 05-08 T2 | 6 | all | manual (human-verify checkpoint, see Manual-Only Verifications) | — | ⬜ pending |

## Requirement → Test Contract

Every command targets test files the plans create; `-k` filters use substrings of planned test names, so none selects zero tests.

| Requirement | Behavior | Test Type | Automated Command | Planned By | Status |
|-------------|----------|-----------|-------------------|------------|--------|
| STATE-01 | 7 states; the 49-pair matrix has exactly the legal edge set; an illegal request leaves the state unchanged; `str(s) == s.value` | unit | `python -m pytest tests/test_experiment_state.py -x` | 05-01 | ⬜ pending |
| STATE-02 | READY→ARMED→RUNNING→COMPLETE; ABORTED; ERROR via fault hook; the listener sees every transition; banner/strip show each state | integration (FakeClock) + qt | `python -m pytest tests/test_experiment_workflow.py tests/test_experiment_controller.py tests/test_experiment_ui_flow.py tests/test_abort_flow.py -x` | 05-01, 05-03, 05-04, 05-07 | ⬜ pending |
| STATE-03 | no or invalid library → IDLE; valid → READY; arm refused in IDLE; load/clear/set_working refused in ARMED/RUNNING without touching the library; acknowledge without a library → IDLE | unit + qt | `python -m pytest tests/test_mock_backend_run.py tests/test_experiment_workflow.py -k "library" -x && python -m pytest tests/test_library_run_lock.py -x` | 05-01, 05-02, 05-04, 05-05 | ⬜ pending |
| STATE-04 | no public start; ARMED→RUNNING only after the rest deadline; rest 0 passes through ARMED; `advance()` in READY/IDLE never reaches RUNNING | unit | `python -m pytest tests/test_experiment_state.py tests/test_executor.py tests/test_experiment_workflow.py -k "start or rest or noop" -x` | 05-01 | ⬜ pending |
| STATE-05 | `schedule_locked` only in ARMED/RUNNING; ScheduleTab edits blocked in the model; library controls disabled on Setup/Generator; editable in READY/COMPLETE/ABORTED/ERROR | unit + pytest-qt | `python -m pytest tests/test_mock_backend_run.py -k "locked or refused" -x && python -m pytest tests/test_experiment_ui_flow.py tests/test_library_run_lock.py -x` | 05-02, 05-03, 05-05 | ⬜ pending |
| STATE-06 | ABORT enabled only in ARMED and RUNNING; abort during rest, at the first sample, mid-step, the last sample and past the end; output zeroed; partial record kept; works from any tab | unit + qt | `python -m pytest tests/test_experiment_controller.py -k abort -x && python -m pytest tests/test_status_banner.py tests/test_abort_flow.py -x` | 05-04, 05-07 | ⬜ pending |
| SCHED-07 | the same pipeline for 1-step and 50-step schedules (parametrized) | integration | `python -m pytest tests/test_experiment_workflow.py -k "1_and_50_steps" -x && python -m pytest tests/test_experiment_ui_flow.py -k quick_check -x` | 05-01, 05-03 | ⬜ pending |
| SCHED-09 | arm per trial; rest countdown; auto start; one record per attempt; banner trial number 1-based and "—" otherwise; next-trial selection; redo after abort; running trial/step presentation; Reset Session | integration + qt | `python -m pytest tests/test_experiment_workflow.py tests/test_session.py tests/test_run_strip.py tests/test_run_presentation.py tests/test_run_strip_session.py -x` | 05-01, 05-03, 05-06, 05-07 | ⬜ pending |
| D-19 | the banner and run strip update after every transition with no manual refresh | pytest-qt | `python -m pytest tests/test_run_controller.py tests/test_experiment_ui_flow.py -x` | 05-03 | ⬜ pending |
| D-14/D-18 | fault, plan/library inconsistency or executor exception → ERROR with a reason; output zeroed; ERROR recorded; latched until Acknowledge | unit | `python -m pytest tests/test_experiment_controller.py -k "fault or exception or mismatch" -x` | 05-04 | ⬜ pending |
| D-24 (+ user clarification) | library lock while ARMED/RUNNING; Generator New Library / Delete last Variable reset the session; other draft publishes keep the session and COMPLETE | pytest-qt | `python -m pytest tests/test_library_run_lock.py -x` | 05-05 | ⬜ pending |
| Arch | executor/state modules import no time, threading, Qt or file I/O; widgets import no concrete backend or controller; test hooks never referenced by UI | AST guard | `python -m pytest tests/test_architecture.py -x` | 05-02, 05-04 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Wave 0 scaffolds are created by the RED task at the start of each TDD plan (05-01 T1, 05-02 T1, 05-04 T1) and by the test-first step of each UI task, not by a separate plan.

- [ ] `tests/conftest.py`: `FakeClock`, a `run_until` helper, `StubBackend` extended with the new Protocol members, and a `schedule_factory` (1-step and N-step schedules) — 05-01 T1, 05-02 T1, 05-04 T1
- [ ] `tests/test_experiment_state.py`, `tests/test_executor.py`, `tests/test_session.py`, `tests/test_experiment_workflow.py` — 05-01 T1
- [ ] `tests/test_mock_backend_run.py` — 05-02 T1; `tests/test_experiment_controller.py` — 05-04 T1
- [ ] `tests/test_run_controller.py`, `tests/test_run_strip.py`, `tests/test_experiment_ui_flow.py` — 05-03
- [ ] Keep the "inactive" wording in the disabled-ABORT tooltip so `test_status_banner` / `test_shell_smoke` stay valid
- No framework install needed

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Visual state colour coding, countdown size, highlight of the running trial and step | STATE-02, SCHED-09 | Visual quality | Run `python scripts/human_check_phase5.py` (it zips and loads `examples/sample_library`), build 2 trials, arm and watch them run through (05-08 T2 steps 1–5) |
| ERROR visible in the real UI | D-14, D-18 | The fault hook is not in the researcher UI | Run `python scripts/human_check_phase5.py --fault-after 1.0`; check the reason text, then Acknowledge (05-08 T2 step 9) |
| ABORT from another tab mid-run | STATE-06 | Cross-tab interaction feel | Arm, switch to the Setup tab while RUNNING, press ABORT in the banner (05-08 T2 step 5) |

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies (05-08 T2 is the human-verify checkpoint)
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 60s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
