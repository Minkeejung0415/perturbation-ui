"""Clock-injected schedule executor timing (D-03, D-13, D-16). Qt-free, no sleeps."""

from __future__ import annotations

import pytest

from perturbation_ui.backend.compiler import compile_schedule
from perturbation_ui.backend.experiment.executor import (
    ScheduleExecutor,
    TickEvent,
    samples_elapsed,
)
from perturbation_ui.backend.schedule import ExperimentSchedule, ScheduleStep, Trial


@pytest.fixture
def FakeClock(fake_clock):  # noqa: N802 - fixture stands in for the conftest class
    return type(fake_clock)


def _names(library) -> list[str]:
    return [v.name for v in library.metadata.variables]


def _trial_plan(library, schedule):
    result = compile_schedule(schedule, library)
    assert result.ok, [issue.format_line() for issue in result.issues]
    return result.plan.trials[0]


@pytest.fixture
def make_plan(sample_library, schedule_factory):
    def make(*, steps=1, step_s=2.0, rest_s=0.0, profile="C"):
        schedule = schedule_factory(
            _names(sample_library), steps=steps, step_s=step_s, rest_s=rest_s, profile=profile
        )
        return _trial_plan(sample_library, schedule)

    return make


def _started(clock, plan) -> ScheduleExecutor:
    executor = ScheduleExecutor(clock)
    executor.arm(plan)
    assert plan.rest_s == 0.0
    assert executor.tick() is TickEvent.STARTED
    return executor


def test_samples_elapsed_float_floor():
    # 0.29 * 100 == 28.999999999999996 in binary floating point.
    assert samples_elapsed(0.29, 100.0, 1000) == 29


@pytest.mark.parametrize("rate", [100.0, 250.0, 1000.0])
def test_samples_elapsed_exact_end_property(rate):
    for n in range(1, 401):
        assert samples_elapsed(n / rate, rate, n) == n


def test_samples_elapsed_clamps():
    assert samples_elapsed(-0.5, 100.0, 200) == 0
    assert samples_elapsed(0.0, 100.0, 200) == 0
    assert samples_elapsed(1_000.0, 100.0, 200) == 200


def test_rest_countdown_then_start(make_plan, FakeClock):
    clock = FakeClock()
    plan = make_plan(rest_s=2.0)
    executor = ScheduleExecutor(clock)
    t0 = clock.t
    executor.arm(plan)
    assert executor.armed_at == t0
    assert executor.rest_remaining_s() == 2.0
    assert executor.tick() is TickEvent.NONE
    assert not executor.is_running

    clock.t = t0 + 1.5
    assert executor.rest_remaining_s() == pytest.approx(0.5)
    assert executor.tick() is TickEvent.NONE

    clock.t = t0 + 1.999
    assert executor.tick() is TickEvent.NONE
    assert executor.started_at is None
    assert executor.samples_played() == 0
    assert executor.step_index() is None

    clock.t = t0 + 2.0
    assert executor.tick() is TickEvent.STARTED
    assert executor.is_running
    assert executor.started_at == t0 + 2.0
    assert executor.rest_remaining_s() is None

    clock.t = executor.started_at + 0.123
    assert executor.samples_played() == 12


def test_rest_zero_starts_on_first_tick(make_plan, FakeClock):
    clock = FakeClock()
    executor = ScheduleExecutor(clock)
    executor.arm(make_plan(rest_s=0.0))
    assert executor.rest_remaining_s() == 0.0
    assert executor.tick() is TickEvent.STARTED
    assert executor.started_at == clock.t


def test_samples_from_elapsed_not_ticks(make_plan, FakeClock):
    plan = make_plan(step_s=2.0)
    jump_clock, tick_clock = FakeClock(), FakeClock()
    jumped = _started(jump_clock, plan)
    ticked = _started(tick_clock, plan)
    t0 = tick_clock.t

    jump_clock.advance(1.0)
    assert jumped.tick() is TickEvent.NONE
    for i in range(1, 101):
        tick_clock.t = t0 + i * 0.01
        assert ticked.tick() is TickEvent.NONE

    assert jump_clock.t == tick_clock.t
    assert jumped.samples_played() == ticked.samples_played() == 100


def test_step_index_boundaries(sample_library, FakeClock):
    names = _names(sample_library)
    none = dict.fromkeys(names)
    schedule = ExperimentSchedule((Trial((ScheduleStep(0.5, none), ScheduleStep(1.0, none))),))
    plan = _trial_plan(sample_library, schedule)
    assert [(s.start, s.end) for s in plan.steps] == [(0, 50), (50, 150)]

    clock = FakeClock()
    executor = _started(clock, plan)
    t0 = executor.started_at

    clock.t = t0 + 0.495
    assert executor.samples_played() == 49
    assert executor.step_index() == 1

    clock.t = t0 + 0.505
    assert executor.samples_played() == 50
    assert executor.step_index() == 2

    clock.t = t0 + 1.5
    assert executor.samples_played() == 150
    assert executor.step_index() == 2

    clock.t = t0 + 50.0
    assert executor.samples_played() == 150
    assert executor.step_index() == 2
    assert executor.elapsed_s() == 1.5


def test_completed_with_deterministic_end_after_stalled_clock(make_plan, FakeClock):
    clock = FakeClock()
    plan = make_plan(steps=2, step_s=0.5)
    executor = _started(clock, plan)
    started = executor.started_at

    clock.advance(100.0 + plan.sample_count / plan.sample_rate_hz)
    assert executor.tick() is TickEvent.COMPLETED
    assert executor.completion_time() == started + plan.sample_count / plan.sample_rate_hz
    assert executor.samples_played() == plan.sample_count


def test_commanded_output_follows_plan_then_zero(make_plan, FakeClock):
    clock = FakeClock()
    plan = make_plan(step_s=2.0, profile="C")
    executor = ScheduleExecutor(clock)
    assert dict(executor.commanded_output()) == {}

    executor.arm(plan)
    executor.tick()
    t0 = executor.started_at
    for dt in (0.0, 0.123, 0.5, 1.234, 1.999, 5.0):
        clock.t = t0 + dt
        idx = min(executor.samples_played(), plan.sample_count - 1)
        output = executor.commanded_output()
        assert set(output) == set(plan.samples)
        for var, arr in plan.samples.items():
            assert output[var] == float(arr[idx])
    assert any(float(arr[50]) != 0.0 for arr in plan.samples.values())

    executor.stop()
    output = executor.commanded_output()
    assert set(output) == set(plan.samples)
    assert all(value == 0.0 for value in output.values())


def test_stop_returns_clamped_samples_and_disarms(make_plan, FakeClock):
    clock = FakeClock()
    plan = make_plan(step_s=0.5)
    executor = _started(clock, plan)
    clock.advance(10.0)
    assert executor.stop() == plan.sample_count
    assert executor.plan is None
    assert executor.started_at is None
    assert not executor.is_running
    assert executor.tick() is TickEvent.NONE
    assert executor.rest_remaining_s() is None
    assert executor.completion_time() is None


def test_tick_without_arm_is_none(FakeClock):
    executor = ScheduleExecutor(FakeClock())
    assert executor.tick() is TickEvent.NONE
    assert executor.plan is None
    assert executor.samples_played() == 0
