"""Validated argv builders; only the fixed environment probe uses a shell."""
import math
import os.path
import posixpath
import re
import shlex

from .paths import require_safe_abs_path, session_cache_dir
from .ports import RiserError
from perturbation_ui.backend.riser.settings import (
    ANKLE_PIVOT_Z_M, AXES, PARTICIPANT_NAME, PENDULUM, WORLD_NAME,
    parse_enabled_axes, parse_pendulum_mode,
)

BAG_READY_PATTERNS = ("Subscribed to topic", "Listening for topics")


def legacy_launch_argv(merged_path: str, headless: bool = False) -> list[str]:
    return ["ros2", "launch", "riser_bringup", "control.launch.py",
            "backend:=gazebo", "command_mode:=actuator_position", "calibrate:=true", "human:=true",
            "controllers_file:=" + require_safe_abs_path(merged_path),
            "plot:=false",
            "plot_telemetry:=true",
            "wrench_input:=false",
            "headless:=" + str(headless).lower()]


def _enabled_axes_arg(enabled_axes: tuple[str, ...]) -> str:
    try:
        return ",".join(parse_enabled_axes(",".join(enabled_axes)))
    except ValueError as exc:
        raise RiserError(str(exc)) from exc


def launch_argv(
    merged_path: str, headless: bool = False, *,
    pendulum_mode: str = "backboard", enabled_axes: tuple[str, ...] = AXES,
) -> list[str]:
    axes = _enabled_axes_arg(enabled_axes)
    try:
        parse_pendulum_mode(pendulum_mode)
    except ValueError as exc:
        raise RiserError(str(exc)) from exc
    required = {"backboard": ("top",), "footplate": ("bottom",), "ml": ("torso", "hip")}
    if not set(required[pendulum_mode]) <= set(enabled_axes):
        names = " and ".join(required[pendulum_mode])
        raise RiserError(f"{pendulum_mode} mode needs the {names} axis enabled")
    return ["ros2", "launch", "riser_bringup", "control.launch.py",
            "backend:=gazebo", "human:=true", f"pendulum_mode:={pendulum_mode}",
            f"enabled_axes:={axes}", "controllers_file:=" + require_safe_abs_path(merged_path),
            "plot:=false", "plot_telemetry:=true", "wrench_input:=false",
            "headless:=" + str(headless).lower()]


def mock_bench_launch_argv(*, enabled_axes: tuple[str, ...]) -> list[str]:
    return ["ros2", "launch", "riser_bringup", "ethercat.launch.py",
            "drive_backend:=mock", f"enabled_axes:={_enabled_axes_arg(enabled_axes)}"]


def spawner_argv(merged_path: str) -> list[str]:
    return ["ros2", "run", "controller_manager", "spawner", PENDULUM,
            "--inactive", "--param-file", require_safe_abs_path(merged_path)]


def spawn_participant_argv(sdf_text: str, pitch_rad: float) -> list[str]:
    if not math.isfinite(pitch_rad) or abs(pitch_rad) > .05:
        raise RiserError("participant pitch must be finite and within 0.05 rad")
    return ["ros2", "run", "ros_gz_sim", "create", "-world", WORLD_NAME,
            "-name", PARTICIPANT_NAME, "-z", str(ANKLE_PIVOT_Z_M),
            "-P", f"{pitch_rad:.6f}", "-string", sdf_text]


def bag_record_argv(out_dir: str, topics, *, use_sim_time: bool = True) -> list[str]:
    topics = list(topics)
    if not topics or any(not re.fullmatch(r"/[A-Za-z0-9_/]+", t) for t in topics):
        raise RiserError("recording topics must be nonempty absolute ROS topic names")
    return ["ros2", "bag", "record", "-o", require_safe_abs_path(out_dir),
            "-s", "mcap", *(["--use-sim-time"] if use_sim_time else []), *topics]


def unique_bag_dir(root, session, trial_index, stamp, exists=os.path.exists) -> str:
    root = require_safe_abs_path(root)
    # Validate both untrusted filename components with the same path-component rule.
    session_cache_dir(root, session, root)
    session_cache_dir(root, stamp, root)
    if isinstance(trial_index, bool) or not isinstance(trial_index, int) or trial_index < 0:
        raise RiserError("trial_index must be a nonnegative integer")
    base = posixpath.join(root, f"{session}_trial{trial_index:02d}_{stamp}")
    path, suffix = base, 2
    while exists(path):
        path = f"{base}_{suffix}"
        suffix += 1
    return path


def bag_finalized(directory, exists=os.path.exists) -> bool:
    return exists(posixpath.join(require_safe_abs_path(directory), "metadata.yaml"))


def ros_env_probe_argv(settings) -> list[str]:
    ros = shlex.quote(require_safe_abs_path(settings.ros_setup))
    workspace = shlex.quote(require_safe_abs_path(settings.workspace_setup))
    return ["bash", "-c", f"source {ros} && source {workspace} && env -0"]


def parse_env0(output: bytes) -> dict[str, str]:
    env = {}
    for item in output.split(b"\0"):
        if b"=" in item:
            key, value = item.split(b"=", 1)
            env[key.decode()] = value.decode()
    return env


def pkg_share_argv(package: str) -> list[str]:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", package):
        raise RiserError(f"invalid ROS package name: {package!r}")
    return ["ros2", "pkg", "prefix", "--share", package]


def apply_ros_env_overrides(env, ros_domain_id=None, discovery_range=None, ros_home=None) -> dict[str, str]:
    result = dict(env, RCUTILS_COLORIZED_OUTPUT="0", PYTHONUNBUFFERED="1")
    if ros_domain_id is not None:
        if isinstance(ros_domain_id, bool) or not isinstance(ros_domain_id, int) or not 0 <= ros_domain_id <= 232:
            raise RiserError("ROS_DOMAIN_ID must be an integer between 0 and 232")
        result["ROS_DOMAIN_ID"] = str(ros_domain_id)
    if discovery_range is not None:
        if discovery_range not in ("SUBNET", "LOCALHOST"):
            raise RiserError("ROS_AUTOMATIC_DISCOVERY_RANGE must be SUBNET or LOCALHOST")
        result["ROS_AUTOMATIC_DISCOVERY_RANGE"] = discovery_range
    if ros_home is not None:
        result["ROS_HOME"] = require_safe_abs_path(ros_home)
    return result
