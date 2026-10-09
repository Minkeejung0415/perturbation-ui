# Phase 5: Experiment State Machine, Schedule Executor & Software Safety Gating - Pattern Map

**Mapped:** 2026-10-09
**Files analyzed:** 27 (13 new source, 7 modified source, 7+ new test files, 3 modified test files, 1 dev script)
**Analogs found:** 25 / 27 (2 have no codebase analog: `ScheduleExecutor` clock-driven logic and `RunController` QTimer adapter; use RESEARCH.md Patterns 2 and 5)

All paths relative to `C:/Users/owner/Documents/perturbation-ui`. Source root is `src/perturbation_ui/`.

## File Classification

### New source files

| New File | Role | Data Flow | Closest Analog | Match Quality |
|----------|------|-----------|----------------|---------------|
| `backend/experiment/__init__.py` | package marker | n/a | `backend/generator/__init__.py` (one-line docstring) | exact |
| `backend/experiment/state.py` | model (state machine) | transform (table lookup) | `backend/compiler.py` (frozen types + `MappingProxyType`, Qt-free) | role-match |
| `backend/experiment/dto.py` | model (frozen DTOs) | transform | `backend/compiler.py` `CompileResult` + `backend/schedule.py` `ScheduleIssue` + `backend/library/models.py` | exact |
| `backend/experiment/session.py` | model / store (in-memory) | CRUD (append-only) | `backend/compiler.py` `ExecutionPlan` (frozen, `eq=False`); `backend/selection.py` for mutable holder | role-match |
| `backend/experiment/executor.py` | service | event-driven (clock tick) | none for clock logic; `compiler.py` for plan access; AST guard `test_compiler_is_io_free` for purity | partial |
| `backend/experiment/controller.py` | service (orchestrator) | request-response + pub-sub | `backend/mock_backend.py` (guard pattern) + `compile_schedule` result-plus-issues | role-match |
| `widgets/run_controller.py` | adapter (QObject) | pub-sub + timer | `widgets/tabs/schedule_tab.py` (`Signal`, `QTimer`) | partial |
| `widgets/tabs/run_strip.py` | component | event-driven (refresh) | `widgets/tabs/schedule_feedback.py` (chip/panel/footer, `_plain_label`) + `schedule_tab.py` `_make_button` | role-match |
| `scripts/human_check_phase5.py` | dev script | event-driven | `main.py` (composition root) | role-match |

### Modified source files

| Modified File | Role | Data Flow | Analog / Pattern Source |
|---------------|------|-----------|--------------------------|
| `backend/interface.py` | contract (Protocol) | request-response | itself (existing Protocol methods) |
| `backend/mock_backend.py` | service (thin delegate) | request-response | itself; `set_working_library` guard is the model |
| `widgets/status_banner.py` | component | event-driven | itself (`refresh_from_backend`, ABORT button) |
| `widgets/tabs/schedule_tab.py` | component | event-driven | itself (`set_locked`, `_sync_feedback`, `root` layout) |
| `widgets/tabs/setup_tab.py` | component | event-driven | itself (`_update_controls`) |
| `widgets/tabs/generator_tab.py` | component | event-driven | itself (`_update_settings_lock`) |
| `main_window.py` | composition / wiring | pub-sub | itself (`_build_tabs`, signal connects) |
| `main.py` | composition root | n/a | itself (clock default is the only change, if any) |

### Test files

| File | Analog |
|------|--------|
| `tests/conftest.py` (modify: `FakeClock`, `run_to_end`, extend `StubBackend`, `schedule_factory`) | itself: `StubBackend` dataclass lines 75-149; fixtures `sample_metadata`/`sample_waveforms` 164-208 |
| `tests/test_architecture.py` (modify: add executor/state purity guard, controller import guards) | `test_compiler_is_io_free` lines 292-320 |
| `tests/test_status_banner.py`, `tests/test_shell_smoke.py` (modify only if copy changes) | existing ABORT contract tests |
| `tests/test_experiment_state.py` | `tests/test_schedule_editor.py` (pure model, parametrized) |
| `tests/test_executor.py`, `test_session.py`, `test_experiment_controller.py` | `tests/test_compiler.py` / `test_compiler_sample_library.py` |
| `tests/test_run_controller.py`, `test_run_strip.py` | `tests/test_schedule_tab.py` (pytest-qt, `stub_backend`) |
| `tests/test_experiment_workflow.py` (end to end) | `tests/test_schedule_integration.py`, `test_compiler_sample_library.py::_zip_dir` |

## Pattern Assignments

### `backend/experiment/state.py` (model, transform)

**Analog:** `backend/compiler.py` (Qt-free module header, frozen types, `MappingProxyType` immutability).

**Module header / imports pattern** (`backend/compiler.py` lines 1-31):
```python
"""Phase 4 schedule compiler: the prepared perturbation buffer.
... Qt-free and free of file I/O (D-11) ...
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
```
Every backend module opens with a docstring citing decision IDs, then `from __future__ import annotations`. Use `# noqa`-free stdlib imports only; no `time`, `threading`, `pathlib`, `os`, `PySide6` (the new AST guard will enforce this for `state.py` and `executor.py`).

**Immutable mapping idiom** (`backend/compiler.py` lines 44-46):
```python
def __post_init__(self) -> None:
    object.__setattr__(self, "profiles", MappingProxyType(dict(self.profiles)))
```
Apply to `TRANSITIONS` (RESEARCH.md Pattern 1 gives the full table; copy verbatim: 7 states, 16 edges, `__str__` returning `self.value`, `IllegalTransitionError(RuntimeError)`).

**Error class style** (`backend/schedule.py` lines 210-214):
```python
class ScheduleLockedError(RuntimeError):
    """Raised when an edit is attempted while the schedule is locked."""

    def __init__(self, message: str = "schedule cannot be edited while an experiment is running"):
        super().__init__(message)
```
Copy for `IllegalTransitionError` and `LibraryLockedError(ValueError)` (ValueError subclass preserves the existing `set_working_library` contract).

**Test counterpart:** `test_experiment_state.py` uses the independent `EXPECTED` edge set parametrized over `itertools.product(S, S)` (RESEARCH.md "Table test independent of the production table"). Also assert `str(s) == s.value` for every member.

---

### `backend/experiment/dto.py` (model, transform)

**Analog:** `CompileResult` (`backend/compiler.py` lines 76-82) and `ScheduleIssue` (`backend/schedule.py` lines 305-322).

**Result-plus-issues pattern** (`backend/compiler.py` lines 76-82):
```python
@dataclass(frozen=True, eq=False)
class CompileResult:
    """ok is True only when issues is empty and plan is set."""

    ok: bool
    issues: tuple[ScheduleIssue, ...]
    plan: ExecutionPlan | None
```
`ArmResult(ok, issues, reason)` mirrors this. Rule: `ok` True only when `issues == ()` and `reason is None`. Compile issues are carried unchanged as `ScheduleIssue` (do not wrap or reword). Non-compile refusals (wrong state, no library, no trials, bad index) set `reason`.

**Plain frozen DTO** (`backend/schedule.py` lines 305-312):
```python
@dataclass(frozen=True)
class ScheduleIssue:
    kind: str
    message: str
    step: int | None = None
    ...
```
Use `@dataclass(frozen=True)` (with `eq` default) for pure-value DTOs (`RunControls`, `RunProgress`); use `@dataclass(frozen=True, eq=False)` only for objects holding numpy arrays (`TrialRecord` holds a `TrialPlan`). Issue-kind constants are module-level `ISSUE_*` strings (`compiler.py` lines 28-30): define arm refusal reasons the same way (e.g. `ARM_REFUSED_NO_LIBRARY`).

---

### `backend/experiment/session.py` (model/store, CRUD append-only)

**Analog:** `backend/compiler.py` `TrialPlan`/`ExecutionPlan` (frozen, `eq=False`, tuple fields normalised in `__post_init__`, lines 48-73).

```python
@dataclass(frozen=True, eq=False)
class TrialPlan:
    index: int
    sample_rate_hz: float
    rest_s: float
    sample_count: int
    time_s: np.ndarray
    samples: Mapping[str, np.ndarray]
    steps: tuple[CompiledStep, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "samples", MappingProxyType(dict(self.samples)))
        object.__setattr__(self, "steps", tuple(self.steps))
```
`TrialRecord` follows this shape (`frozen=True, eq=False`, holds `plan: TrialPlan` by reference so later schedule edits cannot alter it, D-10/D-17). `Session` is a plain class with a private list; expose `attempts_for()` as a tuple (never the list). `next_trial(trial_count)` = first 1-based index with no COMPLETE attempt, else None. Use 1-based trial indices everywhere (matches `ScheduleIssue.trial`, `TrialPlan.index`).

---

### `backend/experiment/executor.py` (service, event-driven)

**Analog:** no existing clock-driven code. Use RESEARCH.md Pattern 2 (`Clock = Callable[[], float]`, `samples_elapsed` with `+1e-9`, `bisect_right` over precomputed `step_ends`, `TickEvent` enum NONE/STARTED/COMPLETED). Inputs come from the Phase 4 types:

**Plan fields to consume** (`backend/compiler.py` lines 34-62): `TrialPlan.rest_s`, `.sample_rate_hz`, `.sample_count`, `.steps[i].end` (half-open `[start, end)`), `.samples[var]` (read-only arrays). Precompute `tuple(s.end for s in plan.steps)` at `arm()`.

**Purity contract** (copy test style from `tests/test_architecture.py` lines 292-320, `test_compiler_is_io_free`):
```python
_COMPILER_BANNED_TOP_LEVEL = {"PySide6", "os", "io", "pathlib", "zipfile", "csv", "yaml", "shutil", "tempfile"}
...
    for node in ast.walk(ast.parse(compiler.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
            offenders.append(f"calls open() at line {node.lineno}")
```
New guard `test_executor_and_state_are_clock_injected_and_io_free`: for `backend/experiment/executor.py` and `state.py`, ban top-level imports `time`, `threading`, `PySide6`, `pathlib`, `io`, `csv`, `yaml`, `os`, plus any `_BANNED_ROS2_TOP_LEVEL` and `perturbation_ui.widgets`/`mock_backend`; ban `open()` calls. `controller.py` gets the same minus nothing (it also takes an injected clock; only `mock_backend.py` or `main.py` may import `time`).

---

### `backend/experiment/controller.py` (service/orchestrator, request-response + pub-sub)

**Analog:** `backend/mock_backend.py` (guards) and `compile_schedule` call contract.

**Compile-at-arm call** (`backend/compiler.py` lines 200-210, 233-235): `compile_schedule(schedule, library)` returns `CompileResult`; any issue at any stage gives `ok=False, plan=None`. Controller pattern:
```python
result = compile_schedule(schedule, self._get_library())
if not result.ok:
    return ArmResult(False, result.issues, None)   # state untouched (Pitfall 6)
plan = result.plan.trials[index - 1]
```
Gate order (RESEARCH Pattern 3): state in {READY, COMPLETE}, library present, schedule has trials, index valid, compile ok (ALL trials), then transitions, then `executor.arm(plan)` (reads clock AFTER compile), then `_notify()`.

**Existing guard to generalise** (`backend/mock_backend.py` lines 152-153):
```python
if self.get_experiment_state() in ("ARMED", "RUNNING"):
    raise ValueError("Cannot change the library while armed or running")
```
Becomes an enum check `controller.library_change_allowed()` raising `LibraryLockedError`.

**Notify-after-commit with tolerant listeners:** no existing analog; follow RESEARCH Pattern 3. Listener failures are caught and logged (`logging.getLogger(__name__)`; no logging pattern exists yet in `src/`, keep it minimal) so a widget bug never leaves backend state half-updated. Intentional broad `except Exception` in `advance()` only (fail-safe to ERROR with reason); do not catch `BaseException`.

---

### `backend/interface.py` (contract, modify)

**Existing Protocol shape** (lines 36-82): `@runtime_checkable class BackendInterface(Protocol)`, one-line docstring per method, bodies `...`, type-only imports under `TYPE_CHECKING`.
```python
@runtime_checkable
class BackendInterface(Protocol):
    ...
    def get_experiment_state(self) -> str:
        """Return the current experiment state-machine state as display text."""
        ...
    def set_working_library(self, draft: "DraftLibrary") -> LibraryLoadResult:
        ...
```
Add (RESEARCH Pattern 6): `arm_trial(schedule, trial_index=None) -> ArmResult`, `disarm() -> bool`, `abort() -> bool`, `acknowledge() -> bool`, `reset_session() -> bool`, `advance() -> None`, `get_run_progress() -> RunProgress`, `get_run_controls() -> RunControls`, `get_session_records() -> tuple[TrialRecord, ...]`, `add_state_listener(cb) -> Callable[[], None]`. Narrow `get_experiment_state` return annotation to `ExperimentState` (a `str` subclass); update the module docstring paragraph at lines 13-16 (it currently says "Phase 5 may narrow"). Import DTO types from `backend.experiment.dto` (Qt-free) at module level, schedule type under `TYPE_CHECKING`. Because the Protocol is `runtime_checkable`, `StubBackend` in `conftest.py` must gain every new member in Wave 0 (Pitfall 5).

---

### `backend/mock_backend.py` (service, modify)

**Constructor and delegating getters** (lines 114-133): currently static stub values (`get_experiment_state` returns `"IDLE"`, `get_trial_number` None, `get_recording_state` `"NOT RECORDING"`). Change to delegate to the controller; keep `get_hardware_state`/`get_controller_state` as `"N/A (mock)"` and `is_connected` False. New ctor: `def __init__(self, clock: Clock = time.monotonic)` (this module may import `time`; the executor may not). `get_recording_state()` returns `"RECORDING"` only while RUNNING, else `"NOT RECORDING"` (D-17). `get_trial_number()` returns the armed/running trial's 1-based index else None.

**Library-mutation guard ordering (Pattern 4 / Pitfall: guard before destroy).** Current unsafe order (lines 135-141):
```python
def load_library(self, path: str) -> LibraryLoadResult:
    # LIB-08: an INVALID load must never leave a previous library current,
    # including when the loader raises an unexpected exception (WR-02).
    self._library = None
    result, library = load_library_zip(path)
    self._library = library if result.ok else None
    return result
```
New order: (1) `self._controller.assert_library_change_allowed()` FIRST, (2) existing body unchanged (keep the LIB-08/WR-02 behavior), (3) `self._controller.on_library_changed()`. Same for `clear_library` (line 146) and `set_working_library` (lines 149-156, replace the string tuple compare). Dev hook `inject_fault(reason)` lives on MockBackend only (D-18) and must not be in the Protocol.

---

### `widgets/status_banner.py` (component, modify)

**ABORT stub to replace** (lines 210-221):
```python
self.abort_button = QPushButton("ABORT")
self.abort_button.setObjectName("abortButton")
self.abort_button.setEnabled(False)
self.abort_button.setToolTip("ABORT is inactive until a backend is connected")
# ... No press handler is wired here — the control stays inert until Phase 5.
self.abort_button.setMinimumWidth(120)
self.abort_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
```
Keep the fixed size policy and min width (reflow guard). Add `clicked.connect(self._on_abort_clicked)`.

**Refresh pattern to extend** (lines 266-282): no literal state strings; every value from the backend; explicit `is None` check on trial number so 0 renders. Append `controls = self.backend.get_run_controls()` then `setEnabled(controls.can_abort)` and tooltip switch. Module constants (like `_TRIAL_PLACEHOLDER`) are the only permitted display literals; the existing test `test_no_literal_state_strings_in_widget_source` forbids `IDLE`, `RUNNING`, `N/A (mock)`, `NOT RECORDING` in this file. Disabled tooltip must still contain "inactive" (e.g. "ABORT is inactive: no trial is armed or running") and avoid "e-stop"/"emergency" (`test_abort_label_is_not_estop`). `_add_field` comment at lines 251-252 anticipates state colour coding via the `{key}Value` objectName hook; colour rules come from the UI-SPEC.

---

### `widgets/tabs/run_strip.py` (component, event-driven) [NEW]

**Analog:** `widgets/tabs/schedule_feedback.py` (small self-contained widgets: `ScheduleValidationChip`, `ScheduleIssuePanel`, footer with `set_*` methods) plus `schedule_tab.py` helpers.

**Label and button helpers** (`schedule_tab.py` lines 166-172 and 458-464):
```python
def _plain_label(text: str, name: str, *, wrap: bool = False) -> QLabel: ...
def _make_button(self, bar: QHBoxLayout, name: str, text: str, tooltip: str) -> QPushButton: ...
```
Reuse the convention: every widget gets an `objectName` (tests find controls by name), copy and tooltips are module-level constants, state-dependent enablement comes ONLY from `backend.get_run_controls()` (never state literals). Public methods: `refresh()` (full) and `refresh_progress()` (tick-rate, cheap), mirroring `StatusBanner.refresh_from_backend`. Constructor takes `backend: BackendInterface` (never a concrete backend, per `test_widgets_never_import_a_concrete_backend`). Click handlers call the backend (`arm_trial(self._schedule_provider(), idx)`) then call `refresh()` directly so the widget is correct without a `RunController` (Pattern 5 note). Arm refusal: forward `ArmResult.issues` to `ScheduleTab.show_arm_issues` via a signal (e.g. `arm_refused = Signal(object)`), because `ScheduleTab` owns the issue panel.

---

### `widgets/tabs/schedule_tab.py` (component, modify)

**Run-strip host (D-23):** strip goes above the stacked pages. Current root layout (lines 218-226):
```python
root = QVBoxLayout(self)
root.setContentsMargins(24, 24, 24, 24)
container = QWidget()
container.setObjectName("scheduleStackContainer")
self._stack = QStackedLayout(container)
...
root.addWidget(container)
```
Insert `root.addWidget(self._run_strip)` before `root.addWidget(container)` so Acknowledge remains visible on the empty (no library) page.

**Lock hook already exists** (lines 440-448, 450-456):
```python
def set_locked(self, locked: bool) -> None:
    locked = bool(locked)
    changed = locked != self._editor.locked
    self._model.set_locked(locked)
    self._present_lock(locked)
    if changed:
        self.locked_changed.emit(locked)
```
Do not change; `MainWindow` drives it from `RunControls.schedule_locked`. Lock text constant `LOCKED_NOTE` (line 91) says "while an experiment is running"; consider whether ARMED wording needs a UI-SPEC tweak (it is also exported in `__all__`, line 745).

**New method `show_arm_issues(issues)`** (Pitfall 7). Analog is `_sync_feedback` (lines 657-664):
```python
issues = self._model.issues
self._chip.set_valid(not issues)
self._issue_panel.set_issues(issues)
```
Add:
```python
def show_arm_issues(self, issues) -> None:
    self._chip.set_valid(False)
    self._issue_panel.set_issues(issues)   # replaced by the next _sync_feedback
```
`ScheduleIssuePanel.set_issues(Sequence[ScheduleIssue])` is at `schedule_feedback.py` line 129, `ScheduleValidationChip.set_valid(bool)` at line 145. Highlighting the running trial/step row (D-06) extends `ScheduleTrialList`/table model with a presentation-only "running" marker; do not store it in the schedule.

**Schedule snapshot supplier:** `arm_trial` needs the immutable `ExperimentSchedule`: `self._editor.schedule` (`ScheduleEditor.schedule`, `schedule.py` lines 224-226). ScheduleTab already exposes `schedule_editor` (line 393).

---

### `widgets/tabs/setup_tab.py` and `widgets/tabs/generator_tab.py` (components, modify)

**Setup disable hook:** extend `_update_controls` (lines 430-439):
```python
valid = self._status == STATUS_VALID
idle = not self._validating
self._open_button.setEnabled(idle and not valid)
self._load_button.setEnabled(bool(self._path_edit.text()) and idle)
self._replace_button.setEnabled(valid and idle)
```
Add `self._library_locked: bool` and a public `set_library_locked(locked)`; AND `not self._library_locked` into every `setEnabled` above and re-run `_update_controls()`. Note `_on_replace_clicked` calls `self.backend.clear_library()` directly (line 553), so the button must be disabled, with the backend refusal as defence in depth.

**Generator disable hook:** `GeneratorTab.working_library_changed` (line 406) fires on every edit and `MainWindow._on_working_library_changed` calls `set_working_library`/`clear_library` unguarded (Pitfall 3). Add `set_library_locked(locked)` that calls `self.setEnabled(not locked)` on the body (or the equivalent central container) so edits and Save & Load are blocked; for the read-only visual style reuse the polish pattern at `generator_tab.py` lines 880-882 (`edit.style().unpolish(edit); edit.style().polish(edit)`).

---

### `main_window.py` (wiring, modify)

**Construction and signal wiring pattern** (lines 339-383): banner built from `backend`, tabs from `TAB_SPECS`, cross-tab wiring by `signal.connect(slot)` in `_build_tabs`, tabs stored on `self._*_tab`.
```python
built[SetupTab].library_changed.connect(built[ScheduleTab].on_library_changed)
self._setup_tab = built[SetupTab]
...
self._generator_tab.working_library_changed.connect(self._on_working_library_changed)
```
Add after `_build_tabs`: `self.run_controller = RunController(self.backend, parent=self)`; connect `state_changed` to a single `_on_run_state_changed` slot that reads `controls = self.backend.get_run_controls()` once, then calls `status_banner.refresh_from_backend()`, `run_strip.refresh()`, `self._schedule_tab.set_locked(controls.schedule_locked)`, `self._setup_tab.set_library_locked(not controls.can_change_library)`, `self._generator_tab.set_library_locked(not controls.can_change_library)`; connect `ticked` to `run_strip.refresh_progress` and `status_banner.refresh_from_backend`. The `_on_working_library_changed` handler (lines 393-406) and `_on_generated_library_saved` (408-420) already update tabs; they need no new session logic because the backend `on_library_changed()` resets the session (D-11). Keep the constructor signature `MainWindow(backend)` (32 existing tests build it that way); `RunController` imports only `BackendInterface`.

---

### `widgets/run_controller.py` (adapter, pub-sub + timer) [NEW]

**Analog:** no existing QTimer adapter. Closest Qt usage: `schedule_tab.py` imports `Qt, QTimer, Signal` (line 27) and uses `QTimer.singleShot(0, self, self._reveal_expanded)` (line ~675); `locked_changed = Signal(bool)` (line 203) is the class-level signal declaration style. Follow RESEARCH.md Pattern 5 verbatim (`state_changed`, `ticked`, `tick()` public for tests, timer runs only while `controls.timer_needed`, `QTimer(self)` parented). Must import only `perturbation_ui.backend.interface` (no concrete backend, no ROS 2: both are checked by `test_widgets_never_import_a_concrete_backend` and `test_no_ros2_imports_anywhere_in_ui`).

---

### `main.py` (composition root, modify only if needed)

Current (lines 14-23):
```python
app = QApplication(sys.argv)
backend = MockBackend()
window = MainWindow(backend)
window.show()
return app.exec()
```
`MockBackend()` default `clock=time.monotonic` means no change is required; `main.py` must remain the ONLY importer of `mock_backend` (`test_mock_backend_imported_only_by_composition_root`, expects exactly `{"src/perturbation_ui/main.py"}`). The dev script `scripts/human_check_phase5.py` therefore must NOT import `mock_backend` if it lives under `src/`; place it outside `src/` (as RESEARCH proposes) so the guard (which scans `src/perturbation_ui` only) is not violated.

---

## Test Patterns

### `tests/conftest.py` (modify)

**StubBackend dataclass** (lines 75-149): plain `@dataclass` with mutable fields, one method per Protocol member, call recorders (`load_calls`, `clear_calls`). Extend with: `run_controls: RunControls | None = None` (default derived from `experiment_state`: `can_abort = experiment_state in ("ARMED","RUNNING")` computed in the TEST helper, not widgets), `abort_calls: int = 0`, `arm_calls: list`, `arm_result: ArmResult | None`, `_listeners: list`, `add_state_listener` returning an unsubscribe closure, no-op `advance()`. The `stub_backend` fixture (lines 152-161) uses `experiment_state="RUNNING"`, so existing banner tests will now see `can_abort` True from the stub unless the default `run_controls` is carefully derived; `test_abort_button_contract` asserts disabled for that fixture, so build a fixture variant or set the stub's default `RunControls` to all-False to keep the legacy tests untouched (preferred; "keep 'inactive' wording to avoid edits").

**Add** `FakeClock` and `run_to_end` exactly as RESEARCH.md "Code Examples", and a `schedule_factory(n_trials, n_steps)` helper producing `ExperimentSchedule`/`Trial`/`ScheduleStep` over `sample_metadata`/`sample_waveforms` (fixtures at lines 164-201; 100 Hz, 2.0 s, variables `force_x`, `force_y`, `elbow_torque`).

**Building schedules** (`tests/test_compiler_sample_library.py` lines 26-47): step with all variables mapped, `ScheduleStep(duration, perturbations)`, `Trial((steps...), rest_s)`, `ExperimentSchedule((trials...))`. For library objects use the real loader: `load_library_zip(archive)` returns `(result, library)`; `_zip_dir` helper at lines 17-23 zips `examples/sample_library`. For backend-level tests `MockBackend(clock=FakeClock())` + `backend.load_library(str(zip_path))`.

### `tests/test_architecture.py` (modify)

Follow the file's rule: AST walk only (module docstring lines 1-10), reuse `_resolved_import_names`, `_top_level`, `_iter_python_files`, and add a discovery assertion that the glob is not silently empty (see `test_library_service_never_extracts_or_loads_unsafe_yaml` lines ~185-189: `assert len(library_files) >= 6`). New guards: executor/state purity (above); `controller.py` imported only by `mock_backend.py` and tests; `backend/experiment` Qt-free is already covered by `test_backend_package_is_qt_free` (scans all of `backend/`). No exceptions needed for `test_selection_model_imported_only_by_perturbations_tab` (do not import `backend.selection` from the new package).

### Qt widget tests (`test_run_strip.py`, `test_run_controller.py`)

Follow `tests/test_schedule_tab.py` (e.g. `test_locked_presentation_both_directions`, line 566): `qtbot.addWidget(widget)`, inject `loaded_stub_backend`, assert on `findChild` by objectName. Use `qtbot.waitSignal(controller.state_changed)` and assert `controller._timer.isActive()` only in ARMED/RUNNING; tests call `controller.tick()` directly with `FakeClock` instead of real time (Pitfall 12).

---

## Shared Patterns

### Qt-free, I/O-free backend modules
**Source:** `backend/compiler.py` (header docstring) + `tests/test_architecture.py::test_backend_package_is_qt_free`, `test_compiler_is_io_free`
**Apply to:** all `backend/experiment/*.py`
Module docstring with decision IDs, `from __future__ import annotations`, frozen dataclasses, no `PySide6`, no `open()`, no ROS 2.

### Result-plus-issues, reject never repair
**Source:** `backend/compiler.py` `CompileResult` (lines 76-82) and `compile_schedule` early-return style (lines 200-217)
**Apply to:** `ArmResult`, controller `arm_trial`
```python
issues = validate_schedule(schedule, metadata)
if issues:
    return CompileResult(False, issues, None)
```
A refusal returns issues and changes no state. Boolean-returning intent methods (`disarm`, `abort`, `acknowledge`, `reset_session`) return False for an illegal request and leave state untouched (illegal transitions via the machine raise `IllegalTransitionError` internally; the controller converts to False/ArmResult).

### Single authority for UI enablement
**Source:** `StatusBanner.refresh_from_backend` (no literals, lines 266-282) and its guard test
**Apply to:** banner, run strip, `MainWindow` slot, Setup/Generator lock
All widgets read `backend.get_run_controls()`; never compare state strings in widget code.

### Lock enforced in model, not widgets
**Source:** `backend/schedule.py` lines 232-238 (`ScheduleEditor.set_locked`, `_apply` raising `ScheduleLockedError`) and `ScheduleTab.set_locked`
**Apply to:** schedule lock (D-10). Phase 5 only calls `set_locked`; do not add a second flag.

### Dependency injection only through the Protocol
**Source:** `ScheduleTab.__init__(backend: BackendInterface, ...)` (line 205), `StatusBanner.__init__` (line 197), tests `test_widgets_never_import_a_concrete_backend`
**Apply to:** `RunStrip`, `RunController`, any new widget.

### Object names and module-level copy constants
**Source:** `schedule_tab.py` (`LOCKED_NOTE`, `ADD_TRIAL_TEXT`, `...TOOLTIP` constants, `setObjectName` everywhere), `status_banner.py` (`_TRIAL_PLACEHOLDER`)
**Apply to:** every new widget; tests locate controls by `objectName`.

### Intentional fail-safe catch
**Source:** no existing precedent for a broad catch; the only precedent for defensive ordering is the LIB-08/WR-02 comment in `mock_backend.load_library` ("including when the loader raises an unexpected exception"). Use the same comment style to justify `except Exception` in `advance()` and listener dispatch; never catch `BaseException`.

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `backend/experiment/executor.py` (tick/clock logic) | service | event-driven | No time-driven code exists; use RESEARCH.md Pattern 2 (inputs from `TrialPlan`/`CompiledStep`) |
| `widgets/run_controller.py` | adapter | pub-sub + QTimer | No QTimer-owning QObject or backend-listener bridge exists; use RESEARCH.md Pattern 5 |
| listener registry (`add_state_listener`) | service | pub-sub | No observer pattern in `backend/`; RESEARCH.md Pattern 3 |
| logging | cross-cutting | n/a | `src/` has no logging usage; keep to stdlib `logging.getLogger(__name__)` in controller only |

## Known Caveats for the Planner

- `get_experiment_state()` is consumed as plain text by `StubBackend` tests (`== "ABORTED"`); `ExperimentState(str, Enum)` with `__str__` override stays compatible. Existing `status_banner` test at `test_status_banner.py` line 63-67 sets the stub to `"ABORTED"` as plain str, so the banner must keep using `setText(self.backend.get_experiment_state())` unchanged.
- `MainWindow` tests build `MainWindow(backend)` with `StubBackend`; the new `RunController` calls `backend.get_run_controls()` and `add_state_listener` at construction, so StubBackend additions are a Wave 0 prerequisite.
- D-21 (index-keyed session) is a known limitation to list in the phase summary and PROJECT.md Key Decisions (project memory: document all decisions).
- No project skills found under `.cursor/skills/` or `.agents/skills/`; no additional rules loaded beyond `CLAUDE.md`.

## Metadata

**Analog search scope:** `src/perturbation_ui/` (backend, widgets, widgets/tabs, main_window, main), `tests/` (conftest, architecture, banner, schedule, compiler tests)
**Files scanned:** about 20 read in full or in targeted ranges
**No Phase 4 PATTERNS.md existed** (phase 4 directory has CONTEXT/RESEARCH/PLAN files only); style follows the gsd-pattern-mapper template.
**Pattern extraction date:** 2026-10-09
