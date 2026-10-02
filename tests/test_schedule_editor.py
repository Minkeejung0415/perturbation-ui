"""ScheduleEditor lock hook tests (SCHED-06, D-15). Qt-free."""

from __future__ import annotations

import pytest

from perturbation_ui.backend.schedule import (
    ExperimentSchedule,
    ScheduleEditor,
    ScheduleLockedError,
)


def _editor_with_two(meta) -> ScheduleEditor:
    ed = ScheduleEditor()
    ed.add_step(meta)
    ed.add_step(meta)
    return ed


def test_initial():
    ed = ScheduleEditor()
    assert ed.schedule == ExperimentSchedule()
    assert ed.locked is False
    existing = ExperimentSchedule()
    assert ScheduleEditor(existing).schedule is existing


def test_replace_not_mutate(sample_metadata):
    ed = ScheduleEditor()
    s0 = ed.schedule
    assert ed.add_step(sample_metadata) == 0
    assert len(s0.steps) == 0
    assert ed.schedule is not s0
    assert len(ed.schedule.steps) == 1


def test_returns(sample_metadata):
    ed = ScheduleEditor()
    ed.add_step(sample_metadata)
    assert ed.duplicate_step(0) == 1
    assert ed.move_step(1, -1) == 0


def test_add_requires_metadata():
    ed = ScheduleEditor()
    before = ed.schedule
    with pytest.raises(ValueError):
        ed.add_step(None)  # type: ignore[arg-type]
    assert ed.schedule is before


MUTATORS = [
    lambda ed, meta: ed.add_step(meta),
    lambda ed, meta: ed.delete_step(0),
    lambda ed, meta: ed.duplicate_step(0),
    lambda ed, meta: ed.move_step(0, 1),
    lambda ed, meta: ed.set_duration(0, 1.0),
    lambda ed, meta: ed.set_profile(0, "force_x", "A"),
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
        ed.delete_step(99)


def test_unlock(sample_metadata):
    ed = ScheduleEditor()
    ed.set_locked(True)
    ed.set_locked(False)
    assert ed.add_step(sample_metadata) == 0


def test_programmer_error_leaves_schedule(sample_metadata):
    ed = _editor_with_two(sample_metadata)
    before = ed.schedule
    with pytest.raises(IndexError):
        ed.delete_step(9)
    assert ed.schedule is before
