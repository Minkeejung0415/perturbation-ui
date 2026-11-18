"""Phase 4 schedule compiler: the prepared perturbation buffer.

Turns a validated ExperimentSchedule plus a LoadedLibrary into one immutable
ExecutionPlan (CLAUDE.md architecture: last object before the real-time
boundary). Qt-free and free of file I/O (D-11): all waveform data comes from
the in-memory library. The compile unit is the Trial (D-01); rest is never
compiled into samples (D-03); invalid schedules are rejected, never repaired
(D-08). Trial and step indices are 1-based, matching ScheduleIssue.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.models import LibraryMetadata, LoadedLibrary
from perturbation_ui.backend.schedule import (
    ExperimentSchedule,
    ScheduleIssue,
    Trial,
    validate_schedule,
)


ISSUE_ZERO_OUTSIDE_LIMITS = "zero_outside_limits"
ISSUE_LIBRARY_INCONSISTENT = "library_inconsistent"
ISSUE_PLAN_TOO_LARGE = "plan_too_large"


@dataclass(frozen=True, eq=False)
class CompiledStep:
    """One step's [start, end) sample range and variable -> profile|None map."""

    index: int
    duration_s: float
    start: int
    end: int
    profiles: Mapping[str, str | None]

    def __post_init__(self) -> None:
        object.__setattr__(self, "profiles", MappingProxyType(dict(self.profiles)))


@dataclass(frozen=True, eq=False)
class TrialPlan:
    """Per-trial common time axis and per-variable read-only sample arrays."""

    index: int
    sample_rate_hz: float
    rest_s: float
    sample_count: int
    time_s: np.ndarray
    samples: Mapping[str, np.ndarray]
    steps: tuple[CompiledStep, ...]
    synchronization: np.ndarray | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "samples", MappingProxyType(dict(self.samples)))
        object.__setattr__(self, "steps", tuple(self.steps))


@dataclass(frozen=True, eq=False)
class ExecutionPlan:
    """Immutable prepared plan with provenance (schedule and library metadata)."""

    trials: tuple[TrialPlan, ...]
    variables: tuple[str, ...]
    sample_rate_hz: float
    schedule: ExperimentSchedule
    metadata: LibraryMetadata


@dataclass(frozen=True, eq=False)
class CompileResult:
    """ok is True only when issues is empty and plan is set."""

    ok: bool
    issues: tuple[ScheduleIssue, ...]
    plan: ExecutionPlan | None


def _build_trial(
    trial: Trial,
    number: int,
    library: LoadedLibrary,
    names: tuple[str, ...],
    counts: list[int],
) -> TrialPlan:
    rate = library.metadata.sample_rate_hz
    total = sum(counts)
    buffers = {name: np.zeros(total, dtype=np.float64) for name in names}
    steps: list[CompiledStep] = []
    start = 0
    for index, (step, n) in enumerate(zip(trial.steps, counts, strict=True), start=1):
        for name in names:
            profile = step.perturbations[name]
            if profile is None:
                continue
            src = library.waveforms[(name, profile)]
            m = min(n, src.shape[0])
            buffers[name][start : start + m] = src[:m]
        steps.append(
            CompiledStep(
                index,
                step.duration_s,
                start,
                start + n,
                {name: step.perturbations[name] for name in names},
            )
        )
        start += n
    for buf in buffers.values():
        buf.setflags(write=False)
    time_s = np.arange(total, dtype=np.float64) / rate
    time_s.setflags(write=False)
    return TrialPlan(number, rate, trial.rest_s, total, time_s, buffers, tuple(steps))


def _consistency_issues(
    schedule: ExperimentSchedule,
    library: LoadedLibrary,
    names: tuple[str, ...],
) -> tuple[ScheduleIssue, ...]:
    """Every used (variable, profile) must exist as a 1-D array of sample_count."""
    expected = library.metadata.sample_count
    issues: list[ScheduleIssue] = []
    for t_no, trial in enumerate(schedule.trials, start=1):
        for s_no, step in enumerate(trial.steps, start=1):
            for name in names:
                profile = step.perturbations[name]
                if profile is None:
                    continue
                arr = library.waveforms.get((name, profile))
                if arr is None:
                    problem = f"profile {profile} has no waveform data in the library"
                elif arr.ndim != 1 or arr.shape[0] != expected:
                    problem = (
                        f"profile {profile} waveform has shape {tuple(arr.shape)}; "
                        f"expected one dimension of {expected} samples"
                    )
                else:
                    continue
                issues.append(
                    ScheduleIssue(ISSUE_LIBRARY_INCONSISTENT, problem, s_no, name, profile, t_no)
                )
    return tuple(issues)


def _plan_size_issues(
    counts_by_trial: list[list[int]], variable_count: int
) -> tuple[ScheduleIssue, ...]:
    total = sum(sum(counts) for counts in counts_by_trial)
    needed = 8 * (variable_count + 1) * total
    cap = limits.MAX_PLAN_BYTES
    if needed <= cap:
        return ()
    mb = 1024 * 1024
    message = (
        f"compiled plan needs {needed / mb:.1f} MB but the cap is {cap / mb:.1f} MB; "
        "shorten the schedule"
    )
    return (ScheduleIssue(ISSUE_PLAN_TOO_LARGE, message),)


def _zero_limit_issues(
    schedule: ExperimentSchedule,
    metadata: LibraryMetadata,
    counts_by_trial: list[list[int]],
) -> tuple[ScheduleIssue, ...]:
    """D-09: zeros (None or padding) must not fall outside declared limits."""
    issues: list[ScheduleIssue] = []
    for t_no, (trial, counts) in enumerate(zip(schedule.trials, counts_by_trial, strict=True), 1):
        for s_no, (step, n) in enumerate(zip(trial.steps, counts, strict=True), start=1):
            for var in metadata.variables:
                if var.min_value is not None and var.min_value > 0:
                    bound = f"minimum {var.min_value:g}"
                elif var.max_value is not None and var.max_value < 0:
                    bound = f"maximum {var.max_value:g}"
                else:
                    continue
                profile = step.perturbations[var.name]
                if profile is None:
                    message = f"None contributes 0, outside the declared {bound}"
                elif n > metadata.sample_count:
                    message = (
                        f"zero padding after profile {profile} ({metadata.sample_count} samples) "
                        f"is outside the declared {bound}"
                    )
                else:
                    continue
                issues.append(
                    ScheduleIssue(ISSUE_ZERO_OUTSIDE_LIMITS, message, s_no, var.name, profile, t_no)
                )
    return tuple(issues)


def compile_schedule(schedule: ExperimentSchedule, library: LoadedLibrary | None) -> CompileResult:
    """Compile a schedule; any issue at any stage yields ok=False and no plan."""
    metadata = library.metadata if library is not None else None
    issues = validate_schedule(schedule, metadata)
    if issues:
        return CompileResult(False, issues, None)
    assert library is not None and metadata is not None
    names = tuple(v.name for v in metadata.variables)
    issues = _consistency_issues(schedule, library, names)
    if issues:
        return CompileResult(False, issues, None)
    # Safe only because validate_schedule already accepted every duration.
    rate = metadata.sample_rate_hz
    counts_by_trial = [
        [round(step.duration_s * rate) for step in trial.steps] for trial in schedule.trials
    ]
    issues = _plan_size_issues(counts_by_trial, len(names))
    if issues:
        return CompileResult(False, issues, None)
    issues = _zero_limit_issues(schedule, metadata, counts_by_trial)
    if issues:
        return CompileResult(False, issues, None)
    trials = tuple(
        _build_trial(trial, number, library, names, counts)
        for number, (trial, counts) in enumerate(
            zip(schedule.trials, counts_by_trial, strict=True), start=1
        )
    )
    plan = ExecutionPlan(trials, names, metadata.sample_rate_hz, schedule, metadata)
    return CompileResult(True, (), plan)
