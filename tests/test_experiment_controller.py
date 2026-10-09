"""Safe stopping on the experiment controller and MockBackend (05-04).

Disarm (D-05), ABORT at every point of an armed or running trial (D-12, D-13,
STATE-06), run-time ERROR from a fault, an executor exception or a plan/library
mismatch (D-14, D-18), the ABORTED/ERROR latch and Acknowledge (D-15, D-20,
STATE-03) and Reset Session (D-11, D-22). Qt-free, fake clock, no sleeps.

The trial used throughout runs at 100 Hz: two steps of 0.5 s and 1.0 s
(150 samples) after a 2.0 s rest.
"""

from __future__ import annotations

import pytest

from perturbation_ui.backend.experiment.controller import ExperimentController
from perturbation_ui.backend.experiment.dto import ARM_REFUSED_STATE
from perturbation_ui.backend.experiment.session import Outcome
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.schedule import ExperimentSchedule, ScheduleStep, Trial

S = ExperimentState
REST_S = 2.0
SAMPLE_COUNT = 150


@pytest.fixture
def holder(sample_library):
    return {"library": sample_library}


@pytest.fixture
def names(sample_library):
    return [v.name for v in sample_library.metadata.variables]


@pytest.fixture
def make_schedule(names):
    def make(trials=1):
        perturbations = dict.fromkeys(names)
        perturbations[names[0]] = "C"
        steps = (ScheduleStep(0.5, perturbations), ScheduleStep(1.0, perturbations))
        return ExperimentSchedule(tuple(Trial(steps, REST_S) for _ in range(trials)))

    return make


@pytest.fixture
def schedule(make_schedule):
    return make_schedule()


@pytest.fixture
def controller(fake_clock, holder):
    ctrl = ExperimentController(fake_clock, lambda: holder["library"])
    ctrl.on_library_changed(reset_session=True)
    return ctrl


@pytest.fixture
def drive(controller, holder, fake_clock, schedule, run_until):
    """Bring the controller to ``target`` with the two-step schedule."""

    def _drive(target, *, attempts=False):
        if attempts:
            assert controller.arm_trial(schedule, 1).ok
            assert run_until(controller.advance, lambda: controller.state, fake_clock) is S.COMPLETE
        if target is S.IDLE:
            holder["library"] = None
            controller.on_library_changed(reset_session=True)
        elif target is S.READY:
            if controller.state is S.COMPLETE:
                assert controller.arm_trial(schedule, 1).ok
                assert controller.abort()
                assert controller.acknowledge()
        elif target is S.COMPLETE:
            if controller.state is not S.COMPLETE:
                assert controller.arm_trial(schedule, 1).ok
                assert run_until(controller.advance, lambda: controller.state, fake_clock) is S.COMPLETE
        else:
            assert controller.arm_trial(schedule, 1).ok
            if target is S.RUNNING:
                fake_clock.advance(REST_S)
                controller.advance()
            elif target is S.ABORTED:
                assert controller.abort()
            elif target is S.ERROR:
                assert controller.fault("simulated fault")
        assert controller.state is target
        return controller

    return _drive


def _recorder(controller):
    seen: list[ExperimentState] = []
    controller.add_listener(lambda: seen.append(controller.state))
    return seen


def _assert_stopped(controller, fake_clock, outcome, *, samples, started_at, armed_at):
    (record,) = controller.records
    assert record.outcome is outcome
    assert record.trial_index == 1 and record.attempt_number == 1
    assert record.samples_played == samples
    assert record.started_at == started_at
    assert record.armed_at == armed_at
    assert record.ended_at == fake_clock()
    assert all(value == 0.0 for value in controller.commanded_output().values())
    assert controller.trial_number is None
    seen = _recorder(controller)
    fake_clock.advance(5.0)
    controller.advance()
    assert controller.state is outcome_state(outcome)
    assert len(controller.records) == 1
    assert seen == []
    return record


def outcome_state(outcome):
    return {Outcome.ABORTED: S.ABORTED, Outcome.ERROR: S.ERROR, Outcome.COMPLETE: S.COMPLETE}[outcome]


# --- Disarm (D-05) -----------------------------------------------------------


def test_disarm_returns_to_ready_without_record(controller, fake_clock, schedule, run_until):
    assert controller.arm_trial(schedule).ok
    seen = _recorder(controller)
    assert controller.disarm() is True
    assert controller.state is S.READY
    assert controller.records == ()
    assert controller.trial_number is None
    assert all(value == 0.0 for value in controller.commanded_output().values())
    assert seen == [S.READY]

    assert controller.arm_trial(schedule).ok
    assert run_until(controller.advance, lambda: controller.state, fake_clock) is S.COMPLETE
    (record,) = controller.records
    assert record.attempt_number == 1


@pytest.mark.parametrize("state", [S.IDLE, S.READY, S.RUNNING, S.COMPLETE], ids=lambda s: s.value)
def test_disarm_illegal_elsewhere(controller, drive, state):
    drive(state)
    records = controller.records
    seen = _recorder(controller)
    assert controller.disarm() is False
    assert controller.state is state
    assert controller.records == records
    assert seen == []


# --- ABORT at every point (D-12, D-13, STATE-06) -----------------------------


def test_abort_during_rest(controller, fake_clock, schedule):
    t0 = fake_clock.t
    assert controller.arm_trial(schedule).ok
    fake_clock.t = t0 + 1.0
    controller.advance()
    assert controller.state is S.ARMED
    seen = _recorder(controller)

    assert controller.abort() is True

    assert controller.state is S.ABORTED
    assert seen == [S.ABORTED]
    _assert_stopped(controller, fake_clock, Outcome.ABORTED, samples=0, started_at=None, armed_at=t0)


def test_abort_at_first_sample(controller, fake_clock, schedule):
    t0 = fake_clock.t
    assert controller.arm_trial(schedule).ok
    fake_clock.t = t0 + REST_S
    controller.advance()
    assert controller.state is S.RUNNING

    assert controller.abort() is True

    assert controller.state is S.ABORTED
    _assert_stopped(
        controller, fake_clock, Outcome.ABORTED, samples=0, started_at=t0 + REST_S, armed_at=t0
    )


def test_abort_mid_step(controller, fake_clock, schedule):
    t0 = fake_clock.t
    assert controller.arm_trial(schedule).ok
    fake_clock.t = t0 + REST_S
    controller.advance()
    fake_clock.t = t0 + 2.73
    controller.advance()
    progress = controller.get_run_progress()
    assert progress.state is S.RUNNING
    assert progress.step_index == 2
    assert progress.samples_played == 73

    assert controller.abort() is True

    assert controller.state is S.ABORTED
    _assert_stopped(
        controller, fake_clock, Outcome.ABORTED, samples=73, started_at=t0 + REST_S, armed_at=t0
    )


def test_abort_at_last_sample(controller, fake_clock, schedule):
    t0 = fake_clock.t
    assert controller.arm_trial(schedule).ok
    fake_clock.t = t0 + REST_S
    controller.advance()
    fake_clock.t = t0 + 3.49
    controller.advance()
    assert controller.state is S.RUNNING

    assert controller.abort() is True

    assert controller.state is S.ABORTED
    _assert_stopped(
        controller, fake_clock, Outcome.ABORTED, samples=149, started_at=t0 + REST_S, armed_at=t0
    )


def test_abort_after_end_without_tick_wins(controller, fake_clock, schedule):
    t0 = fake_clock.t
    assert controller.arm_trial(schedule).ok
    fake_clock.t = t0 + REST_S
    controller.advance()
    assert controller.state is S.RUNNING
    fake_clock.t = t0 + 10.0

    assert controller.abort() is True

    assert controller.state is S.ABORTED
    record = _assert_stopped(
        controller,
        fake_clock,
        Outcome.ABORTED,
        samples=SAMPLE_COUNT,
        started_at=t0 + REST_S,
        armed_at=t0,
    )
    assert record.outcome is not Outcome.COMPLETE


@pytest.mark.parametrize(
    "state", [S.IDLE, S.READY, S.COMPLETE, S.ABORTED, S.ERROR], ids=lambda s: s.value
)
def test_abort_illegal_elsewhere(controller, drive, state):
    drive(state)
    records = controller.records
    seen = _recorder(controller)
    assert controller.abort() is False
    assert controller.state is state
    assert controller.records == records
    assert seen == []


def test_abort_ends_current_trial_only(controller, make_schedule):
    schedule = make_schedule(trials=2)
    result = controller.arm_trial(schedule)
    assert result.ok and result.trial_index == 1
    assert controller.abort()
    assert controller.acknowledge()
    assert controller.state is S.READY

    assert controller.session.attempts_for(2) == ()
    (record,) = controller.session.attempts_for(1)
    assert record.outcome is Outcome.ABORTED

    result = controller.arm_trial(schedule)
    assert result.ok and result.trial_index == 1
    assert controller.session.attempts_for(2) == ()


# --- Latch and Acknowledge (D-15, D-20, STATE-03) ----------------------------


@pytest.mark.parametrize("state", [S.ABORTED, S.ERROR], ids=lambda s: s.value)
def test_latched_states_refuse_arm_and_reset(controller, drive, schedule, state):
    drive(state)
    records = controller.records
    seen = _recorder(controller)
    result = controller.arm_trial(schedule)
    assert not result.ok and result.reason == ARM_REFUSED_STATE
    assert controller.reset_session() is False
    assert controller.state is state
    assert controller.records == records
    assert seen == []


@pytest.mark.parametrize("state", [S.ABORTED, S.ERROR], ids=lambda s: s.value)
def test_acknowledge_to_ready_with_library(controller, drive, state):
    drive(state)
    seen = _recorder(controller)
    assert controller.acknowledge() is True
    assert controller.state is S.READY
    assert len(controller.records) == 1
    assert seen == [S.READY]


def test_acknowledge_to_idle_without_library(controller, holder, drive):
    drive(S.ABORTED)
    holder["library"] = None
    controller.on_library_changed(reset_session=True)
    assert controller.state is S.ABORTED
    assert controller.records == ()

    assert controller.acknowledge() is True
    assert controller.state is S.IDLE


@pytest.mark.parametrize(
    "state", [S.IDLE, S.READY, S.ARMED, S.RUNNING, S.COMPLETE], ids=lambda s: s.value
)
def test_acknowledge_illegal_elsewhere(controller, drive, state):
    drive(state)
    records = controller.records
    seen = _recorder(controller)
    assert controller.acknowledge() is False
    assert controller.state is state
    assert controller.records == records
    assert seen == []


# --- ERROR (D-14, D-18) ------------------------------------------------------


def test_fault_in_running_enters_error(controller, fake_clock, schedule, drive):
    t0 = fake_clock.t
    drive(S.RUNNING)
    fake_clock.advance(0.4)
    seen = _recorder(controller)

    assert controller.fault("simulated fault") is True

    assert controller.state is S.ERROR
    assert seen == [S.ERROR]
    record = _assert_stopped(
        controller, fake_clock, Outcome.ERROR, samples=40, started_at=t0 + REST_S, armed_at=t0
    )
    assert record.error_reason == "simulated fault"


def test_fault_in_ready_is_refused(controller):
    seen = _recorder(controller)
    assert controller.fault("simulated fault") is False
    assert controller.state is S.READY
    assert controller.records == ()
    assert seen == []


def test_fault_while_armed_enters_error(controller, fake_clock, drive):
    t0 = fake_clock.t
    drive(S.ARMED)
    fake_clock.advance(0.5)
    assert controller.fault("bench fault") is True
    assert controller.state is S.ERROR
    record = _assert_stopped(
        controller, fake_clock, Outcome.ERROR, samples=0, started_at=None, armed_at=t0
    )
    assert record.error_reason == "bench fault"


def test_executor_exception_enters_error(controller, fake_clock, drive, monkeypatch):
    drive(S.RUNNING)
    seen = _recorder(controller)

    def boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(controller._executor, "tick", boom)
    fake_clock.advance(0.1)
    controller.advance()

    assert controller.state is S.ERROR
    assert seen == [S.ERROR]
    (record,) = controller.records
    assert record.outcome is Outcome.ERROR
    assert record.error_reason == "RuntimeError: boom"
    assert all(value == 0.0 for value in controller.commanded_output().values())


def test_keyboard_interrupt_is_not_swallowed(controller, fake_clock, drive, monkeypatch):
    drive(S.RUNNING)

    def interrupt():
        raise KeyboardInterrupt

    monkeypatch.setattr(controller._executor, "tick", interrupt)
    fake_clock.advance(0.1)
    with pytest.raises(KeyboardInterrupt):
        controller.advance()


def test_library_mismatch_at_start_enters_error(
    controller, holder, fake_clock, names, sample_library_zip
):
    perturbations = dict.fromkeys(names)
    perturbations[names[0]] = "C"
    schedule = ExperimentSchedule((Trial((ScheduleStep(0.5, perturbations),), 1.0),))
    assert controller.arm_trial(schedule).ok
    seen = _recorder(controller)

    result, fresh = load_library_zip(sample_library_zip)
    assert result.ok and fresh is not None and fresh is not holder["library"]
    holder["library"] = fresh
    fake_clock.advance(1.0)
    controller.advance()

    assert controller.state is S.ERROR
    assert S.RUNNING not in seen
    (record,) = controller.records
    assert record.outcome is Outcome.ERROR
    assert "library" in record.error_reason
    assert record.started_at is None
    assert record.samples_played == 0
    assert all(value == 0.0 for value in controller.commanded_output().values())


# --- Reset Session (D-11, D-22) ----------------------------------------------


@pytest.mark.parametrize(
    "state,attempts,allowed",
    [
        (S.READY, True, True),
        (S.COMPLETE, True, True),
        (S.READY, False, False),
        (S.ARMED, True, False),
        (S.RUNNING, True, False),
        (S.ABORTED, True, False),
        (S.ERROR, True, False),
    ],
    ids=lambda v: v.value if isinstance(v, ExperimentState) else str(v),
)
def test_reset_session_rules(controller, drive, state, attempts, allowed):
    drive(state, attempts=attempts)
    records = controller.records
    assert bool(records) is attempts
    seen = _recorder(controller)

    assert controller.reset_session() is allowed

    if allowed:
        assert controller.records == ()
        assert controller.state is S.READY
        assert seen == [S.READY]
    else:
        assert controller.state is state
        assert controller.records == records
        assert seen == []


@pytest.mark.parametrize("state", [S.ABORTED, S.ERROR], ids=lambda s: s.value)
def test_run_controls_follow_latch(controller, drive, state):
    drive(state)
    controls = controller.get_run_controls()
    enabled = {name for name, value in vars(controls).items() if value}
    assert enabled == {"can_acknowledge", "can_change_library"}


# --- MockBackend contract (D-18) ---------------------------------------------


@pytest.fixture
def backend(fake_clock, sample_library_zip):
    backend = MockBackend(clock=fake_clock)
    result = backend.load_library(str(sample_library_zip))
    assert result.ok, [issue.message for issue in result.issues]
    return backend


@pytest.fixture
def backend_schedule(backend):
    names = [v.name for v in backend.get_library_metadata().variables]
    perturbations = dict.fromkeys(names)
    perturbations[names[0]] = "C"
    steps = (ScheduleStep(0.5, perturbations), ScheduleStep(1.0, perturbations))
    return ExperimentSchedule((Trial(steps, REST_S),))


def test_mock_backend_intents_delegate(backend, backend_schedule, fake_clock):
    assert backend.arm_trial(backend_schedule).ok
    assert backend.disarm() is True
    assert backend.get_experiment_state() is S.READY
    assert backend.get_session_records() == ()

    assert backend.arm_trial(backend_schedule).ok
    assert backend.abort() is True
    assert backend.get_experiment_state() is S.ABORTED
    assert backend.acknowledge() is True
    assert backend.get_experiment_state() is S.READY

    assert backend.arm_trial(backend_schedule).ok
    fake_clock.advance(REST_S)
    backend.advance()
    assert backend.get_experiment_state() is S.RUNNING
    assert backend.inject_fault("bench fault") is True
    assert backend.get_experiment_state() is S.ERROR
    assert backend.get_session_records()[-1].error_reason == "bench fault"
    assert backend.inject_fault() is False

    assert backend.acknowledge() is True
    assert backend.reset_session() is True
    assert backend.get_session_records() == ()
    assert backend.get_experiment_state() is S.READY


def test_protocol_has_intents_but_not_inject_fault(stub_backend, fake_clock):
    for name in ("disarm", "abort", "acknowledge", "reset_session"):
        assert hasattr(BackendInterface, name), name
    assert not hasattr(BackendInterface, "inject_fault")
    assert isinstance(stub_backend, BackendInterface)
    assert isinstance(MockBackend(clock=fake_clock), BackendInterface)


def test_mock_backend_commanded_output_hook(fake_clock, sample_library_zip):
    backend = MockBackend(clock=fake_clock)
    assert backend.load_library(str(sample_library_zip)).ok
    names = [v.name for v in backend.get_library_metadata().variables]
    perturbations = dict.fromkeys(names)
    perturbations[names[0]] = "C"
    steps = (ScheduleStep(0.5, perturbations), ScheduleStep(1.0, perturbations))
    schedule = ExperimentSchedule((Trial(steps, REST_S),))

    assert backend.commanded_output() == {}
    t0 = fake_clock.t
    assert backend.arm_trial(schedule).ok
    fake_clock.t = t0 + REST_S
    backend.advance()
    fake_clock.t = t0 + 2.73
    backend.advance()
    assert backend.get_experiment_state() is S.RUNNING

    output = backend.commanded_output()
    plan = backend._controller._executor.plan
    assert set(output) == set(names)
    for name in names:
        assert output[name] == float(plan.samples[name][73])
    assert any(value != 0.0 for value in output.values())

    assert backend.abort()
    assert all(value == 0.0 for value in backend.commanded_output().values())
    assert not hasattr(BackendInterface, "commanded_output")
