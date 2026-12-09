import pytest
from fakes_riser import FakeRosPort, FakeProcessPort
from perturbation_ui.backend.riser.trial import prepare_trial, start_recording, start_playback, finish_trial, trial_event_payload, DEACTIVATE_ORDER
from perturbation_ui.backend.riser.ports import CallResult, ParamResult, RiserError
from perturbation_ui.backend.riser.settings import RiserSettings, PENDULUM, CALIBRATION, WRENCH_PLOT_BCAST

S = RiserSettings()
CHANGES = {"ankle_wrench": {"perturbation.csv_path": "/x.csv"}, "inverted_pendulum": {"mass": 71.3}}


def ros():
    r = FakeRosPort(launched=True)
    r.controllers[PENDULUM], r.controllers[CALIBRATION] = "active", "inactive"
    return r


def test_prepare_order():
    r = ros()
    prepare_trial(r, CHANGES, settings=S)
    assert [c[0] for c in r.calls] == ["list_controllers", "switch_controllers", "set_parameters",
        "set_parameters", "configure_controller", "configure_controller", "switch_controllers",
        "switch_controllers", "call_set_bool", "switch_controllers"]
    assert r.calls[1][1:3] == ((), DEACTIVATE_ORDER)
    assert r.calls[8][1:3] == ("/ankle_wrench/tare", False)


def test_inactive_pendulum_skipped():
    r = ros()
    r.controllers[PENDULUM] = "inactive"
    prepare_trial(r, CHANGES, settings=S)
    assert PENDULUM not in r.calls[1][2]


def test_calibration_single_swap():
    r = ros()
    r.controllers[PENDULUM], r.controllers[CALIBRATION] = "inactive", "active"
    prepare_trial(r, CHANGES, settings=S)
    assert r.calls[-1][1:3] == ((PENDULUM,), (CALIBRATION,))


@pytest.mark.parametrize("state", [None, "inactive"])
def test_optional_consumer_skipped(state):
    r = ros()
    if state is None:
        del r.controllers[WRENCH_PLOT_BCAST]
    else:
        r.controllers[WRENCH_PLOT_BCAST] = state
    prepare_trial(r, CHANGES, settings=S)
    assert all(WRENCH_PLOT_BCAST not in c[1] + c[2] for c in r.calls if c[0] == "switch_controllers")


def test_switch_refusal():
    r = ros()
    r.responses["switch_controllers"] = CallResult(False, "x")
    with pytest.raises(RiserError, match="switch_controller refused: x"):
        prepare_trial(r, CHANGES, settings=S)
    assert not any(c[0] == "set_parameters" for c in r.calls)


def test_parameter_refusal():
    r = ros()
    r.set_parameters = lambda *args: (ParamResult("perturbation.csv_path", False, "r"),)
    with pytest.raises(RiserError, match="ankle_wrench rejected perturbation.csv_path: r"):
        prepare_trial(r, CHANGES, settings=S)


def test_configure_refusal():
    r = ros()
    r.responses["configure_controller"] = CallResult(False, "bad config")
    with pytest.raises(RiserError, match="configure ankle_wrench failed: bad config"):
        prepare_trial(r, CHANGES, settings=S)


def test_tare_refusal():
    r = ros()
    r.responses["/ankle_wrench/tare"] = CallResult(False, "no feedback")
    with pytest.raises(RiserError, match="standing tare refused: no feedback"):
        prepare_trial(r, CHANGES, settings=S)


def test_abort_between_steps():
    r = ros()
    with pytest.raises(RiserError, match="trial preparation aborted"):
        prepare_trial(r, CHANGES, settings=S, abort=lambda: len(r.calls) >= 2)
    assert len(r.calls) == 2


def test_recorder_ready():
    p = FakeProcessPort()
    original = p.start
    def start(*args):
        h = original(*args)
        h.ready_patterns.add("Listening for topics")
        return h
    p.start = start
    h = start_recording(p, {}, "/bags/one", ["/clock"], settings=S)
    assert h.name == "rosbag_trial" and not p.stopped


def test_recorder_timeout_and_exit():
    p = FakeProcessPort()
    with pytest.raises(RiserError, match="did not start listening within 20 s"):
        start_recording(p, {}, "/bags/one", ["/clock"], settings=S)
    assert p.stopped == p.started
    original = p.start
    def start(*args):
        h = original(*args)
        h.exit(1)
        h.lines = ["disk full"]
        return h
    p.start = start
    with pytest.raises(RiserError, match="disk full"):
        start_recording(p, {}, "/bags/two", ["/clock"], settings=S)


def test_playback_and_refusal():
    r = ros()
    assert start_playback(r, multisine_peak_nm=2, settings=S, trial_index=1, csv_path="/x.csv", wall_time="now") == 0
    assert [c[0] for c in r.calls] == ["call_trigger", "call_set_bool", "publish_trial_event"]
    r.calls.clear()
    r.responses["/ankle_wrench/play_perturbation"] = CallResult(False, "busy")
    with pytest.raises(RiserError, match="play_perturbation refused: busy"):
        start_playback(r, multisine_peak_nm=2, settings=S, trial_index=1, csv_path="/x.csv", wall_time="now")
    assert len(r.calls) == 1


def test_finish_and_metadata():
    r, p = ros(), FakeProcessPort()
    h = p.start("bag", ["fake"], {})
    assert finish_trial(r, p, h, "/bags/one", completed=True, multisine_on=True, settings=S,
                        exists=lambda path: True) == "/bags/one"
    assert p.stopped == [h] and r.events[-1]["event"] == "trial_finished"
    with pytest.raises(RiserError, match="recording not finalized: metadata.yaml missing"):
        finish_trial(r, p, h, "/bags/one", completed=True, multisine_on=False, settings=S, exists=lambda path: False)


def test_event_payload():
    assert trial_event_payload("playback_started", trial_index=2, sim_time_s=12.5,
        wall_time="2026-11-27T10:15:00", csv_path="/x.csv") == {"event": "playback_started",
        "trial": 2, "sim_time_s": 12.5, "wall_time": "2026-11-27T10:15:00", "csv_path": "/x.csv"}

def test_dev_prepare_start_and_return():
    from fakes_riser import FakeRosPort
    from perturbation_ui.backend.riser.pendulum import PendulumObserver
    from perturbation_ui.backend.riser import trial
    from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings
    from perturbation_ui.backend.robot_session import PendulumState

    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    settings = RiserSettings()
    observer = PendulumObserver()
    trial.prepare_dev_trial(ros, observer, {"ankle_wrench": {}, "inverted_pendulum": {"mass": 70.}},
                            settings=settings, angle_joint=settings.angle_joint, clock=ros.mono)
    assert observer.settled(ros.mono())
    trial.start_pendulum_playback(ros, observer, multisine_peak_nm=0, settings=settings,
                                 trial_index=1, csv_path="/tmp/x.csv", wall_time="now", now=ros.mono)
    assert observer.state(ros.mono()) == PendulumState.PENDULUM_ACTIVE

    def sleep(seconds):
        ros.mono.advance(seconds)
        ros.finish_return()

    trial.return_and_settle(ros, observer, settings=settings, angle_joint=settings.angle_joint,
                            clock=ros.mono, sleep=sleep)
    assert observer.settled(ros.mono())

@pytest.mark.parametrize("finalized", [False, True])
def test_finish_marker_warning_requires_a_finalized_bag(finalized):
    from unittest.mock import Mock
    from perturbation_ui.backend.riser.ports import TrialMarkerError, RiserError
    from perturbation_ui.backend.riser.trial import stop_recording

    ros, proc, handle = Mock(), Mock(), Mock()
    ros.publish_trial_event.side_effect = TrialMarkerError("marker ack timed out")
    warnings = []
    def finish():
        return stop_recording(ros, proc, handle, "/bag", completed=True, trial_index=2,
                              csv_path=None, exists=lambda _: finalized, marker_warning=warnings.append)
    if finalized:
        assert finish() == "/bag"
        assert len(warnings) == 1 and "trial 2 finish marker is unconfirmed" in warnings[0]
    else:
        with pytest.raises(RiserError, match="recording not finalized"):
            finish()
        assert not warnings
    proc.stop.assert_called_once_with(handle)

def test_dev_playback_does_not_activate_until_recorder_is_discovered(monkeypatch):
    from fakes_riser import FakeRosPort
    from perturbation_ui.backend.riser import trial
    from perturbation_ui.backend.riser.pendulum import PendulumObserver
    from perturbation_ui.backend.riser.ports import TrialMarkerError
    from perturbation_ui.backend.riser.settings import RiserSettings

    ros = FakeRosPort()
    observer = PendulumObserver()
    observer.on_lifecycle("active", 0)
    observer.on_angle(0, 0, 0)

    def no_recorder():
        raise TrialMarkerError("recorder subscription unavailable")

    monkeypatch.setattr(ros, "wait_for_trial_recorder", no_recorder)
    with pytest.raises(TrialMarkerError, match="recorder subscription unavailable"):
        trial.start_pendulum_playback(
            ros, observer, multisine_peak_nm=0, settings=RiserSettings(),
            trial_index=1, csv_path="/trial.csv", wall_time="now", now=0,
        )
    assert not ros.calls


def _dev_prepare(ros, changes=None):
    from perturbation_ui.backend.riser import trial
    from perturbation_ui.backend.riser.pendulum import PendulumObserver
    from perturbation_ui.backend.riser.settings import RiserSettings

    settings = RiserSettings()
    trial.prepare_dev_trial(ros, PendulumObserver(),
                            changes or {"ankle_wrench": {}, "inverted_pendulum": {"mass": 70.}},
                            settings=settings, angle_joint=settings.angle_joint, clock=ros.mono)


def _no_motion_calls(ros):
    return not any(c[0] in ("switch_controllers", "set_parameters", "set_parameters_atomically",
                            "configure_controller", "call_trigger") for c in ros.calls)


def test_dev_prepare_refuses_missing_home_position_before_any_motion():
    from perturbation_ui.backend.riser.settings import BackendKind

    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    ros.params["inverted_pendulum"].pop("home_position_rad")
    with pytest.raises(RiserError, match="no home_position_rad parameter.*a6e1541"):
        _dev_prepare(ros)
    assert _no_motion_calls(ros)


def test_dev_prepare_refuses_nonzero_home_position_before_any_motion():
    from perturbation_ui.backend.riser.settings import BackendKind

    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    ros.params["inverted_pendulum"]["home_position_rad"] = 0.1
    with pytest.raises(RiserError, match="home_position_rad is 0.1 rad.*requires 0"):
        _dev_prepare(ros)
    assert _no_motion_calls(ros)


def test_dev_prepare_proceeds_with_zero_home_position():
    from perturbation_ui.backend.riser.settings import BackendKind

    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    ros.mono.advance(0)
    _dev_prepare(ros)
    assert any(c[0] == "switch_controllers" and c[1] == ("inverted_pendulum",) for c in ros.calls)


def test_dev_prepare_refuses_changes_writing_home_position():
    from perturbation_ui.backend.riser.settings import BackendKind

    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    with pytest.raises(RiserError, match="never writes home_position_rad"):
        _dev_prepare(ros, {"ankle_wrench": {}, "inverted_pendulum": {"home_position_rad": 0.0}})
    assert _no_motion_calls(ros)


def test_home_position_never_live_or_stock():
    from perturbation_ui.backend.riser import config_export as ce

    assert "home_position_rad" in ce.PENDULUM_NEVER_LIVE
    assert "home_position_rad" not in ce.PENDULUM_LIVE_KEYS
    assert "home_position_rad" not in ce.STOCK_PENDULUM_FALLBACKS


def test_removed_return_to_vertical_service_is_refused_by_fake_and_absent_from_src():
    import pathlib
    from perturbation_ui.backend.riser.settings import BackendKind

    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    assert not ros.call_trigger("/inverted_pendulum/return_to_vertical", 1).ok
    src = pathlib.Path(__file__).resolve().parents[1] / "src"
    assert not [p for p in src.rglob("*.py") if "return_to_vertical" in p.read_text(encoding="utf-8")]
