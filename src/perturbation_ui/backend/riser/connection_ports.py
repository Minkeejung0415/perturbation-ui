"""Internal seams of the robot connection service (Qt-free)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from .ports import RiserError


class HostUnreachable(RiserError):
    pass


class HostKeyMismatch(RiserError):
    pass


class HostKeyUnknown(RiserError):
    pass


class KeyAuthRejected(RiserError):
    pass


class PasswordRejected(RiserError):
    pass


class KeyInstallFailed(RiserError):
    pass


class PromptCancelled(RiserError):
    pass


class RemoteCommandFailed(RiserError):
    pass


@dataclass(frozen=True)
class SshTarget:
    hostname: str
    port: int
    user: str
    identity_file: str
    known_hosts_path: str
    host_label: str  # known_hosts name: hostname, or "[hostname]:port" when port != 22


@dataclass(frozen=True)
class HostKeyInfo:
    host_label: str
    key_type: str
    fingerprint: str
    public_line: str


@dataclass(frozen=True)
class RemoteResult:
    exit_status: int
    stdout: str
    stderr: str = ""


@dataclass(frozen=True)
class BringupSpec:
    commissioning_disabled: bool = True  # D-01: inhibited unless explicitly replaced
    enabled_axes: tuple[str, ...] = ("bottom", "hip", "torso")
    force_plates: bool = True
    pendulum_mode: str = "footplate"
    ros_domain_id: int = 63
    ros_setup: str = "/opt/ros/jazzy/setup.bash"
    workspace_setup: str = "/home/smplab/riser-control/install/setup.bash"


@dataclass(frozen=True)
class RemoteStatus:
    state: str
    pid: int | None = None
    commissioning_disabled: bool | None = None
    foreign_count: int = 0
    detail: str = ""


class TrustDecision(str, Enum):
    MATCH = "match"
    UNKNOWN = "unknown"
    MISMATCH = "mismatch"


STATE_RUNNING = "running"
STATE_STOPPED = "stopped"
STATE_FOREIGN = "foreign"
STATE_STUCK = "stuck"
STATE_BUSY = "busy"
STATE_WORKSPACE_MISSING = "workspace_missing"
STATE_STARTED = "started"
STATE_EXITED = "exited"
STATE_SPAWNER_LOCK_HELD = "spawner_lock_held"


@runtime_checkable
class RemoteHost(Protocol):
    def run(self, script: str, *, timeout_s: float) -> RemoteResult:
        """Feed `script` on stdin of `bash -s` on the remote host."""
        ...

    def ensure_private_dir(self, path: str) -> None: ...

    def is_active(self) -> bool: ...

    def close(self) -> None: ...


@runtime_checkable
class TrustStore(Protocol):
    def check(self, info: HostKeyInfo) -> TrustDecision: ...

    def pin(self, info: HostKeyInfo) -> None: ...


@runtime_checkable
class SshConnector(Protocol):
    def probe(self, target: SshTarget, timeout_s: float) -> HostKeyInfo: ...

    def connect(self, target: SshTarget, timeout_s: float) -> RemoteHost: ...

    def install_key(self, target: SshTarget, password: str, timeout_s: float) -> None: ...

    def client_public_line(self, target: SshTarget) -> str: ...


@runtime_checkable
class BringupRecipe(Protocol):
    name: str
    session_kind: Any
    discovery_range: str

    def launch_argv(self, spec: BringupSpec) -> list[str]: ...


@runtime_checkable
class BringupDriver(Protocol):
    def status(self) -> RemoteStatus: ...

    def start(self, spec: BringupSpec, recipe: BringupRecipe) -> RemoteStatus: ...

    def stop(self) -> RemoteStatus: ...

    def tail(self, lines: int = 200) -> tuple[str, ...]: ...


@runtime_checkable
class ConnectableSession(Protocol):
    settings: Any

    def snapshot(self) -> Any: ...

    def attach(self) -> bool: ...

    def stop(self) -> bool: ...

    def reconfigure(self, settings: Any, file_transfer: Any) -> bool: ...

    def set_run_locked(self, locked: bool) -> None: ...
