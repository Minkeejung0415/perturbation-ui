"""Qt-free, ROS-free contract between the UI and the robot connection service."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol, runtime_checkable


class ConnectionStep(str, Enum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    AWAITING_TRUST = "AWAITING_TRUST"
    KEY_SETUP = "KEY_SETUP"
    CONNECTED = "CONNECTED"
    LOST = "LOST"
    FAILED = "FAILED"


class BringupState(str, Enum):
    UNKNOWN = "UNKNOWN"
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    RUNNING_ATTACHED = "RUNNING_ATTACHED"
    RUNNING_NOT_ATTACHED = "RUNNING_NOT_ATTACHED"
    STOPPING = "STOPPING"
    FAILED = "FAILED"
    STUCK = "STUCK"
    FOREIGN = "FOREIGN"


class MotionState(str, Enum):
    UNKNOWN = "UNKNOWN"
    INHIBITED = "INHIBITED"
    ENABLED = "ENABLED"


class BackendChoice(str, Enum):
    GAZEBO = "gazebo"
    MOCK_BENCH = "mock_bench"
    REAL = "real"


class ConnectionIssue(str, Enum):
    UNREACHABLE = "UNREACHABLE"
    HOST_KEY_MISMATCH = "HOST_KEY_MISMATCH"
    HOST_KEY_REFUSED = "HOST_KEY_REFUSED"
    PASSWORD_REJECTED = "PASSWORD_REJECTED"
    KEY_INSTALL_FAILED = "KEY_INSTALL_FAILED"
    KEY_AUTH_FAILED = "KEY_AUTH_FAILED"
    WORKSPACE_MISSING = "WORKSPACE_MISSING"
    BRINGUP_EXITED = "BRINGUP_EXITED"
    START_TIMEOUT = "START_TIMEOUT"
    INVALID_FIELD = "INVALID_FIELD"
    ROS_NOT_VISIBLE = "ROS_NOT_VISIBLE"
    STOP_NOT_CONFIRMED = "STOP_NOT_CONFIRMED"
    FOREIGN_BRINGUP = "FOREIGN_BRINGUP"
    RUN_LOCKED = "RUN_LOCKED"
    CONNECTION_LOST = "CONNECTION_LOST"
    SPAWNER_LOCK_HELD = "SPAWNER_LOCK_HELD"


ACTION_CONNECT = "connect"
ACTION_DISCONNECT = "disconnect"
ACTION_SETUP_KEY = "setup_key"
ACTION_START_ROBOT = "start_robot"
ACTION_STOP_ROBOT = "stop_robot"
ACTION_ENABLE_MOTION = "enable_motion"
ACTION_INHIBIT_MOTION = "inhibit_motion"
ACTION_SELECT_BACKEND = "select_backend"
ACTION_EDIT_SETTINGS = "edit_settings"


@dataclass(frozen=True)
class HostKeyPrompt:
    host: str
    fingerprint: str
    key_type: str


@dataclass(frozen=True)
class PasswordPrompt:
    """Asks the researcher for a one-time password. Never holds the password itself."""

    user: str
    host: str
    retry: bool = False


@dataclass(frozen=True)
class ConnectionFields:
    backend: BackendChoice = BackendChoice.GAZEBO
    host: str = "riserms"
    user: str = "smplab"
    port: int = 22
    ros_domain_id: int = 63
    enabled_axes: tuple[str, ...] = ("bottom", "hip", "torso")
    pendulum_mode: str = "footplate"
    force_plates: bool = True
    remote_csv_dir: str = "/home/smplab/expmaster-csv"
    remote_workspace: str = "/home/smplab/riser-control/install/setup.bash"


@dataclass(frozen=True)
class RobotConnectionSnapshot:
    step: ConnectionStep = ConnectionStep.DISCONNECTED
    bringup: BringupState = BringupState.UNKNOWN
    motion: MotionState = MotionState.UNKNOWN
    busy: bool = False
    busy_text: str = ""
    allowed: frozenset[str] = frozenset(
        {ACTION_CONNECT, ACTION_SELECT_BACKEND, ACTION_EDIT_SETTINGS}
    )
    prompt: HostKeyPrompt | PasswordPrompt | None = None
    fields: ConnectionFields = field(default_factory=ConnectionFields)
    overridden: tuple[tuple[str, str], ...] = ()  # field name -> env var name
    issue: ConnectionIssue | None = None
    issue_detail: str = ""
    reattached: bool = False
    host_label: str = ""
    key_installed: bool | None = None
    run_locked: bool = False
    start_elapsed_s: float | None = None
    start_budget_s: float = 180.0
    log_tail: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


@runtime_checkable
class RobotConnection(Protocol):
    """UI-facing connection service. Actions only enqueue work and return False when not allowed."""

    def snapshot(self) -> RobotConnectionSnapshot: ...

    def poll(self) -> bool: ...

    def select_backend(self, choice: BackendChoice) -> bool: ...

    def update_fields(self, fields: ConnectionFields) -> tuple[str, ...]:
        """Return "{field}: {reason}" issues; never repairs input silently."""
        ...

    def connect(self) -> bool: ...

    def answer_host_key(self, accept: bool) -> None: ...

    def provide_password(self, password: str | None) -> None:
        """Hand over a one-time password (None cancels). It is never stored."""
        ...

    def setup_key(self) -> bool: ...

    def disconnect(self) -> bool: ...

    def start_robot(self) -> bool: ...

    def stop_robot(self, confirmed: bool) -> bool: ...

    def enable_motion(self, confirmed: bool) -> bool:
        """Returns False when confirmed is False (D-01: motion enable is always explicit)."""
        ...

    def inhibit_motion(self, confirmed: bool) -> bool:
        """Returns False when confirmed is False (D-01)."""
        ...

    def set_run_locked(self, locked: bool) -> None: ...

    def robot_running(self) -> bool: ...

    def save_settings(self) -> None: ...

    def clear_errors(self) -> None: ...

    def shutdown(self, stop_robot: bool = False) -> None:
        """Close the connection. The remote bringup keeps running unless stop_robot=True (D-02)."""
        ...
