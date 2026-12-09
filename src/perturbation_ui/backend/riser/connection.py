"""Qt-free robot connection service: connect lifecycle, trust, key install, re-attach.

The UI only enqueues actions and polls ``snapshot()``. Every SSH operation runs on
the worker thread. Prompts are published as snapshot fields and answered through a
one-slot mailbox, so no password or decision is ever kept on the service.

D-02: disconnecting or losing the connection never stops the remote bringup.
D-03: a host key is pinned only after an explicit accept; a mismatch is refused
without a prompt; the one-time password is a local variable only.
D-04: fields are validated, never repaired, and persisted on a successful Connect.
"""

from __future__ import annotations

from dataclasses import replace
import queue
import threading
import time

from . import settings as rs
from .connection_settings import (
    ConnectionSettings,
    ConnectionSettingsStore,
    resolve_connection_settings,
    validate_fields,
)
from .worker import RiserWorker
from ..robot_connection import (
    ACTION_CONNECT,
    ACTION_DISCONNECT,
    ACTION_EDIT_SETTINGS,
    ACTION_ENABLE_MOTION,
    ACTION_INHIBIT_MOTION,
    ACTION_SELECT_BACKEND,
    ACTION_SETUP_KEY,
    ACTION_START_ROBOT,
    ACTION_STOP_ROBOT,
    BackendChoice,
    BringupState,
    ConnectionFields,
    ConnectionIssue,
    ConnectionStep,
    MotionState,
    RobotConnectionSnapshot,
)

# Field captions used in "{Caption}: set by environment variable {NAME}".
FIELD_CAPTIONS: dict[str, str] = {
    "backend": "Backend",
    "host": "Host",
    "user": "User",
    "port": "Port",
    "ros_domain_id": "ROS domain ID",
    "enabled_axes": "Axes",
    "pendulum_mode": "Pendulum mode",
    "force_plates": "Force plates",
    "remote_csv_dir": "Robot CSV folder",
    "remote_workspace": "Workspace",
}

_RUNNING = (BringupState.RUNNING_ATTACHED, BringupState.RUNNING_NOT_ATTACHED)


def fields_from_settings(cs: ConnectionSettings) -> ConnectionFields:
    return ConnectionFields(
        backend=BackendChoice(cs.backend),
        host=cs.host,
        user=cs.user,
        port=cs.port,
        ros_domain_id=cs.ros_domain_id,
        enabled_axes=cs.enabled_axes,
        pendulum_mode=cs.pendulum_mode,
        force_plates=cs.force_plates,
        remote_csv_dir=cs.remote_csv_dir,
        remote_workspace=cs.remote_workspace,
    )


def settings_from_fields(f: ConnectionFields, base: ConnectionSettings) -> ConnectionSettings:
    """remote_ros_setup and identity_file are not panel fields and are kept from ``base``."""
    return replace(
        base,
        backend=f.backend.value,
        host=f.host,
        user=f.user,
        port=f.port,
        ros_domain_id=f.ros_domain_id,
        enabled_axes=f.enabled_axes,
        pendulum_mode=f.pendulum_mode,
        force_plates=f.force_plates,
        remote_csv_dir=f.remote_csv_dir,
        remote_workspace=f.remote_workspace,
    )


class RobotConnectionService:
    def __init__(
        self,
        base_settings,
        session,
        *,
        connector,
        trust,
        driver_factory,
        recipe,
        store: ConnectionSettingsStore,
        environ,
        resolve_target,
        transfer_factory,
        worker=None,
        clock=time.monotonic,
        prompt_timeout_s: float = 300.0,
        connect_timeout_s: float = 10.0,
        tail_interval_s: float = 2.0,
    ) -> None:
        self._base = base_settings
        self._session = session
        self._connector, self._trust = connector, trust
        self._driver_factory, self._recipe = driver_factory, recipe
        self._store = store
        self._resolve_target, self._transfer_factory = resolve_target, transfer_factory
        self._clock = clock
        self._prompt_timeout_s = prompt_timeout_s
        self._connect_timeout_s = connect_timeout_s
        self._tail_interval_s = tail_interval_s
        self._lock = threading.RLock()
        self._answers: queue.Queue = queue.Queue(maxsize=1)
        self._closed = False
        self._host = None
        self._driver = None
        self._transfer = None
        self._target = None
        self._attached_settings = None
        self._attached_target = None
        self._attach_pending = False
        self._attach_error_base: tuple = ()
        self._poll_pending = False
        self._last_poll = float("-inf")

        stored, load_notices = store.load()
        resolved = resolve_connection_settings(environ, stored, load_notices)
        self._stored = stored
        self._cs = resolved.settings
        self._state = RobotConnectionSnapshot(
            fields=fields_from_settings(self._cs),
            overridden=resolved.overridden,
            errors=tuple(resolved.notices)[-50:],
        )
        self._worker = worker or RiserWorker(self._on_job_error)

    # ------------------------------------------------------------------ state
    def _set(self, **changes) -> None:
        with self._lock:
            self._state = replace(self._state, **changes)

    def _error(self, message: str) -> None:
        with self._lock:
            self._state = replace(self._state, errors=(*self._state.errors, str(message))[-50:])

    def _compute_allowed(self, s: RobotConnectionSnapshot) -> frozenset[str]:
        if s.busy:
            return frozenset()
        allowed: set[str] = set()
        if s.step in (ConnectionStep.DISCONNECTED, ConnectionStep.FAILED):
            allowed |= {ACTION_SELECT_BACKEND, ACTION_EDIT_SETTINGS}
            if s.fields.backend == BackendChoice.REAL:
                allowed.add(ACTION_CONNECT)
            if s.step == ConnectionStep.FAILED and s.issue == ConnectionIssue.KEY_AUTH_FAILED:
                allowed.add(ACTION_SETUP_KEY)
        elif s.step == ConnectionStep.LOST:
            allowed |= {ACTION_CONNECT, ACTION_EDIT_SETTINGS}
        elif s.step == ConnectionStep.CONNECTED:
            allowed.add(ACTION_DISCONNECT)
            if s.bringup == BringupState.STOPPED:
                allowed |= {ACTION_START_ROBOT, ACTION_EDIT_SETTINGS}
            elif s.bringup in _RUNNING:
                allowed.add(ACTION_STOP_ROBOT)
                allowed.add(
                    ACTION_INHIBIT_MOTION if s.motion == MotionState.ENABLED else ACTION_ENABLE_MOTION
                )
        if s.run_locked:
            allowed -= {
                ACTION_START_ROBOT,
                ACTION_STOP_ROBOT,
                ACTION_ENABLE_MOTION,
                ACTION_INHIBIT_MOTION,
                ACTION_SELECT_BACKEND,
                ACTION_EDIT_SETTINGS,
            }
        return frozenset(allowed)

    def snapshot(self) -> RobotConnectionSnapshot:
        with self._lock:
            return replace(self._state, allowed=self._compute_allowed(self._state))

    def _on_job_error(self, name, exc) -> None:
        # Fixed text only: exception messages could carry secrets.
        self._error(f"Robot connection job '{name}' failed ({type(exc).__name__})")
        self._set(busy=False, busy_text="", prompt=None)

    def robot_running(self) -> bool:
        with self._lock:
            return self._state.bringup in _RUNNING

    def clear_errors(self) -> None:
        self._set(errors=())

    def set_run_locked(self, locked: bool) -> None:
        self._session.set_run_locked(locked)
        self._set(run_locked=bool(locked))

    # -------------------------------------------------------- settings/fields
    def _session_settings(self, fields: ConnectionFields):
        """RISER session settings for REAL; carries the laptop ROS identity (RCON-06)."""
        return replace(
            self._base,
            backend_kind=self._recipe.session_kind,
            ros_domain_id=fields.ros_domain_id,
            ros_discovery_range=self._recipe.discovery_range,
            enabled_axes=fields.enabled_axes,
            pendulum_mode=fields.pendulum_mode,
            robot_host=fields.host,
            remote_csv_dir=fields.remote_csv_dir,
        )

    def select_backend(self, choice: BackendChoice) -> bool:
        choice = BackendChoice(choice)
        with self._lock:
            if ACTION_SELECT_BACKEND not in self._compute_allowed(self._state):
                return False
            current = self._state
        if choice != BackendChoice.REAL:
            kind = rs.BackendKind(choice.value)
            if not self._session.reconfigure(replace(self._base, backend_kind=kind), None):
                return False
        with self._lock:
            self._state = replace(
                self._state,
                fields=replace(current.fields, backend=choice),
                step=ConnectionStep.DISCONNECTED,
                issue=None,
                issue_detail="",
            )
        return True

    def update_fields(self, fields: ConnectionFields) -> tuple[str, ...]:
        with self._lock:
            current = self._state.fields
            allowed = ACTION_EDIT_SETTINGS in self._compute_allowed(self._state)
            overridden = self._state.overridden
        if fields == current:
            return ()
        if not allowed:
            return ("Settings: cannot be changed while connecting, connected or running",)
        issues: list[str] = []
        candidate = fields
        for name, env_name in overridden:
            if getattr(candidate, name) != getattr(current, name):
                issues.append(f"{FIELD_CAPTIONS[name]}: set by environment variable {env_name}")
                candidate = replace(candidate, **{name: getattr(current, name)})
        backend_changed = candidate.backend != current.backend
        issues.extend(validate_fields(settings_from_fields(candidate, self._cs)))
        if issues:
            return tuple(issues)
        if backend_changed and not self.select_backend(candidate.backend):
            return ("Backend: cannot be changed now",)
        with self._lock:
            self._state = replace(self._state, fields=candidate)
        return ()

    def save_settings(self) -> None:
        with self._lock:
            fields = self._state.fields
            overridden = {name for name, _ in self._state.overridden}
        merged = settings_from_fields(fields, self._stored)
        for name in overridden:
            merged = replace(merged, **{name: getattr(self._stored, name)})
        try:
            self._store.save(merged)
        except (ValueError, OSError) as exc:
            self._error(f"Connection settings were not saved ({type(exc).__name__})")
            return
        self._stored = merged

    # --------------------------------------------------------------- lifecycle
    def shutdown(self, stop_robot: bool = False) -> None:
        """Close SSH and the worker. The remote bringup is left running (D-02)."""
        with self._lock:
            self._closed = True
            host = self._host
        try:
            self._answers.put_nowait((None,))  # unblock a pending prompt
        except queue.Full:
            pass
        if host is not None:
            try:
                host.close()
            except Exception:
                self._error("Closing the SSH connection failed")
        self._worker.shutdown(timeout_s=5.0)
