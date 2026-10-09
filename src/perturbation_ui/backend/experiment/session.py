"""Session records: one TrialRecord per finished attempt (D-09, D-11, D-17).

A record keeps a reference to the compiled TrialPlan it ran, so later schedule
edits never change what was recorded. Records live in memory only (no I/O).
Qt-free.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from perturbation_ui.backend.compiler import TrialPlan


class Outcome(str, Enum):
    COMPLETE = "COMPLETE"
    ABORTED = "ABORTED"
    ERROR = "ERROR"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, eq=False)
class TrialRecord:
    """One finished attempt of one trial; trial_index and attempt_number are 1-based."""

    trial_index: int
    attempt_number: int
    plan: TrialPlan
    armed_at: float
    started_at: float | None
    ended_at: float
    outcome: Outcome
    samples_played: int
    error_reason: str | None = None


def next_incomplete_trial(records: Iterable[TrialRecord], trial_count: int) -> int | None:
    """First 1-based trial without a COMPLETE record; None when all are complete."""
    completed = {r.trial_index for r in records if r.outcome is Outcome.COMPLETE}
    for index in range(1, trial_count + 1):
        if index not in completed:
            return index
    return None


class Session:
    """Ordered in-memory list of TrialRecords for the current library."""

    def __init__(self) -> None:
        self._records: list[TrialRecord] = []

    def add(self, record: TrialRecord) -> None:
        self._records.append(record)

    @property
    def records(self) -> tuple[TrialRecord, ...]:
        return tuple(self._records)

    def attempts_for(self, trial_index: int) -> tuple[TrialRecord, ...]:
        return tuple(r for r in self._records if r.trial_index == trial_index)

    def next_attempt_number(self, trial_index: int) -> int:
        return len(self.attempts_for(trial_index)) + 1

    @property
    def has_attempts(self) -> bool:
        return bool(self._records)

    def reset(self) -> None:
        self._records.clear()
