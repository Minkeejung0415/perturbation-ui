"""Experiment state table and machine: the single authority for state (D-01).

Seven states and exactly sixteen legal edges. ``ExperimentStateMachine.transition``
is the only mutator; there is no start, force or set-state API, so RUNNING is
reachable only from ARMED (D-03, STATE-04). Qt-free.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum
from types import MappingProxyType


class ExperimentState(str, Enum):
    """Experiment state; compares equal to its plain-string name."""

    IDLE = "IDLE"
    READY = "READY"
    ARMED = "ARMED"
    RUNNING = "RUNNING"
    COMPLETE = "COMPLETE"
    ABORTED = "ABORTED"
    ERROR = "ERROR"

    def __str__(self) -> str:
        return self.value


_S = ExperimentState

TRANSITIONS: Mapping[ExperimentState, frozenset[ExperimentState]] = MappingProxyType(
    {
        _S.IDLE: frozenset({_S.READY}),
        _S.READY: frozenset({_S.IDLE, _S.ARMED}),
        _S.ARMED: frozenset({_S.READY, _S.RUNNING, _S.ABORTED, _S.ERROR}),
        _S.RUNNING: frozenset({_S.COMPLETE, _S.ABORTED, _S.ERROR}),
        _S.COMPLETE: frozenset({_S.IDLE, _S.READY}),
        _S.ABORTED: frozenset({_S.IDLE, _S.READY}),
        _S.ERROR: frozenset({_S.IDLE, _S.READY}),
    }
)

ACTIVE_STATES = frozenset({_S.ARMED, _S.RUNNING})
LATCHED_STATES = frozenset({_S.ABORTED, _S.ERROR})


class IllegalTransitionError(RuntimeError):
    """Raised when a transition is not in TRANSITIONS; the state is left unchanged."""

    def __init__(self, src: ExperimentState, dst: ExperimentState) -> None:
        super().__init__(f"{src} -> {dst} is not allowed")
        self.src = src
        self.dst = dst


class ExperimentStateMachine:
    """Holds the current state; every change is validated against TRANSITIONS."""

    def __init__(self) -> None:
        self._state = ExperimentState.IDLE

    @property
    def state(self) -> ExperimentState:
        return self._state

    def can(self, target: ExperimentState) -> bool:
        return target in TRANSITIONS[self._state]

    def transition(self, target: ExperimentState) -> ExperimentState:
        if not self.can(target):
            raise IllegalTransitionError(self._state, target)
        self._state = target
        return target
