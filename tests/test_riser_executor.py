import numpy as np
import pytest
from perturbation_ui.backend.compiler import TrialPlan
from perturbation_ui.backend.experiment.executor import TickEvent
from perturbation_ui.backend.riser.executor import RiserExecutor
from perturbation_ui.backend.riser.ports import RiserError, TrialStatus
from fakes_riser import FakeSimClock


class Driver:
    def __init__(self):
        self.sim = 0.0
        self.status = TrialStatus(phase="preparing")
        self.calls = []
        self.error = None
    def begin_trial(self, plan, metadata):
        if self.error:
            raise RiserError(self.error)
        self.calls.append("begin")
    def sim_time_s(self):
        return self.sim
    def trial_status(self):
        return self.status
    def start_playback(self):
        self.calls.append("start")
    def end_trial(self, *, completed):
        self.calls.append(("end", completed))
        if self.error:
            raise RiserError(self.error)


def setup(rest=2):
    driver, wall = Driver(), FakeSimClock()
    executor = RiserExecutor(wall, lambda: object(), driver)
    plan = TrialPlan(index=1, rest_s=rest, sample_rate_hz=1000,
                     sample_count=1001, time_s=np.arange(1001) / 1000,
                     samples={"torque": np.ones(1001)}, steps=())
    return executor, driver, wall, plan


def test_no_library():
    e, d, w, p = setup()
    e = RiserExecutor(w, lambda: None, d)
    e.arm(p)
    with pytest.raises(RuntimeError, match="no library is loaded"):
        e.tick()
    assert not d.calls


def test_begin_refusal():
    e, d, _, p = setup()
    d.error = "no AP-torque variable is mapped; choose one in the RISER tab"
    e.arm(p)
    with pytest.raises(RuntimeError, match=d.error):
        e.tick()


def test_missing_clock():
    e, d, _, p = setup()
    d.sim = None
    e.arm(p)
    with pytest.raises(RuntimeError, match="session clock unavailable"):
        e.tick()


def test_rest_and_start_ack():
    e, d, w, p = setup()
    e.arm(p)
    d.status = TrialStatus(phase="prepared")
    d.sim = .5
    assert e.tick() is TickEvent.NONE and "start" not in d.calls
    d.sim = 2
    assert e.tick() is TickEvent.NONE and d.calls.count("start") == 1
    assert e.tick() is TickEvent.NONE and d.calls.count("start") == 1
    w.advance(4)
    d.status = TrialStatus(phase="playing", playback_started_sim_s=2)
    assert e.tick() is TickEvent.STARTED and e.started_at == 4
    assert e.tick() is TickEvent.NONE


def test_late_preparation():
    e, d, _, p = setup()
    e.arm(p)
    d.sim = 3
    e.tick()
    assert "start" not in d.calls
    d.status = TrialStatus(phase="prepared")
    e.tick()
    assert d.calls.count("start") == 1


def test_startup_uses_sim():
    e, d, _, p = setup()
    e.arm(p, startup_delay_s=3)
    d.sim = 1
    assert e.startup_remaining_s() == 2 and e.rest_remaining_s() == 2
    d.sim = 4
    assert e.startup_remaining_s() == 0 and e.rest_remaining_s() == 1


def test_completion_samples_and_output():
    e, d, _, p = setup(rest=0)
    e.arm(p)
    assert e.commanded_output() == {"torque": 0}
    d.status = TrialStatus(phase="playing", playback_started_sim_s=0)
    assert e.tick() is TickEvent.STARTED
    d.sim = .5
    assert e.samples_played() == 500 and e.commanded_output() == {"torque": 1}
    d.sim = 1.249
    assert e.tick() is TickEvent.NONE
    d.sim = 1.25
    assert e.tick() is TickEvent.COMPLETED and e.samples_played() == 1001
    assert e.stop() == 1001 and d.calls[-1] == ("end", True)
    assert e.plan is None and e.synchronization_output() == 0


def test_driver_failure():
    e, d, _, p = setup()
    e.arm(p)
    d.status = TrialStatus(phase="failed", error="switch_controller refused: x")
    with pytest.raises(RuntimeError, match="switch_controller refused: x"):
        e.tick()


def test_stall():
    e, _, w, p = setup()
    e.arm(p)
    w.advance(11)
    with pytest.raises(RuntimeError, match="session clock stalled"):
        e.tick()


def test_stop_aborts_and_swallows_failure():
    e, d, _, p = setup()
    e.arm(p)
    d.error = "stop failed"
    assert e.stop() == 0
    assert d.calls[-1] == ("end", False)


def test_wall_completion_time():
    e, d, w, p = setup()
    e.arm(p)
    w.advance(7)
    d.status = TrialStatus(phase="playing", playback_started_sim_s=2)
    d.sim = 2
    e.tick()
    assert e.completion_time() == pytest.approx(8.001)

def test_dev_executor_waits_for_vertical():
    e, im, _, plan = setup(rest=0)
    im.finish_playback = lambda: im.calls.append("finish")
    e.arm(plan)
    im.status = TrialStatus(phase="playing", playback_started_sim_s=0)
    assert e.tick() is TickEvent.STARTED
    im.sim = 1.25
    assert e.tick() is TickEvent.NONE
    assert im.calls.count("finish") == 1
    assert e.tick() is TickEvent.NONE
    assert im.calls.count("finish") == 1
    im.status = TrialStatus(phase="finished")
    assert e.tick() is TickEvent.COMPLETED


def test_dev_backend_abort_passes_through():
    from perturbation_ui.backend.experiment.executor import ExecutorAbort

    e, driver, _, plan = setup()
    e.arm(plan)
    driver.status = TrialStatus(phase="backend_abort", abort_reason="drive fault")
    with pytest.raises(ExecutorAbort, match="drive fault"):
        e.tick()
