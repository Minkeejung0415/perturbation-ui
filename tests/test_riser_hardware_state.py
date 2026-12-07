from dataclasses import replace

import pytest

from fakes_riser import FakeRosPort
from perturbation_ui.backend.riser.hardware import (
    GateInputs, commissioning_disabled_from_description, drive_rows, gate_reasons,
)
from perturbation_ui.backend.riser.settings import BackendKind, KIND_PROFILES
from perturbation_ui.backend.robot_session import PendulumState


def healthy(kind=BackendKind.GAZEBO):
    fake = FakeRosPort.ready_for(kind)
    return fake, GateInputs("arm", KIND_PROFILES[kind], fake.telemetry(), 0, 1,
                            fake.angle_joint, False, True, PendulumState.VERTICAL, 70)


@pytest.mark.parametrize("value,expected", [
    ("1", True), ("0", False), ("True", True), (" FALSE ", False), ("yes", None),
])
def test_description(value, expected):
    assert commissioning_disabled_from_description(
        f'<param name="commissioning_disabled">{value}</param>'
    ) is expected


def test_description_conflict():
    assert commissioning_disabled_from_description(
        '<param name="commissioning_disabled">1</param><param name="commissioning_disabled">0</param>'
    ) is None


def test_healthy_frame():
    assert gate_reasons(healthy()[1]) == ()


@pytest.mark.parametrize("changes,expected", [
    ({"frame": None}, "no hardware telemetry"),
    ({"now": 2}, "telemetry is stale"),
    ({"now": -1}, "telemetry is stale"),
    ({"mass_kg": None}, "subject mass"),
    ({"mass_kg": float("nan")}, "subject mass"),
    ({"mass_kg": 0}, "subject mass"),
    ({"commissioning_disabled": True}, "motion inhibited"),
    ({"pendulum_state": PendulumState.UNKNOWN}, "pendulum state unknown"),
    ({"pendulum_state": PendulumState.RETURN_TO_VERTICAL}, "wait for VERTICAL"),
    ({"purpose": "start", "pendulum_state": PendulumState.INACTIVE}, "START needs VERTICAL"),
    ({"movement_conflicts": ("resource in use",)}, "resource in use"),
])
def test_gate(changes, expected):
    assert any(expected in reason for reason in gate_reasons(replace(healthy()[1], **changes)))


def test_real_unknown_is_closed():
    fake, inputs = healthy(BackendKind.REAL)
    del fake.frame["bottom_motor"]["host_fault"]
    reasons = gate_reasons(replace(inputs, frame=fake.telemetry(),
                                   commissioning_disabled=None, motion_confirmed=False))
    assert any("host_fault not reported" in reason for reason in reasons)
    assert any("commissioning state unknown" in reason for reason in reasons)
    assert any("not confirmed" in reason for reason in reasons)


def test_drive_fault_and_excluded_joint():
    fake, inputs = healthy()
    fake.set_interfaces("excluded_motor", discovered=0)
    fake.set_interfaces("bottom_motor", host_fault=5, fault_code=8976, ready=1, feedback_valid=0)
    assert "excluded_motor" not in {row.name for row in drive_rows(fake.telemetry())}
    reasons = gate_reasons(replace(inputs, frame=fake.telemetry()))
    assert "bottom_motor: host fault 5 (drive fault), drive fault code 0x2310" in reasons
    assert "bottom_motor: not operation-enabled (ready=1)" in reasons
    assert "bottom_motor: feedback not valid" in reasons


def test_run_ignores_start_only_requirements():
    _, inputs = healthy(BackendKind.REAL)
    assert gate_reasons(replace(inputs, purpose="run", motion_confirmed=False,
                                mass_kg=None, movement_conflicts=("resource in use",))) == ()
