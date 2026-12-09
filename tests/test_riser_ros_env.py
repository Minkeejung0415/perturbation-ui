import os
import shutil
import subprocess
import sys
import textwrap
import time

import pytest

from perturbation_ui.backend.riser import ros_port
from perturbation_ui.backend.riser.commands import apply_ros_env_overrides
from perturbation_ui.backend.riser.ports import RiserError
from perturbation_ui.backend.riser.process_port import SubprocessProcessPort
from perturbation_ui.backend.riser.settings import (
    BackendKind, RiserSettings, effective_discovery_range, effective_ros_home,
)


def test_overrides_set_domain_and_range():
    env = apply_ros_env_overrides({}, 63, "SUBNET")
    assert env["ROS_DOMAIN_ID"] == "63"
    assert env["ROS_AUTOMATIC_DISCOVERY_RANGE"] == "SUBNET"


def test_overrides_leave_inherited_range_untouched():
    env = apply_ros_env_overrides({"ROS_AUTOMATIC_DISCOVERY_RANGE": "OFF"}, None, None)
    assert env["ROS_AUTOMATIC_DISCOVERY_RANGE"] == "OFF"
    assert "ROS_HOME" not in env


@pytest.mark.parametrize("bad", ["off", "SUBNET ", "", "LOCAL"])
def test_overrides_reject_bad_range(bad):
    with pytest.raises(RiserError):
        apply_ros_env_overrides({}, None, bad)


@pytest.mark.parametrize("kind,expected", [
    (BackendKind.REAL, "SUBNET"),
    (BackendKind.GAZEBO, "LOCALHOST"),
    (BackendKind.MOCK_BENCH, "LOCALHOST"),
])
def test_effective_range_per_kind(kind, expected):
    assert effective_discovery_range(RiserSettings(backend_kind=kind)) == expected


def test_explicit_range_wins():
    s = RiserSettings(backend_kind=BackendKind.REAL, ros_discovery_range="LOCALHOST")
    assert effective_discovery_range(s) == "LOCALHOST"


def test_from_environ_range():
    s = RiserSettings.from_environ({"EXPMASTER_RISER_DISCOVERY_RANGE": "SUBNET"})
    assert s.ros_discovery_range == "SUBNET"
    with pytest.raises(ValueError):
        RiserSettings.from_environ({"EXPMASTER_RISER_DISCOVERY_RANGE": "OFF"})


def _port(settings, tmp_path):
    runs = []
    port = SubprocessProcessPort(settings, run=lambda *a, **k: runs.append(a))
    port.which = lambda exe, env: "/usr/bin/ros2"
    return port


def test_process_port_env_and_reconfigure(tmp_path, monkeypatch):
    monkeypatch.setenv("ROS_DISTRO", "jazzy")
    monkeypatch.setenv("AMENT_PREFIX_PATH", "")
    home = str(tmp_path / "rh")
    settings = RiserSettings(backend_kind=BackendKind.REAL, ros_domain_id=63, cache_root=str(tmp_path),
                             ros_home=home.replace("\\", "/"))
    port = SubprocessProcessPort(settings, run=_probe_run)
    env = port.ros_env()
    assert env["ROS_AUTOMATIC_DISCOVERY_RANGE"] == "SUBNET"
    assert env["ROS_DOMAIN_ID"] == "63"
    port.reconfigure(RiserSettings(backend_kind=BackendKind.GAZEBO, ros_domain_id=7, cache_root=str(tmp_path),
                                   ros_home=home.replace("\\", "/")))
    env = port.ros_env()
    assert env["ROS_AUTOMATIC_DISCOVERY_RANGE"] == "LOCALHOST"
    assert env["ROS_DOMAIN_ID"] == "7"


def _probe_run(argv, **kwargs):
    class R:
        returncode = 0
        stdout = b"PATH=/bin\0"
        stderr = b""
    return R()


def test_export_ros_identity_copies_only_two_keys():
    target = {}
    ros_port.export_ros_identity(
        {"ROS_DOMAIN_ID": "5", "ROS_AUTOMATIC_DISCOVERY_RANGE": "SUBNET", "PATH": "/x"}, target)
    assert target == {"ROS_DOMAIN_ID": "5", "ROS_AUTOMATIC_DISCOVERY_RANGE": "SUBNET"}
    target = {}
    ros_port.export_ros_identity({"PATH": "/x"}, target)
    assert target == {}


class _FakeRclpy:
    """Stands in for the lazy rclpy imports is overkill; test the guard directly."""


@pytest.mark.parametrize("per_context", [True, False])
def test_range_change_guard(monkeypatch, per_context):
    monkeypatch.setattr(ros_port, "DISCOVERY_RANGE_PER_CONTEXT", per_context)
    port = ros_port.RclpyRosPort()
    port._range_used = "LOCALHOST"
    if per_context:
        port.check_range_change({"ROS_AUTOMATIC_DISCOVERY_RANGE": "SUBNET"})
    else:
        with pytest.raises(RiserError, match="Close and reopen ExpMaster"):
            port.check_range_change({"ROS_AUTOMATIC_DISCOVERY_RANGE": "SUBNET"})
    port.check_range_change({"ROS_AUTOMATIC_DISCOVERY_RANGE": "LOCALHOST"})
    ros_port.RclpyRosPort().check_range_change({"ROS_AUTOMATIC_DISCOVERY_RANGE": "SUBNET"})


# Cross-process DDS discovery is unreliable under mirrored WSL, so the peer lives in the same
# process as the subject. In-process, a LOCALHOST context discovers another LOCALHOST context
# while an OFF context discovers nothing, which is enough to observe whether the range is
# re-read for every new Context.
SUBJECT = textwrap.dedent("""
    import os, time
    import rclpy
    from rclpy.context import Context
    from std_msgs.msg import String

    def init(rng):
        os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = rng
        ctx = Context()
        rclpy.init(args=[], context=ctx)
        return ctx

    def sees(node, timeout):
        end = time.time() + timeout
        while time.time() < end:
            if "/expmaster_spike" in dict(node.get_topic_names_and_types()):
                return True
            time.sleep(0.2)
        return False

    peer_ctx = init("LOCALHOST")
    peer = rclpy.create_node("spike_peer", context=peer_ctx)
    peer.create_publisher(String, "/expmaster_spike", 1)
    c1 = init("OFF")
    n1 = rclpy.create_node("spike_off", context=c1)
    first = sees(n1, 5)
    n1.destroy_node()
    rclpy.shutdown(context=c1)
    c2 = init("LOCALHOST")
    n2 = rclpy.create_node("spike_localhost", context=c2)
    second = sees(n2, 10)
    n2.destroy_node()
    rclpy.shutdown(context=c2)
    rclpy.shutdown(context=peer_ctx)
    print("RESULT", first, second, flush=True)
""")


ROS_SETUP = "/opt/ros/jazzy/setup.bash"


def _ros_argv(code):
    # Source Jazzy so rclpy resolves even when the caller's PYTHONPATH is customised.
    return ["bash", "-c", f"source {ROS_SETUP} && exec {sys.executable} -c \"$0\"", code]


@pytest.mark.ros
def test_discovery_range_is_reread_per_context(tmp_path):
    if sys.platform != "linux" or not os.path.isfile(ROS_SETUP):
        pytest.skip("no ROS 2 Jazzy installation")
    env = dict(os.environ, ROS_DOMAIN_ID="151", ROS_HOME=str(tmp_path / "rh"),
               ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST")
    result = subprocess.run(_ros_argv(SUBJECT), env=env, capture_output=True, text=True, timeout=90)
    line = [ln for ln in result.stdout.splitlines() if ln.startswith("RESULT")]
    assert line, result.stdout + result.stderr
    first, second = line[0].split()[1:]
    print("SPIKE", first, second)
    assert first == "False"
    assert (second == "True") == ros_port.DISCOVERY_RANGE_PER_CONTEXT
