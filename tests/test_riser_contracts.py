"""Contract tests for the RISER ports, settings and RobotSession."""

from __future__ import annotations

import pytest

from perturbation_ui.backend.riser.ports import RiserError, TrialStatus, wait_for
from perturbation_ui.backend.riser.settings import DEFAULT_BAG_TOPICS, RiserSettings
from perturbation_ui.backend.robot_session import (
    ACTION_ATTACH,
    ACTION_LAUNCH,
    RobotSessionSnapshot,
    SessionStep,
)


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += dt


def test_wait_for_returns_when_true() -> None:
    c = _Clock()
    wait_for(lambda: c.now >= 0.2, timeout_s=1.0, what="x", clock=c, sleep=c.sleep)
    assert c.now <= 1.0


def test_wait_for_times_out_without_oversleeping() -> None:
    c = _Clock()
    with pytest.raises(RiserError) as ei:
        wait_for(lambda: False, timeout_s=1.0, what="x", clock=c, sleep=c.sleep)
    assert str(ei.value) == "timed out after 1 s waiting for x"
    assert c.now <= 1.0 + 1e-9


def test_wait_for_abort() -> None:
    c = _Clock()
    with pytest.raises(RiserError, match="aborted while waiting for x"):
        wait_for(
            lambda: False,
            timeout_s=1.0,
            what="x",
            clock=c,
            sleep=c.sleep,
            abort=lambda: True,
        )


def test_snapshot_defaults() -> None:
    s = RobotSessionSnapshot()
    assert s.step is SessionStep.DISCONNECTED
    assert s.busy is False
    assert s.allowed == frozenset({ACTION_LAUNCH, ACTION_ATTACH})
    assert s.errors == ()


def test_trial_status() -> None:
    assert TrialStatus().phase == "idle"
    with pytest.raises(ValueError):
        TrialStatus(phase="bogus")


def test_settings_defaults_and_environ() -> None:
    s = RiserSettings()
    assert s.bag_topics == DEFAULT_BAG_TOPICS
    assert s.csv_cap_nm == 50.0
    assert s.headless is False
    assert s.ap_variable is None
    t = RiserSettings.from_environ({"EXPMASTER_RISER_BAG_TOPICS": "/clock, /tf"})
    assert t.bag_topics == ("/clock", "/tf")
    with pytest.raises(ValueError):
        RiserSettings.from_environ({"EXPMASTER_RISER_BAG_TOPICS": "clock"})


# --- fakes satisfy the contracts -------------------------------------------

from pathlib import Path  # noqa: E402

from fakes_riser import (  # noqa: E402
    FakeProcessPort,
    FakeRobotSession,
    FakeRosPort,
    FakeTrialDriver,
)
from perturbation_ui.backend.riser.ports import (  # noqa: E402
    ProcessPort,
    RosPort,
    TrialDriver,
)
from perturbation_ui.backend.robot_session import RobotSession  # noqa: E402


def test_fakes_satisfy_protocols() -> None:
    assert isinstance(FakeRosPort(), RosPort)
    assert isinstance(FakeProcessPort(), ProcessPort)
    assert isinstance(FakeTrialDriver(), TrialDriver)
    assert isinstance(FakeRobotSession(), RobotSession)


def test_fake_ros_strict_switch() -> None:
    ros = FakeRosPort(launched=True)
    res = ros.switch_controllers([], ["inverted_pendulum"], 1.0)
    assert not res.ok
    ros.controllers["inverted_pendulum"] = "inactive"
    assert not ros.switch_controllers([], ["inverted_pendulum"], 1.0).ok


def test_fake_ros_refuses_params_on_active_node() -> None:
    ros = FakeRosPort(launched=True)
    res = ros.set_parameters("ankle_wrench", {"x": 1.0}, 1.0)
    assert not res[0].ok


def test_fixtures_present() -> None:
    d = Path(__file__).parent / "fixtures" / "riser"
    for name in ("controllers.yaml", "pendulum.yaml", "participant.sdf", "ap_perturbation_plot.xml"):
        assert (d / name).is_file()
    assert "controller_manager:" in (d / "controllers.yaml").read_text(encoding="utf-8")

def test_dev_backend_settings():
    from perturbation_ui.backend.riser.settings import BackendKind, RiserSettings

    assert RiserSettings().effective_pendulum_mode == "backboard"
    settings = RiserSettings.from_environ({
        "EXPMASTER_RISER_KIND": "real",
        "EXPMASTER_RISER_ENABLED_AXES": "bottom,hip",
    })
    assert settings.backend_kind is BackendKind.REAL
    assert settings.effective_pendulum_mode == "footplate"
    assert settings.enabled_axes == ("bottom", "hip")
    assert not settings.profile.launches
    assert settings.profile.host_fault_required
    assert "/clock" not in settings.effective_bag_topics


def test_dev_settings_reject_unsafe_values():
    import pytest
    from perturbation_ui.backend.riser.settings import RiserSettings

    for key, value in (
        ("KIND", "robot"),
        ("ENABLED_AXES", "bottom,bottom"),
        ("ENABLED_AXES", ""),
        ("PENDULUM_MODE", "upright"),
        ("ROBOT_HOST", "-oProxyCommand=x"),
        ("REMOTE_CSV_DIR", "/tmp/../etc"),
    ):
        with pytest.raises(ValueError):
            RiserSettings.from_environ({f"EXPMASTER_RISER_{key}": value})

def test_dev_fake_pendulum_session():
    from perturbation_ui.backend.riser import settings
    from perturbation_ui.backend.riser.ports import DevRosPort, FileTransferPort, TrialStatus
    from fakes_riser import FakeFileTransfer, FakeRosPort

    ros = FakeRosPort.ready_for(settings.BackendKind.GAZEBO)
    assert isinstance(ros, DevRosPort)
    assert isinstance(FakeFileTransfer(), FileTransferPort)
    assert not ros.call_trigger(settings.ACTIVATE_PENDULUM_SRV, 1).ok
    assert ros.switch_controllers([settings.PENDULUM], [], 1).ok
    assert ros.call_trigger(settings.ACTIVATE_PENDULUM_SRV, 1).ok
    assert ros.call_trigger(settings.RETURN_TO_VERTICAL_SRV, 1).ok
    assert not ros.call_trigger(settings.ACTIVATE_PENDULUM_SRV, 1).ok
    ros.finish_return()
    assert ros.pendulum_state == "VERTICAL"
    assert ros.telemetry().value("backboard_pitch", "velocity") == 0
    assert TrialStatus(phase="backend_abort", abort_reason="fault").abort_reason == "fault"
