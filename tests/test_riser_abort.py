import pytest
from fakes_riser import FakeRosPort
from perturbation_ui.backend.riser.abort import abort_motion, return_home
from perturbation_ui.backend.riser.ports import CallResult, RiserError
from perturbation_ui.backend.riser.settings import RiserSettings, PENDULUM, CALIBRATION, ANKLE_CONSUMERS

RESTORE = {"ankle_wrench": {"perturbation.multisine_peak_nm": 0., "perturbation.csv_path": ""},
           "inverted_pendulum": {"mass": 0.}}
SETTINGS = RiserSettings()


def ros():
    r = FakeRosPort(launched=True)
    r.controllers[PENDULUM], r.controllers[CALIBRATION] = "active", "inactive"
    return r


def test_abort_never_activates_calibration():
    r = ros()
    assert abort_motion(r, RESTORE, settings=SETTINGS) == ()
    assert r.calls[0][:3] == ("call_set_bool", "/ankle_wrench/set_multisine", False)
    switches = [c for c in r.calls if c[0] == "switch_controllers"]
    assert switches[0][1:3] == ((), (PENDULUM,))
    assert all(CALIBRATION not in c[1] and PENDULUM not in c[1] for c in switches)
    assert r.controllers[PENDULUM] == "inactive"
    assert all(r.controllers[c] == "active" for c in ANKLE_CONSUMERS)
    actions = [c[0] for c in r.calls]
    assert actions.count("configure_controller") == 2


def test_failures_collected_and_still_stops():
    r = ros()
    r.responses["/ankle_wrench/set_multisine"] = CallResult(False, "refused multisine")
    original = r.set_parameters
    def setting(node, values, timeout_s):
        if node == "ankle_wrench":
            raise RiserError("parameter connection lost")
        return original(node, values, timeout_s)
    r.set_parameters = setting
    problems = abort_motion(r, RESTORE, settings=SETTINGS)
    assert any("refused multisine" in p for p in problems)
    assert any("parameter connection lost" in p for p in problems)
    assert r.controllers[PENDULUM] == "inactive"
    assert any(c[0] == "configure_controller" for c in r.calls)


def test_inactive_and_minimal_abort():
    r = ros()
    r.controllers[PENDULUM] = "inactive"
    assert abort_motion(r, RESTORE, settings=SETTINGS, restore_params=False) == ()
    assert not any(c[0] in ("switch_controllers", "set_parameters", "configure_controller") for c in r.calls)


def test_return_home_guard_and_switch():
    r = ros()
    with pytest.raises(RiserError, match="deactivate the pendulum"):
        return_home(r, settings=SETTINGS)
    r.controllers[PENDULUM] = "inactive"
    return_home(r, settings=SETTINGS)
    assert r.controllers[CALIBRATION] == "active"
    with pytest.raises(RiserError, match="already active"):
        return_home(r, settings=SETTINGS)


def test_return_home_refusal():
    r = ros()
    r.controllers[PENDULUM] = "inactive"
    r.responses["switch_controllers"] = CallResult(False, "cannot claim")
    with pytest.raises(RiserError, match="return to home refused: cannot claim"):
        return_home(r, settings=SETTINGS)

def test_dev_abort_requests_return_without_deactivation():
    from fakes_riser import FakeRosPort
    from perturbation_ui.backend.riser.abort import abort_to_vertical
    from perturbation_ui.backend.riser.pendulum import PendulumObserver, feed_from_port
    from perturbation_ui.backend.riser.settings import (
        ACTIVATE_PENDULUM_SRV, BackendKind, PENDULUM, RETURN_TO_HOME_SRV, RiserSettings,
    )

    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    settings = RiserSettings()
    observer = PendulumObserver()
    ros.switch_controllers([PENDULUM], [], 1)
    feed_from_port(observer, ros, angle_joint=settings.angle_joint, now=0)
    result = ros.call_trigger(ACTIVATE_PENDULUM_SRV, 1)
    observer.on_request_result("activate_pendulum", result.ok, 0)
    ros.calls.clear()

    def sleep(seconds):
        ros.mono.advance(seconds)
        ros.finish_return()

    assert abort_to_vertical(ros, observer, settings=settings, angle_joint=settings.angle_joint,
                             clock=ros.mono, sleep=sleep) == ()
    assert ros.calls[0][:2] == ("call_trigger", RETURN_TO_HOME_SRV)
    assert ros.controllers[PENDULUM] == "active"
    assert ros.events[-1]["csv_playback_may_continue"]


def test_dev_abort_calls_return_to_home_not_return_to_vertical():
    from fakes_riser import FakeRosPort
    from perturbation_ui.backend.riser.abort import abort_to_vertical
    from perturbation_ui.backend.riser.pendulum import PendulumObserver, feed_from_port
    from perturbation_ui.backend.riser.settings import ACTIVATE_PENDULUM_SRV, BackendKind, PENDULUM, RiserSettings

    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    settings = RiserSettings()
    observer = PendulumObserver()
    ros.switch_controllers([PENDULUM], [], 1)
    feed_from_port(observer, ros, angle_joint=settings.angle_joint, now=0)
    observer.on_request_result("activate_pendulum", ros.call_trigger(ACTIVATE_PENDULUM_SRV, 1).ok, 0)
    ros.calls.clear()

    def sleep(seconds):
        ros.mono.advance(seconds)
        ros.finish_return()

    abort_to_vertical(ros, observer, settings=settings, angle_joint=settings.angle_joint,
                      clock=ros.mono, sleep=sleep)
    triggers = [c[1] for c in ros.calls if c[0] == "call_trigger"]
    assert "/inverted_pendulum/return_to_home" in triggers
    assert "/inverted_pendulum/return_to_vertical" not in triggers
    assert ros.pendulum_state == "HOLDING"
