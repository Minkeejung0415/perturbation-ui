from dataclasses import replace

import pytest

from fakes_riser import FakeRosPort
from perturbation_ui.backend.riser.calibration import run_calibration
from perturbation_ui.backend.riser.ports import CallResult, LogEvent, RiserError
from perturbation_ui.backend.riser.settings import BackendKind, CALIBRATION, RiserSettings


def setup():
    ros = FakeRosPort.ready_for(BackendKind.GAZEBO)
    ros.params[CALIBRATION] = {"result.bottom_motor.valid": True}
    return ros


def run(ros, **kwargs):
    return run_calibration(ros, motors=("bottom_motor",), angle_joint="backboard_pitch",
                           settings=replace(RiserSettings(), calibration_s=2),
                           clock=ros.mono, sleep=kwargs.pop("sleep", ros.mono.sleep), **kwargs)


def test_calibration_result_and_cleanup():
    ros = setup()
    assert run(ros)["bottom_motor"]["valid"] is True
    assert ros.controllers[CALIBRATION] == "inactive"
    assert [call[1:3] for call in ros.calls if call[0] == "switch_controllers"] == [
        ((CALIBRATION,), ()), ((), (CALIBRATION,)),
    ]
    assert all("bottom_motor" in key for call in ros.calls if call[0] == "get_parameters" for key in call[2])


@pytest.mark.parametrize("name", ["inverted_pendulum", "top_profile"])
def test_movement_conflict(name):
    ros = setup()
    ros.controllers[name] = "active"
    with pytest.raises(RiserError, match=name):
        run(ros)
    assert all(call[0] != "switch_controllers" for call in ros.calls)


def test_activation_refusal():
    ros = setup()
    ros.responses["switch_controllers"] = CallResult(False, "denied")
    with pytest.raises(RiserError, match="denied"):
        run(ros)
    assert sum(call[0] == "switch_controllers" for call in ros.calls) == 1


@pytest.mark.parametrize("mark", ["invalid joint", "invalid motor"])
def test_timeout_requires_both(mark):
    ros = setup()
    if mark == "invalid joint":
        ros.set_interfaces("backboard_pitch", valid=0.)
    else:
        ros.params[CALIBRATION].clear()
    with pytest.raises(RiserError, match="timed out"):
        run(ros)
    assert ros.controllers[CALIBRATION] == "inactive"


def test_stale_logs_drained():
    ros = setup()
    ros.logs.append(LogEvent(CALIBRATION, 40, "previous error"))
    assert run(ros)["bottom_motor"]["valid"] is True


@pytest.mark.parametrize("case", ["error", "abort", "later valid"])
def test_calibration_wait(case):
    ros = setup()
    ros.set_interfaces("backboard_pitch", valid=0.)

    def sleep(dt):
        ros.mono.advance(dt)
        if case == "error":
            ros.logs.append(LogEvent(CALIBRATION, 40, "Calibration stopped"))
        elif case == "later valid":
            ros.set_interfaces("backboard_pitch", valid=1.)

    if case == "later valid":
        assert run(ros, sleep=sleep)["bottom_motor"]["valid"] is True
    else:
        with pytest.raises(RiserError, match="Calibration stopped" if case == "error" else "aborted"):
            run(ros, sleep=sleep, abort=lambda: case == "abort" and ros.mono() > 0)
    assert ros.controllers[CALIBRATION] == "inactive"
