"""Experiment Schedule model, edit helpers, lock holder and validation (Qt-free).

Terminology (D-02): a Perturbation Library holds Perturbation Profiles per
variable; a Perturbation Configuration is the profile (or None) chosen for each
variable; a Schedule Step is a Perturbation Configuration with a duration; an
Experiment Schedule is an ordered sequence of Schedule Steps.

The Experiment Schedule is the single execution mechanism (D-01): a short
check is simply a schedule with few steps, never a separate type.

Steps and schedules are immutable (SCHED-06, D-04). Every edit helper returns a
new object and leaves its input untouched. A new step defaults every library
variable to None (D-05). Nothing is ever repaired, rounded, clamped or reset
(D-13, D-14): invalid values are stored as given and reported by
``validate_schedule``.

Execution rule recorded for the later compiler (D-16, not implemented here): a
selected profile plays once from its start, zero-padded if the step is longer
than the profile and truncated if shorter; None contributes zeros. Step
boundaries are not ramped or blended (D-17).

This module performs no file I/O and defines no save or load (D-18, D-20).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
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
class ExperimentSchedule:
    """An ordered tuple of Schedule Steps."""

    steps: tuple[ScheduleStep, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "steps", tuple(self.steps))


def new_step(metadata: LibraryMetadata) -> ScheduleStep:
    """A step with the library duration and every library variable set to None."""
    return ScheduleStep(
        metadata.duration_s, dict.fromkeys(v.name for v in metadata.variables)
    )


def _check_index(schedule: ExperimentSchedule, index: int) -> None:
    if index < 0 or index >= len(schedule.steps):
        raise IndexError(f"step index {index} is out of range")


def add_step(schedule: ExperimentSchedule, step: ScheduleStep) -> ExperimentSchedule:
    return ExperimentSchedule(schedule.steps + (step,))


def delete_step(schedule: ExperimentSchedule, index: int) -> ExperimentSchedule:
    _check_index(schedule, index)
    return ExperimentSchedule(schedule.steps[:index] + schedule.steps[index + 1 :])


def duplicate_step(schedule: ExperimentSchedule, index: int) -> ExperimentSchedule:
    _check_index(schedule, index)
    steps = schedule.steps
    return ExperimentSchedule(steps[: index + 1] + (steps[index],) + steps[index + 1 :])


def move_step(schedule: ExperimentSchedule, index: int, delta: int) -> ExperimentSchedule:
    if delta not in (-1, 1):
        raise ValueError("delta must be -1 or +1")
    _check_index(schedule, index)
    target = index + delta
    _check_index(schedule, target)
    steps = list(schedule.steps)
    steps[index], steps[target] = steps[target], steps[index]
    return ExperimentSchedule(tuple(steps))


def set_duration(schedule: ExperimentSchedule, index: int, duration_s: float) -> ExperimentSchedule:
    """Store the duration exactly as given (D-12)."""
    _check_index(schedule, index)
    old = schedule.steps[index]
    new = ScheduleStep(duration_s, old.perturbations)
    return ExperimentSchedule(schedule.steps[:index] + (new,) + schedule.steps[index + 1 :])


def set_profile(
    schedule: ExperimentSchedule, index: int, variable: str, profile: str | None
) -> ExperimentSchedule:
    """Change one variable's profile only; no library check (D-14)."""
    _check_index(schedule, index)
    old = schedule.steps[index]
    perturbations = dict(old.perturbations)
    perturbations[variable] = profile
    new = ScheduleStep(old.duration_s, perturbations)
    return ExperimentSchedule(schedule.steps[:index] + (new,) + schedule.steps[index + 1 :])


def total_duration_s(schedule: ExperimentSchedule) -> float:
    """Sum of durations that are finite real numbers (bool excluded)."""
    total = 0.0
    for step in schedule.steps:
        d = step.duration_s
        if isinstance(d, (int, float)) and not isinstance(d, bool) and math.isfinite(d):
            total += d
    return total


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

    def add_step(self, metadata: LibraryMetadata) -> int:
        if self._locked:
            raise ScheduleLockedError()
        if metadata is None:
            raise ValueError("a valid library is required to add a step")
        self._apply(lambda s: add_step(s, new_step(metadata)))
        return len(self._schedule.steps) - 1

    def delete_step(self, index: int) -> None:
        self._apply(lambda s: delete_step(s, index))

    def duplicate_step(self, index: int) -> int:
        self._apply(lambda s: duplicate_step(s, index))
        return index + 1

    def move_step(self, index: int, delta: int) -> int:
        self._apply(lambda s: move_step(s, index, delta))
        return index + delta

    def set_duration(self, index: int, duration_s: float) -> None:
        self._apply(lambda s: set_duration(s, index, duration_s))

    def set_profile(self, index: int, variable: str, profile: str | None) -> None:
        self._apply(lambda s: set_profile(s, index, variable, profile))


ISSUE_NO_LIBRARY = "no_library"
ISSUE_NO_STEPS = "no_steps"
ISSUE_BAD_DURATION = "bad_duration"
ISSUE_NON_INTEGRAL_DURATION = "non_integral_duration"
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

    def format_line(self) -> str:
        if self.step is None:
            return f"Schedule: {self.message}"
        if self.variable is None:
            return f"Step {self.step}: {self.message}"
        return f"Step {self.step} / {self.variable}: {self.message}"


def _duration_issue(d: object, rate: float, n: int) -> ScheduleIssue | None:
    if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d):
        return ScheduleIssue(ISSUE_BAD_DURATION, "duration must be a finite number", step=n)
    if d <= 0:
        return ScheduleIssue(ISSUE_BAD_DURATION, "duration must be greater than 0 s", step=n)
    product = d * rate
    message = f"{format_duration(d)} is not a whole number of samples at {format_rate(rate)}"
    if not math.isfinite(product):
        return ScheduleIssue(ISSUE_NON_INTEGRAL_DURATION, message, step=n)
    count = round(product)
    if count < 1 or abs(product - count) > SAMPLE_COUNT_REL_TOL * max(1.0, product):
        return ScheduleIssue(ISSUE_NON_INTEGRAL_DURATION, message, step=n)
    return None


def validate_schedule(
    schedule: ExperimentSchedule, metadata: LibraryMetadata | None
) -> tuple[ScheduleIssue, ...]:
    """Collect every issue; never mutates or repairs the schedule."""
    if metadata is None:
        return (ScheduleIssue(ISSUE_NO_LIBRARY, "no valid library is loaded"),)
    if not schedule.steps:
        return (ScheduleIssue(ISSUE_NO_STEPS, "add at least one step"),)
    issues: list[ScheduleIssue] = []
    known = {v.name for v in metadata.variables}
    for n, step in enumerate(schedule.steps, start=1):
        issue = _duration_issue(step.duration_s, metadata.sample_rate_hz, n)
        if issue is not None:
            issues.append(issue)
        for var in metadata.variables:
            if var.name not in step.perturbations:
                issues.append(
                    ScheduleIssue(
                        ISSUE_MISSING_VARIABLE, "choose None or a profile", n, var.name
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
                    )
                )
        for key in step.perturbations:
            if key not in known:
                issues.append(
                    ScheduleIssue(
                        ISSUE_UNKNOWN_VARIABLE, "variable is not in the loaded library", n, key
                    )
                )
    return tuple(issues)

