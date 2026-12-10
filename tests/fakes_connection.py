"""In-memory fakes for every robot-connection seam (usable on Windows and Linux)."""

from __future__ import annotations

import dataclasses

from fakes_riser import FakeRobotSession

from perturbation_ui.backend.riser import settings as rs
from perturbation_ui.backend.riser.connection_ports import (
    STATE_EXITED,
    STATE_FOREIGN,
    STATE_RUNNING,
    STATE_SPAWNER_LOCK_HELD,
    STATE_STOPPED,
    STATE_STUCK,
    STATE_WORKSPACE_MISSING,
    BringupSpec,
    HostKeyInfo,
    HostUnreachable,
    KeyAuthRejected,
    PasswordRejected,
    RemoteResult,
    RemoteStatus,
    SshTarget,
    TrustDecision,
)
from perturbation_ui.backend.robot_connection import (
    BackendChoice,
    ConnectionFields,
    RobotConnectionSnapshot,
)
from perturbation_ui.backend.robot_session import SessionStep


class FakeRemoteHost:
    def __init__(self, responses: dict[str, RemoteResult] | None = None) -> None:
        self.responses = responses or {}
        self.scripts: list[str] = []
        self.dirs: list[str] = []
        self.calls: list[tuple] = []
        self.active = True
        self.closed = False
        self.fail: Exception | None = None

    def run(self, script: str, *, timeout_s: float) -> RemoteResult:
        self.scripts.append(script)
        self.calls.append(("run", timeout_s))
        if self.fail is not None:
            raise self.fail
        for key, result in self.responses.items():
            if key in script:
                return result
        return RemoteResult(0, "")

    def ensure_private_dir(self, path: str) -> None:
        self.dirs.append(path)
        self.calls.append(("ensure_private_dir", path))

    def is_active(self) -> bool:
        return self.active and not self.closed

    def close(self) -> None:
        self.closed = True
        self.active = False
        self.calls.append(("close",))


class FakeTrustStore:
    def __init__(self, known: dict[str, str] | None = None) -> None:
        self.known: dict[str, str] = dict(known or {})
        self.pinned: list[HostKeyInfo] = []
        self.calls: list[tuple] = []

    def check(self, info: HostKeyInfo) -> TrustDecision:
        self.calls.append(("check", info.host_label))
        if info.host_label not in self.known:
            return TrustDecision.UNKNOWN
        if self.known[info.host_label] == info.public_line:
            return TrustDecision.MATCH
        return TrustDecision.MISMATCH

    def pin(self, info: HostKeyInfo) -> None:
        self.calls.append(("pin", info.host_label))
        self.pinned.append(info)
        self.known[info.host_label] = info.public_line


class FakeSshConnector:
    def __init__(
        self,
        host_key: HostKeyInfo,
        *,
        key_installed: bool = False,
        password: str = "secret",
        unreachable: bool = False,
        new_host_each_connect: bool = False,
    ) -> None:
        self.host_key = host_key
        self.key_installed = key_installed
        self.password = password
        self.unreachable = unreachable
        self.new_host_each_connect = new_host_each_connect
        self.host = FakeRemoteHost()
        self.calls: list[tuple] = []

    def probe(self, target: SshTarget, timeout_s: float) -> HostKeyInfo:
        self.calls.append(("probe", target.hostname))
        if self.unreachable:
            raise HostUnreachable(f"{target.hostname} unreachable")
        return self.host_key

    def connect(self, target: SshTarget, timeout_s: float) -> FakeRemoteHost:
        self.calls.append(("connect", target.hostname))
        if self.unreachable:
            raise HostUnreachable(f"{target.hostname} unreachable")
        if not self.key_installed:
            raise KeyAuthRejected("key not accepted")
        if self.new_host_each_connect:
            self.host = FakeRemoteHost()
        return self.host

    def install_key(self, target: SshTarget, password: str, timeout_s: float) -> None:
        self.calls.append(("install_key", target.user))  # never records the password
        if password != self.password:
            raise PasswordRejected("password rejected")
        self.key_installed = True

    def client_public_line(self, target: SshTarget) -> str:
        return "ssh-ed25519 AAAAFAKE expmaster"


class FakeBringupDriver:
    def __init__(self) -> None:
        self.running = False
        self.pid = 0
        self.commissioning_disabled: bool | None = None
        self.foreign_count = 0
        self.stuck = False
        self.workspace_missing = False
        self.spawner_lock_held = False
        self.exit_after_start = False
        self.starts: list[BringupSpec] = []
        self.stops = 0

    def _status(self, state: str) -> RemoteStatus:
        return RemoteStatus(
            state,
            pid=self.pid if self.running else None,
            commissioning_disabled=self.commissioning_disabled,
            foreign_count=self.foreign_count,
        )

    def status(self) -> RemoteStatus:
        if self.foreign_count:
            return self._status(STATE_FOREIGN)
        return self._status(STATE_RUNNING if self.running else STATE_STOPPED)

    def start(self, spec: BringupSpec, recipe) -> RemoteStatus:
        if self.workspace_missing:
            return RemoteStatus(STATE_WORKSPACE_MISSING)
        if self.foreign_count:
            return self._status(STATE_FOREIGN)
        if self.spawner_lock_held:
            return RemoteStatus(STATE_SPAWNER_LOCK_HELD)
        self.starts.append(spec)
        self.pid += 1
        self.commissioning_disabled = spec.commissioning_disabled
        if self.exit_after_start:
            self.running = False
            return RemoteStatus(STATE_EXITED, detail="exited")
        self.running = True
        return self._status(STATE_RUNNING)

    def stop(self) -> RemoteStatus:
        self.stops += 1
        if self.stuck:
            return self._status(STATE_STUCK)
        self.running = False
        return self._status(STATE_STOPPED)

    def tail(self, lines: int = 200) -> tuple[str, ...]:
        return ("line 1", "line 2")


class FakeBringupRecipe:
    def __init__(
        self,
        session_kind: rs.BackendKind = rs.BackendKind.REAL,
        discovery_range: str = "SUBNET",
        name: str = "fake",
    ) -> None:
        self.name = name
        self.session_kind = session_kind
        self.discovery_range = discovery_range

    def launch_argv(self, spec: BringupSpec) -> list[str]:
        return ["ros2", "launch", "fake", f"inhibit={int(spec.commissioning_disabled)}"]


class FakeConnectableSession(FakeRobotSession):
    def __init__(self, state=None, settings: rs.RiserSettings | None = None) -> None:
        super().__init__(state)
        self.settings = settings or rs.RiserSettings()
        self.reconfigured: list[tuple] = []
        self.run_locked = False
        self.attach_succeeds = False

    def reconfigure(self, settings, file_transfer) -> bool:
        if self.state.step != SessionStep.DISCONNECTED or self.state.busy:
            return False
        self.settings = settings
        self.reconfigured.append((settings, file_transfer))
        return True

    def set_run_locked(self, locked: bool) -> None:
        self.run_locked = locked

    def attach(self) -> bool:
        allowed = super().attach()
        if self.attach_succeeds:
            self.state = dataclasses.replace(self.state, step=SessionStep.CONNECTED, attached=True)
        return allowed

    def stop(self) -> bool:
        allowed = super().stop()
        self.state = dataclasses.replace(
            self.state, step=SessionStep.DISCONNECTED, attached=False, motion_confirmed=False
        )
        return allowed


class FakeRobotConnection:
    def __init__(self, state: RobotConnectionSnapshot | None = None) -> None:
        self.state = state or RobotConnectionSnapshot()
        self.requested: list[tuple] = []
        self.running = False
        self.field_issues: tuple[str, ...] = ()
        self.run_locked = False

    def snapshot(self) -> RobotConnectionSnapshot:
        return self.state

    def poll(self) -> bool:
        return False

    def _act(self, name: str, *args) -> bool:
        self.requested.append((name, *args))
        return name in self.state.allowed

    def select_backend(self, choice: BackendChoice) -> bool:
        return self._act("select_backend", choice)

    def update_fields(self, fields: ConnectionFields) -> tuple[str, ...]:
        self.requested.append(("update_fields", fields))
        return self.field_issues

    def connect(self) -> bool:
        return self._act("connect")

    def answer_host_key(self, accept: bool) -> None:
        self.requested.append(("answer_host_key", accept))

    def provide_password(self, password: str | None) -> None:
        self.requested.append(("provide_password", password is not None))

    def setup_key(self) -> bool:
        return self._act("setup_key")

    def disconnect(self) -> bool:
        return self._act("disconnect")

    def start_robot(self) -> bool:
        return self._act("start_robot")

    def stop_robot(self, confirmed: bool) -> bool:
        self.requested.append(("stop_robot", confirmed))
        return confirmed and "stop_robot" in self.state.allowed

    def enable_motion(self, confirmed: bool) -> bool:
        self.requested.append(("enable_motion", confirmed))
        return confirmed and "enable_motion" in self.state.allowed

    def inhibit_motion(self, confirmed: bool) -> bool:
        self.requested.append(("inhibit_motion", confirmed))
        return confirmed and "inhibit_motion" in self.state.allowed

    def set_run_locked(self, locked: bool) -> None:
        self.run_locked = locked
        self.requested.append(("set_run_locked", locked))

    def robot_running(self) -> bool:
        return self.running

    def save_settings(self) -> None:
        self.requested.append(("save_settings",))

    def clear_errors(self) -> None:
        self.requested.append(("clear_errors",))

    def shutdown(self, stop_robot: bool = False) -> None:
        self.requested.append(("shutdown", stop_robot))
