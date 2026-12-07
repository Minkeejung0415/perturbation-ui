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

def test_start_marker_waits_for_recorder_and_checks_acknowledgement(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from perturbation_ui.backend.riser.ports import TrialMarkerError
    from perturbation_ui.backend.riser.ros_port import RclpyRosPort

    port = RclpyRosPort()
    port._node = Mock()
    port._publisher = Mock()
    port._types = {"String": SimpleNamespace, "RclpyDuration": SimpleNamespace}
    port._node.get_subscriptions_info_by_topic.side_effect = [
        [SimpleNamespace(node_name="other_listener")],
        [SimpleNamespace(node_name="rosbag2_recorder")],
    ]
    port._publisher.get_subscription_count.return_value = 1
    port._publisher.wait_for_all_acked.return_value = False
    with pytest.raises(TrialMarkerError, match="playback_started marker acknowledgement"):
        port.publish_trial_event({"event": "playback_started"})
    assert port._node.get_subscriptions_info_by_topic.call_count == 2
    port._publisher.publish.assert_called_once()


def test_finish_marker_refuses_without_recorder():
    from unittest.mock import Mock
    from perturbation_ui.backend.riser.ports import TrialMarkerError
    from perturbation_ui.backend.riser.ros_port import RclpyRosPort

    port = RclpyRosPort()
    port._node = Mock()
    port._publisher = Mock()
    port._node.get_subscriptions_info_by_topic.return_value = []
    with pytest.raises(TrialMarkerError, match="recorder subscription unavailable"):
        port.wait_for_trial_recorder(timeout_s=0)
    port._publisher.publish.assert_not_called()

@pytest.mark.ros
@pytest.mark.skipif(
    not os.getenv("RISER_WS") or not os.getenv("RISER_RECORDER_TEST_DOMAIN")
    or importlib.util.find_spec("rclpy") is None
    or importlib.util.find_spec("rosbag2_py") is None,
    reason="requires sourced Jazzy, RISER_WS and an isolated RISER_RECORDER_TEST_DOMAIN",
)
def test_consecutive_live_bags_only_receive_their_own_markers(tmp_path, monkeypatch):
    import json
    from rosbag2_py import ConverterOptions, SequentialReader, StorageOptions
    from rclpy.serialization import deserialize_message
    from std_msgs.msg import String

    from perturbation_ui.backend.riser.process_port import SubprocessProcessPort
    from perturbation_ui.backend.riser.settings import RiserSettings, TRIAL_EVENT_TOPIC
    from perturbation_ui.backend.riser.trial import start_recording, stop_recording

    monkeypatch.setenv("ROS_DOMAIN_ID", os.environ["RISER_RECORDER_TEST_DOMAIN"])
    monkeypatch.setenv("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")
    port = RclpyRosPort()
    settings = RiserSettings()
    proc = SubprocessProcessPort(settings)
    try:
        port.set_time_mode("wall")
        port.connect(os.environ)
        for index in (1, 2):
            bag = str(tmp_path / f"trial-{index}")
            recorder = start_recording(proc, os.environ, bag, [TRIAL_EVENT_TOPIC],
                                       settings=settings, use_sim_time=False)
            try:
                port.publish_trial_event({"event": "playback_started", "trial": index})
                stop_recording(port, proc, recorder, bag, completed=True, trial_index=index, csv_path=None)
            finally:
                if recorder.poll() is None:
                    proc.stop(recorder)
            reader = SequentialReader()
            reader.open(StorageOptions(uri=bag, storage_id="mcap"), ConverterOptions("", ""))
            events = []
            while reader.has_next():
                _, data, _ = reader.read_next()
                marker = json.loads(deserialize_message(data, String).data)
                events.append((marker["trial"], marker["event"]))
            assert events == [(index, "playback_started"), (index, "trial_finished")]
    finally:
        port.close()
