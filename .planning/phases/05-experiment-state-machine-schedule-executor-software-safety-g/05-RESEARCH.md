# Phase 5: Experiment State Machine, Schedule Executor & Software Safety Gating - Research

**Researched:** 2026-10-09
**Domain:** Qt-free explicit state machine + clock-injected mock executor, Protocol-based backend extension, PySide6 live-UI wiring, deterministic testing
**Confidence:** HIGH (everything is derived from the existing codebase and standard library / Qt behaviour verified locally; no new third-party packages)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**State machine and gating**
- **D-01:** `ExperimentState` is a `str`-based `Enum` with IDLE, READY, ARMED, RUNNING, COMPLETE, ABORTED and ERROR. `get_experiment_state()` narrows to it, so the banner stays display-compatible (see the `interface.py` docstring). The legal transition table is explicit, lives in a Qt-free backend module, and is the single authority. Any illegal transition request is rejected and changes no state, and every edge is unit-tested.
- **D-02:** Library gating (STATE-03): with no library loaded, or an INVALID one, the state is **IDLE**. A VALID library moves IDLE → READY. Clearing or replacing the library while READY/COMPLETE/ABORTED returns to IDLE (or READY again if the new library is valid). Library load, replace, clear and Generator Save & Load are **refused while ARMED or RUNNING**. `set_working_library` already refuses this, and `load_library`/`clear_library` must follow, with the Setup and Generator controls disabled to match. ERROR is not used for library problems (see D-14).
- **D-03:** There is no START button. START is the automatic ARMED → RUNNING transition when the rest countdown reaches zero (SCHED-09), and it can only fire from ARMED (STATE-04). A rest time of 0 starts the trial immediately on the next tick, and it still passes through ARMED.

**Arm / run controls (user-selected)**
- **D-04:** ARM lives in a **run-control strip on the Schedule tab**: an "Arm Trial N" button, Disarm, the session controls (D-10), and progress (D-06). The status banner keeps state, trial number and ABORT; ABORT stays in the banner so it can't be hidden. Each button is enabled only when its transition is legal from the current state.
- **D-05:** **Disarm** is allowed in ARMED, including during the rest countdown, and goes back to READY. Nothing is recorded and no trial attempt is consumed.
- **D-06:** Progress appears on the Schedule tab as text, for example "Trial 2 of 5 · Step 3 of 8 · 12.4 s / 40.0 s", with a progress bar and a large rest countdown while ARMED. The running trial section and step row are highlighted in the table. There are no live waveform plots (the Live Monitor is deferred).
- **D-07:** **Compile at every ARM.** Arm compiles the current schedule against the current library with `compile_schedule`. If the result has issues, the arm is refused, the state stays READY, and the issues show in the existing Schedule feedback widgets. On success the armed trial's `TrialPlan` is held by the executor. A plan never outlives an arm, so no staleness detection is needed. Phase 4's all-or-nothing rule still applies: every trial must compile, not just the armed one.

**Trial sequencing**
- **D-08:** When the last step of a trial finishes, the state goes RUNNING → **COMPLETE**, and the run strip shows that trial's summary. From COMPLETE the researcher can arm the next trial directly; that path goes COMPLETE → READY → ARMED with the same gates as READY → ARMED. After the final trial the strip shows "All trials complete" and the state stays COMPLETE until the next arm or a session reset.
- **D-09:** By default "Arm" targets the **next trial not yet completed**, in schedule order. The researcher can also pick any trial to arm, for example to redo trial 3 after an abort. Every run is a new **attempt** with its own recording (D-17). The banner's trial number shows the armed or running trial's 1-based schedule index (SCHED-09), and shows "—" when no trial is armed or running.
- **D-10:** Editing the schedule mid-session is allowed in READY, COMPLETE and ABORTED. It is locked in **ARMED and RUNNING** through the existing `ScheduleEditor.set_locked` / `ScheduleTab.set_locked` hook (3.1 D-15), and the lock is enforced in the model, not only in widgets. Arm recompiles anyway (D-07). Edits never alter attempts already recorded, because recordings keep their own plan reference.
- **D-11:** Progress is tracked in an in-memory **session**: per trial, which attempts ran and how each ended. **Reset Session** clears it back to trial 1 / READY, asking for confirmation if any attempt exists. A library change (load, replace, clear, or Generator Save & Load) also resets the session. Nothing is persisted to disk.

**ABORT & ERROR**
- **D-12:** **ABORT ends the current trial only.** The state goes to ABORTED, the remaining trials are untouched, and the session continues. The banner's ABORT is enabled in **ARMED and RUNNING** and disabled in every other state (STATE-06); it replaces the Phase 1 "inactive until a backend is connected" stub. ABORT is instant, with no confirmation dialog.
- **D-13:** On ABORT the executor stops advancing at once, and the mock's commanded output drops to zero (the safe-output convention for real hardware later). The partial attempt is recorded with outcome ABORTED, the samples it played and the abort time. ABORT during the rest countdown records an ABORTED attempt with zero samples played (Disarm is the gentle cancel).
- **D-14:** **ERROR** is for run-time faults only: an executor exception, an inconsistency between plan and library at start, or an injected mock fault. A compile failure at arm is not an error; the arm is just refused (D-07). An invalid library is not an error either; it means IDLE (D-02). Entering ERROR stops the executor, zeroes the output, records the attempt with outcome ERROR and the reason, and shows the reason in the run strip.
- **D-15:** **ABORTED and ERROR latch.** The researcher must press **Acknowledge** in the run strip to leave them. Acknowledge goes to READY if a valid library is loaded and to IDLE otherwise. No auto-recovery. Arm stays disabled until the state is acknowledged.

**Mock run & recording**
- **D-16:** The simulated run plays in **real time**: a 40 s trial takes 40 s of wall-clock time. The executor is Qt-free and driven by an injected clock/tick source. In the app a `QTimer` at a coarse UI rate (around 50–100 ms) advances it from the Qt side (composition or adapter layer), and the sample index is derived from elapsed time, never from the number of ticks. Tests inject a fake clock, so a 50-step schedule runs instantly and deterministically. The executor never does file I/O, parsing or allocation per tick beyond what the progress readout needs. This keeps the real-time rules ready for the later ros2_control swap.
- **D-17:** A **recording** in v1 is an in-memory `TrialRecord` per attempt. It holds the trial index, attempt number, `TrialPlan` reference, start and end times, outcome (COMPLETE/ABORTED/ERROR), samples played and the error reason. No files are written; the Results tab and export are deferred (RES-01/02). `get_recording_state()` reports RECORDING while RUNNING and NOT RECORDING otherwise.
- **D-18:** Mock fault injection (to reach ERROR) is a **test and developer hook on the mock backend or executor only**. It never appears in the researcher UI. ERROR must still be shown end to end in tests and in the human-check script.
- **D-19:** The banner and the run strip must show every transition **live** (success criterion 5). The UI learns of state changes through a notification from the backend layer, or a refresh driven by the UI tick, without polling ROS 2-style. The exact mechanism is Claude's discretion (see below), but the banner must never show a stale state after a transition.

### Claude's Discretion
- Exact names and modules for the state machine, executor, session, `TrialRecord`, and the new `BackendInterface` methods (e.g. `arm_trial(index)`, `disarm()`, `abort()`, `acknowledge()`, `reset_session()`, `get_run_progress()`). Follow the existing Protocol + `MockBackend` + Qt-free backend pattern and the result-plus-issues style (`CompileResult`, `ScheduleIssue`).
- How state changes reach the UI (a Qt signal on an adapter, a backend callback, or a refresh driven by the UI tick), provided D-19 holds and UI code never imports a concrete backend.
- Run-strip layout and copy details, through the UI-SPEC flow as in earlier phases.
- The tick interval and the time-to-sample mapping (floor of elapsed × sample_rate_hz is the expected rule).

### Deferred Ideas (OUT OF SCOPE)
- Writing recordings to disk, plus trial browsing and export: Results tab (RES-01/02, v2).
- Live commanded-waveform playhead or plots during RUNNING: Live Monitor (MON-01..04, v2).
- Pausing or resuming a running trial: not requested; would be a new capability.
- Skipping the rest countdown ("start now"): not requested; rest 0 already covers instant starts.
- Step-boundary ramps or blending (3.1 D-17): still deferred.
- Moving library loading to a worker thread (Phase 2 WR-04): still deferred.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| STATE-01 | Explicit state machine with 7 states | `ExperimentState` str-Enum + `TRANSITIONS` table (Pattern 1); 7x7 matrix test |
| STATE-02 | Full mock workflow driven by one mock Schedule Executor | `ScheduleExecutor` + `ExperimentController` + `RunController` timer (Patterns 2, 3, 5) |
| STATE-03 | Invalid/not-loaded library never reaches READY | Library-gate hook in controller called from every library mutation (Pattern 4); guard ordering pitfall in `load_library` |
| STATE-04 | START impossible before ARMED | No start API at all; only `ARMED->RUNNING` edge fired by executor tick; table test + "no public start" API test |
| STATE-05 | Schedule + armed plan locked while RUNNING | `RunControls.schedule_locked` -> `ScheduleTab.set_locked`; model-level `ScheduleLockedError`; plan is frozen/read-only arrays |
| STATE-06 | ABORT available while RUNNING -> ABORTED | `abort()` legal from ARMED/RUNNING; banner button enabled from `RunControls.can_abort` |
| SCHED-07 | One executor for 1-step and 50-step schedules | Single code path; parametrized tests with 1-step and 50-step schedules, same pipeline |
| SCHED-09 | Arm before each trial, rest countdown, auto-start, one recording per trial, banner trial number | D-03 flow in executor; `TrialRecord` per attempt; `get_trial_number()` |
</phase_requirements>

## Summary

Phase 5 is pure orchestration over already-built pieces. No new third-party packages are needed. The work splits into (a) three Qt-free backend modules (state machine, executor, session/record) composed by one Qt-free controller that `MockBackend` delegates to, (b) an extension of the `BackendInterface` Protocol with intent methods, read-only DTOs, a state-change listener and an `advance()` tick, (c) a thin Qt adapter (`RunController`, a `QObject` owning a `QTimer` and exposing a `state_changed` signal) plus a run strip on the Schedule tab, and (d) wiring in `MainWindow` to the banner, the schedule lock, and the Setup/Generator disable.

The three most important design findings: (1) the schedule lives in the UI-owned `ScheduleEditor` inside `ScheduleTab`, not in the backend, so `arm_trial` must take the immutable `ExperimentSchedule` snapshot as an argument; (2) `get_experiment_state()` returns a `(str, Enum)` that works with `QLabel.setText` but whose `str()`/f-string is `"ExperimentState.IDLE"` on Python 3.12, so `__str__` must be overridden (project allows Python >=3.10, so `StrEnum` is not available); (3) an existing unguarded path (`MainWindow._on_working_library_changed` -> `set_working_library` on every Generator keystroke) will raise `ValueError` in ARMED/RUNNING unless the Generator tab is disabled while locked.

**Primary recommendation:** Put all state authority in a new Qt-free `backend/experiment/` package (`state.py`, `executor.py`, `session.py`, `controller.py`); expose it to the UI only through new `BackendInterface` methods that return frozen DTOs, including a `RunControls` DTO that is the single source for every button's enabled state; bridge to Qt with a `RunController(QObject)` that owns the `QTimer`, calls `backend.advance()`, and re-emits backend listener callbacks as a Qt signal.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Legal transition table, gating | Backend (Qt-free `experiment/state.py`) | — | Single authority; must survive the rclpy swap (EXEC-03) |
| Rest countdown, step/sample progress, completion | Backend (Qt-free executor, injected clock) | — | Time-derived, deterministic, no GUI |
| Session / attempts / `TrialRecord` | Backend (Qt-free `session.py`) | — | In-memory v1, becomes recording later |
| Compile at arm | Backend controller (calls `compile_schedule`) | UI supplies schedule snapshot | Schedule is UI-owned (`ScheduleEditor`); backend owns the library |
| Driving ticks | Qt adapter (`RunController` QTimer) | Composition root only supplies clock | Executor must not import Qt/time; D-16 |
| Live notification to banner/strip | Backend listener -> Qt signal in adapter | — | Keeps Protocol Qt-free, satisfies D-19 |
| Button enable logic | Backend (`RunControls` DTO) | Widgets render | One authority; banner test forbids state literals in widget source |
| Schedule lock | Backend decides (`schedule_locked`) | `ScheduleTab.set_locked` -> model enforces | Lock enforced in model per D-10 |
| Library-change disable (Setup/Generator) | Backend decides (`can_change_library`) | Widgets disable controls | Defence in depth; backend also raises |
| Commanded output zeroing | Backend executor (mock) | — | Mirrors real hardware safe-output |

## Standard Stack

No new dependencies. [VERIFIED: pyproject.toml / `pip list`]

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python stdlib (`enum`, `dataclasses`, `bisect`, `types.MappingProxyType`, `typing.Protocol`) | 3.12.10 locally; project `requires-python >=3.10` | State machine, DTOs, step lookup | Already the project idiom (frozen dataclasses, Protocol) |
| numpy | 2.5.3 installed (`>=1.26`) | `TrialPlan.samples` (read-only) | Phase 4 output |
| PySide6 | 6.11.2 installed (`>=6.7`) | `QObject`/`Signal`/`QTimer` in adapter + widgets only | Mandated stack |
| pytest / pytest-qt | 9.1.1 / 4.5.0 | Tests | Existing conventions |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| hand-written transition dict | `transitions` library | Extra dependency, CLAUDE.md says no new frameworks without concrete need; 16 edges is trivial |
| `enum.StrEnum` | `(str, Enum)` + `__str__` | `StrEnum` is 3.11+, project allows 3.10 |
| Backend listener + Qt bridge | UI-tick polling only | Polling leaves Setup-driven transitions (IDLE->READY on library load) stale up to one tick; listener has zero staleness |

**Installation:** none.

## Package Legitimacy Audit

No external packages are installed or recommended by this phase. Audit not applicable. Packages removed: none. Packages flagged: none.

## Architecture Patterns

### System Architecture Diagram

```
 Setup tab / Generator tab (library mutations)         Schedule tab run strip
        |  load_library/clear/set_working_library            | arm_trial(schedule, idx) / disarm / acknowledge / reset_session
        v                                                    v
 +-------------------------- BackendInterface (Protocol) ---------------------------+
 |  intent methods + get_run_controls() + get_run_progress() + add_state_listener() |
 +----------------------------------------------------------------------------------+
        |                                  ^ banner ABORT -> abort()
        v                                  |
 MockBackend (thin; holds library, clock) --delegates--> ExperimentController (Qt-free)
                                                            |  owns
              +------------------+--------------------------+----------------+
              v                  v                          v                v
   ExperimentStateMachine   ScheduleExecutor           Session          listeners[]
   (TRANSITIONS table)      (injected clock,           (TrialRecord[])   (fired AFTER commit)
                             rest -> run -> done)
                                   ^
                                   | advance()  (every ~50 ms while ARMED/RUNNING)
 RunController(QObject) --- QTimer ---+      ---- listener ----> Signal state_changed
        |  emits state_changed / ticked
        v
 MainWindow wiring:  banner.refresh_from_backend | run_strip.refresh | schedule_tab.set_locked(controls.schedule_locked)
                     setup_tab.set_library_locked | generator_tab.set_library_locked
 -------------------- (future real-time boundary: rclpy adapter replaces MockBackend only) --------------------
```

### Recommended Project Structure
```
src/perturbation_ui/
├── backend/
│   ├── experiment/            # NEW, Qt-free
│   │   ├── __init__.py
│   │   ├── state.py           # ExperimentState, TRANSITIONS, IllegalTransitionError, ExperimentStateMachine
│   │   ├── executor.py        # ScheduleExecutor, Clock alias, samples_elapsed()
│   │   ├── session.py         # Outcome, TrialRecord, Session
│   │   ├── controller.py      # ExperimentController (gates, arm/disarm/abort/ack/reset, listeners)
│   │   └── dto.py             # ArmResult, RunProgress, RunControls (frozen dataclasses)
│   ├── interface.py           # extended Protocol
│   └── mock_backend.py        # delegates; takes clock=time.monotonic; inject_fault() dev hook
├── widgets/
│   ├── run_controller.py      # NEW RunController(QObject): QTimer + state_changed/ticked signals
│   ├── status_banner.py       # ABORT wired + enabled from RunControls
│   └── tabs/run_strip.py      # NEW RunStrip widget hosted by ScheduleTab
└── main.py                    # composition root: MockBackend(clock=time.monotonic) (default)
tests/
├── test_experiment_state.py  test_executor.py  test_session.py  test_experiment_controller.py
├── test_run_controller.py    test_run_strip.py   test_experiment_workflow.py (end-to-end)
```
Rationale for a `backend/experiment/` package: the existing `test_backend_package_is_qt_free` already scans all of `backend/`, so the new package is guarded for free. `MockBackend` stays thin so the v2 rclpy adapter can reuse the state machine, session and controller.

### Pattern 1: Explicit transition table (single authority)
**What:** `ExperimentState(str, Enum)` with `__str__` returning the value; an immutable table; a machine whose only mutator validates against the table.
**Example:**
```python
# Source: stdlib enum / types; verified locally that str(S.IDLE) == 'S.IDLE' on 3.12 (needs __str__ override)
class ExperimentState(str, Enum):
    IDLE = "IDLE"; READY = "READY"; ARMED = "ARMED"; RUNNING = "RUNNING"
    COMPLETE = "COMPLETE"; ABORTED = "ABORTED"; ERROR = "ERROR"
    def __str__(self) -> str:
        return self.value

S = ExperimentState
TRANSITIONS: Mapping[S, frozenset[S]] = MappingProxyType({
    S.IDLE:     frozenset({S.READY}),
    S.READY:    frozenset({S.IDLE, S.ARMED}),
    S.ARMED:    frozenset({S.READY, S.RUNNING, S.ABORTED, S.ERROR}),   # READY = disarm
    S.RUNNING:  frozenset({S.COMPLETE, S.ABORTED, S.ERROR}),
    S.COMPLETE: frozenset({S.IDLE, S.READY}),
    S.ABORTED:  frozenset({S.IDLE, S.READY}),                         # acknowledge
    S.ERROR:    frozenset({S.IDLE, S.READY}),                         # acknowledge
})  # 16 legal edges; no self transitions

class IllegalTransitionError(RuntimeError): ...

class ExperimentStateMachine:
    def __init__(self) -> None: self._state = S.IDLE
    @property
    def state(self) -> S: return self._state
    def can(self, target: S) -> bool: return target in TRANSITIONS[self._state]
    def transition(self, target: S) -> S:
        if not self.can(target):
            raise IllegalTransitionError(f"{self._state} -> {target} is not allowed")
        self._state = target     # nothing else mutates state
        return target
```
Notes: COMPLETE -> ARMED is NOT an edge. Arming from COMPLETE is the controller doing COMPLETE->READY then READY->ARMED atomically after the compile succeeded (so a refused arm leaves COMPLETE untouched). The only way to RUNNING is the executor's rest-elapsed branch while ARMED; there is no `start()` API anywhere (STATE-04 is then structurally true and also asserted by an API-surface test).

### Pattern 2: Clock-injected executor, sample index from elapsed time
**What:** Executor holds an armed `TrialPlan`, a deadline, and a start time. `tick()` reads the clock once, never counts ticks.
```python
Clock = Callable[[], float]          # seconds, monotonic; default injected by composition root

def samples_elapsed(elapsed_s: float, rate_hz: float, total: int) -> int:
    # +1e-9 guards float flooring: 0.29 * 100 == 28.999999999999996 (classic), would floor to 28
    return min(total, max(0, int(elapsed_s * rate_hz + 1e-9)))

class ScheduleExecutor:
    def __init__(self, clock: Clock): ...
    def arm(self, plan: TrialPlan) -> None:
        now = self._clock()
        self._plan, self._armed_at = plan, now
        self._rest_deadline = now + plan.rest_s
        self._step_ends = tuple(s.end for s in plan.steps)   # precomputed once; per-tick uses bisect, no allocation
        self._started_at = None
    def tick(self) -> TickEvent:                              # enum: NONE / STARTED / COMPLETED
        now = self._clock()
        if self._started_at is None:
            if now >= self._rest_deadline:                    # rest 0 -> fires on first tick, still passed through ARMED
                self._started_at = now
                return TickEvent.STARTED
            return TickEvent.NONE
        idx = samples_elapsed(now - self._started_at, self._plan.sample_rate_hz, self._plan.sample_count)
        return TickEvent.COMPLETED if idx >= self._plan.sample_count else TickEvent.NONE
    # step_index = min(bisect_right(self._step_ends, idx), n_steps - 1) (1-based for display)
```
`progress()` builds the `RunProgress` DTO on demand (this is the only per-tick allocation, allowed by D-16). Commanded output (mock): `commanded_output()` returns `{var: plan.samples[var][min(idx, N-1)]}` while running and all-zero mapping in every other state; abort/error/complete call `zero_output()`. A 1-step and a 50-step schedule use identical code (SCHED-07); only the plan differs.

Completion end time is recorded deterministically as `started_at + sample_count/rate` (not "when the tick noticed"), so stalls of the event loop do not skew records. Abort records `samples_played = samples_elapsed(...)` at the abort call.

### Pattern 3: Controller owns gates, machine, executor, session; notifies after commit
```python
class ExperimentController:
    def __init__(self, clock, get_library: Callable[[], LoadedLibrary | None]): ...
    def on_library_changed(self) -> None:          # called by MockBackend after EVERY library mutation
        if state in {IDLE, READY, COMPLETE}:       # see Open Question 1 for ABORTED/ERROR
            self._session.reset()
            self._goto(READY if library_present else IDLE)   # no-op if same state (not an edge)
        self._notify()
    def arm_trial(self, schedule, trial_index=None) -> ArmResult:
        # gates, in order: state in {READY, COMPLETE}; library present; schedule has trials;
        # index valid (default: session.next_trial(n)); compile_schedule(schedule, library) ok (ALL trials);
        # then (if COMPLETE) COMPLETE->READY, READY->ARMED; executor.arm(plan.trials[i-1]); notify
    def advance(self) -> None:                     # called by the adapter timer
        if state not in {ARMED, RUNNING}: return
        try:
            event = self._executor.tick() ... STARTED: verify plan.metadata is library.metadata (else ERROR); ARMED->RUNNING
            ... COMPLETED: record COMPLETE; RUNNING->COMPLETE; zero output
        except Exception as exc:                   # intentional fail-safe catch -> ERROR(reason)
            self._fault(f"{type(exc).__name__}: {exc}")
        finally: self._notify()
```
`_notify()` runs listeners after state is committed, in a loop that tolerates a listener raising (log, continue) so a buggy widget never leaves backend state half-updated. Listeners only read getters (no re-entrant mutation).

### Pattern 4: Library gating wired into every mutation
In `MockBackend`, all of `load_library`, `clear_library`, `set_working_library` must: (1) FIRST check `controller.library_change_allowed()` and raise `LibraryLockedError(ValueError)` before touching `self._library` (the current `load_library` sets `_library = None` before anything else, so a late guard would destroy the library), (2) mutate, (3) call `controller.on_library_changed()`. `set_working_library`'s string compare `in ("ARMED","RUNNING")` is replaced by the enum check. `ValueError` subclass keeps the existing contract.

### Pattern 5: Qt adapter owns the timer and bridges to signals
```python
# widgets/run_controller.py  (Qt allowed here; imports only BackendInterface)
class RunController(QObject):
    state_changed = Signal()      # any transition / session / library change
    ticked = Signal()             # progress refresh while ARMED/RUNNING
    def __init__(self, backend: BackendInterface, interval_ms: int = 50, parent=None):
        super().__init__(parent)
        self._backend = backend
        self._timer = QTimer(self); self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.tick)
        self._unsubscribe = backend.add_state_listener(self._on_backend_changed)
    def tick(self) -> None:                       # tests call this directly with a FakeClock
        self._backend.advance(); self.ticked.emit()
    def _on_backend_changed(self) -> None:
        controls = self._backend.get_run_controls()
        (self._timer.start if controls.timer_needed else self._timer.stop)()   # only run while ARMED/RUNNING
        self.state_changed.emit()
```
This keeps `BackendInterface` a Protocol, keeps Qt out of `backend/`, and lets the composition root stay unchanged except choosing the clock. `MainWindow` creates one `RunController(self.backend)` and connects `state_changed` to `banner.refresh_from_backend`, `run_strip.refresh`, `schedule_tab.set_locked(controls.schedule_locked)`, `setup_tab.set_library_locked(...)`, `generator_tab.set_library_locked(...)`; `ticked` to `run_strip.refresh_progress` and banner refresh. Widgets stay constructible without a controller (the 32 existing tests that build `ScheduleTab(...)`/`MainWindow(...)` keep working); they also call `refresh_from_backend()` directly after local actions (e.g. banner after `abort()`), so they do not depend on the controller for correctness.

### Pattern 6: Protocol extension (DTOs are Qt-free frozen dataclasses)
New members on `BackendInterface`: `arm_trial(schedule: ExperimentSchedule, trial_index: int | None = None) -> ArmResult`, `disarm() -> bool`, `abort() -> bool`, `acknowledge() -> bool`, `reset_session() -> bool`, `advance() -> None`, `get_run_progress() -> RunProgress`, `get_run_controls() -> RunControls`, `get_session_records() -> tuple[TrialRecord, ...]`, `add_state_listener(cb: Callable[[], None]) -> Callable[[], None]` (returns unsubscribe). `get_experiment_state()` annotation narrows to `ExperimentState` (a `str` subclass, so `StubBackend` returning plain strings and `== "ABORTED"` assertions keep working).
- `ArmResult(ok: bool, issues: tuple[ScheduleIssue, ...], reason: str | None)` - compile issues are carried as the existing `ScheduleIssue`; non-compile refusals (wrong state, no library, no trials, bad index) use `reason` (and may add a single schedule-level `ScheduleIssue`).
- `RunControls(can_arm, can_disarm, can_abort, can_acknowledge, can_reset_session, schedule_locked, can_change_library, timer_needed)` - computed from state + library + session; the single source for button enablement. Required because `test_no_literal_state_strings_in_widget_source` forbids "IDLE"/"RUNNING" literals in `status_banner.py`.
- `RunProgress(state, trial_index|None, trial_count|None, step_index|None, step_count|None, elapsed_s, trial_duration_s, rest_remaining_s|None, samples_played, sample_count, all_complete: bool, last_outcome|None, reason|None)`.

### Pattern 7: Session / attempts / records
```python
class Outcome(str, Enum): COMPLETE="COMPLETE"; ABORTED="ABORTED"; ERROR="ERROR"   # + __str__
@dataclass(frozen=True, eq=False)
class TrialRecord:
    trial_index: int; attempt_number: int; plan: TrialPlan
    armed_at: float; started_at: float | None; ended_at: float
    outcome: Outcome; samples_played: int; error_reason: str | None = None
class Session:
    def add(self, record) -> None
    def next_trial(self, trial_count: int) -> int | None   # first 1..n with no COMPLETE attempt; None = all complete
    def attempts_for(self, trial_index) -> tuple[TrialRecord, ...]
    @property has_attempts; def reset(self)
```
`attempt_number` = count of prior records for that trial + 1 (disarm records nothing, so no attempt consumed, D-05). One record per ABORTED/ERROR/COMPLETE end including abort during rest (`started_at=None`, `samples_played=0`, D-13). Times are monotonic-clock seconds; wall-clock stamps are a v2 recording concern.

### Anti-Patterns to Avoid
- **A public `start()` or "force state" setter** - breaks STATE-04 structurally. State only changes via `ExperimentStateMachine.transition`.
- **Counting ticks to derive progress** - D-16 forbids; jittery Windows timers (~15 ms granularity) would drift.
- **Executor importing `time`/Qt/`pathlib`** - add an AST guard (see Validation) so the clock is always injected.
- **Widgets branching on state strings** - use `RunControls`; banner test forbids literals.
- **Notify-before-commit** - the banner could read a half-updated backend.
- **Library guard after `self._library = None`** in `load_library`.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Step lookup from sample index | linear scan each tick | `bisect.bisect_right` on a tuple of `CompiledStep.end` precomputed at arm | O(log n), no per-tick allocation |
| Immutable table | mutable dict | `MappingProxyType` + `frozenset` | Same idiom as `CompiledStep.profiles` |
| Schedule lock | a second lock flag | existing `ScheduleEditor.set_locked` via `ScheduleTab.set_locked` | Already enforced in model (`ScheduleLockedError`) |
| Compile/validation | custom arm-time checks | `compile_schedule` (+ `ScheduleIssue`) | Phase 4 all-or-nothing rules |
| Fake time in tests | `time.sleep`, `qtbot.wait` for runs | a ~10-line `FakeClock` | Deterministic, instant 50-step runs |
| Feedback display of arm issues | new issue widget | `ScheduleIssuePanel.set_issues` / `ScheduleValidationChip` (see Pitfall 7) | Already styled/tested |

**Key insight:** every hard problem here (immutability, validation, locking, issue display) already has a Phase 3.1/4 asset; Phase 5 adds only sequencing and notification.

## Runtime State Inventory

Not a rename/refactor phase. Omitted.

## Common Pitfalls

### Pitfall 1: `str(Enum)` is not the value
**What goes wrong:** `f"{state}"` / `str(state)` yields `"ExperimentState.IDLE"` (verified on Python 3.12.10 with a `(str, Enum)`), while `QLabel.setText(state)` and `==` with plain strings do work (verified).
**How to avoid:** override `__str__` to return `self.value` on `ExperimentState` and `Outcome`; do not use `StrEnum` (3.11+; project allows 3.10). Test `str(s) == s.value` for all members.

### Pitfall 2: Float flooring of the sample index
**What goes wrong:** `int(0.29 * 100)` is 28, so a trial at exactly 0.29 s reports 28 of 29 samples and completion lags a tick.
**How to avoid:** `samples_elapsed` with `+1e-9`, clamp to `[0, N]`; property test over many (rate, n) pairs that `samples_elapsed(n / rate, rate, n) == n`.

### Pitfall 3: Unguarded Generator publish path
**What goes wrong:** `GeneratorTab` emits `working_library_changed` on every edit; `MainWindow._on_working_library_changed` calls `backend.set_working_library`/`clear_library` unguarded -> `ValueError` inside a Qt slot while ARMED/RUNNING.
**How to avoid:** disable the whole Generator tab body while `can_change_library` is False (edits and Save & Load), plus a backend refusal. Same for `SetupTab._update_controls` (Open/Load/Replace) - note `_on_replace_clicked` calls `clear_library()` directly.

### Pitfall 4: Banner/ABORT existing tests
`tests/test_status_banner.py` and `tests/test_shell_smoke.py` assert ABORT is disabled with a tooltip containing "inactive", and forbid literals `IDLE`, `RUNNING`, `N/A (mock)`, `NOT RECORDING` in `status_banner.py` source. Keep the disabled tooltip text containing "inactive" (e.g. "ABORT is inactive: no trial is armed or running") and make the enabled tooltip something like "Abort the current trial"; drive enablement from `get_run_controls().can_abort`. The StubBackend there reports RUNNING with `can_abort` derived from its `experiment_state`. `test_abort_is_rightmost`/fixed-size layout tests stay valid. The "ABORT is not E-stop" test: avoid the words e-stop/emergency in text.

### Pitfall 5: StubBackend / runtime_checkable
`BackendInterface` is `runtime_checkable`; `tests/conftest.py::StubBackend` must gain the new methods (Wave 0) or any `isinstance` check/AttributeError in widgets using them fails. Give StubBackend simple defaults (`get_run_controls()` derived from `experiment_state`, no-op listener registration returning a no-op unsubscribe).

### Pitfall 6: COMPLETE -> READY -> ARMED atomicity
Compile and gate first, transition after. If compile fails from COMPLETE the state must remain COMPLETE (not drift to READY).

### Pitfall 7: Compile issues do not reach the Schedule feedback widgets by themselves
`ScheduleTab._sync_feedback` renders `self._model.issues` (validation only). `compile_schedule` can produce additional kinds (`library_inconsistent`, `plan_too_large`, `zero_outside_limits`). Add a `ScheduleTab.show_arm_issues(issues)` that calls `self._chip.set_valid(False)` and `self._issue_panel.set_issues(issues)`; the next `_sync_feedback` (any edit/library change) naturally replaces it. Reuse existing widgets, per D-07.

### Pitfall 8: Abort vs. completion race
Single-threaded GUI: `abort()` acts on the state as of the last tick; if the clock is already past the end but no tick ran, ABORT still wins (RUNNING -> ABORTED with `samples_played` clamped to N). Never settle-by-advancing inside abort (a safety control must not depend on a completion path). Document and test.

### Pitfall 9: Session index staleness after schedule edits
Sessions key attempts by 1-based trial index (D-09/D-11). Editing (reorder/delete) in READY/COMPLETE/ABORTED shifts which trial an index means, so "next not completed" may point at a different trial. Out of the locked scope to fix; mitigate by clamping/validating the index at arm (refuse with a clear reason if out of range) and listing it as a known limitation in the plan. See Open Question 2.

### Pitfall 10: Latch vs. library change in ABORTED/ERROR
D-02 says a library change in ABORTED returns to IDLE/READY, but D-15 says ABORTED/ERROR can only be left via Acknowledge. See Open Question 1.

### Pitfall 11: Blocking compile at arm on the GUI thread
`MAX_PLAN_BYTES` is 1 GiB, so a pathological schedule could stall the GUI during arm. Accepted for v1 (worker threads deferred); the executor start is measured from the post-arm clock reading, so the stall does not eat rest time (arm reads the clock AFTER compile succeeds).

### Pitfall 12: Timer lifecycle
Start the `QTimer` only while ARMED/RUNNING and give it the `RunController` as parent; stop on `destroyed`/window close. Tests that leave a controller alive with a real clock must not leak a running timer - tests use a `FakeClock` and call `tick()` directly.

### Pitfall 13: Executor exception handling swallows bugs
The broad `except Exception` in `advance()` is intentional (fail to ERROR with reason), but tests must also assert the reason text is surfaced and that `KeyboardInterrupt`/`SystemExit` are not caught.

## Code Examples

### FakeClock and a deterministic 50-step run
```python
# tests/conftest.py (Wave 0)
class FakeClock:
    def __init__(self, t: float = 1000.0): self.t = t
    def __call__(self) -> float: return self.t
    def advance(self, dt: float) -> None: self.t += dt

def run_to_end(backend, clock, step=0.05, max_s=10_000):
    while backend.get_experiment_state() in ("ARMED", "RUNNING") and max_s > 0:
        clock.advance(step); backend.advance(); max_s -= step
```
`MockBackend(clock=clock)` with `compile`d sample-library schedule; assert states observed through a listener: `[READY, ARMED, RUNNING, COMPLETE]` and one `TrialRecord` with `samples_played == plan.sample_count`.

### Table test independent of the production table
```python
EXPECTED = {(S.IDLE,S.READY),(S.READY,S.IDLE),(S.READY,S.ARMED),(S.ARMED,S.READY),(S.ARMED,S.RUNNING),
            (S.ARMED,S.ABORTED),(S.ARMED,S.ERROR),(S.RUNNING,S.COMPLETE),(S.RUNNING,S.ABORTED),
            (S.RUNNING,S.ERROR),(S.COMPLETE,S.IDLE),(S.COMPLETE,S.READY),(S.ABORTED,S.IDLE),
            (S.ABORTED,S.READY),(S.ERROR,S.IDLE),(S.ERROR,S.READY)}
@pytest.mark.parametrize("src,dst", list(itertools.product(S, S)))
def test_edge(src, dst):
    m = machine_in(src)            # test helper sets _state directly
    if (src, dst) in EXPECTED: m.transition(dst); assert m.state is dst
    else:
        with pytest.raises(IllegalTransitionError): m.transition(dst)
        assert m.state is src
```

### Banner wiring (no state literals)
```python
def refresh_from_backend(self):
    ...existing labels...
    controls = self.backend.get_run_controls()
    self.abort_button.setEnabled(controls.can_abort)
    self.abort_button.setToolTip(ABORT_ENABLED_TIP if controls.can_abort else ABORT_DISABLED_TIP)
# in __init__: self.abort_button.clicked.connect(self._on_abort_clicked)
def _on_abort_clicked(self): self.backend.abort(); self.refresh_from_backend()
```

## State of the Art

| Old Approach | Current Approach | Impact |
|--------------|------------------|--------|
| Phase 1 string state + disabled ABORT stub | Enum + table + `RunControls` | Banner reads enablement from backend |
| `set_working_library` string guard | enum guard in all three library mutators | Defence in depth (D-02) |

**Deprecated:** the Phase 1 tooltip "inactive until a backend is connected" - replace with state-based copy that still contains "inactive" when disabled.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Windows `QTimer` granularity (~15 ms) is acceptable for a 50 ms tick | Pattern 5 | None functionally, since sample index derives from elapsed time; only progress smoothness |
| A2 | `QLabel.setText` with `(str, Enum)` works on PySide6 >= 6.7 (verified only on 6.11.2) | Pitfall 1 | Banner might show repr; mitigated by `RunProgress`/banner using `str(state)` with `__str__` override |
| A3 | `validate_schedule` rejects a zero-trial schedule (not checked); the controller adds its own `no_trials` gate regardless | Pattern 3 | Minor; covered by explicit gate + test |

## Open Questions (RESOLVED)

1. **Library change while ABORTED/ERROR (D-02 vs D-15).** — **RESOLVED by D-20** (allowed, resets the session, latch stays; Acknowledge → READY or IDLE).
   - D-02 lists ABORTED as returning to IDLE/READY on a library change; D-15 says latched states leave only via Acknowledge, and "IDLE otherwise" at Acknowledge only makes sense if the library can be cleared while latched.
   - Recommendation: library changes (clear/replace) are allowed in ABORTED/ERROR and reset the session, but the state stays latched; Acknowledge then goes READY if a valid library is present else IDLE. Table edges for library changes originate only from IDLE/READY/COMPLETE. Planner should confirm or ask the user; note it in PROJECT.md Key Decisions (project memory: document all decisions).
2. **Trial-index staleness after mid-session schedule edits (Pitfall 9).** — **RESOLVED by D-21** (known limitation accepted; index validated at arm). Recommendation: accept the limitation for v1, validate the index at arm.
3. **Reset Session from ABORTED/ERROR.** — **RESOLVED by D-22** (READY and COMPLETE only). Recommendation: allowed only in READY and COMPLETE (latched states must be acknowledged first).
4. **Where the run strip sits when no library is loaded.** — **RESOLVED by D-23** (above the stacked pages in ScheduleTab). Recommend it lives above the stacked pages in `ScheduleTab` so Acknowledge/status remain visible in IDLE; left to the UI-SPEC step.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | all | yes | 3.12.10 | - |
| PySide6 | UI | yes | 6.11.2 | - |
| pytest / pytest-qt | tests | yes | 9.1.1 / 4.5.0 | - |
| numpy | plan arrays | yes | 2.5.3 | - |
| Offscreen Qt (`QT_QPA_PLATFORM=offscreen`) | UI tests | yes (set in conftest) | - | - |

No missing dependencies. Existing suite is green at the start of the phase (`python -m pytest`).

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 + pytest-qt 4.5.0 (`qt_api = "pyside6"`) |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` (testpaths `tests`, pythonpath `src`, `-q`) |
| Quick run command | `python -m pytest tests/test_experiment_state.py tests/test_executor.py tests/test_session.py tests/test_experiment_controller.py -x` |
| Full suite command | `python -m pytest` |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| STATE-01 | 7 states; 49-pair matrix = exactly 16 legal edges; illegal leaves state unchanged; `str(s)==value` | unit | `pytest tests/test_experiment_state.py -x` | Wave 0 |
| STATE-02 | READY->ARMED->RUNNING->COMPLETE; ABORTED; ERROR via fault hook; listener sees every transition | integration (fake clock) | `pytest tests/test_experiment_workflow.py -x` | Wave 0 |
| STATE-03 | no/invalid library -> IDLE; valid -> READY; clear/replace returns; arm refused in IDLE; load/clear/set_working refused in ARMED/RUNNING without touching library | unit | `pytest tests/test_experiment_controller.py -k library -x` | Wave 0 |
| STATE-04 | no public `start`; ARMED->RUNNING only after rest deadline; rest 0 starts on first tick via ARMED; READY/IDLE `advance()` never reaches RUNNING | unit | `pytest tests/test_executor.py tests/test_experiment_controller.py -k start -x` | Wave 0 |
| STATE-05 | `schedule_locked` true in ARMED/RUNNING only; ScheduleTab edits raise/blocked after lock; plan arrays read-only; edits allowed READY/COMPLETE/ABORTED | unit + pytest-qt | `pytest tests/test_run_strip.py tests/test_experiment_controller.py -k lock -x` | Wave 0 |
| STATE-06 | abort enabled ARMED+RUNNING only; abort at first sample, mid-step, last sample, and during rest; zero output; partial record | unit + qt | `pytest tests/test_executor.py tests/test_status_banner.py -k abort -x` | Wave 0 (banner file exists, extend) |
| SCHED-07 | identical pipeline for 1-step and 50-step schedules (parametrized) | integration | `pytest tests/test_experiment_workflow.py -k steps -x` | Wave 0 |
| SCHED-09 | arm per trial; rest countdown; auto start; one record per attempt; banner trial number 1-based and "—" otherwise; next-trial selection; redo after abort | integration + qt | `pytest tests/test_experiment_workflow.py tests/test_session.py -x` | Wave 0 |
| D-19 | banner/run strip updated with no manual refresh after every transition (including Setup-driven IDLE->READY) | pytest-qt | `pytest tests/test_run_controller.py -x` | Wave 0 |
| D-14/D-18 | injected fault, plan/library inconsistency at start, executor exception -> ERROR with reason, output zeroed, record ERROR; latch until acknowledge | unit | `pytest tests/test_experiment_controller.py -k error -x` | Wave 0 |

### Test design notes
- Time: all executor/controller tests use `FakeClock`; assert progress at exact boundaries (step ends, `n/rate`), plus the float-flooring property test and a stalled-clock jump test (single `advance(100)` completes the trial with `ended_at` deterministic).
- Architecture guards (extend `tests/test_architecture.py` in the existing AST style): `backend/experiment/executor.py` and `state.py` import none of `time`, `threading`, `PySide6`, `pathlib`, `io`, `csv`, `yaml`, `os`; no call to builtin `open`; widgets never import `backend.experiment.controller` or `mock_backend`; `mock_backend` still imported only by `main.py`.
- Qt: `RunController` tested with `qtbot` and `qtbot.waitSignal(state_changed, timeout=...)` triggered by backend calls; assert the timer is active only in ARMED/RUNNING (`controller._timer.isActive()`); the real `QTimer` is exercised by one slow-ish test at most, with the real clock and a tiny (0.1 s) plan.
- End to end: a `MainWindow` + `MockBackend(FakeClock)` test loads the sample library through the real loader (`make_library_zip`), builds a schedule via `ScheduleTab.schedule_editor`, clicks the run-strip Arm button, advances the clock and asserts banner text, strip text, lock chip, Setup/Generator disabled states at each step.
- Human check (D-18): a developer script `scripts/human_check_phase5.py` (not shipped in the package) launches `MainWindow` with `MockBackend`, with a QTimer-scheduled `inject_fault("simulated fault")` so ERROR can be seen in the real UI; the VERIFICATION checklist lists the visual items (colour coding, countdown size, highlight of the running step).

### Sampling Rate
- **Per task commit:** the quick run command for the touched module(s)
- **Per wave merge:** `python -m pytest`
- **Phase gate:** full suite green before `/gsd:verify-work`

### Wave 0 Gaps
- [ ] `tests/conftest.py` - add `FakeClock`, `run_to_end` helper, extend `StubBackend` with new Protocol members, a `schedule_factory` helper (1-step and N-step schedules over `sample_metadata` or the library fixture)
- [ ] `tests/test_experiment_state.py`, `test_executor.py`, `test_session.py`, `test_experiment_controller.py`, `test_run_controller.py`, `test_run_strip.py`, `test_experiment_workflow.py`
- [ ] Update `tests/test_status_banner.py::test_abort_button_contract` and `tests/test_shell_smoke.py::test_abort_button_present_and_disabled` only if copy changes; keep "inactive" wording to avoid edits
- [ ] No framework install needed

## Security Domain

`security_enforcement` is not disabled in config, so noted; this phase has no auth, network, crypto, file or parsing surface.

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2/V3 Authentication, Session | no | (the "session" here is an in-memory experiment session, not a security session) |
| V4 Access Control | no | - |
| V5 Input Validation | yes | Trial index and schedule validated at arm (`compile_schedule`, index range, state gate); reject, never repair |
| V6 Cryptography | no | - |

### Known Threat Patterns
| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Starting a run bypassing ARMED | Elevation / Tampering | No start API; table is single authority; tests |
| Editing schedule/library under an armed or running plan | Tampering | Immutable frozen plan, read-only arrays, model-level lock, backend refusal of library mutations |
| ABORT unavailable or ignored | Denial of safety function | ABORT lives in the persistent banner, no confirmation, acts on last committed state, zeroes output |
| Executor error leaves output active | Safety | Any exception -> ERROR, `zero_output()` first, latched until Acknowledge |

Hardware safety rule from CLAUDE.md is respected: no hardware/ROS 2 code is introduced; fault injection exists only on the mock.

## Sources

### Primary (HIGH confidence) - read from the repository in this session
- `src/perturbation_ui/backend/interface.py`, `mock_backend.py`, `compiler.py`, `schedule.py` (ScheduleEditor lock, ScheduleIssue)
- `src/perturbation_ui/widgets/status_banner.py`, `tabs/schedule_tab.py` (`set_locked`, `_sync_feedback`), `tabs/setup_tab.py` (`_update_controls`, `_on_replace_clicked`), `tabs/generator_tab.py` (`working_library_changed`, Save & Load), `main_window.py`, `main.py`
- `tests/test_architecture.py`, `tests/conftest.py`, `tests/test_status_banner.py`, `tests/test_shell_smoke.py`
- `.planning/phases/05-.../05-CONTEXT.md`, `REQUIREMENTS.md`, `ROADMAP.md`, `CLAUDE.md`
- Local experiments: `str(S.IDLE)` returns `'S.IDLE'` for `(str, Enum)` on Python 3.12.10 while `QLabel.setText` renders `'IDLE'`; existing test suite passes.

### Secondary (MEDIUM)
- Python float behaviour for `0.29 * 100` (well known IEEE-754 case; not re-run here - the property test in the plan will confirm).

### Tertiary (LOW)
- none

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - no new packages; versions read from environment
- Architecture: HIGH - derived from existing code boundaries and tests; the listener/adapter design is a recommendation within the discretion granted
- Pitfalls: HIGH - each tied to a concrete file/line in the repo; Open Questions 1-3 need user/planner confirmation

**Research date:** 2026-10-09
**Valid until:** 2026-11-08 (stable; no external dependencies)
