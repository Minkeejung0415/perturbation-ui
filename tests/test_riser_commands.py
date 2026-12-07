import shlex
import pytest
from perturbation_ui.backend.riser.commands import (
    mock_bench_launch_argv, launch_argv, spawner_argv, spawn_participant_argv, bag_record_argv,
    unique_bag_dir, bag_finalized, BAG_READY_PATTERNS, ros_env_probe_argv,
    parse_env0, pkg_share_argv, apply_ros_env_overrides,
)
from perturbation_ui.backend.riser.ports import RiserError
from perturbation_ui.backend.riser.settings import RiserSettings


def test_launch_and_spawner():
    path = "/home/u/a b/controllers.merged.yaml"
    assert launch_argv(path, False) == ["ros2", "launch", "riser_bringup", "control.launch.py",
        "backend:=gazebo", "human:=true", "pendulum_mode:=backboard",
        "enabled_axes:=top,torso,hip,bottom",
        f"controllers_file:={path}", "plot:=false", "plot_telemetry:=true", "wrench_input:=false", "headless:=false"]
    assert launch_argv(path, True)[-1] == "headless:=true"
    assert spawner_argv(path) == ["ros2", "run", "controller_manager", "spawner",
        "inverted_pendulum", "--inactive", "--param-file", path]
    with pytest.raises(RiserError):
        launch_argv("relative", False)


def test_spawn():
    assert spawn_participant_argv("<sdf/>", .0012) == ["ros2", "run", "ros_gz_sim", "create",
        "-world", "riser_world", "-name", "riser_participant", "-z", "0.6477", "-P", "0.001200", "-string", "<sdf/>"]


@pytest.mark.parametrize("pitch", [float("nan"), float("inf"), -.051, .051])
def test_bad_pitch(pitch):
    with pytest.raises(RiserError):
        spawn_participant_argv("<sdf/>", pitch)


def test_bag_command_and_finalization():
    assert bag_record_argv("/bags/one", ["/clock"]) == ["ros2", "bag", "record", "-o", "/bags/one", "-s", "mcap", "--use-sim-time", "/clock"]
    assert bag_finalized("/bags/one", exists=lambda p: p == "/bags/one/metadata.yaml")
    assert not bag_finalized("/bags/one", exists=lambda p: False)
    assert "Subscribed to topic" in BAG_READY_PATTERNS
    assert "Listening for topics" in BAG_READY_PATTERNS


@pytest.mark.parametrize("topics", [[], ["clock"], ["/a;evil"], ["/bad\n"]])
def test_bad_topics(topics):
    with pytest.raises(RiserError):
        bag_record_argv("/bags/one", topics)


def test_unique_dir():
    base = "/home/u/bags/s1_trial02_20261127-101500"
    assert unique_bag_dir("/home/u/bags", "s1", 2, "20261127-101500", exists=lambda p: False) == base
    assert unique_bag_dir("/home/u/bags", "s1", 2, "20261127-101500", exists=lambda p: p in (base, base + "_2")) == base + "_3"


def test_env_probe_quotes_paths():
    settings = RiserSettings(workspace_setup="/home/u/a b/$(evil)/setup.bash")
    argv = ros_env_probe_argv(settings)
    assert argv == ["bash", "-c", "source /opt/ros/jazzy/setup.bash && source " + shlex.quote(settings.workspace_setup) + " && env -0"]
    assert parse_env0(b"A=1\0B=x=y\0") == {"A": "1", "B": "x=y"}
    with pytest.raises(RiserError):
        ros_env_probe_argv(RiserSettings(workspace_setup="relative"))


def test_package_and_env():
    assert pkg_share_argv("riser_bringup") == ["ros2", "pkg", "prefix", "--share", "riser_bringup"]
    with pytest.raises(RiserError):
        pkg_share_argv("bad;command")
    original = {"PATH": "/bin"}
    env = apply_ros_env_overrides(original, None)
    assert env["RCUTILS_COLORIZED_OUTPUT"] == "0" and env["PYTHONUNBUFFERED"] == "1"
    assert "ROS_DOMAIN_ID" not in env and original == {"PATH": "/bin"}
    assert apply_ros_env_overrides(env, 7)["ROS_DOMAIN_ID"] == "7"

def test_mock_bench_and_wall_clock_recording():
    assert mock_bench_launch_argv(enabled_axes=("bottom",)) == [
        "ros2", "launch", "riser_bringup", "ethercat.launch.py",
        "drive_backend:=mock", "enabled_axes:=bottom",
    ]
    assert "--use-sim-time" not in bag_record_argv("/abs/bag", ["/state"], use_sim_time=False)
