"""Settings and constants for the RISER Gazebo backend (stdlib only)."""

from __future__ import annotations

from collections.abc import Mapping
import math
from dataclasses import dataclass

DEFAULT_BAG_TOPICS: tuple[str, ...] = (
    "/joint_states",
    "/riser/physical_joint_states",
    "/ankle_wrench_state_broadcaster/dynamic_joint_states",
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
JSB = "joint_state_broadcaster"
WRENCH_STATE_BCAST = "ankle_wrench_state_broadcaster"
WRENCH_PLOT_BCAST = "ankle_wrench_plot_broadcaster"

ANKLE_CONSUMERS = (JSB, WRENCH_STATE_BCAST, WRENCH_PLOT_BCAST)
LAUNCH_READY_CONTROLLERS = (
    JSB,
    CALIBRATION,
    ANKLE_WRENCH,
    WRENCH_STATE_BCAST,
    WRENCH_PLOT_BCAST,
)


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

    @classmethod
    def from_environ(cls, environ: Mapping[str, str]) -> RiserSettings:
        kwargs: dict[str, object] = {}
        ws = environ.get("EXPMASTER_RISER_WS")
        if ws:
            kwargs["workspace_setup"] = ws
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
