"""Qt-free experiment manager with precompiled schedule-wide execution.

The UI confirms intent and calls arm_schedule. All buffers are prepared before
ARMED, then a three-second countdown and the first trial rest precede RUNNING.
Later trials run automatically, keeping RUNNING and edit locks during rests.
Every completed trial has its own record. Abort/error stop the entire sequence;
disarm cancels the initial countdown. arm_trial remains a lower-level
single-trial intent for adapters and focused tests.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from perturbation_ui.backend.compiler import CompileResult, ExecutionPlan, TrialPlan, compile_schedule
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
from perturbation_ui.backend.experiment.executor import Clock, ExecutorAbort, ScheduleExecutor, TickEvent
from perturbation_ui.backend.experiment.session import (
    Outcome,
    Session,
    TrialRecord,
    next_incomplete_trial,
)
from perturbation_ui.backend.experiment.state import (
    ACTIVE_STATES,
    LATCHED_STATES,
    ExperimentState,
    ExperimentStateMachine,
)
from perturbation_ui.backend.library.models import LibraryMetadata, LoadedLibrary
from perturbation_ui.backend.schedule import ExperimentSchedule

logger = logging.getLogger(__name__)

_S = ExperimentState
_ARMABLE_STATES = frozenset({_S.READY, _S.COMPLETE})
LIBRARY_MISMATCH_REASON = "The loaded library no longer matches the armed plan"


class LibraryLockedError(ValueError):
    """Raised when the library would change while a trial is armed or running."""

    def __init__(self, message: str = "Cannot change the library while a trial is armed or running"):
        super().__init__(message)


class ExperimentController:
    """Library gate, compile-at-arm, rest countdown, auto start and completion."""

    def __init__(
        self, clock: Clock, get_library: Callable[[], LoadedLibrary | None],
        prepare_plan: Callable[[ExecutionPlan], CompileResult] | None = None,
        executor: ScheduleExecutor | None = None,
    ) -> None:
        self._clock = clock
        self._get_library = get_library
        self._prepare_plan = prepare_plan
        self._machine = ExperimentStateMachine()
        # The mock plays on the PC clock; DeviceExecutor (myRIO) has the same interface.
        self._executor = executor if executor is not None else ScheduleExecutor(clock)
        self._session = Session()
        self._listeners: list[Callable[[], None]] = []
        self._trial_count: int | None = None
        self._armed_trial: int | None = None
        self._armed_metadata: LibraryMetadata | None = None
        self._armed_library: LoadedLibrary | None = None
        self._library_reset_notice = False
        self._remaining_trials: tuple[TrialPlan, ...] = ()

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
        """Legacy single-trial intent; the researcher UI uses arm_schedule."""
        return self._arm(schedule, trial_index, all_trials=False)

    def arm_schedule(self, schedule: ExperimentSchedule) -> ArmResult:
        """Prepare all trials, then run in order after one three-second countdown."""
        return self._arm(schedule, 1, all_trials=True)

    def _arm(self, schedule: ExperimentSchedule, trial_index: int | None, *, all_trials: bool) -> ArmResult:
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
        if result.ok and result.plan is not None and self._prepare_plan is not None:
            result = self._prepare_plan(result.plan)
        if not result.ok or result.plan is None:
            return ArmResult(False, result.issues, None)
        plan = result.plan
        if state is _S.COMPLETE:
            self._machine.transition(_S.READY)
        self._machine.transition(_S.ARMED)
        # Armed after compiling, so a slow compile never eats rest time.
        self._executor.arm(plan.trials[trial_index - 1], startup_delay_s=3.0 if all_trials else 0.0)
        self._remaining_trials = plan.trials[1:] if all_trials else ()
        self._armed_trial = trial_index
        self._trial_count = count
        self._armed_metadata = plan.metadata
        self._armed_library = library
        self._library_reset_notice = False
        self._notify()
        return ArmResult(True, (), None, trial_index)

    def advance(self) -> None:
        if self.state not in ACTIVE_STATES:
            return
        try:
            self._advance()
        except ExecutorAbort as exc:
            if self.state in ACTIVE_STATES:
                self._stop_and_record(Outcome.ABORTED, error_reason=exc.reason)
                self._machine.transition(_S.ABORTED)
                self._notify()
        except Exception as exc:
            # Intentional broad catch (fail-safe, like WR-02): an executor fault
            # must end in a zeroed, latched ERROR, never a silently running output.
            # KeyboardInterrupt and SystemExit are not Exceptions and still propagate.
            if self.state not in ACTIVE_STATES:
                raise
            logger.exception("experiment executor failed")
            self._enter_error(f"{type(exc).__name__}: {exc}")

    def _advance(self) -> None:
        event = self._executor.tick()
        if event is TickEvent.STARTED:
            # D-14: the plan was compiled from that exact library object.
            if self._get_library() is not self._armed_library:
                self._enter_error(LIBRARY_MISMATCH_REASON, started=False)
                return
            if self.state is _S.ARMED:
                self._machine.transition(_S.RUNNING)
            self._notify()
        elif event is TickEvent.COMPLETED:
            remaining = self._remaining_trials
            library = self._armed_library
            self._stop_and_record(Outcome.COMPLETE)
            if remaining:
                # Stay RUNNING across inter-trial rest: edits remain locked and
                # ABORT remains available. All buffers were prepared at ARM.
                self._remaining_trials = remaining[1:]
                self._executor.arm(remaining[0])
                self._armed_trial = remaining[0].index
                self._armed_library = library
            else:
                self._machine.transition(_S.COMPLETE)
            self._notify()

    def disarm(self) -> bool:
        """ARMED → READY; stops the countdown and records nothing (D-05)."""
        if self.state is not _S.ARMED:
            return False
        self._executor.stop()
        self._clear_armed()
        self._machine.transition(_S.READY)
        self._notify()
        return True

    def abort(self) -> bool:
        """ARMED/RUNNING → ABORTED at once with one ABORTED record (D-12, D-13).

        Never settles completion first: ABORT wins even when the clock is
        already past the end of the trial (samples are clamped to its length).
        """
        if self.state not in ACTIVE_STATES:
            return False
        self._stop_and_record(Outcome.ABORTED)
        self._machine.transition(_S.ABORTED)
        self._notify()
        return True

    def acknowledge(self) -> bool:
        """ABORTED/ERROR → READY with a library, IDLE without (D-15, D-20)."""
        if self.state not in LATCHED_STATES:
            return False
        self._machine.transition(_S.READY if self._get_library() is not None else _S.IDLE)
        self._notify()
        return True

    def reset_session(self) -> bool:
        """Clear every record from READY or COMPLETE with attempts; ends in READY (D-11, D-22)."""
        state = self.state
        if state not in _ARMABLE_STATES or not self._session.has_attempts:
            return False
        self._session.reset()
        self._library_reset_notice = False
        if state is _S.COMPLETE:
            self._machine.transition(_S.READY)
        self._notify()
        return True

    def fault(self, reason: str) -> bool:
        """ARMED/RUNNING → ERROR with ``reason``.

        Backs the MockBackend developer/test fault hook; never exposed to the UI (D-18).
        """
        if self.state not in ACTIVE_STATES:
            return False
        self._enter_error(reason)
        return True

    def _enter_error(self, reason: str, *, started: bool = True) -> None:
        self._stop_and_record(Outcome.ERROR, error_reason=reason, started=started)
        self._machine.transition(_S.ERROR)
        self._notify()

    def _stop_and_record(
        self, outcome: Outcome, *, error_reason: str | None = None, started: bool = True
    ) -> None:
        executor = self._executor
        plan = executor.plan
        armed_at = executor.armed_at
        started_at = executor.started_at if started else None
        completed_at = executor.completion_time()
        trial = self._armed_trial
        # The output goes to zero before anything is recorded or committed.
        played = executor.stop()
        self._clear_armed()
        if plan is None or armed_at is None or trial is None:
            return
        if outcome is Outcome.COMPLETE and completed_at is not None:
            ended_at, samples = completed_at, plan.sample_count
        else:
            ended_at, samples = self._clock(), played if started else 0
        self._session.add(
            TrialRecord(
                trial_index=trial,
                attempt_number=self._session.next_attempt_number(trial),
                plan=plan,
                armed_at=armed_at,
                started_at=started_at,
                ended_at=ended_at,
                outcome=outcome,
                samples_played=samples,
                error_reason=error_reason,
            )
        )

    def _clear_armed(self) -> None:
        self._armed_trial = None
        self._armed_library = None
        self._remaining_trials = ()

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
                startup_remaining_s=executor.startup_remaining_s(),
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

    def synchronization_output(self) -> float:
        return self._executor.synchronization_output()

    def _notify(self) -> None:
        for callback in list(self._listeners):
            # Intentional broad catch: a widget bug must never leave backend
            # state half-updated or stop later listeners (T-05-04).
            try:
                callback()
            except Exception:
                logger.exception("experiment listener failed")
