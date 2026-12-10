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
from .connection_ports import (
    STATE_EXITED,
    STATE_FOREIGN,
    STATE_RUNNING,
    STATE_SPAWNER_LOCK_HELD,
    STATE_STARTED,
    STATE_STOPPED,
    STATE_STUCK,
    STATE_WORKSPACE_MISSING,
    BringupSpec,
    HostKeyMismatch,
    HostUnreachable,
    KeyAuthRejected,
    KeyInstallFailed,
    PasswordRejected,
    PromptCancelled,
    TrustDecision,
)
from .connection_settings import (
    ConnectionSettings,
    ConnectionSettingsStore,
    resolve_connection_settings,
    validate_fields,
)
from .ports import RiserError
from .remote_bringup import validate_spec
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
    HostKeyPrompt,
    MotionState,
    PasswordPrompt,
    RobotConnectionSnapshot,
)
from ..robot_session import SessionStep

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
_SETTINGS_CHANGED = (
    "Settings changed while the robot session is attached. "
    "Disconnect the robot session (Stop RISER) before applying them."
)
# Close-path stop bound: driver int_timeout_s (30) + term_timeout_s (10) + 15 s slack.
STOP_BOUND_S = 55.0
_SESSION_STOP_WAIT_S = 10.0  # part of the 15 s slack
_ATTACH_POLL_S = 0.25
_SESSION_BUSY = "The robot session is busy. Try again when it has finished."


class _HostKeyRefused(PromptCancelled):
    """The researcher refused (or did not answer) the host-key prompt."""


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
        sleep=time.sleep,
        start_budget_s: float = 180.0,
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
        self._sleep = sleep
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
            start_budget_s=float(start_budget_s),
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
            elif s.bringup == BringupState.UNKNOWN and s.issue == ConnectionIssue.SPAWNER_LOCK_HELD:
                # Retrying reruns the lock and foreign-bringup checks before starting.
                allowed.add(ACTION_START_ROBOT)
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
        if name in ("connect", "setup_key"):
            self._fail(None)
        else:
            self._set(busy=False, busy_text="", prompt=None)

    def robot_running(self) -> bool:
        """True while a bringup (ours or foreign) is running, starting or stuck, as last known."""
        with self._lock:
            return self._state.bringup in (
                *_RUNNING, BringupState.STARTING, BringupState.STUCK, BringupState.FOREIGN
            )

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
        if choice == BackendChoice.REAL:
            session = self._session.snapshot()
            if session.step != SessionStep.DISCONNECTED or session.busy:
                return False
        else:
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
            if name == "identity_file":
                continue  # The key path is not editable through ConnectionFields.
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

    # ------------------------------------------------------------ prompts
    def _await(self, prompt, timeout_s: float):
        """Publish ``prompt`` and block the worker until it is answered (None on timeout/close)."""
        with self._lock:
            if self._closed:
                return None
            while True:  # drop any stale answer
                try:
                    self._answers.get_nowait()
                except queue.Empty:
                    break
            self._state = replace(
                self._state,
                prompt=prompt,
                step=(ConnectionStep.AWAITING_TRUST if isinstance(prompt, HostKeyPrompt)
                      else ConnectionStep.KEY_SETUP),
            )
        try:
            return self._answers.get(timeout=timeout_s)[0]
        except queue.Empty:
            return None
        finally:
            self._set(prompt=None)

    def answer_host_key(self, accept: bool) -> None:
        with self._lock:
            if not isinstance(self._state.prompt, HostKeyPrompt):
                return
        try:
            self._answers.put_nowait((bool(accept),))
        except queue.Full:
            pass

    def provide_password(self, password) -> None:
        with self._lock:
            if not isinstance(self._state.prompt, PasswordPrompt):
                return
        try:
            self._answers.put_nowait((password,))
        except queue.Full:
            pass

    # ------------------------------------------------------------ connect
    def _submit(self, name, fn) -> bool:
        return self._worker.submit(name, fn)

    def connect(self) -> bool:
        with self._lock:
            if self._closed or ACTION_CONNECT not in self._compute_allowed(self._state):
                return False
            fields = self._state.fields
            issues = validate_fields(settings_from_fields(fields, self._cs))
            if issues:
                self._state = replace(
                    self._state, issue=ConnectionIssue.INVALID_FIELD, issue_detail=issues[0]
                )
                return False
            previous = self._state
            self._state = replace(
                previous,
                step=ConnectionStep.CONNECTING,
                busy=True,
                busy_text="Connecting...",
                issue=None,
                issue_detail="",
                prompt=None,
                reattached=False,
            )
        if not self._submit("connect", lambda: self._connect_job(fields, False)):
            with self._lock:
                self._state = previous
            return False
        return True

    def setup_key(self) -> bool:
        with self._lock:
            s = self._state
            ok = not s.busy and not self._closed and (
                s.step == ConnectionStep.CONNECTED
                or (s.step == ConnectionStep.FAILED and s.issue == ConnectionIssue.KEY_AUTH_FAILED)
            )
            if not ok:
                return False
            previous = s
            self._state = replace(
                s, step=ConnectionStep.CONNECTING, busy=True, busy_text="Setting up key...",
                issue=None, issue_detail="", prompt=None,
            )
            fields = s.fields
        if not self._submit("setup_key", lambda: self._connect_job(fields, True)):
            with self._lock:
                self._state = previous
            return False
        return True

    def _drop_host(self) -> None:
        with self._lock:
            host, self._host, self._driver = self._host, None, None
        if host is not None:
            try:
                host.close()
            except Exception:
                self._error("Closing the SSH connection failed")

    def _fail(self, issue, detail: str = "") -> None:
        self._drop_host()
        self._set(
            step=ConnectionStep.FAILED, busy=False, busy_text="", prompt=None,
            issue=issue, issue_detail=detail,
        )
        self._error(f"Connection failed: {issue.value}" if issue else "Connection failed")

    def _connect_job(self, fields: ConnectionFields, force_key: bool) -> None:
        self._drop_host()
        try:
            target = self._resolve_target(fields)
            host = self._establish(target, fields, force_key)
            self._finish_connect(host, target, fields)
        except _HostKeyRefused:
            self._fail(ConnectionIssue.HOST_KEY_REFUSED, fields.host)
        except HostKeyMismatch:
            self._fail(ConnectionIssue.HOST_KEY_MISMATCH, fields.host)
        except HostUnreachable:
            self._fail(ConnectionIssue.UNREACHABLE, fields.host)
        except KeyAuthRejected:
            self._set(key_installed=False)
            self._fail(ConnectionIssue.KEY_AUTH_FAILED, fields.host)
        except (KeyInstallFailed, PromptCancelled):
            self._fail(ConnectionIssue.KEY_INSTALL_FAILED, fields.host)
        except RiserError:
            self._fail(None)

    def _establish(self, target, fields: ConnectionFields, force_key: bool):
        timeout = self._connect_timeout_s
        info = self._connector.probe(target, timeout)
        decision = self._trust.check(info)
        if decision == TrustDecision.MISMATCH:
            raise HostKeyMismatch("host key changed")
        if decision == TrustDecision.UNKNOWN:
            answer = self._await(
                HostKeyPrompt(info.host_label, info.fingerprint, info.key_type),
                self._prompt_timeout_s,
            )
            if answer is not True:
                raise _HostKeyRefused("host key not confirmed")
            self._trust.pin(info)  # only after an explicit accept (D-03)
            self._set(step=ConnectionStep.CONNECTING)
        if not force_key:
            try:
                return self._connector.connect(target, timeout)
            except KeyAuthRejected:
                self._set(key_installed=False)
        self._key_install_flow(target, fields)
        self._set(step=ConnectionStep.CONNECTING)
        return self._connector.connect(target, timeout)  # KeyAuthRejected -> KEY_AUTH_FAILED

    def _key_install_flow(self, target, fields: ConnectionFields) -> None:
        """Ask for the one-time password and install the key. The secret stays local."""
        retry = False
        while True:
            password = self._await(
                PasswordPrompt(fields.user, fields.host, retry), self._prompt_timeout_s
            )
            if password is None:
                raise PromptCancelled("password prompt cancelled")
            try:
                self._connector.install_key(target, password, self._connect_timeout_s)
            except PasswordRejected:
                retry = True
                self._set(issue=ConnectionIssue.PASSWORD_REJECTED, issue_detail="")
                continue
            finally:
                del password
            break
        self._set(issue=None, issue_detail="")

    # ------------------------------------------------- remote status / attach
    def _apply_status(self, status) -> str:
        if status.state == STATE_RUNNING:
            motion = {True: MotionState.INHIBITED, False: MotionState.ENABLED}.get(
                status.commissioning_disabled, MotionState.UNKNOWN
            )
            self._set(bringup=BringupState.RUNNING_NOT_ATTACHED, motion=motion, reattached=True)
        elif status.state == STATE_FOREIGN:
            self._set(bringup=BringupState.FOREIGN, motion=MotionState.UNKNOWN, reattached=True)
        elif status.state == STATE_STOPPED:
            self._set(bringup=BringupState.STOPPED, motion=MotionState.UNKNOWN)
        elif status.state == STATE_STUCK:
            self._set(bringup=BringupState.STUCK, motion=MotionState.UNKNOWN)
        elif status.state == STATE_WORKSPACE_MISSING:
            self._set(bringup=BringupState.FAILED, issue=ConnectionIssue.WORKSPACE_MISSING)
        elif status.state == STATE_EXITED:
            self._set(bringup=BringupState.FAILED, issue=ConnectionIssue.BRINGUP_EXITED)
        elif status.state == STATE_SPAWNER_LOCK_HELD:
            self._set(bringup=BringupState.UNKNOWN, issue=ConnectionIssue.SPAWNER_LOCK_HELD)
        else:
            self._set(bringup=BringupState.UNKNOWN, motion=MotionState.UNKNOWN)
        return status.state

    def _refresh_remote_status(self):
        status = self._driver.status()
        self._apply_status(status)
        return status

    def _apply_session(self, fields: ConnectionFields, target, state: str) -> None:
        """Reconfigure (when safe) and attach. Never touches an already attached session."""
        wants_attach = state in (STATE_RUNNING, STATE_FOREIGN)
        new = self._session_settings(fields)
        snap = self._session.snapshot()
        if snap.step != SessionStep.DISCONNECTED:
            if snap.busy or snap.step == SessionStep.STOPPING:
                self._set(issue=ConnectionIssue.INVALID_FIELD, issue_detail=_SESSION_BUSY)
                return
            same = new == self._session.settings and self._attached_target in (None, target)
            if not same:
                self._set(issue=ConnectionIssue.INVALID_FIELD, issue_detail=_SETTINGS_CHANGED)
                self._error(_SETTINGS_CHANGED)
            elif state == STATE_RUNNING:
                self._set(bringup=BringupState.RUNNING_ATTACHED)
            return
        if not self._session.reconfigure(new, self._transfer):
            self._set(issue=ConnectionIssue.INVALID_FIELD, issue_detail=_SESSION_BUSY)
            return
        self._attached_settings, self._attached_target = new, target
        if wants_attach:
            self._attach_error_base = tuple(snap.errors)
            if not self._session.attach():
                self._error("The robot session could not attach")
                return
            self._attach_pending = True
            self._sync_attach()

    def _sync_attach(self) -> None:
        with self._lock:
            if not self._attach_pending:
                return
            snap = self._session.snapshot()
            new_errors = tuple(snap.errors) != self._attach_error_base
            if new_errors and snap.step in (SessionStep.DISCONNECTED, SessionStep.ERROR):
                self._attach_pending = False
                self._state = replace(self._state, issue=ConnectionIssue.ROS_NOT_VISIBLE)
            elif snap.step != SessionStep.DISCONNECTED and not new_errors and not snap.busy:
                self._attach_pending = False
                if self._state.bringup == BringupState.RUNNING_NOT_ATTACHED:
                    self._state = replace(self._state, bringup=BringupState.RUNNING_ATTACHED)

    def _finish_connect(self, host, target, fields: ConnectionFields) -> None:
        host.ensure_private_dir(fields.remote_csv_dir)
        with self._lock:
            self._host, self._target = host, target
            self._driver = self._driver_factory(host)
        self._transfer = self._transfer_factory(target, fields)
        self._last_poll = float("-inf")
        self._set(step=ConnectionStep.CONNECTED, host_label=target.host_label, key_installed=True)
        self.save_settings()
        status = self._refresh_remote_status()
        self._apply_session(fields, target, status.state)
        self._set(busy=False, busy_text="")

    # --------------------------------------------------- disconnect / loss / poll
    def disconnect(self) -> bool:
        with self._lock:
            if self._closed or ACTION_DISCONNECT not in self._compute_allowed(self._state):
                return False
            self._state = replace(self._state, busy=True, busy_text="Disconnecting...")
        if not self._submit("disconnect", self._disconnect_job):
            self._set(busy=False, busy_text="")
            return False
        return True

    def _disconnect_job(self) -> None:
        self._drop_host()  # SSH only; the remote bringup is never stopped (D-02)
        with self._lock:
            locked = self._state.run_locked
            bringup = self._state.bringup
            if bringup in _RUNNING:
                keep = locked and bringup == BringupState.RUNNING_ATTACHED
                bringup = BringupState.RUNNING_ATTACHED if keep else BringupState.RUNNING_NOT_ATTACHED
            self._attach_pending = False
            self._state = replace(
                self._state, step=ConnectionStep.DISCONNECTED, bringup=bringup,
                motion=MotionState.UNKNOWN, busy=False, busy_text="", prompt=None,
                reattached=False, log_tail=(),
            )
        if not locked and self._session.snapshot().step != SessionStep.DISCONNECTED:
            self._session.stop()

    def _on_lost(self) -> None:
        self._drop_host()
        self._attach_pending = False
        self._set(
            step=ConnectionStep.LOST, busy=False, busy_text="",
            issue=ConnectionIssue.CONNECTION_LOST, issue_detail="",
        )
        self._error("The connection to the robot computer was lost")

    def poll(self) -> bool:
        """Called by the panel timer. Enqueues at most one tail/liveness job."""
        self._sync_attach()
        with self._lock:
            if (self._closed or self._state.step != ConnectionStep.CONNECTED or self._state.busy
                    or self._poll_pending):
                return False
            now = self._clock()
            if now - self._last_poll < self._tail_interval_s:
                return False
            self._poll_pending, self._last_poll = True, now
        if not self._submit("poll", self._poll_job):
            self._poll_pending = False
            return False
        return True

    def _poll_job(self) -> None:
        try:
            with self._lock:
                host, driver, step = self._host, self._driver, self._state.step
            if step != ConnectionStep.CONNECTED or host is None or driver is None:
                return
            if not host.is_active():
                self._on_lost()
                return
            try:
                tail = driver.tail(200)
            except Exception:
                if not host.is_active():
                    self._on_lost()
                else:
                    self._error("Reading the robot log failed")
                return
            with self._lock:
                if self._state.step == ConnectionStep.CONNECTED:
                    self._state = replace(self._state, log_tail=tuple(tail))
        finally:
            self._poll_pending = False

    # ------------------------------------------------- bringup lifecycle (D-01/D-02)
    def _spec(self, commissioning_disabled: bool) -> BringupSpec:
        """The only place a BringupSpec is built; the flag is always passed explicitly."""
        with self._lock:
            f = self._state.fields
        return BringupSpec(
            commissioning_disabled=commissioning_disabled,
            enabled_axes=f.enabled_axes,
            force_plates=f.force_plates,
            pendulum_mode=f.pendulum_mode,
            ros_domain_id=f.ros_domain_id,
            ros_setup=self._cs.remote_ros_setup,
            workspace_setup=f.remote_workspace,
        )

    def _spec_problem(self, spec: BringupSpec, fields: ConnectionFields) -> str:
        issues = validate_fields(settings_from_fields(fields, self._cs))
        if issues:
            return issues[0]
        try:
            validate_spec(spec)
            self._recipe.launch_argv(spec)
        except RiserError as exc:
            return str(exc)
        return ""

    def _wait_session_stopped(self) -> None:
        start = self._clock()
        while True:
            snap = self._session.snapshot()
            if snap.step == SessionStep.DISCONNECTED and not snap.busy:
                return
            if self._clock() - start >= _SESSION_STOP_WAIT_S:
                return
            self._sleep(_ATTACH_POLL_S)

    def _stop_bringup(self) -> bool:
        """Stop the session, then the bringup; True only when it is confirmed gone (Pitfall 10)."""
        self._set(bringup=BringupState.STOPPING)
        if self._session.snapshot().step != SessionStep.DISCONNECTED:
            self._session.stop()
            self._wait_session_stopped()
        self._attach_pending = False
        confirmed = False
        try:
            status = self._driver.stop()
            confirmed = status.state == STATE_STOPPED and self._driver.status().state == STATE_STOPPED
        except RiserError:
            confirmed = False
        if confirmed:
            self._set(bringup=BringupState.STOPPED, motion=MotionState.UNKNOWN,
                      issue=None, issue_detail="")
            return True
        self._set(bringup=BringupState.STUCK, motion=MotionState.UNKNOWN,
                  issue=ConnectionIssue.STOP_NOT_CONFIRMED, issue_detail="")
        self._error("Stop not confirmed: the robot bringup may still be running")
        return False

    def _launch_and_attach(self, spec: BringupSpec, fields: ConnectionFields) -> bool:
        """Start the bringup with ``spec`` and attach the session. True when attached."""
        self._set(bringup=BringupState.STARTING, motion=MotionState.UNKNOWN,
                  start_elapsed_s=0.0, issue=None, issue_detail="")
        try:
            status = self._driver.start(spec, self._recipe)
        except RiserError:
            self._set(bringup=BringupState.FAILED, start_elapsed_s=None)
            self._error("Starting the robot failed")
            return False
        state = status.state
        if state == STATE_WORKSPACE_MISSING:
            self._set(bringup=BringupState.FAILED, start_elapsed_s=None,
                      issue=ConnectionIssue.WORKSPACE_MISSING,
                      issue_detail=status.detail or spec.workspace_setup)
            return False
        if state == STATE_EXITED:
            self._set(bringup=BringupState.FAILED, start_elapsed_s=None,
                      issue=ConnectionIssue.BRINGUP_EXITED, issue_detail=status.detail)
            return False
        if state == STATE_SPAWNER_LOCK_HELD:
            self._set(bringup=BringupState.UNKNOWN, start_elapsed_s=None,
                      issue=ConnectionIssue.SPAWNER_LOCK_HELD, issue_detail=status.detail)
            return False
        if state == STATE_FOREIGN:
            self._set(bringup=BringupState.FOREIGN, start_elapsed_s=None,
                      issue=ConnectionIssue.FOREIGN_BRINGUP)
            return False
        if state not in (STATE_STARTED, STATE_RUNNING):
            self._set(bringup=BringupState.UNKNOWN, start_elapsed_s=None)
            self._error("Starting the robot gave an unexpected result")
            return False
        motion = MotionState.INHIBITED if spec.commissioning_disabled else MotionState.ENABLED
        self._set(bringup=BringupState.RUNNING_NOT_ATTACHED, motion=motion)
        new = self._session_settings(fields)
        snap = self._session.snapshot()
        if snap.step == SessionStep.DISCONNECTED and not snap.busy:
            if not self._session.reconfigure(new, self._transfer):
                self._set(start_elapsed_s=None, issue=ConnectionIssue.INVALID_FIELD,
                          issue_detail=_SESSION_BUSY)
                return False
            self._attached_settings, self._attached_target = new, self._target
        base = tuple(snap.errors)
        self._session.attach()
        t0 = self._clock()
        while True:
            snap = self._session.snapshot()
            new_errors = tuple(snap.errors) != base
            if new_errors and snap.step in (SessionStep.DISCONNECTED, SessionStep.ERROR):
                self._set(start_elapsed_s=None, issue=ConnectionIssue.ROS_NOT_VISIBLE)
                return False
            if (snap.step not in (SessionStep.DISCONNECTED, SessionStep.ERROR)
                    and not new_errors and not snap.busy):
                self._set(bringup=BringupState.RUNNING_ATTACHED, start_elapsed_s=None)
                return True
            elapsed = self._clock() - t0
            self._set(start_elapsed_s=elapsed)
            if self._closed:
                return False
            if elapsed >= self._state.start_budget_s:
                # The bringup is left running; the researcher decides what to do (no auto stop).
                self._set(start_elapsed_s=None, issue=ConnectionIssue.START_TIMEOUT)
                return False
            self._sleep(_ATTACH_POLL_S)

    def _begin(self, name, text, fn, **changes) -> bool:
        """Mark busy and enqueue ``fn``; roll the snapshot back if the worker refuses."""
        with self._lock:
            previous = self._state
            self._state = replace(previous, busy=True, busy_text=text, **changes)
        if not self._submit(name, fn):
            with self._lock:
                self._state = previous
            return False
        return True

    def start_robot(self) -> bool:
        """Always launches with motion inhibited (D-01)."""
        with self._lock:
            if (self._closed or self._driver is None
                    or ACTION_START_ROBOT not in self._compute_allowed(self._state)):
                return False
            fields = self._state.fields
        session = self._session.snapshot()
        if session.step != SessionStep.DISCONNECTED or session.busy:
            self._set(issue=ConnectionIssue.INVALID_FIELD, issue_detail=_SESSION_BUSY)
            return False
        spec = self._spec(True)
        problem = self._spec_problem(spec, fields)
        if problem:
            self._set(issue=ConnectionIssue.INVALID_FIELD, issue_detail=problem)
            return False
        return self._begin(
            "start_robot", "Starting the robot...", lambda: self._start_job(spec, fields),
            bringup=BringupState.STARTING, start_elapsed_s=0.0, issue=None, issue_detail="",
        )

    def _start_job(self, spec: BringupSpec, fields: ConnectionFields) -> None:
        try:
            self._launch_and_attach(spec, fields)
        finally:
            self._set(busy=False, busy_text="", start_elapsed_s=None)

    def stop_robot(self, confirmed: bool) -> bool:
        """Stops only a bringup this app started (D-02). Requires confirmation."""
        if not confirmed:
            return False
        with self._lock:
            if (self._closed or self._driver is None
                    or ACTION_STOP_ROBOT not in self._compute_allowed(self._state)):
                return False
        return self._begin("stop_robot", "Stopping the robot...", self._stop_job,
                           issue=None, issue_detail="")

    def _stop_job(self) -> None:
        try:
            self._stop_bringup()
        finally:
            self._set(busy=False, busy_text="")

    def enable_motion(self, confirmed: bool) -> bool:
        """Confirmed relaunch with motion enabled (D-01)."""
        return self._relaunch(commissioning_disabled=False, confirmed=confirmed)

    def inhibit_motion(self, confirmed: bool) -> bool:
        """Confirmed relaunch with motion inhibited (D-01)."""
        return self._relaunch(commissioning_disabled=True, confirmed=confirmed)

    def _relaunch_blocked(self, commissioning_disabled: bool) -> bool:
        """Guards shared by the call and the job (busy is checked by the caller)."""
        s = self._state
        if (self._closed or self._driver is None or s.step != ConnectionStep.CONNECTED
                or s.run_locked or s.bringup not in _RUNNING):
            return True
        target = MotionState.INHIBITED if commissioning_disabled else MotionState.ENABLED
        if s.motion == target:
            return True
        return self._session.snapshot().step == SessionStep.TRIAL_ACTIVE

    def _relaunch(self, commissioning_disabled: bool, confirmed: bool) -> bool:
        if not confirmed:
            return False
        with self._lock:
            if self._state.busy or self._relaunch_blocked(commissioning_disabled):
                return False
            fields = self._state.fields
        spec = self._spec(commissioning_disabled)
        problem = self._spec_problem(spec, fields)
        if problem:
            self._set(issue=ConnectionIssue.INVALID_FIELD, issue_detail=problem)
            return False
        text = "Inhibiting motion..." if commissioning_disabled else "Enabling motion..."
        return self._begin(
            "relaunch", text, lambda: self._relaunch_job(spec, fields),
            issue=None, issue_detail="",
        )

    def _relaunch_job(self, spec: BringupSpec, fields: ConnectionFields) -> None:
        try:
            with self._lock:
                blocked = self._relaunch_blocked(spec.commissioning_disabled)
                locked = self._state.run_locked
            if blocked:
                if locked:
                    self._set(issue=ConnectionIssue.RUN_LOCKED)
                return
            if not self._stop_bringup():
                return  # stuck: never relaunch over a live process (Pitfall 10)
            self._launch_and_attach(spec, fields)
        finally:
            self._set(busy=False, busy_text="", start_elapsed_s=None)

    # --------------------------------------------------------------- lifecycle
    def shutdown(self, stop_robot: bool = False) -> None:
        """Close SSH and the worker. The remote bringup is left running (D-02).

        With ``stop_robot=True`` an app-started bringup is stopped first (session stop, then
        bringup stop). This blocks for at most STOP_BOUND_S (driver int 30 s + term 10 s + 15 s)
        and is for non-GUI callers only; the window-close path uses the asynchronous stop_robot.
        """
        with self._lock:
            ours = self._state.bringup in _RUNNING and self._driver is not None
            self._closed = True
            host = self._host
        try:
            self._answers.put_nowait((None,))  # unblock a pending prompt
        except queue.Full:
            pass
        if stop_robot and ours and host is not None:
            try:
                self._stop_bringup()
            except Exception:
                self._error("Stopping the robot failed")
        if host is not None:
            try:
                host.close()
            except Exception:
                self._error("Closing the SSH connection failed")
        self._worker.shutdown(timeout_s=5.0)
