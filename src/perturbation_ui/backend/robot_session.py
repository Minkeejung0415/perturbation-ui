"""Qt-free, ROS-free contract between the UI and a RISER robot session."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from perturbation_ui.backend.library.models import LibraryMetadata


class SessionStep(str, Enum):
    DISCONNECTED = "DISCONNECTED"
    LAUNCHING = "LAUNCHING"
    CONNECTED = "CONNECTED"
    HOMING = "HOMING"
    HOMED = "HOMED"
    EMPTY_TARED = "EMPTY_TARED"
    PARTICIPANT_SPAWNED = "PARTICIPANT_SPAWNED"
    WEIGHED = "WEIGHED"
    ENGAGED = "ENGAGED"
    TRIAL_ACTIVE = "TRIAL_ACTIVE"
    HOLDING = "HOLDING"
    RETURNING_HOME = "RETURNING_HOME"
    STOPPING = "STOPPING"
    ERROR = "ERROR"


ACTION_LAUNCH = "launch"
ACTION_ATTACH = "attach"
ACTION_TARE_EMPTY = "tare_empty"
ACTION_SPAWN = "spawn_participant"
ACTION_WEIGH = "weigh"
ACTION_ENGAGE = "engage"
ACTION_ABORT_MOTION = "abort_motion"
ACTION_RETURN_HOME = "return_home"
ACTION_OPEN_PLOT = "open_live_plot"
ACTION_STOP = "stop"
ACTION_CALIBRATE = "calibrate"
ACTION_CONFIRM_MOTION = "confirm_motion_enable"
ACTION_APPLY_PENDULUM = "apply_pendulum_parameters"

ROLE_AP_TORQUE = "AP ankle torque -> RISER ankle_wrench torque.x"
ROLE_PREVIEW_ONLY = "preview only (not sent to RISER)"


class PendulumState(str, Enum):
    INACTIVE = "INACTIVE"
    VERTICAL = "VERTICAL"
    PENDULUM_ACTIVE = "PENDULUM_ACTIVE"
    RETURN_TO_VERTICAL = "RETURN_TO_VERTICAL"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class DriveRow:
    name: str
    ready: float | None = None
    feedback_valid: float | None = None
    host_fault: float | None = None
    host_fault_text: str = ""
    fault_code: float | None = None
    discovered: float | None = None
    reverse_limit: float | None = None
    forward_limit: float | None = None
    position: float | None = None


@dataclass(frozen=True)
class RobotSessionSnapshot:
    step: SessionStep = SessionStep.DISCONNECTED
    busy: bool = False
    busy_text: str = ""
    attached: bool = False
    subject_mass_kg: float | None = None
    mass_source: str | None = None  # "measured", "carried" or "override"
    controllers: tuple[tuple[str, str], ...] = ()
    allowed: frozenset[str] = frozenset({ACTION_LAUNCH, ACTION_ATTACH})
    errors: tuple[str, ...] = ()
    log_tail: tuple[str, ...] = ()
    ap_variable: str | None = None
    bag_root: str | None = None
    last_bag_dir: str | None = None
    plot_status: str = "PlotJuggler not running"
    sim_time_s: float | None = None
    backend_kind: str = "gazebo"
    pendulum_state: PendulumState = PendulumState.UNKNOWN
    pendulum_mode: str | None = None
    drives: tuple[DriveRow, ...] = ()
    joint_positions: tuple[tuple[str, float, float], ...] = ()
    calibrated: bool | None = None
    wrench_valid: bool | None = None
    commissioning_inhibited: bool | None = None
    motion_confirmed: bool = False
    gate_reasons: tuple[str, ...] = ()
    telemetry_age_s: float | None = None
    ros_domain_id: str | None = None
    pendulum_hard_bounds: tuple[float, float] | None = None


@runtime_checkable
class RobotSession(Protocol):
    """What the UI may ask of a RISER session.

    Every action method only enqueues work and returns False when the action
    is not in `snapshot().allowed`.
    """

    def snapshot(self) -> RobotSessionSnapshot: ...

    def launch(self, headless: bool = False) -> bool: ...

    def attach(self) -> bool: ...

    def tare_empty(self) -> bool: ...

    def spawn_participant(self) -> bool: ...

    def weigh(self) -> bool: ...

    def engage(self) -> bool: ...

    def abort_motion(self) -> bool: ...

    def return_home(self) -> bool: ...

    def open_live_plot(self) -> bool: ...

    def stop(self) -> bool: ...

    def set_ap_variable(self, name: str | None) -> tuple[str, ...]: ...

    def set_bag_root(self, path: str) -> tuple[str, ...]: ...

    def channel_roles(
        self, metadata: LibraryMetadata | None
    ) -> tuple[tuple[str, str], ...]: ...

    def clear_errors(self) -> None: ...

    def shutdown(self) -> None: ...

    def calibrate(self, confirmed: bool = False) -> bool: ...
    def confirm_motion_enable(self) -> bool: ...
    def apply_pendulum_parameters(self) -> bool: ...
