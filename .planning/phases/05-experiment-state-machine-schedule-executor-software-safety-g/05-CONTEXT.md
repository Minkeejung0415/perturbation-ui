# Phase 5: Experiment State Machine, Schedule Executor & Software Safety Gating - Context

**Gathered:** 2026-10-09
**Status:** Ready for planning

<domain>
## Phase Boundary

A mock-driven experiment workflow that exercises the full state machine: IDLE → READY → ARMED → RUNNING → COMPLETE, plus ABORTED and ERROR. One mock Schedule Executor plays the Phase 4 `ExecutionPlan` one trial at a time and step by step, on a simulated clock. The same executor handles a 1-step quick check and a 50-step protocol (SCHED-07). Software safety gates apply: an invalid library never reaches READY, an invalid schedule cannot arm, START cannot happen without ARMED, the schedule is locked while ARMED/RUNNING, and ABORT always works. Trials follow SCHED-09: arm before every trial, the rest countdown runs, then the trial starts automatically, with one recording per trial.

Not in scope: ROS 2 / rclpy, ros2_control, real or simulated hardware, live plots (Live Monitor, MON-*), the full Safety tab (SAFE-*), and the Results tab or data export (RES-*).

</domain>

<decisions>
## Implementation Decisions

> Arm / run controls were chosen by the user one question at a time. The other areas were resolved on 2026-10-09 with the recommended option, at the user's instruction: "auto run the discuss phase as the recommendation for all the choices".

### State machine and gating
- **D-01:** `ExperimentState` is a `str`-based `Enum` with IDLE, READY, ARMED, RUNNING, COMPLETE, ABORTED and ERROR. `get_experiment_state()` narrows to it, so the banner stays display-compatible (see the `interface.py` docstring). The legal transition table is explicit, lives in a Qt-free backend module, and is the single authority. Any illegal transition request is rejected and changes no state, and every edge is unit-tested.
- **D-02:** Library gating (STATE-03): with no library loaded, or an INVALID one, the state is **IDLE**. A VALID library moves IDLE → READY. Clearing or replacing the library while READY/COMPLETE/ABORTED returns to IDLE (or READY again if the new library is valid). Library load, replace, clear and Generator Save & Load are **refused while ARMED or RUNNING**. `set_working_library` already refuses this, and `load_library`/`clear_library` must follow, with the Setup and Generator controls disabled to match. ERROR is not used for library problems (see D-14).
- **D-03:** There is no START button. START is the automatic ARMED → RUNNING transition when the rest countdown reaches zero (SCHED-09), and it can only fire from ARMED (STATE-04). A rest time of 0 starts the trial immediately on the next tick, and it still passes through ARMED.

### Arm / run controls (user-selected)
- **D-04:** ARM lives in a **run-control strip on the Schedule tab**: an "Arm Trial N" button, Disarm, the session controls (D-10), and progress (D-06). The status banner keeps state, trial number and ABORT; ABORT stays in the banner so it can't be hidden. Each button is enabled only when its transition is legal from the current state.
- **D-05:** **Disarm** is allowed in ARMED, including during the rest countdown, and goes back to READY. Nothing is recorded and no trial attempt is consumed.
- **D-06:** Progress appears on the Schedule tab as text, for example "Trial 2 of 5 · Step 3 of 8 · 12.4 s / 40.0 s", with a progress bar and a large rest countdown while ARMED. The running trial section and step row are highlighted in the table. There are no live waveform plots (the Live Monitor is deferred).
- **D-07:** **Compile at every ARM.** Arm compiles the current schedule against the current library with `compile_schedule`. If the result has issues, the arm is refused, the state stays READY, and the issues show in the existing Schedule feedback widgets. On success the armed trial's `TrialPlan` is held by the executor. A plan never outlives an arm, so no staleness detection is needed. Phase 4's all-or-nothing rule still applies: every trial must compile, not just the armed one.

### Trial sequencing (recommended defaults)
- **D-08:** When the last step of a trial finishes, the state goes RUNNING → **COMPLETE**, and the run strip shows that trial's summary. From COMPLETE the researcher can arm the next trial directly; that path goes COMPLETE → READY → ARMED with the same gates as READY → ARMED. After the final trial the strip shows "All trials complete" and the state stays COMPLETE until the next arm or a session reset.
- **D-09:** By default "Arm" targets the **next trial not yet completed**, in schedule order. The researcher can also pick any trial to arm, for example to redo trial 3 after an abort. Every run is a new **attempt** with its own recording (D-17). The banner's trial number shows the armed or running trial's 1-based schedule index (SCHED-09), and shows "—" when no trial is armed or running.
- **D-10:** Editing the schedule mid-session is allowed in READY, COMPLETE and ABORTED. It is locked in **ARMED and RUNNING** through the existing `ScheduleEditor.set_locked` / `ScheduleTab.set_locked` hook (3.1 D-15), and the lock is enforced in the model, not only in widgets. Arm recompiles anyway (D-07). Edits never alter attempts already recorded, because recordings keep their own plan reference.
- **D-11:** Progress is tracked in an in-memory **session**: per trial, which attempts ran and how each ended. **Reset Session** clears it back to trial 1 / READY, asking for confirmation if any attempt exists. A library change (load, replace, clear, or Generator Save & Load) also resets the session. Nothing is persisted to disk.

### ABORT & ERROR (recommended defaults)
- **D-12:** **ABORT ends the current trial only.** The state goes to ABORTED, the remaining trials are untouched, and the session continues. This answers the question 3.1 D-25 left open. The banner's ABORT is enabled in **ARMED and RUNNING** and disabled in every other state (STATE-06); it replaces the Phase 1 "inactive until a backend is connected" stub. ABORT is instant, with no confirmation dialog.
- **D-13:** On ABORT the executor stops advancing at once, and the mock's commanded output drops to zero (the safe-output convention for real hardware later). The partial attempt is recorded with outcome ABORTED, the samples it played and the abort time. ABORT during the rest countdown records an ABORTED attempt with zero samples played (Disarm is the gentle cancel).
- **D-14:** **ERROR** is for run-time faults only: an executor exception, an inconsistency between plan and library at start, or an injected mock fault. A compile failure at arm is not an error; the arm is just refused (D-07). An invalid library is not an error either; it means IDLE (D-02). Entering ERROR stops the executor, zeroes the output, records the attempt with outcome ERROR and the reason, and shows the reason in the run strip.
- **D-15:** **ABORTED and ERROR latch.** The researcher must press **Acknowledge** in the run strip to leave them. Acknowledge goes to READY if a valid library is loaded and to IDLE otherwise. No auto-recovery. Arm stays disabled until the state is acknowledged.

### Mock run & recording (recommended defaults)
- **D-16:** The simulated run plays in **real time**: a 40 s trial takes 40 s of wall-clock time. The executor is Qt-free and driven by an injected clock/tick source. In the app a `QTimer` at a coarse UI rate (around 50–100 ms) advances it from the Qt side (composition or adapter layer), and the sample index is derived from elapsed time, never from the number of ticks. Tests inject a fake clock, so a 50-step schedule runs instantly and deterministically. The executor never does file I/O, parsing or allocation per tick beyond what the progress readout needs. This keeps the real-time rules ready for the later ros2_control swap.
- **D-17:** A **recording** in v1 is an in-memory `TrialRecord` per attempt. It holds the trial index, attempt number, `TrialPlan` reference, start and end times, outcome (COMPLETE/ABORTED/ERROR), samples played and the error reason. No files are written; the Results tab and export are deferred (RES-01/02). `get_recording_state()` reports RECORDING while RUNNING and NOT RECORDING otherwise.
- **D-18:** Mock fault injection (to reach ERROR) is a **test and developer hook on the mock backend or executor only**. It never appears in the researcher UI. ERROR must still be shown end to end in tests and in the human-check script.
- **D-19:** The banner and the run strip must show every transition **live** (success criterion 5). The UI learns of state changes through a notification from the backend layer, or a refresh driven by the UI tick, without polling ROS 2-style. The exact mechanism is Claude's discretion (see below), but the banner must never show a stale state after a transition.

### Research follow-ups (recommended defaults, 2026-10-09)
> These are the 05-RESEARCH.md open questions. Each takes the researcher's recommendation, following the user's standing instruction to use recommended options. The user can override any of them.
- **D-20:** A library change while ABORTED/ERROR is allowed and resets the session, but **the latched state stays latched**. Acknowledge then goes to READY if a valid library is present and to IDLE otherwise. This reconciles D-02 with D-15.
- **D-21:** Session progress is keyed by **trial index**. Reordering or deleting trials between runs can make an index refer to a different trial; v1 accepts this. Arm validates that the index exists. This is a known limitation, to be listed in the phase summary.
- **D-22:** **Reset Session** is allowed only in READY and COMPLETE. ABORTED/ERROR must be acknowledged first.
- **D-24:** (UI-check follow-up) **Every draft-mutating Generator control is disabled while ARMED/RUNNING**, not only Save & Load. `MainWindow._on_working_library_changed` publishes on every edit and would otherwise raise. Only a *real* library change resets the session (D-11): Setup load, replace or clear, and Generator Save & Load. Publishing a Generator draft through `set_working_library` while READY/COMPLETE/ABORTED/ERROR does **not** reset the session.
  - **D-24 clarification (user-confirmed 2026-10-09):** emptying the library from the Generator — **New Library**, or **Delete Variable on the last variable** — is a real library change. Both reach `backend.clear_library()` through `MainWindow._on_working_library_changed` when the draft has no variables, and both reset the session, like Setup Replace. A draft publish that keeps at least one variable never resets the session, and while COMPLETE it leaves COMPLETE (and its summary) unchanged, per D-08.
- **D-23:** The run strip sits **above the stacked pages** in `ScheduleTab`, so Acknowledge stays visible when no library is loaded. Final layout is set by the UI-SPEC.

### Claude's Discretion
- Exact names and modules for the state machine, executor, session, `TrialRecord`, and the new `BackendInterface` methods (e.g. `arm_trial(index)`, `disarm()`, `abort()`, `acknowledge()`, `reset_session()`, `get_run_progress()`). Follow the existing Protocol + `MockBackend` + Qt-free backend pattern and the result-plus-issues style (`CompileResult`, `ScheduleIssue`).
- How state changes reach the UI (a Qt signal on an adapter, a backend callback, or a refresh driven by the UI tick), provided D-19 holds and UI code never imports a concrete backend.
- Run-strip layout and copy details, through the UI-SPEC flow as in earlier phases.
- The tick interval and the time-to-sample mapping (floor of elapsed × sample_rate_hz is the expected rule).

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope and requirements
- `.planning/ROADMAP.md` §"Phase 5" — goal and the 5 success criteria
- `.planning/REQUIREMENTS.md` — STATE-01..06, SCHED-07, SCHED-09 (and EXEC-03 for the v2 swap this must not block)
- `.planning/PROJECT.md` — Key Decisions (single Schedule Executor, Trial level, no schedule save/load)
- `CLAUDE.md` (project root) — state machine rules, real-time rules, safety rules

### Prior phase decisions this phase builds on
- `.planning/phases/04-schedule-compilation-prepared-execution-plan/04-CONTEXT.md` — D-01..D-13: ExecutionPlan/TrialPlan shape, compile all or nothing, rest as metadata, staleness deferred to Phase 5
- `.planning/phases/03.1-experiment-schedule-schedule-tab/03.1-CONTEXT.md` — D-15 (lock hook), D-21..D-26 (Trial model; D-25 execution semantics)
- `.planning/phases/01-desktop-shell-persistent-status-bar/01-CONTEXT.md` — banner and ABORT placement (banner is a sibling of the tabs, so it can't be hidden)

### Code
- `src/perturbation_ui/backend/interface.py` — BackendInterface Protocol (the only contract the UI may import); note on narrowing to the `ExperimentState` enum
- `src/perturbation_ui/backend/mock_backend.py` — MockBackend stubs to replace; existing ARMED/RUNNING guard in `set_working_library`
- `src/perturbation_ui/backend/compiler.py` — `compile_schedule` → `CompileResult` / `ExecutionPlan` / `TrialPlan` / `CompiledStep`
- `src/perturbation_ui/backend/schedule.py` — `ExperimentSchedule`, `Trial`, `ScheduleEditor.set_locked`, `ScheduleLockedError`
- `src/perturbation_ui/widgets/status_banner.py` — `refresh_from_backend`, the ABORT button (currently disabled)
- `src/perturbation_ui/widgets/tabs/schedule_tab.py` — `set_locked`, `locked_changed`, LOCKED_NOTE; host for the run strip
- `src/perturbation_ui/main_window.py` — library_changed wiring between Setup, Generator, Perturbations and Schedule
- `tests/test_architecture.py` — AST guard: no Qt or ROS 2 in backend modules, no concrete backend imports in UI

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `compile_schedule(schedule, library)`: called at every arm (D-07); its `ScheduleIssue`s feed the existing Schedule feedback widgets.
- `ScheduleEditor.set_locked` / `ScheduleTab.set_locked` + `ScheduleLockedChip` + `LOCKED_NOTE`: a ready-made lock for ARMED/RUNNING (D-10).
- `StatusBanner.refresh_from_backend`: already reads state and trial number through the Protocol; needs a trigger on each transition and ABORT wiring.
- `MockBackend.set_working_library` guard: the pattern to extend to `load_library`/`clear_library` (D-02).

### Established Patterns
- Qt-free backend modules with frozen dataclasses and result-plus-issues returns; Qt lives only in widgets and the composition root (`main.py`).
- BackendInterface is a `runtime_checkable` Protocol, injected through the constructor; `main.py` is the only place that imports `MockBackend`.
- TDD mode is on (config `tdd_mode: true`); AST architecture guards enforce layering.
- Reject, never repair: invalid input produces specific issues and is never silently corrected.

### Integration Points
- New backend methods on BackendInterface + MockBackend (arm/disarm/abort/acknowledge/reset_session/progress).
- The Schedule tab gains the run strip; the banner's ABORT is wired to `backend.abort()`.
- The Setup and Generator tabs must disable library-changing actions while ARMED/RUNNING.
- `main_window.py` library_changed handlers also reset the session (D-11).

</code_context>

<specifics>
## Specific Ideas

- Progress text format: "Trial 2 of 5 · Step 3 of 8 · 12.4 s / 40.0 s".
- Final message after the last trial: "All trials complete".
- Abort zeroes the commanded output (matches the convention of real DAQ/hardware abort handling).

</specifics>

<deferred>
## Deferred Ideas

- Writing recordings to disk, plus trial browsing and export: Results tab (RES-01/02, v2).
- Live commanded-waveform playhead or plots during RUNNING: Live Monitor (MON-01..04, v2).
- Pausing or resuming a running trial: not requested; would be a new capability.
- Skipping the rest countdown ("start now"): not requested; rest 0 already covers instant starts.
- Step-boundary ramps or blending (3.1 D-17): still deferred.
- Moving library loading to a worker thread (Phase 2 WR-04): still deferred.

</deferred>

---

*Phase: 05-experiment-state-machine-schedule-executor-software-safety-g*
*Context gathered: 2026-10-09*
