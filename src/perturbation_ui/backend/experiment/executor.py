"""Mock schedule executor: plays one compiled TrialPlan on an injected clock.

Stand-in for the future ros2_control update loop, so it follows the real-time
rules: no wall-clock reads of its own (the clock is injected), no I/O, and per
tick nothing is allocated beyond the return values (D-16). The sample index is
derived from elapsed time, never from the number of ticks (D-16). Rest is a
countdown after arming; the trial starts by itself when it reaches zero (D-03,
D-13).
"""

from __future__ import annotations

import bisect
from collections.abc import Callable, Mapping
from enum import Enum

from perturbation_ui.backend.compiler import TrialPlan

Clock = Callable[[], float]


def samples_elapsed(elapsed_s: float, rate_hz: float, total: int) -> int:
    """Whole samples played after ``elapsed_s`` seconds, clamped to [0, total]."""
    # The epsilon guard keeps exact sample times from flooring one short:
    # 0.29 * 100 == 28.999999999999996 in binary floating point.
    return min(total, max(0, int(elapsed_s * rate_hz + 1e-9)))


class ExecutorAbort(Exception):
    """The backend ended the trial and supplied an operator-facing reason."""

    def __init__(self, reason: str):
        self.reason = reason or "RISER ended the trial"
        super().__init__(self.reason)


class TickEvent(Enum):
    NONE = "none"
    STARTED = "started"
    COMPLETED = "completed"


class ScheduleExecutor:
    """Arms one TrialPlan, counts down its rest, then plays it to the end."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._plan: TrialPlan | None = None
        self._armed_at: float | None = None
        self._started_at: float | None = None
        self._deadline = 0.0
        self._startup_deadline = 0.0
        self._step_ends: tuple[int, ...] = ()
        self._variables: tuple[str, ...] = ()

    def arm(self, plan: TrialPlan, *, startup_delay_s: float = 0.0) -> None:
        now = self._clock()
        self._plan = plan
        self._armed_at = now
        self._started_at = None
        self._startup_deadline = now + startup_delay_s
        self._deadline = self._startup_deadline + plan.rest_s
        self._step_ends = tuple(step.end for step in plan.steps)
        self._variables = tuple(plan.samples)

    def tick(self) -> TickEvent:
        plan = self._plan
        if plan is None:
            return TickEvent.NONE
        now = self._clock()
        if self._started_at is None:
            if now >= self._deadline:
                self._started_at = now
                return TickEvent.STARTED
            return TickEvent.NONE
        played = samples_elapsed(now - self._started_at, plan.sample_rate_hz, plan.sample_count)
        if played >= plan.sample_count:
            return TickEvent.COMPLETED
        return TickEvent.NONE

    @property
    def plan(self) -> TrialPlan | None:
        return self._plan

    @property
    def armed_at(self) -> float | None:
        return self._armed_at

    @property
    def started_at(self) -> float | None:
        return self._started_at

    @property
    def is_running(self) -> bool:
        return self._started_at is not None

    def rest_remaining_s(self) -> float | None:
        if self._plan is None or self._started_at is not None:
            return None
        return min(self._plan.rest_s, max(0.0, self._deadline - self._clock()))

    def startup_remaining_s(self) -> float:
        if self._plan is None or self._started_at is not None:
            return 0.0
        return max(0.0, self._startup_deadline - self._clock())

    def samples_played(self) -> int:
        plan = self._plan
        if plan is None or self._started_at is None:
            return 0
        return samples_elapsed(
            self._clock() - self._started_at, plan.sample_rate_hz, plan.sample_count
        )

    def step_index(self) -> int | None:
        """1-based step containing the current sample; the last step at or after the end."""
        if self._plan is None or self._started_at is None or not self._step_ends:
            return None
        position = bisect.bisect_right(self._step_ends, self.samples_played())
        return min(position, len(self._step_ends) - 1) + 1

    def elapsed_s(self) -> float:
        plan = self._plan
        if plan is None:
            return 0.0
        return self.samples_played() / plan.sample_rate_hz

    def completion_time(self) -> float | None:
        plan = self._plan
        if plan is None or self._started_at is None:
            return None
        return self._started_at + plan.sample_count / plan.sample_rate_hz

    def commanded_output(self) -> Mapping[str, float]:
        """Per-variable commanded value; 0.0 for every variable unless running."""
        plan = self._plan
        if plan is None or self._started_at is None or plan.sample_count == 0:
            return dict.fromkeys(self._variables, 0.0)
        index = min(self.samples_played(), plan.sample_count - 1)
        return {name: float(plan.samples[name][index]) for name in self._variables}

    def stop(self) -> int:
        """Disarm; returns samples played at the call, clamped to the trial length."""
        played = self.samples_played()
        self._plan = None
        self._armed_at = None
        self._started_at = None
        self._deadline = 0.0
        self._step_ends = ()
        return played

    def synchronization_output(self) -> float:
        """Separate mock sync channel, zero during countdown/rest or after stop."""
        plan = self._plan
        if plan is None or self._started_at is None or plan.synchronization is None:
            return 0.0
        index = self.samples_played()
        if index >= plan.sample_count:
            return 0.0
        return float(plan.synchronization[index])
