"""ScheduleEditor lock hook and trial-indexed edits (SCHED-06, SCHED-08, D-15, D-21, D-24).

Qt-free. Every edit goes through the one lock choke point, including add_trial.
"""

from __future__ import annotations

import pytest

from perturbation_ui.backend.schedule import (
    ExperimentSchedule,
    ScheduleEditor,
    ScheduleLockedError,
    Trial,
)


def _editor_with_two(meta) -> ScheduleEditor:
    ed = ScheduleEditor()
    ed.add_trial()
    ed.add_step(0, meta)
    ed.add_step(0, meta)
    return ed


def test_initial():
    ed = ScheduleEditor()
    assert ed.schedule == ExperimentSchedule()
    assert ed.schedule.trials == ()
    assert ed.locked is False
    existing = ExperimentSchedule()
    assert ScheduleEditor(existing).schedule is existing


def test_add_trial_returns_index():
    ed = ScheduleEditor()
    s0 = ed.schedule
    assert ed.add_trial() == 0
    assert ed.add_trial() == 1
    assert len(s0.trials) == 0
    assert ed.schedule is not s0
    assert ed.schedule.trials == (Trial(), Trial())


def test_replace_not_mutate(sample_metadata):
    ed = ScheduleEditor()
    ed.add_trial()
    s0 = ed.schedule
    assert ed.add_step(0, sample_metadata) == 0
    assert len(s0.trials[0].steps) == 0
    assert ed.schedule is not s0
    assert len(ed.schedule.trials[0].steps) == 1


def test_add_step_touches_only_its_trial(sample_metadata):
    ed = ScheduleEditor()
    ed.add_trial()
    ed.add_trial()
    first = ed.schedule.trials[0]
    assert ed.add_step(1, sample_metadata) == 0
    assert ed.schedule.trials[0] is first
    assert len(ed.schedule.trials[1].steps) == 1


def test_returns(sample_metadata):
    ed = ScheduleEditor()
    ed.add_trial()
    ed.add_step(0, sample_metadata)
    assert ed.duplicate_step(0, 0) == 1
    assert ed.move_step(0, 1, -1) == 0


def test_step_ops_target_the_given_trial(sample_metadata):
    ed = ScheduleEditor()
    ed.add_trial()
    ed.add_trial()
    ed.add_step(1, sample_metadata)
    ed.set_duration(1, 0, 4.0)
    ed.set_profile(1, 0, "force_x", "A")
    assert ed.schedule.trials[0].steps == ()
    step = ed.schedule.trials[1].steps[0]
    assert step.duration_s == 4.0
    assert step.perturbations["force_x"] == "A"
    ed.delete_step(1, 0)
    assert ed.schedule.trials[1].steps == ()


def test_bad_trial_index_is_index_error(sample_metadata):
    ed = _editor_with_two(sample_metadata)
    before = ed.schedule
    for call in (
        lambda: ed.add_step(3, sample_metadata),
        lambda: ed.delete_step(-1, 0),
        lambda: ed.duplicate_step(1, 0),
        lambda: ed.move_step(5, 0, 1),
        lambda: ed.set_duration(2, 0, 1.0),
        lambda: ed.set_profile(9, 0, "force_x", "A"),
    ):
        with pytest.raises(IndexError):
            call()
    assert ed.schedule is before


def test_add_requires_metadata():
    ed = ScheduleEditor()
    ed.add_trial()
    before = ed.schedule
    with pytest.raises(ValueError):
        ed.add_step(0, None)  # type: ignore[arg-type]
    assert ed.schedule is before


MUTATORS = [
    lambda ed, meta: ed.add_trial(),
    lambda ed, meta: ed.add_step(0, meta),
    lambda ed, meta: ed.delete_step(0, 0),
    lambda ed, meta: ed.duplicate_step(0, 0),
    lambda ed, meta: ed.move_step(0, 0, 1),
    lambda ed, meta: ed.set_duration(0, 0, 1.0),
    lambda ed, meta: ed.set_profile(0, 0, "force_x", "A"),
]


@pytest.mark.parametrize("call", MUTATORS)
def test_locked_blocks_every_mutator(call, sample_metadata):
    ed = _editor_with_two(sample_metadata)
    ed.set_locked(True)
    before = ed.schedule
    assert ed.locked is True
    with pytest.raises(ScheduleLockedError):
        call(ed, sample_metadata)
    assert ed.schedule is before
    assert issubclass(ScheduleLockedError, RuntimeError)


def test_locked_checked_before_index(sample_metadata):
    ed = _editor_with_two(sample_metadata)
    ed.set_locked(True)
    with pytest.raises(ScheduleLockedError):
        ed.delete_step(0, 99)
    with pytest.raises(ScheduleLockedError):
        ed.delete_step(99, 0)


def test_unlock(sample_metadata):
    ed = ScheduleEditor()
    ed.set_locked(True)
    ed.set_locked(False)
    assert ed.add_trial() == 0
    assert ed.add_step(0, sample_metadata) == 0


def test_programmer_error_leaves_schedule(sample_metadata):
    ed = _editor_with_two(sample_metadata)
    before = ed.schedule
    with pytest.raises(IndexError):
        ed.delete_step(0, 9)
    assert ed.schedule is before


# -- D-23, D-24 trial operations through the lock choke point


def _two_trials(meta) -> ScheduleEditor:
    ed = _editor_with_two(meta)
    ed.add_trial()
    ed.add_step(1, meta)
    return ed


def test_trial_ops_return_values(sample_metadata):
    ed = _two_trials(sample_metadata)
    first = ed.schedule.trials[0]
    assert ed.duplicate_trial(0) == 1
    assert len(ed.schedule.trials) == 3 and ed.schedule.trials[1] == first
    assert ed.move_trial(1, -1) == 0
    ed.delete_trial(0)
    assert len(ed.schedule.trials) == 2
    ed.set_rest(0, 5.0)
    assert ed.schedule.trials[0].rest_s == 5.0


def test_trial_ops_bad_index(sample_metadata):
    ed = _two_trials(sample_metadata)
    for call in (
        lambda: ed.delete_trial(5),
        lambda: ed.duplicate_trial(5),
        lambda: ed.move_trial(0, -1),
        lambda: ed.set_rest(5, 1.0),
    ):
        with pytest.raises(IndexError):
            call()


def test_trial_ops_locked(sample_metadata):
    ed = _two_trials(sample_metadata)
    ed.set_locked(True)
    s0 = ed.schedule
    for call in (
        lambda: ed.delete_trial(0),
        lambda: ed.duplicate_trial(0),
        lambda: ed.move_trial(0, 1),
        lambda: ed.set_rest(0, 3.0),
        lambda: ed.delete_trial(9),
    ):
        with pytest.raises(ScheduleLockedError):
            call()
        assert ed.schedule is s0
