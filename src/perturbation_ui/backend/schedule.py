"""Experiment Schedule model, edit helpers, lock holder and validation (Qt-free).

Terminology (D-02): a Perturbation Library holds Perturbation Profiles per
variable; a Perturbation Configuration is the profile (or None) chosen for each
variable; a Schedule Step is a Perturbation Configuration with a duration; a
Trial is an ordered list of Schedule Steps plus a rest time; an Experiment
Schedule is an ordered list of Trials (D-21).

The Experiment Schedule is the single execution mechanism (D-01): a short
check is simply a schedule of one trial with few steps, never a separate type.
Phase 4 compiles each trial's ``steps`` tuple on its own and never compiles
rest (D-25). The lock covers trial edits as well as step edits (D-24).

Steps and schedules are immutable (SCHED-06, D-04). Every edit helper returns a
new object and leaves its input untouched. A new step defaults every library
variable to None (D-05). Nothing is ever repaired, rounded, clamped or reset
(D-13, D-14): invalid values are stored as given and reported by
``validate_schedule``.

A Trial is an ordered list of Schedule Steps plus a rest time, run and recorded
as one unit (D-21); rest is the countdown before the trial starts once armed and
is never compiled into waveforms (D-25, Phase 5).

Execution rule recorded for the later compiler (D-16, not implemented here): a
selected profile plays once from its start, zero-padded if the step is longer
than the profile and truncated if shorter; None contributes zeros. Step
boundaries are not ramped or blended (D-17).

This module performs no file I/O and defines no save or load (D-18, D-20).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import TYPE_CHECKING

from perturbation_ui.backend.library.limits import SAMPLE_COUNT_REL_TOL
from perturbation_ui.backend.preview import format_duration, format_rate

if TYPE_CHECKING:
    from perturbation_ui.backend.library.models import LibraryMetadata


@dataclass(frozen=True)
class ScheduleStep:
    """One timed Perturbation Configuration."""

    duration_s: float
    perturbations: Mapping[str, str | None] = field(hash=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "perturbations", MappingProxyType(dict(self.perturbations)))


@dataclass(frozen=True)
class Trial:
    """An ordered tuple of Schedule Steps plus a rest time in seconds (D-21).

    ``rest_s`` is stored exactly as given; validation reports, never repairs.
    """

    steps: tuple[ScheduleStep, ...] = ()
    rest_s: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "steps", tuple(self.steps))


@dataclass(frozen=True)
class ExperimentSchedule:
    """An ordered tuple of Trials (D-21)."""

    trials: tuple[Trial, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "trials", tuple(self.trials))


def new_step(metadata: LibraryMetadata) -> ScheduleStep:
    """A step with the library duration and every library variable set to None."""
    return ScheduleStep(
        metadata.duration_s, dict.fromkeys(v.name for v in metadata.variables)
    )


def _check_index(trial: Trial, index: int) -> None:
    if index < 0 or index >= len(trial.steps):
        raise IndexError(f"step index {index} is out of range")


def add_step(trial: Trial, step: ScheduleStep) -> Trial:
    return replace(trial, steps=trial.steps + (step,))


def delete_step(trial: Trial, index: int) -> Trial:
    _check_index(trial, index)
    return replace(trial, steps=trial.steps[:index] + trial.steps[index + 1 :])


def duplicate_step(trial: Trial, index: int) -> Trial:
    _check_index(trial, index)
    steps = trial.steps
    return replace(trial, steps=steps[: index + 1] + (steps[index],) + steps[index + 1 :])


def move_step(trial: Trial, index: int, delta: int) -> Trial:
    if delta not in (-1, 1):
        raise ValueError("delta must be -1 or +1")
    _check_index(trial, index)
    target = index + delta
    _check_index(trial, target)
    steps = list(trial.steps)
    steps[index], steps[target] = steps[target], steps[index]
    return replace(trial, steps=tuple(steps))


def set_duration(trial: Trial, index: int, duration_s: float) -> Trial:
    """Store the duration exactly as given (D-12)."""
    _check_index(trial, index)
    old = trial.steps[index]
    new = ScheduleStep(duration_s, old.perturbations)
    return replace(trial, steps=trial.steps[:index] + (new,) + trial.steps[index + 1 :])


def set_profile(trial: Trial, index: int, variable: str, profile: str | None) -> Trial:
    """Change one variable's profile only; no library check (D-14)."""
    _check_index(trial, index)
    old = trial.steps[index]
    perturbations = dict(old.perturbations)
    perturbations[variable] = profile
    new = ScheduleStep(old.duration_s, perturbations)
    return replace(trial, steps=trial.steps[:index] + (new,) + trial.steps[index + 1 :])


def _is_finite_real(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def total_duration_s(trial: Trial) -> float:
    """Sum of step durations that are finite real numbers (bool excluded)."""
    total = 0.0
    for step in trial.steps:
        if _is_finite_real(step.duration_s):
            total += step.duration_s
    return total


def add_trial(schedule: ExperimentSchedule, trial: Trial) -> ExperimentSchedule:
    return replace(schedule, trials=schedule.trials + (trial,))


def _check_trial_index(schedule: ExperimentSchedule, index: int) -> None:
    if index < 0 or index >= len(schedule.trials):
        raise IndexError(f"trial index {index} is out of range")


def _replace_trial(schedule: ExperimentSchedule, index: int, trial: Trial) -> ExperimentSchedule:
    _check_trial_index(schedule, index)
    trials = schedule.trials
    return replace(schedule, trials=trials[:index] + (trial,) + trials[index + 1 :])


def delete_trial(schedule: ExperimentSchedule, index: int) -> ExperimentSchedule:
    _check_trial_index(schedule, index)
    trials = schedule.trials
    return replace(schedule, trials=trials[:index] + trials[index + 1 :])


def duplicate_trial(schedule: ExperimentSchedule, index: int) -> ExperimentSchedule:
    """Insert the same frozen Trial right after itself (stale entries kept)."""
    _check_trial_index(schedule, index)
    trials = schedule.trials
    return replace(schedule, trials=trials[: index + 1] + (trials[index],) + trials[index + 1 :])


def move_trial(schedule: ExperimentSchedule, index: int, delta: int) -> ExperimentSchedule:
    if delta not in (-1, 1):
        raise ValueError("delta must be -1 or +1")
    _check_trial_index(schedule, index)
    target = index + delta
    _check_trial_index(schedule, target)
    trials = list(schedule.trials)
    trials[index], trials[target] = trials[target], trials[index]
    return replace(schedule, trials=tuple(trials))


def set_rest(schedule: ExperimentSchedule, index: int, rest_s: float) -> ExperimentSchedule:
    """Store the rest time exactly as given (D-24)."""
    _check_trial_index(schedule, index)
    return _replace_trial(schedule, index, replace(schedule.trials[index], rest_s=rest_s))


def schedule_total_duration_s(schedule: ExperimentSchedule) -> float:
    """Finite step durations over all trials; rest is excluded."""
    return sum((total_duration_s(trial) for trial in schedule.trials), 0.0)


def schedule_total_rest_s(schedule: ExperimentSchedule) -> float:
    """Finite real rest times over all trials (bool excluded)."""
    return sum((t.rest_s for t in schedule.trials if _is_finite_real(t.rest_s)), 0.0)


def schedule_step_count(schedule: ExperimentSchedule) -> int:
    return sum(len(trial.steps) for trial in schedule.trials)


class ScheduleLockedError(RuntimeError):
    """Raised when an edit is attempted while the schedule is locked."""

    def __init__(self, message: str = "schedule cannot be edited while an experiment is running"):
        super().__init__(message)


class ScheduleEditor:
    """The single mutable holder of the current schedule, with a lock (D-15)."""

    def __init__(self, schedule: ExperimentSchedule | None = None) -> None:
        self._schedule = schedule if schedule is not None else ExperimentSchedule()
        self._locked = False

    @property
    def schedule(self) -> ExperimentSchedule:
        return self._schedule

    @property
    def locked(self) -> bool:
        return self._locked

    def set_locked(self, locked: bool) -> None:
        self._locked = bool(locked)

    def _apply(self, builder: Callable[[ExperimentSchedule], ExperimentSchedule]) -> None:
        if self._locked:
            raise ScheduleLockedError()
        self._schedule = builder(self._schedule)

    def _edit_trial(self, trial: int, fn: Callable[[Trial], Trial]) -> None:
        """Apply ``fn`` to one trial; the lock is checked before the index (D-15)."""

        def build(schedule: ExperimentSchedule) -> ExperimentSchedule:
            _check_trial_index(schedule, trial)
            return _replace_trial(schedule, trial, fn(schedule.trials[trial]))

        self._apply(build)

    def clear(self) -> None:
        self._apply(lambda _s: ExperimentSchedule())

    def add_trial(self) -> int:
        self._apply(lambda s: add_trial(s, Trial()))
        return len(self._schedule.trials) - 1

    def delete_trial(self, trial: int) -> None:
        self._apply(lambda s: delete_trial(s, trial))

    def duplicate_trial(self, trial: int) -> int:
        self._apply(lambda s: duplicate_trial(s, trial))
        return trial + 1

    def move_trial(self, trial: int, delta: int) -> int:
        self._apply(lambda s: move_trial(s, trial, delta))
        return trial + delta

    def set_rest(self, trial: int, rest_s: float) -> None:
        self._apply(lambda s: set_rest(s, trial, rest_s))

    def add_step(self, trial: int, metadata: LibraryMetadata) -> int:
        if self._locked:
            raise ScheduleLockedError()
        if metadata is None:
            raise ValueError("a valid library is required to add a step")
        self._edit_trial(trial, lambda t: add_step(t, new_step(metadata)))
        return len(self._schedule.trials[trial].steps) - 1

    def delete_step(self, trial: int, index: int) -> None:
        self._edit_trial(trial, lambda t: delete_step(t, index))

    def duplicate_step(self, trial: int, index: int) -> int:
        self._edit_trial(trial, lambda t: duplicate_step(t, index))
        return index + 1

    def move_step(self, trial: int, index: int, delta: int) -> int:
        self._edit_trial(trial, lambda t: move_step(t, index, delta))
        return index + delta

    def set_duration(self, trial: int, index: int, duration_s: float) -> None:
        self._edit_trial(trial, lambda t: set_duration(t, index, duration_s))

    def set_profile(self, trial: int, index: int, variable: str, profile: str | None) -> None:
        self._edit_trial(trial, lambda t: set_profile(t, index, variable, profile))


ISSUE_NO_LIBRARY = "no_library"
ISSUE_NO_TRIALS = "no_trials"
ISSUE_NO_STEPS = "no_steps"
ISSUE_BAD_DURATION = "bad_duration"
ISSUE_NON_INTEGRAL_DURATION = "non_integral_duration"
ISSUE_BAD_REST = "bad_rest"
ISSUE_NON_INTEGRAL_REST = "non_integral_rest"
ISSUE_MISSING_VARIABLE = "missing_variable"
ISSUE_UNKNOWN_PROFILE = "unknown_profile"
ISSUE_UNKNOWN_VARIABLE = "unknown_variable"


@dataclass(frozen=True)
class ScheduleIssue:
    kind: str
    message: str
    step: int | None = None
    variable: str | None = None
    profile: str | None = None
    trial: int | None = None

    def format_line(self) -> str:
        prefix = f"Trial {self.trial} / " if self.trial is not None else ""
        if self.step is None:
            if self.trial is None:
                return f"Schedule: {self.message}"
            return f"Trial {self.trial}: {self.message}"
        if self.variable is None:
            return f"{prefix}Step {self.step}: {self.message}"
        return f"{prefix}Step {self.step} / {self.variable}: {self.message}"


def _is_whole_samples(value: float, rate: float, minimum: int) -> bool:
    """True if value * rate is a whole sample count of at least ``minimum``."""
    product = value * rate
    if not math.isfinite(product):
        return False
    count = round(product)
    return count >= minimum and abs(product - count) <= SAMPLE_COUNT_REL_TOL * max(1.0, product)


def _duration_issue(
    d: object, rate: float, n: int, trial: int | None = None
) -> ScheduleIssue | None:
    if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d):
        return ScheduleIssue(
            ISSUE_BAD_DURATION, "duration must be a finite number", step=n, trial=trial
        )
    if d <= 0:
        return ScheduleIssue(
            ISSUE_BAD_DURATION, "duration must be greater than 0 s", step=n, trial=trial
        )
    if not _is_whole_samples(d, rate, 1):
        message = f"{format_duration(d)} is not a whole number of samples at {format_rate(rate)}"
        return ScheduleIssue(ISSUE_NON_INTEGRAL_DURATION, message, step=n, trial=trial)
    return None


def _rest_issue(rest: object, rate: float, trial: int) -> ScheduleIssue | None:
    if isinstance(rest, bool) or not isinstance(rest, (int, float)) or not math.isfinite(rest):
        return ScheduleIssue(ISSUE_BAD_REST, "rest time must be a finite number", trial=trial)
    if rest < 0:
        return ScheduleIssue(ISSUE_BAD_REST, "rest time must be 0 s or more", trial=trial)
    if not _is_whole_samples(rest, rate, 0):
        message = (
            f"rest time {format_duration(rest)} is not a whole number of samples "
            f"at {format_rate(rate)}"
        )
        return ScheduleIssue(ISSUE_NON_INTEGRAL_REST, message, trial=trial)
    return None


def _step_issues(
    steps: tuple[ScheduleStep, ...], metadata: LibraryMetadata, trial: int | None
) -> list[ScheduleIssue]:
    issues: list[ScheduleIssue] = []
    known = {v.name for v in metadata.variables}
    for n, step in enumerate(steps, start=1):
        issue = _duration_issue(step.duration_s, metadata.sample_rate_hz, n, trial)
        if issue is not None:
            issues.append(issue)
        for var in metadata.variables:
            if var.name not in step.perturbations:
                issues.append(
                    ScheduleIssue(
                        ISSUE_MISSING_VARIABLE,
                        "choose None or a profile",
                        n,
                        var.name,
                        trial=trial,
                    )
                )
                continue
            value = step.perturbations[var.name]
            if value is None:
                continue
            if not isinstance(value, str) or value not in var.profiles:
                issues.append(
                    ScheduleIssue(
                        ISSUE_UNKNOWN_PROFILE,
                        f"profile {value} is not in the loaded library",
                        n,
                        var.name,
                        str(value),
                        trial,
                    )
                )
        for key in step.perturbations:
            if key not in known:
                issues.append(
                    ScheduleIssue(
                        ISSUE_UNKNOWN_VARIABLE,
                        "variable is not in the loaded library",
                        n,
                        key,
                        trial=trial,
                    )
                )
    return issues


def validate_schedule(
    schedule: ExperimentSchedule, metadata: LibraryMetadata | None
) -> tuple[ScheduleIssue, ...]:
    """Collect every issue; never mutates or repairs the schedule."""
    if metadata is None:
        return (ScheduleIssue(ISSUE_NO_LIBRARY, "no valid library is loaded"),)
    if not schedule.trials:
        return (ScheduleIssue(ISSUE_NO_TRIALS, "add at least one trial"),)
    issues: list[ScheduleIssue] = []
    for number, trial in enumerate(schedule.trials, start=1):
        issues.extend(validate_trial(trial, metadata, number))
    return tuple(issues)


def validate_trial(
    trial: Trial, metadata: LibraryMetadata, number: int
) -> tuple[ScheduleIssue, ...]:
    """Collect every issue of one trial (1-based ``number``); never repairs (D-13, D-24)."""
    issues: list[ScheduleIssue] = []
    if not trial.steps:
        issues.append(ScheduleIssue(ISSUE_NO_STEPS, "add at least one step", trial=number))
    rest = _rest_issue(trial.rest_s, metadata.sample_rate_hz, number)
    if rest is not None:
        issues.append(rest)
    issues.extend(_step_issues(trial.steps, metadata, number))
    return tuple(issues)
