---
phase: 05-experiment-state-machine-schedule-executor-software-safety-g
plan: 07
subsystem: researcher-ui
tags: [abort, banner, disarm, acknowledge, reset-session, pyside6, safety, tdd]
requires:
  - 05-04 BackendInterface intents disarm / abort / acknowledge / reset_session, MockBackend.inject_fault / commanded_output test hooks
  - 05-03 ScheduleRunStrip, RunController, MainWindow wiring (state_changed -> banner + strip refresh)
  - 05-05 Setup / Generator library lock (re-enabled when the state leaves ARMED/RUNNING)
  - 05-01 compute_run_controls, RunProgress.library_reset_notice, TrialRecord
provides:
  - StatusBanner live ABORT (enabled from RunControls.can_abort, no confirmation) and the experimentValue state tint
  - ScheduleRunStrip runDisarmButton / runAcknowledgeButton / runResetButton and their handlers
  - abort_position(record) and latched_copy(state, records) pure helpers
  - format_reset_confirmation / build_reset_session_confirmation / confirm_reset_session
  - tests/test_abort_flow.py MainWindow end-to-end ABORT and ERROR coverage
affects:
  - Phase 5 verification (STATE-06, STATE-02, SCHED-09 are now exercised on screen)
tech-stack:
  added: []
  patterns:
    - "Run strip enables controls disable-first, so a focused control that becomes disabled never hands focus to a just-enabled Acknowledge"
    - "Confirmation split into a pure formatter, a build-without-exec helper and a module-level confirm wrapper that tests monkeypatch"
    - "Latched copy comes from the latest TrialRecord only when its outcome matches the state; otherwise a record-free fallback"
key-files:
  created:
    - tests/test_run_strip_safety.py
    - tests/test_run_strip_session.py
    - tests/test_abort_flow.py
  modified:
    - src/perturbation_ui/widgets/status_banner.py
    - src/perturbation_ui/widgets/tabs/schedule_run_strip.py
    - tests/test_status_banner.py
    - tests/test_run_strip.py
    - tests/test_experiment_ui_flow.py
key-decisions:
  - "05-07: The strip applies enable states disable-first (_apply_enabled) so Qt's automatic focus hand-off from a newly disabled control cannot land on Acknowledge (T-05-31)"
  - "05-07: The e2e schedule uses force_x profile B, because force_x profile A in the sample library is all zeros and the pre-abort non-zero output assertion needs a non-zero waveform"
  - "05-07: Disarm reads 'Disarm Trial {n}' only in ARMED; in every other state (including RUNNING) it reads 'Disarm Trial'"
requirements-completed: [STATE-06, STATE-02, SCHED-09]
coverage:
  - deliverable: "Banner ABORT live from any tab with state tint"
    human_judgment: false
    verification:
      - kind: test
        ref: tests/test_status_banner.py
        status: pass
      - kind: test
        ref: tests/test_abort_flow.py#test_abort_from_setup_tab_while_running
        status: pass
  - deliverable: "Disarm, Acknowledge and ABORTED/ERROR presentation with focus rules"
    human_judgment: false
    verification:
      - kind: test
        ref: tests/test_run_strip_safety.py
        status: pass
      - kind: test
        ref: tests/test_abort_flow.py#test_error_via_dev_hook
        status: pass
  - deliverable: "Reset Session with confirmation and session notices"
    human_judgment: false
    verification:
      - kind: test
        ref: tests/test_run_strip_session.py
        status: pass
  - deliverable: "Visual look of tints, alert block and button row"
    human_judgment: true
    rationale: "Colours and layout are asserted through properties and stylesheet rules only; the rendered look needs a human check"
metrics:
  duration: 9min
  started: 2026-10-13T11:48:00-07:00
  completed: 2026-10-13
  tasks: 3
  files: 8
---

# Phase 5 Plan 07: ABORT, Disarm, Acknowledge and Reset Session Summary

A researcher can now stop a trial from any tab with the banner ABORT, cancel an armed trial with Disarm, read where a trial stopped or why it failed, clear the ABORTED/ERROR latch with Acknowledge, and start the session over with a confirmed Reset Session. All of it is driven by `RunControls`; no widget decides legality or touches the fault hook.

## What was built

- **`status_banner.py`**:
  - ABORT is connected to `_on_abort_clicked`, which calls `backend.abort()` and then `refresh_from_backend()` in the same handler. There is no dialog and no focus change.
  - `refresh_from_backend()` reads `get_run_controls()` and sets ABORT's enabled state and tooltip from `can_abort`. The tooltips are `Stop the current trial now. The output is set to zero and the other trials are kept.` and `ABORT is inactive: no trial is armed or running`.
  - `experimentValue` gets a dynamic `state` property (`str(state).lower()`, re-polished only on change). The six UI-SPEC tint rules are appended to that label's stylesheet only. The source still contains no state literals.
- **`schedule_run_strip.py`**:
  - `runDisarmButton` and `runAcknowledgeButton` sit right after Arm. `runResetButton` (min width 140) sits after the stretch plus 16px at the far right. All of them have `setAutoDefault(False)`.
  - Enable states come from `can_arm` / `can_disarm` / `can_acknowledge` / `can_reset_session`. They are applied disable-first, and every state has its UI-SPEC tooltip.
  - `abort_position(record)` uses the executor's step rule (`bisect_right` over step ends, clamped to the last step) and returns `(step, steps, seconds)`, or `None` when the trial never started.
  - `latched_copy(state, records)` returns the headings `Trial n aborted` (step or rest detail) and `Trial n stopped by an error` (reason plus `Output was set to zero. Acknowledge to continue.`). It falls back to `Trial aborted` / `Trial stopped by an error` when the latest record does not match the latched state.
  - `runErrorReason` (plain text, selectable) now sits between the heading and the detail. It is visible only when there is a reason.
  - Focus: an accepted Arm moves to Disarm, and Disarm moves to Arm. Acknowledge moves to Arm unless the strip is hidden (IDLE). A refresh never moves focus. `focus_chain()` is picker, Arm, Disarm, Acknowledge, Reset.
  - Reset: `format_reset_confirmation`, `build_reset_session_confirmation` (title `Reset session?`, buttons `Reset Session` / `Keep Session`; Keep is the default and Escape button) and the module-level `confirm_reset_session`. The click handler counts attempts and distinct trials, asks through the module global, then calls `backend.reset_session()`, clears the manual picker choice and refreshes.
  - The session notice `Session reset because the library changed.` and the READY copy `Trial n has already run. Arming it records a new attempt.` already existed from 05-03. They are now covered on a MockBackend and on MainWindow.
- **Tests**: `test_status_banner.py` (6 new tests, 16 total), `test_run_strip_safety.py` (30), `test_run_strip_session.py` (19) and `test_abort_flow.py` (6, MainWindow e2e).

## TDD Gate Compliance

| Gate | Commit | Evidence |
|------|--------|----------|
| RED (Task 1) | `420bf79` test(05-07): add failing tests for live banner ABORT and state tint | 6 failed (ABORT never enabled, no `state` property, no tints) |
| GREEN (Task 1) | `0f2362a` feat(05-07): wire banner ABORT to the backend | banner, persistence and smoke tests: 29 passed |
| RED (Task 2) | `d243255` test(05-07): add failing tests for disarm, acknowledge and latched-state copy | collection error (`abort_position` missing); 3 updated 05-03 tests failed |
| GREEN (Task 2) | `4db8be6` feat(05-07): add disarm, acknowledge and latched-state presentation | safety, run strip and UI flow tests all passed |
| RED (Task 3) | `810a9f8` test(05-07): add failing tests for reset session and the end-to-end abort flow | `test_run_strip_session.py` collection error (`build_reset_session_confirmation` missing). The 6 `test_abort_flow.py` tests already passed; see note below |
| GREEN (Task 3) | `529218c` feat(05-07): add reset session and session notices | full suite 1312 passed |
| REFACTOR | none | Not needed |

Note on the Task 3 RED: `test_abort_flow.py` is end-to-end evidence for behaviour that Tasks 1 and 2 had already delivered (banner ABORT, latched copy, Acknowledge) and that 05-01/05-03 delivered (library-change notice). Its tests could not fail at that point. The RED gate for Task 3's new code is `test_run_strip_session.py`. I also checked that the focus test is not vacuous. After ABORT is clicked with focus on it, Qt hands focus to the tab bar, not to Acknowledge.

## Verification

- `python -m pytest -q`: exit 0, **1312 passed**, 0 failed (was 1251 after 05-06). Use `-o addopts=""` to see the summary line.
- Grep gates (all PASS):
  - `status_banner.py` has one `backend.abort()` line, and `can_abort` appears.
  - `status_banner.py` contains no `IDLE`, `RUNNING` or `NOT RECORDING`, and no `QMessageBox`.
  - `schedule_run_strip.py`:
    - `runDisarmButton|runAcknowledgeButton` matches 5 lines.
    - There is one `def abort_position`.
    - `Output was set to zero. Acknowledge to continue.` appears once.
    - There are no `"ABORTED"`, `"ERROR"`, `"ARMED"` or `"RUNNING"` literals, and no `inject_fault`.
    - The three `def` lines for the reset helpers are present.
    - The `Session reset because the library changed.` line appears once.
    - `runResetButton` matches 4 lines.
  - `test_abort_flow.py` has 6 `def test_` lines.
  - `inject_fault` under `src/perturbation_ui` appears only in `backend/mock_backend.py`. Neither `inject_fault` nor `commanded_output` appears in `widgets/` or `main_window.py`.
- Each `feat(05-07)` commit is preceded by its `test(05-07)` commit.
- Threat register:
  - T-05-29: ABORT is clicked from the Setup tab and after the trial end with no tick, with no confirmation.
  - T-05-30: Reset always asks first, Keep Session is the default and Escape button, and the button is disabled in ARMED, RUNNING and the latched states.
  - T-05-31: ABORT never moves focus to Acknowledge, enables are applied disable-first, and the buttons have no auto-default.
  - T-05-32: `runErrorReason` uses PlainText.
  - T-05-33: no widget references `inject_fault`.

## Deviations from Plan

1. **[Rule 3 - Blocking] Three 05-03 test assertions conflicted with the plan and were updated, not relaxed.**
   - `test_run_strip.py::test_focus_chain_and_auto_default` expected a 2-item chain. The plan extends it to 5 items, and the test now asserts all 5.
   - `test_run_strip.py::test_latched_states_render_empty_message` expected an empty heading in ABORTED/ERROR, which was a 05-03 placeholder. It is now `test_latched_states_render_alert_message` and asserts the fallback heading and the `alert` tone.
   - `test_experiment_ui_flow.py::test_strip_precedes_schedule_in_tab_order` unpacked exactly two chain items. It now walks the whole chain and checks that the last strip control leads into `addTrialButton`.

   These changes were in the Task 2 RED commit `d243255`.
2. **[Rule 1 - Bug in the plan's test spec] The e2e schedule uses profile B instead of A.** In the shipped sample library, `force_x` profile A is all zeros. The plan's required "at least one non-zero commanded value before ABORT" check could never pass with A. Profile B is a non-zero sine, and the test picks the first non-zero sample from `backend.get_waveform` so the check is deterministic.
3. **[Rule 2 - Critical] Enable states are applied disable-first.** When a focused widget is disabled, Qt moves focus to the next enabled widget in the chain. If Acknowledge were enabled first, a held Enter/Space after ABORT could chain into it (T-05-31). `_apply_enabled` prevents this, and it is covered by `test_abort_does_not_move_focus` and `test_abort_never_hands_focus_to_acknowledge`.
4. **Extra tests beyond the plan list:**
   - Button order in the controls row.
   - Latched copy that ignores a record with another outcome.
   - The error reason hidden after Acknowledge.
   - Acknowledge without a library going to IDLE with the strip hidden.
   - A refused arm keeping focus on Arm.
   - A reset that returns a manual picker choice to Trial 1.
   - A kept reset on a MockBackend.
   - The tint rules applied to `experimentValue` only.

**Total deviations:** 3 auto-fixed (1 blocking test conflict, 1 plan test-spec bug, 1 critical safety ordering). **Impact:** none on scope. All acceptance criteria hold as written.

## Known Stubs

None.

## Self-Check: PASSED

- All 8 key files exist on disk.
- Commits 420bf79, 0f2362a, d243255, 4db8be6, 810a9f8 and 529218c exist on the phase branch.
