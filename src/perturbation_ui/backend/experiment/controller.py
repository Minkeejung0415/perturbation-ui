"""Experiment controller: the one owner of state, executor and session.

Implements the tracer workflow (D-01, D-02, D-03, D-07..D-11, D-16, D-17, D-20,
D-21, D-24): a library gates IDLE/READY; every arm compiles the whole schedule
before any transition and refuses without side effects otherwise; the armed
trial counts down its rest, starts by itself and completes with one TrialRecord.
The controller is the only caller of ``ExperimentStateMachine.transition`` and
offers no start or force API. Listeners are notified only after state is
committed. Qt-free; the clock is injected.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from perturbation_ui.backend.compiler import compile_schedule
from perturbation_ui.backend.experiment.dto import (
    ARM_REFUSED_ALL_COMPLETE,
    ARM_REFUSED_BAD_INDEX,
    ARM_REFUSED_NO_LIBRARY,
    ARM_REFUSED_NO_TRIALS,
    ARM_REFUSED_STATE,
    ArmResult,
    RunControls,
    RunProgress,
    compute_run_controls,
)
from perturbation_ui.backend.experiment.executor import Clock, ScheduleExecutor, TickEvent
from perturbation_ui.backend.experiment.session import (
    Outcome,
    Session,
    TrialRecord,
    next_incomplete_trial,
)
from perturbation_ui.backend.experiment.state import (
    ACTIVE_STATES,
    ExperimentState,
    ExperimentStateMachine,
)
from perturbation_ui.backend.library.models import LibraryMetadata, LoadedLibrary
from perturbation_ui.backend.schedule import ExperimentSchedule

logger = logging.getLogger(__name__)

_S = ExperimentState
_ARMABLE_STATES = frozenset({_S.READY, _S.COMPLETE})


class LibraryLockedError(ValueError):
    """Raised when the library would change while a trial is armed or running."""

    def __init__(self, message: str = "Cannot change the library while a trial is armed or running"):
        super().__init__(message)


class ExperimentController:
    """Library gate, compile-at-arm, rest countdown, auto start and completion."""

    def __init__(
        self, clock: Clock, get_library: Callable[[], LoadedLibrary | None]
    ) -> None:
        self._get_library = get_library
        self._machine = ExperimentStateMachine()
        self._executor = ScheduleExecutor(clock)
        self._session = Session()
        self._listeners: list[Callable[[], None]] = []
        self._trial_count: int | None = None
        self._armed_trial: int | None = None
        self._armed_metadata: LibraryMetadata | None = None
        self._library_reset_notice = False

    @property
    def state(self) -> ExperimentState:
        return self._machine.state

    @property
    def trial_number(self) -> int | None:
        return self._armed_trial if self.state in ACTIVE_STATES else None

    @property
    def records(self) -> tuple[TrialRecord, ...]:
        return self._session.records

    @property
    def session(self) -> Session:
        return self._session

    def add_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(callback)

        def unsubscribe() -> None:
            if callback in self._listeners:
                self._listeners.remove(callback)

        return unsubscribe

    def library_change_allowed(self) -> bool:
        return self.state not in ACTIVE_STATES

    def assert_library_change_allowed(self) -> None:
        if not self.library_change_allowed():
            raise LibraryLockedError()

    def on_library_changed(self, *, reset_session: bool) -> None:
        self.assert_library_change_allowed()
        changed = False
        if reset_session:
            had_attempts = self._session.has_attempts
            self._session.reset()
            changed = had_attempts or self._library_reset_notice != had_attempts
            self._library_reset_notice = had_attempts
        present = self._get_library() is not None
        state = self.state
        target: ExperimentState | None = None
        if state in (_S.IDLE, _S.READY):
            target = _S.READY if present else _S.IDLE
        elif state is _S.COMPLETE and (reset_session or not present):
            # D-08: COMPLETE persists across a draft publish (reset_session=False)
            # while a library is present; a real change drops the session it summarised.
            target = _S.READY if present else _S.IDLE
        # ABORTED and ERROR stay latched until acknowledged (D-20).
        if target is not None and target is not state:
            self._machine.transition(target)
            changed = True
        if changed:
            self._notify()

    def arm_trial(
        self, schedule: ExperimentSchedule, trial_index: int | None = None
    ) -> ArmResult:
        state = self.state
        if state not in _ARMABLE_STATES:
            return ArmResult(False, (), ARM_REFUSED_STATE)
        library = self._get_library()
        if library is None:
            return ArmResult(False, (), ARM_REFUSED_NO_LIBRARY)
        count = len(schedule.trials)
        if count == 0:
            return ArmResult(False, (), ARM_REFUSED_NO_TRIALS)
        if trial_index is None:
            trial_index = next_incomplete_trial(self._session.records, count)
            if trial_index is None:
                return ArmResult(False, (), ARM_REFUSED_ALL_COMPLETE)
        elif (
            isinstance(trial_index, bool)
            or not isinstance(trial_index, int)
            or not 1 <= trial_index <= count
        ):
            return ArmResult(False, (), ARM_REFUSED_BAD_INDEX)
        result = compile_schedule(schedule, library)
        if not result.ok or result.plan is None:
            return ArmResult(False, result.issues, None)
        plan = result.plan
        if state is _S.COMPLETE:
            self._machine.transition(_S.READY)
        self._machine.transition(_S.ARMED)
        # Armed after compiling, so a slow compile never eats rest time.
        self._executor.arm(plan.trials[trial_index - 1])
        self._armed_trial = trial_index
        self._trial_count = count
        self._armed_metadata = plan.metadata
        self._library_reset_notice = False
        self._notify()
        return ArmResult(True, (), None, trial_index)

    def advance(self) -> None:
        if self.state not in ACTIVE_STATES:
            return
        event = self._executor.tick()
        if event is TickEvent.STARTED:
            self._machine.transition(_S.RUNNING)
            self._notify()
        elif event is TickEvent.COMPLETED:
            self._record_completion()
            self._machine.transition(_S.COMPLETE)
            self._notify()

    def _record_completion(self) -> None:
        executor = self._executor
        plan = executor.plan
        trial = self._armed_trial
        armed_at = executor.armed_at
        ended_at = executor.completion_time()
        assert plan is not None and trial is not None
        assert armed_at is not None and ended_at is not None
        self._session.add(
            TrialRecord(
                trial_index=trial,
                attempt_number=self._session.next_attempt_number(trial),
                plan=plan,
                armed_at=armed_at,
                started_at=executor.started_at,
                ended_at=ended_at,
                outcome=Outcome.COMPLETE,
                samples_played=plan.sample_count,
            )
        )
        executor.stop()
        self._armed_trial = None

    def get_run_progress(self) -> RunProgress:
        state = self.state
        executor = self._executor
        plan = executor.plan
        if state in ACTIVE_STATES and plan is not None:
            return RunProgress(
                state=state,
                trial_index=self._armed_trial,
                trial_count=self._trial_count,
                step_index=executor.step_index(),
                step_count=len(plan.steps),
                elapsed_s=executor.elapsed_s(),
                trial_duration_s=plan.sample_count / plan.sample_rate_hz,
                rest_s=plan.rest_s,
                rest_remaining_s=executor.rest_remaining_s(),
                samples_played=executor.samples_played(),
                sample_count=plan.sample_count,
                library_reset_notice=self._library_reset_notice,
            )
        return RunProgress(
            state=state,
            trial_index=None,
            trial_count=None,
            step_index=None,
            step_count=None,
            elapsed_s=0.0,
            trial_duration_s=0.0,
            rest_s=None,
            rest_remaining_s=None,
            samples_played=0,
            sample_count=0,
            library_reset_notice=self._library_reset_notice,
        )

    def get_run_controls(self) -> RunControls:
        return compute_run_controls(
            self.state,
            library_present=self._get_library() is not None,
            has_attempts=self._session.has_attempts,
        )

    def commanded_output(self) -> Mapping[str, float]:
        return self._executor.commanded_output()

    def _notify(self) -> None:
        for callback in list(self._listeners):
            # Intentional broad catch: a widget bug must never leave backend
            # state half-updated or stop later listeners (T-05-04).
            try:
                callback()
            except Exception:
                logger.exception("experiment listener failed")
