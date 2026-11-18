"""Run DTOs crossing the backend boundary: arm results, controls, progress (D-04, D-07).

``compute_run_controls`` is the single authority for which run controls are
enabled in each state; widgets read it and never decide legality themselves
(D-04). Qt-free.
"""

from __future__ import annotations

from dataclasses import dataclass

from perturbation_ui.backend.experiment.state import (
    ACTIVE_STATES,
    LATCHED_STATES,
    ExperimentState,
)
from perturbation_ui.backend.schedule import ScheduleIssue

ARM_REFUSED_STATE = "state"
ARM_REFUSED_NO_LIBRARY = "no_library"
ARM_REFUSED_NO_TRIALS = "no_trials"
ARM_REFUSED_BAD_INDEX = "bad_index"
ARM_REFUSED_ALL_COMPLETE = "all_complete"

_ARMABLE_STATES = frozenset({ExperimentState.READY, ExperimentState.COMPLETE})


@dataclass(frozen=True)
class ArmResult:
    """ok is True only when issues is empty and reason is None."""

    ok: bool
    issues: tuple[ScheduleIssue, ...]
    reason: str | None
    trial_index: int | None = None


@dataclass(frozen=True)
class RunControls:
    can_arm: bool
    can_disarm: bool
    can_abort: bool
    can_acknowledge: bool
    can_reset_session: bool
    schedule_locked: bool
    can_change_library: bool
    timer_needed: bool


@dataclass(frozen=True)
class RunProgress:
    state: ExperimentState
    trial_index: int | None
    trial_count: int | None
    step_index: int | None
    step_count: int | None
    elapsed_s: float
    trial_duration_s: float
    rest_s: float | None
    rest_remaining_s: float | None
    samples_played: int
    sample_count: int
    library_reset_notice: bool
    startup_remaining_s: float = 0.0


def compute_run_controls(
    state: ExperimentState, *, library_present: bool, has_attempts: bool
) -> RunControls:
    active = state in ACTIVE_STATES
    armable = state in _ARMABLE_STATES
    return RunControls(
        can_arm=armable and library_present,
        can_disarm=state is ExperimentState.ARMED,
        can_abort=active,
        can_acknowledge=state in LATCHED_STATES,
        can_reset_session=armable and has_attempts,
        schedule_locked=active,
        can_change_library=not active,
        timer_needed=active,
    )
