import pytest

from fakes_riser import FakeRosPort
from perturbation_ui.backend.riser.pendulum import PendulumObserver, feed_from_port
from perturbation_ui.backend.riser.settings import BackendKind, PENDULUM
from perturbation_ui.backend.robot_session import PendulumState as State


def vertical():
    observer = PendulumObserver()
    observer.on_lifecycle("active", 0)
    observer.on_angle(0, 0, 0)
    return observer


def test_initial_and_inactive():
    observer = PendulumObserver()
    assert observer.state(0) == State.UNKNOWN
    observer.on_lifecycle("inactive", 0)
    assert observer.state(2) == State.INACTIVE


def test_activation_and_old_lifecycle():
    observer = vertical()
    assert observer.on_request_result("activate_pendulum", True, .1) == State.PENDULUM_ACTIVE
    observer.on_lifecycle("inactive", 0)
    observer.on_lifecycle("active", .2)
    assert observer.state(.2) == State.PENDULUM_ACTIVE


@pytest.mark.parametrize("name", ["activate_pendulum", "return_to_vertical"])
def test_refusal(name):
    assert vertical().on_request_result(name, False, 0) == State.VERTICAL


def test_invalid_request():
    with pytest.raises(ValueError):
        vertical().on_request_result("unknown", True, 0)


@pytest.mark.parametrize("position,velocity", [(0, 0), (.002, .001), (-.002, -.001)])
def test_settle_distinct_samples(position, velocity):
    observer = vertical()
    observer.on_request_result("return_to_vertical", True, .1)
    for i in range(1, 5):
        observer.on_angle(position, velocity, i / 10)
        observer.on_angle(position, velocity, i / 10)
    assert not observer.settled(.4)
    observer.on_angle(position, velocity, .5)
    assert observer.settled(.5)
    assert observer.take_backend_exit() is None


@pytest.mark.parametrize("outside", [.003, float("nan"), float("inf")])
def test_outside_resets_count(outside):
    observer = vertical()
    observer.on_request_result("return_to_vertical", True, .1)
    for i in range(1, 5):
        observer.on_angle(0, 0, i / 10)
    observer.on_angle(outside, 0, .5)
    observer.on_angle(0, 0, .6)
    assert not observer.settled(.6)


def test_stale_and_reset():
    observer = vertical()
    assert observer.state(1.01) == State.UNKNOWN
    observer.on_angle(0, 0, 2)
    assert observer.settled(2)
    observer.reset()
    assert observer.angle() is None
    assert observer.state(2) == State.UNKNOWN


def test_backend_deactivation_once():
    observer = vertical()
    observer.on_request_result("activate_pendulum", True, 0)
    observer.on_lifecycle("inactive", .1)
    assert observer.take_backend_exit() == f"{PENDULUM} became inactive (controller_manager)"
    assert observer.take_backend_exit() is None


def test_separation():
    observer = vertical()
    observer.on_request_result("activate_pendulum", True, 0)
    observer.on_separation_limit(True, .1)
    assert observer.state(.1) == State.RETURN_TO_VERTICAL
    assert observer.take_backend_exit() == "ML separation limit forced return to vertical"


def test_feeder_only_uses_cached_data():
    port = FakeRosPort.ready_for(BackendKind.GAZEBO)
    observer = PendulumObserver()
    port.controllers[PENDULUM] = "active"
    assert feed_from_port(observer, port, angle_joint="backboard_pitch", now=0) == State.VERTICAL
    assert port.calls == []
