import ast
import builtins
import importlib.util
import os
from pathlib import Path
import pytest
from perturbation_ui.backend.riser.ros_port import RclpyRosPort, parameter_value_fields
from perturbation_ui.backend.riser.ports import RiserError


@pytest.mark.parametrize("value, expected", [(True, ("bool", True)), (3.0, ("double", 3.0)),
    (250, ("integer", 250)), ("/x.csv", ("string", "/x.csv"))])
def test_parameter_types(value, expected):
    assert parameter_value_fields(value) == expected


@pytest.mark.parametrize("value", [None, [], {}, float("nan")])
def test_bad_parameter(value):
    with pytest.raises(RiserError):
        parameter_value_fields(value)


def test_no_module_level_ros_imports():
    import perturbation_ui.backend.riser.ros_port as module
    tree = ast.parse(Path(module.__file__).read_text())
    banned = {"rclpy", "std_msgs", "sensor_msgs", "rcl_interfaces", "controller_manager_msgs", "std_srvs", "rosgraph_msgs", "builtin_interfaces"}
    for statement in tree.body:
        if isinstance(statement, ast.Import):
            assert all(n.name.split(".")[0] not in banned for n in statement.names)
        if isinstance(statement, ast.ImportFrom):
            assert (statement.module or "").split(".")[0] not in banned


def test_missing_ros(monkeypatch):
    original = builtins.__import__
    def importing(name, *args, **kwargs):
        if name.startswith("rclpy"):
            raise ImportError("missing ROS")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", importing)
    with pytest.raises(RiserError, match="^ROS 2 is not available"):
        RclpyRosPort().connect({})


@pytest.mark.ros
@pytest.mark.skipif(not os.getenv("RISER_WS") or importlib.util.find_spec("rclpy") is None,
                    reason="requires sourced ROS and RISER_WS")
def test_ros_smoke():
    port = RclpyRosPort()
    try:
        port.connect({})
        assert port.sim_time_s() is None or isinstance(port.sim_time_s(), float)
    finally:
        port.close()
    assert not port._thread.is_alive()

def test_dev_message_conversions_and_clock():
    from types import SimpleNamespace as Msg
    from perturbation_ui.backend.riser.ports import DevRosPort
    from perturbation_ui.backend.riser.ros_port import (
        RclpyRosPort, activity_from_message, controller_info_from_state,
        frame_from_dynamic_joint_state,
    )

    port = RclpyRosPort()
    assert isinstance(port, DevRosPort)
    assert port.now_s() is None
    port.set_time_mode("wall")
    assert isinstance(port.now_s(), float)
    with pytest.raises(ValueError):
        port.set_time_mode("bogus")
    frame = frame_from_dynamic_joint_state(
        Msg(joint_names=["bottom_motor"], interface_values=[Msg(interface_names=["ready"], values=[2.])]), 1.,
    )
    assert frame.value("bottom_motor", "ready") == 2.
    events = activity_from_message(Msg(controllers=[Msg(name="g5_plot", state=Msg(label="active"))]), 2.)
    assert events[0].state == "active"
    info = controller_info_from_state(Msg(name="profile", state="active", claimed_interfaces=["axis/velocity"]))
    assert info.claimed_interfaces == ("axis/velocity",)
