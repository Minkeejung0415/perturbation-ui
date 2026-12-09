import pytest

from perturbation_ui.backend.riser.movement import ankle_consumers, movement_conflicts, switch_refusal_text
from perturbation_ui.backend.riser.ports import CallResult, ControllerInfo


@pytest.mark.parametrize("purpose", ["arm", "start", "calibrate"])
def test_profile_claim(purpose):
    assert movement_conflicts([ControllerInfo("motor_profile", "active")], purpose) == (
        f"motor_profile is active and moves an axis: deactivate it (g5_console) before {purpose}",
    )


@pytest.mark.parametrize("state", ["inactive", "unconfigured"])
def test_idle_profile(state):
    assert movement_conflicts([ControllerInfo("motor_profile", state)], "arm") == ()


def test_unknown_purpose():
    with pytest.raises(ValueError):
        movement_conflicts([], "move")


def test_lifecycle_conflicts():
    assert "still active" in movement_conflicts([ControllerInfo("calibration_controller", "active")], "start")[0]
    assert "must be inactive" in movement_conflicts([ControllerInfo("inverted_pendulum", "active")], "calibrate")[0]


def test_other_claims():
    controller = ControllerInfo("other", "active", claimed_interfaces=("axis/position",))
    assert movement_conflicts([controller], "arm") == ("other claims axis/position: only one movement at a time",)


def test_live_ankle_consumers():
    controllers = [
        ControllerInfo("g5_plot", "active"),
        ControllerInfo("ankle_wrench_plot_broadcaster", "active"),
        ControllerInfo("ankle_wrench_state_broadcaster", "inactive"),
        ControllerInfo("inverted_pendulum", "active", required_state_interfaces=("ankle_wrench/valid",)),
        ControllerInfo("consumer", "active", required_state_interfaces=("ankle_wrench/valid",)),
    ]
    assert ankle_consumers(controllers) == ("ankle_wrench_plot_broadcaster", "consumer", "g5_plot")


@pytest.mark.parametrize("message", ["refused", ""])
def test_switch_refusal(message):
    expected = message or "no message from controller_manager"
    assert switch_refusal_text(CallResult(False, message), ["a"], ["b"]) == (
        f"switch_controller refused (activate [a], deactivate [b]): {expected}"
    )


def test_real_controller_set_has_no_ankle_consumers():
    controllers = [ControllerInfo("ankle_wrench", "active"), ControllerInfo("calibration_controller", "inactive"),
                   ControllerInfo("inverted_pendulum", "inactive")]
    assert ankle_consumers(controllers) == ()
