from dataclasses import replace
import pytest
from fakes_riser import FakeRosPort, FakeProcessPort, FakeSimClock
from perturbation_ui.backend.riser.bringup import (
    start_launch, wait_launch_ready, attach, wait_homed, tare_empty, stop_launch, HOME_DONE_TEXT,
)
from perturbation_ui.backend.riser.ports import RiserError, JointSample, LogEvent, CallResult
from perturbation_ui.backend.riser.settings import RiserSettings

S = replace(RiserSettings(), launch_ready_s=.5, homing_s=4)


def settled(r):
    r.joints = {n: JointSample(0, 0, r.sim()) for n in ("foot_plate_pitch", "backboard_pitch")}


def test_duplicate_launch():
    r, p = FakeRosPort(launched=True), FakeProcessPort()
    with pytest.raises(RiserError, match="already running: use Attach"):
        start_launch(r, p, {}, "/merged.yaml")
    assert not p.started


def test_launch_command():
    r, p = FakeRosPort(), FakeProcessPort()
    h = start_launch(r, p, {}, "/merged.yaml")
    assert h.name == "riser_launch" and "backend:=gazebo" in h.argv


def test_ready_clock_and_controllers():
    r = FakeRosPort(launched=True)
    assert wait_launch_ready(r, None, settings=S)


def test_launch_exit():
    r, p = FakeRosPort(), FakeProcessPort()
    h = start_launch(r, p, {}, "/merged.yaml")
    h.exit(1)
    h.lines = ["plugin failure"]
    with pytest.raises(RiserError, match="exit code 1.*plugin failure"):
        wait_launch_ready(r, h, settings=S)


def test_ready_timeout():
    r = FakeRosPort()
    with pytest.raises(RiserError, match="calibration_controller"):
        wait_launch_ready(r, None, settings=S, clock=r.sim, sleep=r.sim.sleep)


def test_attach():
    with pytest.raises(RiserError, match="no running RISER"):
        attach(FakeRosPort(), settings=S)
    assert attach(FakeRosPort(launched=True), settings=S)


def test_home_requires_log_and_sim_settle():
    r = FakeRosPort(launched=True)
    r.logs = [LogEvent("calibration_controller", 20, HOME_DONE_TEXT)]
    def sleep(dt):
        r.sim.sleep(dt)
        settled(r)
        if 1 < r.sim() < 1.5:
            r.joints["foot_plate_pitch"] = JointSample(.1, 0, r.sim())
    settled(r)
    wait_homed(r, settings=S, clock=r.sim, sleep=sleep)
    assert r.sim() >= 3.5


def test_top_log_not_done():
    r = FakeRosPort()
    r.logs = [LogEvent("calibration_controller", 20, "top_actuator: home commanded")]
    settled(r)
    with pytest.raises(RiserError, match="homing"):
        wait_homed(r, settings=S, clock=r.sim, sleep=r.sim.sleep)


def test_home_failure_verbatim():
    r = FakeRosPort()
    r.logs = [LogEvent("ns.calibration_controller", 40, "Calibration stopped: lower switch timeout")]
    with pytest.raises(RiserError, match="Calibration stopped: lower switch timeout"):
        wait_homed(r, settings=S)


def test_no_logs_timeout_and_abort():
    r = FakeRosPort()
    with pytest.raises(RiserError, match="/rosout.*calibration_controller"):
        wait_homed(r, settings=S, clock=r.sim, sleep=r.sim.sleep)
    with pytest.raises(RiserError, match="aborted while waiting for homing"):
        wait_homed(r, settings=S, abort=lambda: True)


def test_tare_and_stop():
    r, p = FakeRosPort(), FakeProcessPort()
    tare_empty(r, settings=S)
    assert r.calls[-1][1:3] == ("/ankle_wrench/tare", True)
    r.responses["/ankle_wrench/tare"] = CallResult(False, "plate not flat")
    with pytest.raises(RiserError, match="empty tare refused: plate not flat"):
        tare_empty(r, settings=S)
    stop_launch(p, None)
    assert not p.stopped
    h = p.start("launch", ["fake"], {})
    stop_launch(p, h)
    assert p.stopped == [h]

def test_dev_readiness_uses_profile():
    from perturbation_ui.backend.riser.bringup import wait_kind_ready
    from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings
    from fakes_riser import FakeRosPort

    for kind in BackendKind:
        settings = RiserSettings(backend_kind=kind)
        fake = FakeRosPort.ready_for(kind)
        infos = wait_kind_ready(fake, settings.profile, settings=settings)
        assert settings.profile.active_at_ready <= {c.name for c in infos if c.state == "active"}

def test_owned_dev_readiness_retries_transient_poll_timeout(monkeypatch):
    from fakes_riser import FakeHandle, FakeRosPort
    from perturbation_ui.backend.riser.bringup import wait_kind_ready
    from perturbation_ui.backend.riser.ports import RiserError
    from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings

    settings = RiserSettings(backend_kind=BackendKind.MOCK_BENCH)
    ros = FakeRosPort.ready_for(settings.backend_kind)
    get_controllers = ros.list_controllers
    attempts = 0

    def poll(timeout_s):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RiserError("/controller_manager/list_controllers timed out after 30 s")
        return get_controllers(timeout_s)

    monkeypatch.setattr(ros, "list_controllers", poll)
    assert wait_kind_ready(ros, settings.profile, FakeHandle("launch", []),
                           settings=settings, clock=ros.mono, sleep=ros.mono.sleep)
    assert attempts == 2

@pytest.mark.parametrize("offset,expected", [(.012, True), (.051, False), (-5.01, False)])
def test_gazebo_platform_settle_tolerates_small_clock_topic_skew(offset, expected):
    from fakes_riser import FakeRosPort
    from perturbation_ui.backend.riser.bringup import platform_settled
    from perturbation_ui.backend.riser.ports import JointSample

    ros = FakeRosPort()
    ros.sim.advance(20)
    for name in ("foot_plate_pitch", "backboard_pitch"):
        ros.joints[name] = JointSample(0, 0, ros.sim() + offset)
    assert platform_settled(ros) is expected


def _a6e1541_real_fake():
    from fakes_riser import FakeRosPort
    from perturbation_ui.backend.riser.settings import BackendKind

    ros = FakeRosPort.ready_for(BackendKind.REAL)
    assert set(ros.controllers) == {"ankle_wrench", "calibration_controller", "inverted_pendulum"}
    return ros


def test_real_ready_with_only_ankle_wrench_active_and_motion_loaded():
    from perturbation_ui.backend.riser.bringup import wait_kind_ready
    from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings

    settings = RiserSettings(backend_kind=BackendKind.REAL)
    ros = _a6e1541_real_fake()
    infos = wait_kind_ready(ros, settings.profile, settings=settings)
    assert {c.name for c in infos if c.state == "active"} == {"ankle_wrench"}


def test_real_not_ready_without_motion_controllers_hints_calibrate_true():
    from perturbation_ui.backend.riser.bringup import wait_kind_ready
    from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings

    settings = replace(RiserSettings(backend_kind=BackendKind.REAL), launch_ready_s=.5)
    ros = _a6e1541_real_fake()
    del ros.controllers["inverted_pendulum"], ros.controllers["calibration_controller"]
    with pytest.raises(RiserError, match="calibrate:=true"):
        wait_kind_ready(ros, settings.profile, settings=settings, clock=ros.mono, sleep=ros.mono.sleep)


def test_kind_profiles_gazebo_mock_unchanged_and_real_bag_topics_kept():
    from perturbation_ui.backend.riser import settings as rs

    gz = rs.KIND_PROFILES[rs.BackendKind.GAZEBO]
    assert gz.active_at_ready == frozenset({"joint_state_broadcaster", "g5_plot", "ankle_wrench",
        "ankle_wrench_state_broadcaster", "ankle_wrench_plot_broadcaster"})
    assert gz.loaded_at_ready == frozenset({"calibration_controller", "inverted_pendulum"})
    mock = rs.KIND_PROFILES[rs.BackendKind.MOCK_BENCH]
    assert mock.active_at_ready == frozenset({"joint_state_broadcaster", "g5_plot"})
    assert mock.loaded_at_ready == frozenset()
    real = rs.KIND_PROFILES[rs.BackendKind.REAL]
    assert "/g5_plot/dynamic_joint_states" in real.bag_topics
    assert "/ankle_wrench_plot_broadcaster/dynamic_joint_states" in real.bag_topics


def test_workspace_defaults_to_riser_control_clone():
    from perturbation_ui.backend.riser.settings import RiserSettings

    assert RiserSettings.from_environ({"HOME": "/home/u"}).workspace_setup == "/home/u/riser-control/install/setup.bash"
