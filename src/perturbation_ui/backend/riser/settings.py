"""Settings and constants for the RISER Gazebo backend (stdlib only)."""

from __future__ import annotations

from collections.abc import Mapping
import math
import os
import posixpath
import re
from enum import Enum
from dataclasses import dataclass

DEFAULT_BAG_TOPICS: tuple[str, ...] = (
    "/g5_plot/joint_states",
    "/riser/physical_joint_states",
    "/g5_plot/dynamic_joint_states",
    "/riser/force_plates/left/wrench",
    "/riser/force_plates/right/wrench",
    "/tf",
    "/tf_static",
    "/clock",
    "/expmaster/trial_event",
    # research extension, editable
    "/ankle_wrench_plot_broadcaster/dynamic_joint_states",
    "/riser/plot/ankle_before_perturbation",
    "/riser/plot/ankle_exported",
)

TRIAL_EVENT_TOPIC = "/expmaster/trial_event"
WORLD_NAME = "riser_world"
PARTICIPANT_NAME = "riser_participant"
ANKLE_PIVOT_Z_M = 0.6477

CALIBRATION = "calibration_controller"
ANKLE_WRENCH = "ankle_wrench"
PENDULUM = "inverted_pendulum"
G5_PLOT = "g5_plot"
WRENCH_PLOT_BCAST = "ankle_wrench_plot_broadcaster"

# g5_plot is an unfiltered JointStateBroadcaster: it claims ankle_wrench/* states once reactivated after ankle_wrench.
ANKLE_CONSUMERS = (G5_PLOT, WRENCH_PLOT_BCAST)
LAUNCH_READY_CONTROLLERS = (
    G5_PLOT,
    CALIBRATION,
    ANKLE_WRENCH,
    WRENCH_PLOT_BCAST,
)


DEV_WORKSPACE_RELATIVE = "riser-control/install/setup.bash"
AXES = ("top", "torso", "hip", "bottom")
PENDULUM_MODES = ("footplate", "backboard", "ml")
PENDULUM_ANGLE_JOINT = {
    "footplate": "foot_plate_pitch", "backboard": "backboard_pitch", "ml": "ml_angle",
}
MOTOR_SUFFIX = "_motor"
PROFILE_SUFFIX = "_profile"
G5_PLOT_TOPIC = "/g5_plot/dynamic_joint_states"
ACTIVITY_TOPIC = "/controller_manager/activity"
ROBOT_DESCRIPTION_TOPIC = "/robot_description"
WRENCH_PLOT_TOPIC = f"/{WRENCH_PLOT_BCAST}/dynamic_joint_states"
ACTIVATE_PENDULUM_SRV = f"/{PENDULUM}/activate_pendulum"
# riser-control a6e1541 removed the old return-to-vertical service; ~/return_to_home targets
# home_position_rad, which the UI requires to be 0 because its settle check
# compares the angle against 0.
RETURN_TO_HOME_SRV = f"/{PENDULUM}/return_to_home"
HOME_POSITION_PARAM = "home_position_rad"
SETTLE_ANGLE_RAD = 0.002
SETTLE_RATE_RAD_S = 0.001


DISCOVERY_RANGES = ("SUBNET", "LOCALHOST")


class BackendKind(str, Enum):
    GAZEBO = "gazebo"
    MOCK_BENCH = "mock_bench"
    REAL = "real"


@dataclass(frozen=True)
class KindProfile:
    kind: BackendKind
    launches: bool
    attach: bool
    has_pendulum: bool
    active_at_ready: frozenset[str]
    loaded_at_ready: frozenset[str]
    time_mode: str
    bag_topics: tuple[str, ...]
    default_pendulum_mode: str
    host_fault_required: bool
    label: str


KIND_PROFILES = {
    BackendKind.GAZEBO: KindProfile(
        BackendKind.GAZEBO, True, True, True,
        frozenset({G5_PLOT, ANKLE_WRENCH, WRENCH_PLOT_BCAST}),
        frozenset({CALIBRATION, PENDULUM}), "sim",
        DEFAULT_BAG_TOPICS, "backboard", False, "Gazebo",
    ),
    BackendKind.MOCK_BENCH: KindProfile(
        BackendKind.MOCK_BENCH, True, True, False, frozenset({G5_PLOT}),
        frozenset(), "wall", (G5_PLOT_TOPIC, TRIAL_EVENT_TOPIC),
        "footplate", True, "mock G5 bench",
    ),
    BackendKind.REAL: KindProfile(
        BackendKind.REAL, False, True, True,
        # a6e1541's real launch loads no plotting or joint-state broadcaster
        # controllers; RiserSystem publishes the same telemetry topics itself.
        frozenset({ANKLE_WRENCH}),
        frozenset({CALIBRATION, PENDULUM}), "wall",
        (G5_PLOT_TOPIC, WRENCH_PLOT_TOPIC, TRIAL_EVENT_TOPIC),
        "footplate", True, "REAL ROBOT",
    ),
}


def parse_backend_kind(text: str) -> BackendKind:
    try:
        return BackendKind(text)
    except ValueError:
        raise ValueError("RISER kind must be gazebo, mock_bench, or real") from None


def parse_pendulum_mode(text: str) -> str:
    if text not in PENDULUM_MODES:
        raise ValueError("Pendulum mode must be footplate, backboard, or ml")
    return text


def parse_enabled_axes(text: str) -> tuple[str, ...]:
    axes = tuple(axis.strip() for axis in text.split(","))
    if not set(axes) <= set(AXES) or len(set(axes)) != len(axes):
        raise ValueError("Select unique axes from top, torso, hip, bottom")
    return axes


def parse_robot_host(text: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", text):
        raise ValueError("Robot host must be a host name or SSH alias")
    return text


def parse_remote_dir(text: str) -> str:
    if not re.fullmatch(r"/[A-Za-z0-9_./-]*", text) or ".." in text.split("/") or "//" in text:
        raise ValueError("Remote CSV directory must be a safe absolute POSIX path")
    return text


def parse_discovery_range(text: str) -> str:
    if text not in DISCOVERY_RANGES:
        raise ValueError("EXPMASTER_RISER_DISCOVERY_RANGE must be SUBNET or LOCALHOST")
    return text


def parse_ros_home(text: str) -> str:
    return parse_remote_dir_like(text, "EXPMASTER_RISER_ROS_HOME")


def parse_remote_dir_like(text: str, name: str) -> str:
    if not re.fullmatch(r"/[A-Za-z0-9_./-]*", text) or ".." in text.split("/") or "//" in text:
        raise ValueError(f"{name} must be a safe absolute POSIX path")
    return text


def parse_bag_topics(text: str) -> tuple[str, ...]:
    topics = tuple(t.strip() for t in text.split(",") if t.strip())
    for topic in topics:
        if not topic.startswith("/"):
            raise ValueError(f"bag topic {topic!r} must start with '/'")
    return topics


@dataclass(frozen=True)
class RiserSettings:
    ros_setup: str = "/opt/ros/jazzy/setup.bash"
    workspace_setup: str = (
        "/mnt/c/Users/owner/Documents/riser-control-main/riser-control-main/install/setup.bash"
    )
    cache_root: str = "~/.cache/expmaster/riser"
    headless: bool = False
    ros_domain_id: int | None = None
    ros_discovery_range: str | None = None
    ros_home: str | None = None
    bag_topics: tuple[str, ...] = DEFAULT_BAG_TOPICS
    csv_cap_nm: float = 50.0
    ap_variable: str | None = None
    bag_root: str | None = None
    launch_ready_s: float = 180.0
    homing_s: float = 300.0
    service_s: float = 30.0
    switch_s: float = 20.0
    bag_ready_s: float = 20.0
    settle_hold_sim_s: float = 2.0
    completion_margin_sim_s: float = 0.25
    ros_setup_timeout_s: float = 120.0

    backend_kind: BackendKind = BackendKind.GAZEBO
    pendulum_mode: str | None = None
    enabled_axes: tuple[str, ...] = AXES
    robot_host: str | None = None
    remote_csv_dir: str | None = None
    calibration_s: float = 600.0
    return_settle_s: float = 30.0
    telemetry_stale_s: float = 1.0
    settle_samples: int = 5
    transfer_s: float = 30.0

    @property
    def profile(self) -> KindProfile:
        return KIND_PROFILES[self.backend_kind]

    @property
    def effective_pendulum_mode(self) -> str:
        return self.pendulum_mode or self.profile.default_pendulum_mode

    @property
    def angle_joint(self) -> str:
        return PENDULUM_ANGLE_JOINT[self.effective_pendulum_mode]

    @property
    def effective_bag_topics(self) -> tuple[str, ...]:
        if self.bag_topics != DEFAULT_BAG_TOPICS:
            return self.bag_topics
        return self.profile.bag_topics

    @classmethod
    def from_environ(cls, environ: Mapping[str, str]) -> RiserSettings:
        kwargs: dict[str, object] = {}
        for suffix, field, parse in (
            ("KIND", "backend_kind", parse_backend_kind),
            ("PENDULUM_MODE", "pendulum_mode", parse_pendulum_mode),
            ("ENABLED_AXES", "enabled_axes", parse_enabled_axes),
            ("ROBOT_HOST", "robot_host", parse_robot_host),
            ("REMOTE_CSV_DIR", "remote_csv_dir", parse_remote_dir),
            ("DISCOVERY_RANGE", "ros_discovery_range", parse_discovery_range),
            ("ROS_HOME", "ros_home", parse_ros_home),
        ):
            value = environ.get(f"EXPMASTER_RISER_{suffix}")
            if value is not None:
                kwargs[field] = parse(value)
        ws = environ.get("EXPMASTER_RISER_WS")
        if ws:
            kwargs["workspace_setup"] = ws
        elif environ.get("HOME", "").startswith("/"):
            kwargs["workspace_setup"] = posixpath.join(environ["HOME"], DEV_WORKSPACE_RELATIVE)
        timeout = environ.get("EXPMASTER_RISER_ROS_SETUP_TIMEOUT_S")
        if timeout is not None:
            try:
                seconds = float(timeout)
            except ValueError:
                seconds = math.nan
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("EXPMASTER_RISER_ROS_SETUP_TIMEOUT_S must be finite and positive")
            kwargs["ros_setup_timeout_s"] = seconds
        headless = environ.get("EXPMASTER_RISER_HEADLESS")
        if headless is not None:
            kwargs["headless"] = headless.strip().lower() in ("1", "true")
        topics = environ.get("EXPMASTER_RISER_BAG_TOPICS")
        if topics:
            kwargs["bag_topics"] = parse_bag_topics(topics)
        return cls(**kwargs)  # type: ignore[arg-type]


def effective_discovery_range(settings: RiserSettings) -> str:
    if settings.ros_discovery_range is not None:
        return settings.ros_discovery_range
    return "SUBNET" if settings.backend_kind is BackendKind.REAL else "LOCALHOST"


def effective_ros_home(settings: RiserSettings) -> str:
    """App-private ROS_HOME so the shared ros2_control spawner lock is not contended."""
    if settings.ros_home is not None:
        return settings.ros_home
    return posixpath.join(os.path.expanduser(settings.cache_root), "ros_home")
