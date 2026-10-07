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

from perturbation_ui.backend.library.models import LibraryMetadata, LoadedLibrary
from perturbation_ui.backend.schedule import (
    ExperimentSchedule,
    ScheduleIssue,
    Trial,
    validate_schedule,
)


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
) -> TrialPlan:
    rate = library.metadata.sample_rate_hz
    # Safe only because validate_schedule already accepted every duration.
    counts = [round(step.duration_s * rate) for step in trial.steps]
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


def compile_schedule(schedule: ExperimentSchedule, library: LoadedLibrary | None) -> CompileResult:
    """Compile a schedule; any validation issue yields ok=False and no plan."""
    metadata = library.metadata if library is not None else None
    issues = validate_schedule(schedule, metadata)
    if issues:
        return CompileResult(False, issues, None)
    assert library is not None and metadata is not None
    names = tuple(v.name for v in metadata.variables)
    trials = tuple(
        _build_trial(trial, number, library, names)
        for number, trial in enumerate(schedule.trials, start=1)
    )
    plan = ExecutionPlan(trials, names, metadata.sample_rate_hz, schedule, metadata)
    return CompileResult(True, (), plan)
