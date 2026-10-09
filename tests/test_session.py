"""Session records: one TrialRecord per finished attempt (D-09, D-11, D-17). Qt-free."""

from __future__ import annotations

import dataclasses

import pytest

from perturbation_ui.backend.compiler import compile_schedule
from perturbation_ui.backend.experiment.session import (
    Outcome,
    Session,
    TrialRecord,
    next_incomplete_trial,
)


@pytest.fixture
def plan(sample_library, schedule_factory):
    names = [v.name for v in sample_library.metadata.variables]
    result = compile_schedule(schedule_factory(names, trials=3), sample_library)
    assert result.ok
    return result.plan


def _record(plan, trial_index, attempt, outcome=Outcome.COMPLETE):
    trial = plan.trials[trial_index - 1]
    return TrialRecord(
        trial_index=trial_index,
        attempt_number=attempt,
        plan=trial,
        armed_at=1000.0,
        started_at=1000.0,
        ended_at=1000.5,
        outcome=outcome,
        samples_played=trial.sample_count,
    )


def test_outcome_str():
    assert [o.value for o in Outcome] == ["COMPLETE", "ABORTED", "ERROR"]
    for outcome in Outcome:
        assert str(outcome) == outcome.value
        assert outcome == outcome.value


def test_record_is_frozen_and_keeps_plan_reference(plan):
    record = _record(plan, 1, 1)
    assert record.plan is plan.trials[0]
    assert record.error_reason is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.outcome = Outcome.ERROR  # type: ignore[misc]


def test_attempt_numbers_per_trial(plan):
    session = Session()
    assert session.next_attempt_number(1) == 1
    session.add(_record(plan, 1, session.next_attempt_number(1), Outcome.ABORTED))
    assert session.next_attempt_number(1) == 2
    session.add(_record(plan, 1, session.next_attempt_number(1)))
    assert session.next_attempt_number(2) == 1
    session.add(_record(plan, 2, session.next_attempt_number(2)))
    assert [r.attempt_number for r in session.attempts_for(1)] == [1, 2]
    assert [r.attempt_number for r in session.attempts_for(2)] == [1]
    assert session.attempts_for(3) == ()


def test_next_incomplete_trial(plan):
    assert next_incomplete_trial((), 3) == 1
    records = [_record(plan, 1, 1, Outcome.ABORTED), _record(plan, 2, 1, Outcome.ERROR)]
    assert next_incomplete_trial(records, 3) == 1
    records.append(_record(plan, 1, 2))
    assert next_incomplete_trial(records, 3) == 2
    records.append(_record(plan, 2, 2))
    records.append(_record(plan, 3, 1))
    assert next_incomplete_trial(records, 3) is None
    assert next_incomplete_trial(records, 4) == 4
    assert next_incomplete_trial((), 0) is None


def test_records_tuple_and_reset(plan):
    session = Session()
    assert session.records == ()
    assert not session.has_attempts
    first, second = _record(plan, 2, 1), _record(plan, 1, 1, Outcome.ABORTED)
    session.add(first)
    session.add(second)
    records = session.records
    assert isinstance(records, tuple)
    assert records == (first, second)
    assert session.has_attempts
    session.reset()
    assert session.records == ()
    assert not session.has_attempts
    assert records == (first, second)
