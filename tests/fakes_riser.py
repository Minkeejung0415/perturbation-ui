"""In-memory fakes for the RISER ports and the RobotSession contract."""

from __future__ import annotations

import dataclasses
import threading
import posixpath
from collections.abc import Mapping, Sequence

from perturbation_ui.backend.riser import settings as rs
from perturbation_ui.backend.riser.ports import (
    CallResult,
    ControllerActivity,
    ControllerInfo,
    JointSample,
    LogEvent,
    ParamResult,
    RiserError,
    TelemetryFrame,
    TrialStatus,
)
from perturbation_ui.backend.robot_session import (
    ROLE_AP_TORQUE,
    ROLE_PREVIEW_ONLY,
    RobotSessionSnapshot,
)


class FakeSimClock:
    """Sim/wall clock for tests; `sleep` advances it."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def advance(self, dt: float) -> None:
        self.now += dt

    def sleep(self, dt: float) -> None:
        self.advance(dt)

    def __call__(self) -> float:
        return self.now


class FakeRosPort:
    def __init__(self, *, launched: bool = False, connected: bool = True) -> None:
        self._lock = threading.RLock()
        self.controllers: dict[str, str] = (
            {name: "active" for name in rs.LAUNCH_READY_CONTROLLERS} if launched else {}
        )
        self.calls: list[tuple] = []
        self.responses: dict[str, CallResult | list[CallResult]] = {}
        self.params: dict[str, dict[str, object]] = {rs.PENDULUM: {rs.HOME_POSITION_PARAM: 0.0}}
        self.logs: list[LogEvent] = []
        self.joints: dict[str, JointSample] = {}
        self.sim = FakeSimClock()
        self.mono = FakeSimClock()
        self.wall = FakeSimClock(1000.0)
        self.time_mode = "sim"
        self.frame: dict[str, dict[str, float]] = {}
        self.frame_received_s = 0.0
        self.activity: list[ControllerActivity] = []
        self.claims: dict[str, tuple[str, ...]] = {}
        self.required: dict[str, tuple[str, ...]] = {}
        self.types: dict[str, str] = {}
        self.description: str | None = None
        self.pendulum_state = "INACTIVE"
        self.angle_joint = "backboard_pitch"
        self.atomic_result: CallResult | None = None
        self.events: list[dict] = []
        self.connected = connected

    @classmethod
    def ready_for(cls, kind: rs.BackendKind, *, pendulum_mode: str | None = None):
        fake = cls()
        profile = rs.KIND_PROFILES[kind]
        fake.controllers.update(dict.fromkeys(sorted(profile.active_at_ready), "active"))
        fake.controllers.update(dict.fromkeys(sorted(profile.loaded_at_ready), "inactive"))
        fake.time_mode = profile.time_mode
        fake.angle_joint = rs.PENDULUM_ANGLE_JOINT[pendulum_mode or profile.default_pendulum_mode]
        mock = kind == rs.BackendKind.MOCK_BENCH
        for axis in rs.AXES:
            values = {"ready": 1.0 if mock else 2.0, "feedback_valid": 1.0}
            if profile.host_fault_required:
                values.update(host_fault=0.0, fault_code=0.0, discovered=1.0)
            fake.set_interfaces(axis + rs.MOTOR_SUFFIX, **values)
        if profile.has_pendulum:
            fake.set_interfaces(fake.angle_joint, position=0.0, velocity=0.0, valid=1.0)
            fake.set_interfaces(rs.ANKLE_WRENCH, valid=1.0)
        inhibit = f'<param name="commissioning_disabled">{int(mock)}</param>'
        fake.description = f"<robot>{inhibit if profile.host_fault_required else ''}</robot>"
        return fake

    def set_time_mode(self, mode: str) -> None:
        self.time_mode = mode

    def now_s(self) -> float:
        return self.sim() if self.time_mode == "sim" else self.wall()

    def set_interfaces(self, joint: str, **values: float) -> None:
        with self._lock:
            self.frame.setdefault(joint, {}).update(values)
            self.frame_received_s = self.mono()

    def telemetry(self) -> TelemetryFrame | None:
        with self._lock:
            if not self.frame:
                return None
            return TelemetryFrame({k: dict(v) for k, v in self.frame.items()}, self.frame_received_s)

    def push_activity(self, name: str, state: str) -> None:
        with self._lock:
            self.activity.append(ControllerActivity(name, state, self.mono()))

    def drain_activity(self) -> tuple[ControllerActivity, ...]:
        with self._lock:
            events = tuple(self.activity)
            self.activity.clear()
            return events

    def _controller_infos(self) -> tuple[ControllerInfo, ...]:
        return tuple(
            ControllerInfo(name, state, self.types.get(name, ""), self.claims.get(name, ()),
                           self.required.get(name, ()))
            for name, state in self.controllers.items()
        )

    def cached_controllers(self) -> tuple[tuple[ControllerInfo, ...], float]:
        with self._lock:
            return self._controller_infos(), self.mono()

    def robot_description(self) -> str | None:
        return self.description

    def set_parameters_atomically(
        self, node: str, values: Mapping[str, bool | int | float | str], timeout_s: float
    ) -> CallResult:
        self._record("set_parameters_atomically", node, dict(values))
        with self._lock:
            if self.atomic_result is not None:
                return self.atomic_result
            if {"hard_lower_angle_rad", "hard_upper_angle_rad"} & values.keys():
                return CallResult(False, "Set hard angles in the startup parameters")
            if "mode" in values and self.controllers.get(node) == "active":
                return CallResult(False, "Deactivate and reconfigure to change interfaces")
            self.params.setdefault(node, {}).update(values)
            return CallResult(True)

    def finish_return(self, angle_joint: str | None = None) -> None:
        with self._lock:
            self.pendulum_state = "HOLDING"
            self.set_interfaces(angle_joint or self.angle_joint, position=0.0, velocity=0.0)

    def _record(self, *call: object) -> None:
        with self._lock:
            self.calls.append(call)

    def _response(self, key: str) -> CallResult | None:
        r = self.responses.get(key)
        if r is None:
            return None
        if isinstance(r, list):
            return r.pop(0) if r else None
        return r

    def connect(self, env: Mapping[str, str]) -> None:
        self._record("connect", dict(env))
        self.connected = True

    def close(self) -> None:
        self._record("close")
        self.connected = False

    def is_connected(self) -> bool:
        return self.connected

    def sim_time_s(self) -> float | None:
        return self.sim.now

    def controller_manager_available(self) -> bool:
        return bool(self.controllers)

    def list_controllers(self, timeout_s: float) -> tuple[ControllerInfo, ...]:
        self._record("list_controllers", timeout_s)
        with self._lock:
            return self._controller_infos()

    def switch_controllers(
        self, activate: Sequence[str], deactivate: Sequence[str], timeout_s: float
    ) -> CallResult:
        self._record("switch_controllers", tuple(activate), tuple(deactivate), timeout_s)
        scripted = self._response("switch_controllers")
        if scripted is not None:
            return scripted
        with self._lock:
            for n in activate:
                if self.controllers.get(n) != "inactive":
                    return CallResult(False, f"{n} is not inactive")
            for n in deactivate:
                if self.controllers.get(n) != "active":
                    return CallResult(False, f"{n} is not active")
            for n in activate:
                self.controllers[n] = "active"
                if n == rs.PENDULUM:
                    self.pendulum_state = "HOLDING"
            for n in deactivate:
                self.controllers[n] = "inactive"
                if n == rs.PENDULUM:
                    self.pendulum_state = "INACTIVE"
        return CallResult(True, "")

    def configure_controller(self, name: str, timeout_s: float) -> CallResult:
        self._record("configure_controller", name, timeout_s)
        scripted = self._response("configure_controller")
        if scripted is not None:
            return scripted
        with self._lock:
            state = self.controllers.get(name)
            if state == "active":
                return CallResult(False, f"{name} is active")
            self.controllers[name] = "inactive"
        return CallResult(True, "")

    def set_parameters(
        self,
        node: str,
        values: Mapping[str, bool | int | float | str],
        timeout_s: float,
    ) -> tuple[ParamResult, ...]:
        self._record("set_parameters", node, dict(values), timeout_s)
        with self._lock:
            if self.controllers.get(node) == "active":
                return tuple(
                    ParamResult(k, False, "controller is active") for k in values
                )
            self.params.setdefault(node, {}).update(values)
        return tuple(ParamResult(k, True) for k in values)

    def get_parameters(
        self, node: str, names: Sequence[str], timeout_s: float
    ) -> dict[str, object]:
        self._record("get_parameters", node, tuple(names), timeout_s)
        with self._lock:
            have = self.params.get(node, {})
            return {n: have[n] for n in names if n in have}

    def call_trigger(self, service: str, timeout_s: float) -> CallResult:
        self._record("call_trigger", service, timeout_s)
        with self._lock:
            scripted = self._response(service)
            if scripted is not None:
                return scripted
            if service == rs.ACTIVATE_PENDULUM_SRV:
                allowed, destination = ("HOLDING",), "PENDULUM_ACTIVE"
            elif service == rs.RETURN_TO_HOME_SRV:
                allowed, destination = ("HOLDING", "PENDULUM_ACTIVE"), "RETURN_TO_HOME"
            elif service == f"/{rs.PENDULUM}/return_to_vertical":
                # removed in riser-control a6e1541
                return CallResult(False, "service not available")
            else:
                return CallResult(True)
            if self.controllers.get(rs.PENDULUM) != "active" or self.pendulum_state not in allowed:
                return CallResult(False)
            self.pendulum_state = destination
            return CallResult(True)

    def call_set_bool(self, service: str, data: bool, timeout_s: float) -> CallResult:
        self._record("call_set_bool", service, data, timeout_s)
        return self._response(service) or CallResult(True, "")

    def drain_logs(self) -> tuple[LogEvent, ...]:
        with self._lock:
            out = tuple(self.logs)
            self.logs.clear()
        return out

    def physical_joint(self, name: str) -> JointSample | None:
        return self.joints.get(name)

    def wait_for_trial_recorder(self, timeout_s: float = 2.0) -> None:
        pass

    def publish_trial_event(self, payload: Mapping[str, object]) -> None:
        self._record("publish_trial_event", dict(payload))
        self.events.append(dict(payload))


class FakeHandle:
    def __init__(self, name: str, argv: Sequence[str], pid: int = 1000) -> None:
        self.name = name
        self.argv = tuple(argv)
        self.pid = pid
        self.returncode: int | None = None
        self.lines: list[str] = []
        self.ready_patterns: set[str] = set()

    def exit(self, code: int = 0) -> None:
        self.returncode = code

    def poll(self) -> int | None:
        return self.returncode

    def output_tail(self, n: int = 50) -> tuple[str, ...]:
        return tuple(self.lines[-n:])

    def wait_for_output(self, pattern: str, timeout_s: float) -> bool:
        return pattern in self.ready_patterns or any(pattern in ln for ln in self.lines)


class FakeProcessPort:
    def __init__(self) -> None:
        self.started: list[FakeHandle] = []
        self.stopped: list[FakeHandle] = []
        self.run_results: dict[str, tuple[int, str]] = {}
        self.ran: list[tuple[str, ...]] = []
        self.executables: dict[str, str] = {}
        self.env: dict[str, str] = {"ROS_DISTRO": "jazzy"}
        self.env_error: str | None = None

    def ros_env(self) -> Mapping[str, str]:
        if self.env_error is not None:
            raise RiserError(self.env_error)
        return dict(self.env)

    def start(self, name: str, argv: Sequence[str], env: Mapping[str, str]) -> FakeHandle:
        handle = FakeHandle(name, argv, pid=1000 + len(self.started))
        self.started.append(handle)
        return handle

    def stop(
        self,
        handle: FakeHandle,
        *,
        sigint_grace_s: float = 20.0,
        sigterm_grace_s: float = 10.0,
    ) -> int | None:
        self.stopped.append(handle)
        if handle.returncode is None:
            handle.returncode = 0
        return handle.returncode

    def run(
        self, argv: Sequence[str], env: Mapping[str, str], timeout_s: float
    ) -> tuple[int, str]:
        self.ran.append(tuple(argv))
        return self.run_results.get(" ".join(argv[:4]), (0, ""))

    def which(self, executable: str, env: Mapping[str, str]) -> str | None:
        return self.executables.get(executable)


class FakeFileTransfer:
    def __init__(self) -> None:
        self.uploads: list[tuple[str, str, str]] = []
        self.fail: Exception | None = None

    def upload(self, local_path: str, remote_dir: str, remote_name: str, timeout_s: float) -> str:
        self.uploads.append((local_path, remote_dir, remote_name))
        if self.fail is not None:
            raise self.fail
        return posixpath.join(remote_dir, remote_name)


class FakeTrialDriver:
    def __init__(self) -> None:
        self.status = TrialStatus()
        self.begin_error: str | None = None
        self.log: list[tuple] = []
        self.sim = 0.0

    def begin_trial(self, plan: object, metadata: object) -> None:
        self.log.append(("begin_trial", plan, metadata))
        if self.begin_error is not None:
            raise RiserError(self.begin_error)

    def trial_status(self) -> TrialStatus:
        return self.status

    def start_playback(self) -> None:
        self.log.append(("start_playback",))

    def finish_playback(self) -> None:
        self.log.append(("finish_playback",))

    def end_trial(self, *, completed: bool) -> None:
        self.log.append(("end_trial", completed))

    def sim_time_s(self) -> float | None:
        return self.sim


class FakeRobotSession:
    def __init__(self, state: RobotSessionSnapshot | None = None) -> None:
        self.state = state or RobotSessionSnapshot()
        self.requested: list[str | tuple[str, bool]] = []
        self.ap_issues: tuple[str, ...] = ()
        self.bag_issues: tuple[str, ...] = ()
        self.bag_root: str | None = None

    def snapshot(self) -> RobotSessionSnapshot:
        return self.state

    def _act(self, name: str) -> bool:
        self.requested.append(name)
        return name in self.state.allowed

    def launch(self, headless: bool = False) -> bool:
        return self._act("launch")

    def attach(self) -> bool:
        return self._act("attach")

    def tare_empty(self) -> bool:
        return self._act("tare_empty")

    def spawn_participant(self) -> bool:
        return self._act("spawn_participant")

    def weigh(self) -> bool:
        return self._act("weigh")

    def engage(self) -> bool:
        return self._act("engage")

    def abort_motion(self) -> bool:
        return self._act("abort_motion")

    def return_home(self) -> bool:
        return self._act("return_home")

    def open_live_plot(self) -> bool:
        return self._act("open_live_plot")

    def stop(self) -> bool:
        return self._act("stop")

    def calibrate(self, confirmed: bool = False) -> bool:
        self.requested.append(("calibrate", confirmed))
        return "calibrate" in self.state.allowed

    def confirm_motion_enable(self) -> bool:
        return self._act("confirm_motion_enable")

    def apply_pendulum_parameters(self) -> bool:
        return self._act("apply_pendulum_parameters")

    def set_ap_variable(self, name: str | None) -> tuple[str, ...]:
        self.state = dataclasses.replace(self.state, ap_variable=name)
        return self.ap_issues

    def set_bag_root(self, path: str) -> tuple[str, ...]:
        self.bag_root = path
        self.state = dataclasses.replace(self.state, bag_root=path)
        return self.bag_issues

    def channel_roles(self, metadata: object) -> tuple[tuple[str, str], ...]:
        if metadata is None:
            return ()
        return tuple(
            (
                v.name,
                ROLE_AP_TORQUE if v.name == self.state.ap_variable else ROLE_PREVIEW_ONLY,
            )
            for v in metadata.variables  # type: ignore[attr-defined]
        )

    def clear_errors(self) -> None:
        self.state = dataclasses.replace(self.state, errors=())

    def shutdown(self) -> None:
        self.requested.append("shutdown")
