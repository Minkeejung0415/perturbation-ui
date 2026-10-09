"""Experiment state table and machine (STATE-01, D-01). Qt-free."""

from __future__ import annotations

import itertools

import pytest

from perturbation_ui.backend.experiment.state import (
    ACTIVE_STATES,
    LATCHED_STATES,
    TRANSITIONS,
    ExperimentState,
    ExperimentStateMachine,
    IllegalTransitionError,
)

S = ExperimentState

# Independent copy of the 16 legal edges; the module table must match it exactly.
EXPECTED = {
    (S.IDLE, S.READY),
    (S.READY, S.IDLE),
    (S.READY, S.ARMED),
    (S.ARMED, S.READY),
    (S.ARMED, S.RUNNING),
    (S.ARMED, S.ABORTED),
    (S.ARMED, S.ERROR),
    (S.RUNNING, S.COMPLETE),
    (S.RUNNING, S.ABORTED),
    (S.RUNNING, S.ERROR),
    (S.COMPLETE, S.IDLE),
    (S.COMPLETE, S.READY),
    (S.ABORTED, S.IDLE),
    (S.ABORTED, S.READY),
    (S.ERROR, S.IDLE),
    (S.ERROR, S.READY),
}

# Shortest legal path from IDLE to each state, used to put a machine in `src`.
PATH_TO = {
    S.IDLE: (),
    S.READY: (S.READY,),
    S.ARMED: (S.READY, S.ARMED),
    S.RUNNING: (S.READY, S.ARMED, S.RUNNING),
    S.COMPLETE: (S.READY, S.ARMED, S.RUNNING, S.COMPLETE),
    S.ABORTED: (S.READY, S.ARMED, S.ABORTED),
    S.ERROR: (S.READY, S.ARMED, S.ERROR),
}


def _machine_in(state: ExperimentState) -> ExperimentStateMachine:
    machine = ExperimentStateMachine()
    for step in PATH_TO[state]:
        machine.transition(step)
    assert machine.state is state
    return machine


def test_members_and_values():
    names = ["IDLE", "READY", "ARMED", "RUNNING", "COMPLETE", "ABORTED", "ERROR"]
    assert [s.name for s in ExperimentState] == names
    for s in ExperimentState:
        assert s.value == s.name
        assert str(s) == s.value
        assert f"{s}" == s.value
        assert s == s.value
    assert ExperimentState("ARMED") is ExperimentState.ARMED


@pytest.mark.parametrize(
    ("src", "dst"),
    list(itertools.product(ExperimentState, ExperimentState)),
    ids=lambda s: s.value,
)
def test_edge(src, dst):
    machine = _machine_in(src)
    if (src, dst) in EXPECTED:
        assert machine.can(dst)
        assert machine.transition(dst) is dst
        assert machine.state is dst
    else:
        assert not machine.can(dst)
        with pytest.raises(IllegalTransitionError):
            machine.transition(dst)
        assert machine.state is src


def test_exactly_sixteen_edges():
    assert sum(len(TRANSITIONS[s]) for s in ExperimentState) == 16
    assert {(src, dst) for src, dsts in TRANSITIONS.items() for dst in dsts} == EXPECTED


def test_table_is_immutable():
    with pytest.raises(TypeError):
        TRANSITIONS[S.IDLE] = frozenset({S.RUNNING})  # type: ignore[index]


def test_machine_starts_idle():
    assert ExperimentStateMachine().state is S.IDLE


def test_state_has_no_setter():
    machine = ExperimentStateMachine()
    with pytest.raises(AttributeError):
        machine.state = S.RUNNING  # type: ignore[misc]
    assert machine.state is S.IDLE


def test_no_start_api():
    machine = ExperimentStateMachine()
    for name in ("start", "set_state", "force"):
        assert not hasattr(machine, name)


def test_illegal_message_names_both_states():
    machine = ExperimentStateMachine()
    with pytest.raises(IllegalTransitionError, match="IDLE -> RUNNING"):
        machine.transition(S.RUNNING)


def test_active_and_latched_sets():
    assert ACTIVE_STATES == frozenset({S.ARMED, S.RUNNING})
    assert LATCHED_STATES == frozenset({S.ABORTED, S.ERROR})
