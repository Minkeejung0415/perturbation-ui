from dataclasses import replace
from pathlib import Path
import pytest
from test_riser_service import setup_service, weighed
from test_riser_csv_export import make
from perturbation_ui.backend.riser.ports import RiserError, CallResult
from perturbation_ui.backend.riser.executor import RiserExecutor
from perturbation_ui.backend.experiment.executor import TickEvent
from perturbation_ui.backend.robot_session import SessionStep as Step


def ready(setup):
    s = weighed(setup)
    s.engage()
    s.set_bag_root("/bags")
    s.set_ap_variable("ap_torque")
    s._exists = lambda path: path.endswith("metadata.yaml")
    plan, metadata = make([0, 2, 0])
    return s, replace(plan, index=1), metadata


def test_not_ready(setup_service):
    s = setup_service[0]
    p, m = make([0, 1, 0])
    with pytest.raises(RiserError, match="RISER is not ready for a trial"):
        s.begin_trial(p, m)
    assert s.snapshot().errors


def test_missing_folder(setup_service):
    s = weighed(setup_service)
    p, m = make([0, 1, 0])
    with pytest.raises(RiserError, match="choose a recording folder"):
        s.begin_trial(p, m)


def test_missing_mapping(setup_service):
    s = weighed(setup_service)
    s.set_bag_root("/bags")
    p, m = make([0, 1, 0])
    with pytest.raises(RiserError, match="no AP-torque variable is mapped"):
        s.begin_trial(p, m)


def test_invalid_csv(setup_service):
    s, _, _ = ready(setup_service)
    p, m = make([0, 1, 2])
    with pytest.raises(RiserError, match="last sample must be exactly 0"):
        s.begin_trial(p, m)


def test_unknown_mass(setup_service):
    s, p, m = ready(setup_service)
    s._carried_mass = None
    with pytest.raises(RiserError, match="subject mass unknown"):
        s.begin_trial(p, m)


def test_prepares_with_library_period(setup_service):
    s, p, m = ready(setup_service)
    s.begin_trial(p, m)
    assert (s.session_dir / "trial01_ap_torque.csv").exists()
    assert s.trial_status().phase == "prepared" and s.snapshot().step == Step.TRIAL_ACTIVE
    assert s.snapshot().mass_source == "carried"
    assert setup_service[1].params["inverted_pendulum"]["mass"] == 71.3
    assert setup_service[1].params["ankle_wrench"]["perturbation.csv_sample_period_s"] == .001
    assert "session_trial01_stamp" in s.trial_status().bag_dir
    assert s.set_ap_variable("other") and s.set_bag_root("/new")


def test_prepare_failure(setup_service):
    s, p, m = ready(setup_service)
    setup_service[1].responses["switch_controllers"] = CallResult(False, "x")
    s.begin_trial(p, m)
    assert s.trial_status().phase == "failed"
    assert "switch_controller refused: x" in s.trial_status().error
    assert not any(h.name == "rosbag_trial" for h in setup_service[2].started)


def test_playback_acknowledged(setup_service):
    s, p, m = ready(setup_service)
    s.begin_trial(p, m)
    s.start_playback()
    assert s.trial_status().phase == "playing" and s.trial_status().playback_started_sim_s == 0


def test_playback_failure(setup_service):
    s, p, m = ready(setup_service)
    s.begin_trial(p, m)
    setup_service[1].responses["/ankle_wrench/play_perturbation"] = CallResult(False, "busy")
    s.start_playback()
    assert s.trial_status().phase == "failed" and "busy" in s.trial_status().error


def test_finalize(setup_service):
    s, p, m = ready(setup_service)
    s.begin_trial(p, m); s.start_playback(); s.end_trial(completed=True)
    assert s.trial_status().phase == "finished"
    assert s.snapshot().step == Step.ENGAGED and s.snapshot().last_bag_dir


def test_missing_metadata(setup_service):
    s, p, m = ready(setup_service)
    s._exists = lambda path: False
    s.begin_trial(p, m); s.end_trial(completed=True)
    assert s.trial_status().phase == "failed"
    assert any("metadata.yaml missing" in e for e in s.snapshot().errors)


def test_abort_independent_of_finalize_error(setup_service):
    s, p, m = ready(setup_service)
    s._exists = lambda path: False
    s.begin_trial(p, m); s.end_trial(completed=False)
    assert s.snapshot().step == Step.HOLDING
    assert setup_service[1].controllers["inverted_pendulum"] == "inactive"
    assert any("metadata.yaml missing" in e for e in s.snapshot().errors)


def test_tab_abort_faults_trial(setup_service):
    s, p, m = ready(setup_service)
    s.begin_trial(p, m); s.abort_motion()
    assert s.trial_status().phase == "failed"
    assert s.trial_status().error == "RISER motion aborted from the RISER tab"


def test_executor_over_service(setup_service):
    s, p, m = ready(setup_service)
    r = setup_service[1]
    e = RiserExecutor(r.sim, lambda: m, s)
    e.arm(p)
    assert s.trial_status().phase == "prepared"
    assert e.tick() == TickEvent.NONE
    assert e.tick() == TickEvent.STARTED
    r.sim.advance(.252)
    assert e.tick() == TickEvent.NONE
    assert e.tick() == TickEvent.COMPLETED
    e.stop()
    assert s.trial_status().phase == "finished" and s.snapshot().last_bag_dir


def test_next_trial_waits_behind_recorder_finalization(setup_service):
    s, p, m = ready(setup_service)
    original = s._worker
    pending = []
    class DeferredWorker:
        def submit(self, name, fn, **kwargs):
            pending.append(fn)
            return True
        def abort_requested(self):
            return False
    s.begin_trial(p, m)
    s._worker = DeferredWorker()
    try:
        s.end_trial(completed=True)
        s.begin_trial(replace(p, index=2), m)
        assert len(pending) == 2
        pending.pop(0)()
        assert s.trial_status().phase == "preparing"
        pending.pop(0)()
        assert s.trial_status().phase == "prepared"
        assert "trial02" in s.trial_status().bag_dir
        assert "trial01" in s.snapshot().last_bag_dir
    finally:
        s._worker = original

def test_dev_trial_recorder_stops_after_vertical(setup_service):
    from fakes_riser import FakeRosPort
    from perturbation_ui.backend.riser.settings import BackendKind

    service, plan, metadata = ready(setup_service)
    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    service.ros = ros
    service._dev = True
    service._clock = ros.mono

    def sleep(seconds):
        ros.mono.advance(seconds)
        ros.finish_return()
    service._sleep = sleep

    service.begin_trial(plan, metadata)
    assert service.trial_status().phase == "prepared"
    service.start_playback()
    assert service.trial_status().phase == "playing"
    service.finish_playback()
    assert service.trial_status().phase == "finished"
    assert service.snapshot().last_bag_dir is not None
    assert service.snapshot().pendulum_state.value == "VERTICAL"
