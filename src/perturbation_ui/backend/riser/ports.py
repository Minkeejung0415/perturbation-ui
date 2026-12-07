"""Port contracts for the RISER Gazebo backend (stdlib only, no ROS, no Qt)."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from perturbation_ui.backend.compiler import TrialPlan
    from perturbation_ui.backend.library.models import LibraryMetadata

LOG_DEBUG = 10
LOG_INFO = 20
LOG_WARN = 30
LOG_ERROR = 40
LOG_FATAL = 50

TRIAL_PHASES = (
    "idle",
    "preparing",
    "prepared",
    "starting",
    "playing",
    "returning",
    "finished",
    "failed",
    "backend_abort",
)


class RiserError(RuntimeError):
    """A RISER failure; the message is shown verbatim in the UI error panel."""


class TrialMarkerError(RiserError):
    """A trial marker could not be confirmed by the recording subscriber."""


@dataclass(frozen=True)
class ControllerInfo:
    name: str
    state: str
    type: str = ""
    claimed_interfaces: tuple[str, ...] = ()
    required_state_interfaces: tuple[str, ...] = ()


@dataclass(frozen=True)
class CallResult:
    ok: bool
    message: str = ""


@dataclass(frozen=True)
class ParamResult:
    name: str
    ok: bool
    reason: str = ""


@dataclass(frozen=True)
class LogEvent:
    logger: str
    level: int
    text: str
    sim_time_s: float | None = None


@dataclass(frozen=True)
class JointSample:
    position: float
    velocity: float
    sim_time_s: float | None


@dataclass(frozen=True)
class TrialStatus:
    """Trial progress measured in the session clock (simulation or wall time)."""

    phase: str = "idle"
    error: str | None = None
    sim_now_s: float | None = None
    playback_started_sim_s: float | None = None
    sample_period_s: float = 0.0
    sample_count: int = 0
    bag_dir: str | None = None
    abort_reason: str | None = None

    def __post_init__(self) -> None:
        if self.phase not in TRIAL_PHASES:
            raise ValueError(
                f"unknown trial phase {self.phase!r}; expected one of {TRIAL_PHASES}"
            )


@runtime_checkable
class RosPort(Protocol):
    """ROS access used by the RISER worker.

    Service-calling methods block (with their own timeout) and are called only
    from RISER worker threads (the normal job thread and the abort thread may
    call concurrently, so implementations must be thread-safe), never from the
    Qt thread. `is_connected`, `sim_time_s`, `controller_manager_available`,
    `physical_joint` and `drain_logs` are non-blocking snapshot reads safe from
    any thread.
    """

    def connect(self, env: Mapping[str, str]) -> None: ...

    def close(self) -> None: ...

    def is_connected(self) -> bool: ...

    def sim_time_s(self) -> float | None: ...

    def controller_manager_available(self) -> bool: ...

    def list_controllers(self, timeout_s: float) -> tuple[ControllerInfo, ...]: ...

    def switch_controllers(
        self, activate: Sequence[str], deactivate: Sequence[str], timeout_s: float
    ) -> CallResult: ...

    def configure_controller(self, name: str, timeout_s: float) -> CallResult: ...

    def set_parameters(
        self,
        node: str,
        values: Mapping[str, bool | int | float | str],
        timeout_s: float,
    ) -> tuple[ParamResult, ...]: ...

    def get_parameters(
        self, node: str, names: Sequence[str], timeout_s: float
    ) -> dict[str, object]: ...

    def call_trigger(self, service: str, timeout_s: float) -> CallResult: ...

    def call_set_bool(self, service: str, data: bool, timeout_s: float) -> CallResult: ...

    def drain_logs(self) -> tuple[LogEvent, ...]: ...

    def physical_joint(self, name: str) -> JointSample | None: ...

    def wait_for_trial_recorder(self, timeout_s: float = 2.0) -> None: ...

    def publish_trial_event(self, payload: Mapping[str, object]) -> None: ...


@runtime_checkable
class ProcessHandle(Protocol):
    name: str
    argv: tuple[str, ...]
    pid: int

    def poll(self) -> int | None: ...

    def output_tail(self, n: int = 50) -> tuple[str, ...]: ...

    def wait_for_output(self, pattern: str, timeout_s: float) -> bool: ...


@runtime_checkable
class ProcessPort(Protocol):
    def ros_env(self) -> Mapping[str, str]:
        """Environment with ROS sourced; raises RiserError if sourcing fails."""
        ...

    def start(
        self, name: str, argv: Sequence[str], env: Mapping[str, str]
    ) -> ProcessHandle: ...

    def stop(
        self,
        handle: ProcessHandle,
        *,
        sigint_grace_s: float = 20.0,
        sigterm_grace_s: float = 10.0,
    ) -> int | None: ...

    def run(
        self, argv: Sequence[str], env: Mapping[str, str], timeout_s: float
    ) -> tuple[int, str]: ...

    def which(self, executable: str, env: Mapping[str, str]) -> str | None: ...


@runtime_checkable
class TrialDriver(Protocol):
    """Called from the Qt thread; every method returns quickly and only enqueues work."""

    def begin_trial(self, plan: TrialPlan, metadata: LibraryMetadata) -> None:
        """Raises RiserError on a synchronous refusal (no AP mapping, bad CSV,
        session not ENGAGED)."""
        ...

    def trial_status(self) -> TrialStatus: ...

    def start_playback(self) -> None: ...

    def finish_playback(self) -> None:
        """Request return to vertical and stop recording after settling."""
        ...

    def end_trial(self, *, completed: bool) -> None: ...

    def sim_time_s(self) -> float | None: ...


def wait_for(
    predicate: Callable[[], bool],
    *,
    timeout_s: float,
    what: str,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    poll_s: float = 0.05,
    abort: Callable[[], bool] | None = None,
) -> None:
    """Poll `predicate` until true; raise RiserError on timeout or abort."""
    deadline = clock() + timeout_s
    while True:
        if predicate():
            return
        if abort is not None and abort():
            raise RiserError(f"aborted while waiting for {what}")
        remaining = deadline - clock()
        if remaining <= 0:
            raise RiserError(f"timed out after {timeout_s:g} s waiting for {what}")
        sleep(min(poll_s, remaining))


@dataclass(frozen=True)
class TelemetryFrame:
    interfaces: Mapping[str, Mapping[str, float]]
    received_s: float

    def value(self, joint: str, interface: str) -> float | None:
        return self.interfaces.get(joint, {}).get(interface)


@dataclass(frozen=True)
class ControllerActivity:
    name: str
    state: str
    received_s: float


@runtime_checkable
class DevRosPort(Protocol):
    def set_time_mode(self, mode: str) -> None: ...
    def now_s(self) -> float | None: ...
    def telemetry(self) -> TelemetryFrame | None: ...
    def drain_activity(self) -> tuple[ControllerActivity, ...]: ...
    def cached_controllers(self) -> tuple[tuple[ControllerInfo, ...], float] | None: ...
    def robot_description(self) -> str | None: ...
    def set_parameters_atomically(
        self, node: str, values: Mapping[str, bool | int | float | str], timeout_s: float
    ) -> CallResult: ...


@runtime_checkable
class FileTransferPort(Protocol):
    def upload(
        self, local_path: str, remote_dir: str, remote_name: str, timeout_s: float
    ) -> str:
        """Return the remote absolute path or raise RiserError."""
        ...
