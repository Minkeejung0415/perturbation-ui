"""Controller-level tracer runs on the shipped sample library with a fake clock.

Covers the library gate, compile-at-arm refusals, rest countdown, auto start,
step-by-step progress and completion records (STATE-01, STATE-04, SCHED-07,
SCHED-09). Qt-free, no sleeps.
"""

from __future__ import annotations

import logging

import pytest

from perturbation_ui.backend.experiment.controller import (
    ExperimentController,
    LibraryLockedError,
)
from perturbation_ui.backend.experiment.dto import (
    ARM_REFUSED_ALL_COMPLETE,
    ARM_REFUSED_BAD_INDEX,
    ARM_REFUSED_NO_LIBRARY,
    ARM_REFUSED_NO_TRIALS,
    ARM_REFUSED_STATE,
    RunControls,
    compute_run_controls,
)
from perturbation_ui.backend.experiment.session import Outcome
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.schedule import ExperimentSchedule

S = ExperimentState


@pytest.fixture
def holder(sample_library):
    return {"library": sample_library}


@pytest.fixture
def names(sample_library):
    return [v.name for v in sample_library.metadata.variables]


@pytest.fixture
def controller(fake_clock, holder):
    ctrl = ExperimentController(fake_clock, lambda: holder["library"])
    ctrl.on_library_changed(reset_session=True)
    return ctrl


@pytest.fixture
def run(controller, fake_clock, run_until):
    """Run the armed trial to its end; returns the final state."""

    def _run():
        return run_until(controller.advance, lambda: controller.state, fake_clock)

    return _run


@pytest.fixture
def complete_trial(controller, run):
    def _complete(schedule, index=None):
        result = controller.arm_trial(schedule, index)
        assert result.ok, result
        assert run() is S.COMPLETE
        return result

    return _complete


def _recorder(controller):
    seen: list[ExperimentState] = []
    controller.add_listener(lambda: seen.append(controller.state))
    return seen


def test_library_gate_idle_ready(fake_clock, holder):
    holder["library"], library = None, holder["library"]
    ctrl = ExperimentController(fake_clock, lambda: holder["library"])
    assert ctrl.state is S.IDLE
    ctrl.on_library_changed(reset_session=True)
    assert ctrl.state is S.IDLE
    holder["library"] = library
    ctrl.on_library_changed(reset_session=True)
    assert ctrl.state is S.READY
    holder["library"] = None
    ctrl.on_library_changed(reset_session=True)
    assert ctrl.state is S.IDLE


def test_happy_path_listener_sequence(fake_clock, holder, names, schedule_factory):
    ctrl = ExperimentController(fake_clock, lambda: holder["library"])
    seen = _recorder(ctrl)
    ctrl.on_library_changed(reset_session=True)
    schedule = schedule_factory(names, step_s=0.5, rest_s=1.0, profile="C")

    result = ctrl.arm_trial(schedule)
    assert result.ok and result.issues == () and result.reason is None
    assert result.trial_index == 1
    assert ctrl.state is S.ARMED
    assert ctrl.trial_number == 1
    assert ctrl.get_run_progress().rest_remaining_s == 1.0

    fake_clock.advance(1.0)
    ctrl.advance()
    assert ctrl.state is S.RUNNING
    fake_clock.advance(0.5)
    ctrl.advance()
    assert ctrl.state is S.COMPLETE
    assert seen == [S.READY, S.ARMED, S.RUNNING, S.COMPLETE]

    (record,) = ctrl.records
    plan = record.plan
    assert record.trial_index == 1
    assert record.attempt_number == 1
    assert record.outcome is Outcome.COMPLETE
    assert record.samples_played == plan.sample_count == 50
    assert record.started_at == record.armed_at + 1.0
    assert record.ended_at == record.started_at + plan.sample_count / plan.sample_rate_hz
    assert record.ended_at == record.started_at + 0.5
    assert all(not arr.flags.writeable for arr in plan.samples.values())


@pytest.mark.parametrize("steps", [1, 50])
def test_same_pipeline_1_and_50_steps(controller, fake_clock, run_until, names, schedule_factory, steps):
    schedule = schedule_factory(names, steps=steps, step_s=0.5, rest_s=0.0, profile="A")
    assert controller.arm_trial(schedule).ok
    seen_steps: list[int] = []

    def advance_and_sample():
        controller.advance()
        progress = controller.get_run_progress()
        if progress.step_index is not None:
            assert progress.step_count == steps
            seen_steps.append(progress.step_index)

    final = run_until(advance_and_sample, lambda: controller.state, fake_clock, step_s=0.05)
    assert final is S.COMPLETE
    (record,) = controller.records
    assert record.outcome is Outcome.COMPLETE
    assert record.samples_played == steps * 50
    assert seen_steps == sorted(seen_steps)
    assert set(seen_steps) == set(range(1, steps + 1))


def test_rest_countdown_then_auto_start(controller, fake_clock, names, schedule_factory):
    t0 = fake_clock.t
    assert controller.arm_trial(schedule_factory(names, rest_s=3.0)).ok
    progress = controller.get_run_progress()
    assert progress.rest_remaining_s == 3.0
    assert progress.rest_s == 3.0
    assert progress.trial_index == 1 and progress.trial_count == 1

    fake_clock.t = t0 + 1.0
    controller.advance()
    assert controller.state is S.ARMED
    assert controller.get_run_progress().rest_remaining_s == pytest.approx(2.0)

    fake_clock.t = t0 + 2.999
    controller.advance()
    assert controller.state is S.ARMED

    fake_clock.t = t0 + 3.0
    controller.advance()
    assert controller.state is S.RUNNING
    assert controller.get_run_progress().rest_remaining_s is None


def test_rest_zero_passes_through_armed(controller, names, schedule_factory):
    seen = _recorder(controller)
    assert controller.arm_trial(schedule_factory(names, rest_s=0.0)).ok
    assert controller.state is S.ARMED
    controller.advance()
    assert controller.state is S.RUNNING
    assert seen == [S.ARMED, S.RUNNING]


def test_advance_outside_armed_running_is_noop(fake_clock, holder):
    holder["library"], library = None, holder["library"]
    ctrl = ExperimentController(fake_clock, lambda: holder["library"])
    seen = _recorder(ctrl)
    for _ in range(3):
        fake_clock.advance(10.0)
        ctrl.advance()
    assert ctrl.state is S.IDLE
    holder["library"] = library
    ctrl.on_library_changed(reset_session=True)
    for _ in range(3):
        fake_clock.advance(10.0)
        ctrl.advance()
    assert ctrl.state is S.READY
    assert seen == [S.READY]
    assert ctrl.records == ()


def test_controller_has_no_start_api(controller):
    for name in ("start", "start_trial", "set_state", "force_state"):
        assert not hasattr(controller, name)


@pytest.mark.parametrize(
    "case", ["idle", "no_library", "empty", "index0", "index3", "invalid"]
)
def test_arm_refusals_change_nothing(controller, holder, names, schedule_factory, case):
    schedule = schedule_factory(names, trials=2)
    index = None
    if case == "idle":
        holder["library"] = None
        controller.on_library_changed(reset_session=True)
        assert controller.state is S.IDLE
    elif case == "no_library":
        holder["library"] = None
    elif case == "empty":
        schedule = ExperimentSchedule()
    elif case == "index0":
        index = 0
    elif case == "index3":
        index = 3
    elif case == "invalid":
        schedule = schedule_factory(names, step_s=0.015)
    state_before = controller.state
    seen = _recorder(controller)

    result = controller.arm_trial(schedule, index)

    assert not result.ok
    expected_reason = {
        "idle": ARM_REFUSED_STATE,
        "no_library": ARM_REFUSED_NO_LIBRARY,
        "empty": ARM_REFUSED_NO_TRIALS,
        "index0": ARM_REFUSED_BAD_INDEX,
        "index3": ARM_REFUSED_BAD_INDEX,
        "invalid": None,
    }[case]
    assert result.reason == expected_reason
    if case == "invalid":
        assert result.issues
    else:
        assert result.issues == ()
    assert controller.state is state_before
    assert controller.records == ()
    assert controller.trial_number is None
    assert seen == []


def test_refused_arm_from_complete_stays_complete(controller, names, schedule_factory, complete_trial):
    complete_trial(schedule_factory(names, trials=2))
    seen = _recorder(controller)
    result = controller.arm_trial(schedule_factory(names, trials=2, step_s=0.015))
    assert not result.ok and result.issues
    assert controller.state is S.COMPLETE
    assert len(controller.records) == 1
    assert seen == []


def test_arm_from_complete_goes_armed(controller, names, schedule_factory, complete_trial):
    schedule = schedule_factory(names, trials=2)
    complete_trial(schedule)
    seen = _recorder(controller)
    result = controller.arm_trial(schedule)
    assert result.ok and result.trial_index == 2
    assert controller.state is S.ARMED
    assert controller.trial_number == 2
    assert seen == [S.ARMED]


def test_default_targets_next_incomplete_and_redo_is_new_attempt(
    controller, names, schedule_factory, complete_trial
):
    schedule = schedule_factory(names, trials=2)
    assert complete_trial(schedule).trial_index == 1
    assert complete_trial(schedule, 1).trial_index == 1
    assert [(r.trial_index, r.attempt_number) for r in controller.records] == [(1, 1), (1, 2)]
    assert complete_trial(schedule).trial_index == 2
    assert [(r.trial_index, r.attempt_number) for r in controller.records][-1] == (2, 1)


def test_all_complete_default_refused(controller, names, schedule_factory, complete_trial):
    schedule = schedule_factory(names, trials=1)
    complete_trial(schedule)
    result = controller.arm_trial(schedule)
    assert not result.ok
    assert result.reason == ARM_REFUSED_ALL_COMPLETE
    assert controller.state is S.COMPLETE
    assert controller.arm_trial(schedule, 1).ok


def test_trial_number_only_while_armed_or_running(controller, fake_clock, names, schedule_factory, run):
    assert controller.trial_number is None
    assert controller.arm_trial(schedule_factory(names, rest_s=1.0)).ok
    assert controller.trial_number == 1
    fake_clock.advance(1.0)
    controller.advance()
    assert controller.state is S.RUNNING
    assert controller.trial_number == 1
    assert run() is S.COMPLETE
    assert controller.trial_number is None
    progress = controller.get_run_progress()
    assert progress.trial_index is None and progress.step_index is None
    assert progress.samples_played == 0 and progress.sample_count == 0


@pytest.mark.parametrize("has_attempts", [False, True])
@pytest.mark.parametrize("state", list(ExperimentState), ids=lambda s: s.value)
def test_compute_run_controls_matrix(state, has_attempts):
    active = state in (S.ARMED, S.RUNNING)
    expected = RunControls(
        can_arm=state in (S.READY, S.COMPLETE),
        can_disarm=state is S.ARMED,
        can_abort=active,
        can_acknowledge=state in (S.ABORTED, S.ERROR),
        can_reset_session=state in (S.READY, S.COMPLETE) and has_attempts,
        schedule_locked=active,
        can_change_library=not active,
        timer_needed=active,
    )
    assert compute_run_controls(state, library_present=True, has_attempts=has_attempts) == expected


def test_compute_run_controls_without_library():
    for state in ExperimentState:
        controls = compute_run_controls(state, library_present=False, has_attempts=True)
        assert not controls.can_arm


def test_controller_run_controls_follow_state(controller, names, schedule_factory, complete_trial):
    controls = controller.get_run_controls()
    assert controls.can_arm and not controls.can_reset_session
    complete_trial(schedule_factory(names))
    controls = controller.get_run_controls()
    assert controls.can_arm and controls.can_reset_session


def test_library_change_resets_session_and_sets_notice(
    controller, names, schedule_factory, complete_trial
):
    schedule = schedule_factory(names, trials=2)
    complete_trial(schedule)
    assert controller.state is S.COMPLETE
    assert not controller.get_run_progress().library_reset_notice
    seen = _recorder(controller)

    controller.on_library_changed(reset_session=True)

    assert controller.state is S.READY
    assert controller.records == ()
    assert controller.get_run_progress().library_reset_notice
    assert seen == [S.READY]

    assert controller.arm_trial(schedule).ok
    assert not controller.get_run_progress().library_reset_notice


def test_library_change_without_reset_keeps_records(
    controller, holder, names, schedule_factory, complete_trial
):
    complete_trial(schedule_factory(names, trials=2))
    library = holder["library"]
    holder["library"] = None
    controller.on_library_changed(reset_session=False)
    assert controller.state is S.IDLE
    holder["library"] = library
    controller.on_library_changed(reset_session=False)
    assert controller.state is S.READY
    seen = _recorder(controller)

    controller.on_library_changed(reset_session=False)

    assert controller.state is S.READY
    assert len(controller.records) == 1
    assert not controller.get_run_progress().library_reset_notice
    assert seen == []


def test_draft_publish_while_complete_keeps_complete(
    controller, names, schedule_factory, complete_trial
):
    complete_trial(schedule_factory(names, trials=1))
    seen = _recorder(controller)

    controller.on_library_changed(reset_session=False)

    assert controller.state is S.COMPLETE
    (record,) = controller.records
    assert record.outcome is Outcome.COMPLETE
    assert not controller.get_run_progress().library_reset_notice
    assert seen == []


@pytest.mark.parametrize("target", [S.ARMED, S.RUNNING], ids=lambda s: s.value)
def test_library_change_refused_while_armed_or_running(
    controller, names, schedule_factory, target
):
    assert controller.arm_trial(schedule_factory(names, rest_s=0.0)).ok
    if target is S.RUNNING:
        controller.advance()
    assert controller.state is target
    assert not controller.library_change_allowed()
    seen = _recorder(controller)
    for reset in (True, False):
        with pytest.raises(LibraryLockedError) as info:
            controller.on_library_changed(reset_session=reset)
        assert isinstance(info.value, ValueError)
        assert "running" in str(info.value)
    with pytest.raises(LibraryLockedError):
        controller.assert_library_change_allowed()
    assert controller.state is target
    assert controller.trial_number == 1
    assert seen == []


def test_listener_error_does_not_break_state(controller, names, schedule_factory, caplog):
    def broken():
        raise RuntimeError("widget bug")

    controller.add_listener(broken)
    seen = _recorder(controller)
    with caplog.at_level(logging.ERROR):
        assert controller.arm_trial(schedule_factory(names)).ok
    assert controller.state is S.ARMED
    assert seen == [S.ARMED]
    assert "widget bug" in caplog.text


def test_unsubscribe(controller, names, schedule_factory):
    calls: list[int] = []
    unsubscribe = controller.add_listener(lambda: calls.append(1))
    unsubscribe()
    assert controller.arm_trial(schedule_factory(names)).ok
    assert calls == []
