"""Non-real-time RISER session orchestration over injected ROS/process ports."""
from dataclasses import replace
from datetime import datetime, timezone
import os
from pathlib import Path
import threading
import time
import uuid
import yaml

from perturbation_ui.backend.robot_session import PendulumState, RobotSessionSnapshot, SessionStep as Step
from . import bringup, participant, abort, config_export, participant_sdf, plotjuggler, csv_export, trial, calibration, hardware, movement
from .commands import launch_argv, mock_bench_launch_argv, pkg_share_argv, spawner_argv, unique_bag_dir
from .pendulum import PendulumObserver, feed_from_port
from .paths import require_safe_abs_path, session_cache_dir
from .ports import RiserError, TrialStatus
from .settings import ANKLE_WRENCH, BackendKind, MOTOR_SUFFIX, PENDULUM, CALIBRATION, SETTLE_ANGLE_RAD, effective_ros_home
from .spawner_lock import check_spawner_lock_free
from .worker import RiserWorker

ALLOWED_ACTIONS = {step: frozenset(actions) for step, actions in {
    Step.DISCONNECTED: ("launch", "attach"), Step.LAUNCHING: ("stop",), Step.HOMING: ("stop",),
    Step.HOMED: ("tare_empty", "open_live_plot", "stop"),
    Step.EMPTY_TARED: ("spawn_participant", "tare_empty", "open_live_plot", "stop"),
    Step.PARTICIPANT_SPAWNED: ("weigh", "open_live_plot", "stop"),
    Step.WEIGHED: ("engage", "weigh", "open_live_plot", "stop"),
    Step.ENGAGED: ("abort_motion", "open_live_plot", "stop"),
    Step.TRIAL_ACTIVE: ("abort_motion", "open_live_plot"),
    Step.HOLDING: ("return_home", "engage", "open_live_plot", "stop"),
    Step.RETURNING_HOME: ("abort_motion", "stop"), Step.STOPPING: (),
    Step.ERROR: ("abort_motion", "stop"),
}.items()}


DEV_ACTIONS = {step: frozenset(actions) for step, actions in {
    Step.DISCONNECTED: ("launch", "attach"), Step.LAUNCHING: ("stop",),
    Step.CONNECTED: ("calibrate", "confirm_motion_enable", "open_live_plot", "stop"),
    Step.HOMING: ("abort_motion", "stop"),
    Step.HOMED: ("tare_empty", "calibrate", "confirm_motion_enable", "apply_pendulum_parameters", "open_live_plot", "stop"),
    Step.EMPTY_TARED: ("spawn_participant", "tare_empty", "calibrate", "confirm_motion_enable", "open_live_plot", "stop"),
    Step.PARTICIPANT_SPAWNED: ("weigh", "open_live_plot", "stop"),
    Step.WEIGHED: ("weigh", "tare_empty", "calibrate", "confirm_motion_enable", "apply_pendulum_parameters", "open_live_plot", "stop"),
    Step.ENGAGED: ("abort_motion", "apply_pendulum_parameters", "calibrate", "confirm_motion_enable", "open_live_plot", "stop"),
    Step.TRIAL_ACTIVE: ("abort_motion", "open_live_plot"),
    Step.ERROR: ("abort_motion", "stop"), Step.STOPPING: (),
}.items()}


class RiserService:
    def __init__(self, settings, ros, proc, *, parameters_path, session_dir=None, worker=None,
                 clock=time.monotonic, sleep=time.sleep, read_text=None, stamp=None, exists=os.path.exists, dev=False, file_transfer=None):
        self.settings, self.ros, self.proc = settings, ros, proc
        self._file_transfer = file_transfer
        self._dev_forced = dev
        self._run_locked = False
        self._dev = dev or settings.backend_kind != BackendKind.GAZEBO
        self._observer = self._build_observer(settings)
        self._hard_bounds = None
        self._initial_robot_description = None
        self._clock, self._sleep = clock, sleep
        self._stamp = stamp or (lambda: datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8])
        self.parameters_path = Path(parameters_path)
        self.session_dir = Path(session_dir or session_cache_dir(settings.cache_root, self._stamp(), os.path.expanduser("~")))
        self.session_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        self._read = read_text or (lambda path: Path(path).read_text(encoding="utf-8"))
        self._lock = threading.RLock()
        self._state = RobotSessionSnapshot(ap_variable=settings.ap_variable, bag_root=settings.bag_root)
        self._worker = worker or RiserWorker(self._on_job_error)
        self._launch_handle = self._plot_handle = None
        self._env, self._stock = {}, {}
        self._merged = None
        self._carried_mass = None
        self._needs_reengage_setup = False
        self._generation = 0
        self._closed = False
        self._exists = exists
        self._trial = None
        self._trial_state = TrialStatus()
        self._finishing = False

    def _build_observer(self, settings):
        # Gazebo's published angle can differ slightly from the controller's
        # value at its switching boundary. Leave the hardware threshold intact.
        gazebo_margin = 0.00001 if self._dev and settings.backend_kind == BackendKind.GAZEBO else 0.0
        return PendulumObserver(settle_angle_rad=SETTLE_ANGLE_RAD + gazebo_margin,
                                settle_samples=settings.settle_samples,
                                stale_s=settings.telemetry_stale_s)

    @property
    def run_locked(self):
        return self._run_locked

    def set_run_locked(self, locked):
        with self._lock:
            self._run_locked = bool(locked)

    def reconfigure(self, settings, file_transfer):
        """Re-point the session at new settings; only while safely DISCONNECTED and idle."""
        with self._lock:
            if (self._closed or self._run_locked or self._trial is not None
                    or self._state.busy or self._state.step != Step.DISCONNECTED):
                return False
            self.settings = settings
            self._file_transfer = file_transfer
            self._dev = self._dev_forced or settings.backend_kind != BackendKind.GAZEBO
            self._observer = self._build_observer(settings)
            self._hard_bounds = None
            self._initial_robot_description = None
            hook = getattr(self.proc, "reconfigure", None)
            if callable(hook):
                hook(settings)
            return True

    def _set(self, **changes):
        with self._lock:
            self._state = replace(self._state, **changes)

    def _error(self, message):
        with self._lock:
            self._state = replace(self._state, errors=(*self._state.errors, str(message))[-50:])

    def snapshot(self):
        with self._lock:
            state = self._state
            if self._dev:
                return self._snapshot_dev(state)
            allowed = ALLOWED_ACTIONS[state.step]
            if state.busy:
                allowed = allowed & {"abort_motion", "stop"}
            return replace(state, allowed=frozenset(allowed), sim_time_s=self.ros.sim_time_s(),
                log_tail=self._launch_handle.output_tail(50) if self._launch_handle else state.log_tail)

    def _allowed(self, state):
        actions = set(DEV_ACTIONS.get(state.step, ()))
        kind = self.settings.backend_kind
        if kind == BackendKind.REAL:
            actions -= {"launch", "spawn_participant"}
            if state.step == Step.EMPTY_TARED:
                actions.add("weigh")
            if state.motion_confirmed:
                actions.discard("confirm_motion_enable")
        else:
            actions.discard("confirm_motion_enable")
            if kind == BackendKind.MOCK_BENCH:
                actions -= {"calibrate", "tare_empty", "spawn_participant", "weigh", "apply_pendulum_parameters"}
        return frozenset(actions & {"abort_motion", "stop"} if state.busy else actions)

    def _observe(self, now):
        return feed_from_port(self._observer, self.ros, angle_joint=self.settings.angle_joint, now=now)

    def _commissioning_inhibited(self):
        description = self.ros.robot_description()
        if description is None:
            description = self._initial_robot_description
        return hardware.commissioning_disabled_from_description(description)

    def _gates(self, state, purpose, mass=None, *, controllers=None):
        now = self._clock()
        pendulum_state = self._observe(now)
        if controllers is None:
            poll = self.ros.cached_controllers()
            controllers = poll[0] if poll else ()
        conflicts = () if purpose == "run" else movement.movement_conflicts(controllers, purpose)
        frame = self.ros.telemetry()
        reasons = hardware.gate_reasons(hardware.GateInputs(
            purpose, self.settings.profile, frame, now, self.settings.telemetry_stale_s,
            self.settings.angle_joint, self._commissioning_inhibited(),
            state.motion_confirmed, pendulum_state, state.subject_mass_kg if mass is None else mass, conflicts,
        ))
        if frame is not None and self.settings.backend_kind == BackendKind.REAL:
            reporting = {row.name for row in hardware.drive_rows(frame)}
            expected = {axis + MOTOR_SUFFIX for axis in self.settings.enabled_axes}
            reasons += tuple(f"{name}: enabled drive telemetry missing" for name in sorted(expected - reporting))
        return reasons

    def _snapshot_dev(self, state):
        now = self._clock()
        pendulum_state = self._observe(now)
        frame = self.ros.telemetry()
        angle, joint = self._observer.angle(), self.settings.angle_joint
        calibrated = frame.value(joint, "valid") if frame else None
        wrench = frame.value(ANKLE_WRENCH, "valid") if frame else None
        return replace(state, allowed=self._allowed(state), backend_kind=self.settings.backend_kind.value,
            pendulum_state=pendulum_state, pendulum_mode=self.settings.effective_pendulum_mode,
            drives=hardware.drive_rows(frame), joint_positions=((joint, *angle),) if angle else (),
            calibrated=None if calibrated is None else calibrated == 1,
            wrench_valid=None if wrench is None else wrench == 1,
            commissioning_inhibited=self._commissioning_inhibited(),
            gate_reasons=self._gates(state, "arm"), telemetry_age_s=now - frame.received_s if frame else None,
            ros_domain_id=self._env.get("ROS_DOMAIN_ID"), pendulum_hard_bounds=self._hard_bounds,
            sim_time_s=self.ros.now_s(), log_tail=self._launch_handle.output_tail(50) if self._launch_handle else state.log_tail)

    def _connect_dev(self, *, launch, headless=False):
        profile = self.settings.profile
        if launch:
            check_spawner_lock_free({"ROS_HOME": effective_ros_home(self.settings)})
        self._env = self.proc.ros_env()
        self.ros.set_time_mode(profile.time_mode)
        self.ros.connect(self._env)
        if launch:
            if profile.kind == BackendKind.GAZEBO:
                self._resolve_stock()
                argv = launch_argv(self._merged, headless, pendulum_mode=self.settings.effective_pendulum_mode,
                                   enabled_axes=self.settings.enabled_axes)
            else:
                argv = mock_bench_launch_argv(enabled_axes=self.settings.enabled_axes)
            self._launch_handle = bringup.start_kind_launch(self.ros, self.proc, self._env, argv, profile=profile)
        controllers = bringup.wait_kind_ready(self.ros, profile, self._launch_handle, **self._waits())
        self._check()
        states = {ctrl.name: ctrl.state for ctrl in controllers}
        if profile.host_fault_required and self.ros.robot_description() is None:
            try:
                response = self.ros.get_parameters("robot_state_publisher", ("robot_description",),
                                                   min(self.settings.service_s, 3.0))
                description = response.get("robot_description")
                if isinstance(description, str):
                    self._initial_robot_description = description
            except RiserError:
                pass  # Commissioning state stays unknown and the real motion gate fails closed.
        if PENDULUM in states:
            config = self._read_pendulum_configuration()
            mode = config.get("mode")
            if mode and mode != self.settings.effective_pendulum_mode:
                self._error(f"inverted_pendulum mode is {mode} but settings say {self.settings.effective_pendulum_mode}: "
                            "use Apply pendulum parameters between trials to reconfigure")
        frame = self.ros.telemetry()
        step = Step.CONNECTED
        if not launch:
            if states.get(PENDULUM) == "active":
                step = Step.ENGAGED
            elif frame and frame.value(self.settings.angle_joint, "valid") == 1:
                step = Step.HOMED
            if profile.kind == BackendKind.GAZEBO:
                self._resolve_stock()
        self._set(step=step, attached=not launch)

    def _read_pendulum_configuration(self):
        config = self.ros.get_parameters(PENDULUM, ("mode", "hard_lower_angle_rad", "hard_upper_angle_rad"),
                                         self.settings.service_s)
        lo, hi = config.get("hard_lower_angle_rad"), config.get("hard_upper_angle_rad")
        self._hard_bounds = (lo, hi) if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) else None
        return config

    def confirm_motion_enable(self):
        with self._lock:
            if not self._dev or "confirm_motion_enable" not in self.snapshot().allowed:
                return False
            self._set(motion_confirmed=True)
            return True

    def calibrate(self, confirmed=False):
        if not self._dev or "calibrate" not in self.snapshot().allowed:
            return False
        real = self.settings.backend_kind == BackendKind.REAL
        if real and not confirmed:
            self._error("Calibration on the REAL robot needs the confirmation dialog")
            return False
        if real:
            reasons = self._gates(self.snapshot(), "calibrate")
            if reasons:
                for reason in reasons:
                    self._error(reason)
                return False

        def run():
            controllers = self.ros.list_controllers(self.settings.service_s)
            active = any(ctrl.name == PENDULUM and ctrl.state == "active" for ctrl in controllers)
            if active:
                if self._observe(self._clock()) != PendulumState.VERTICAL:
                    raise RiserError("Pendulum must be vertical before calibration")
                self._switch([], [PENDULUM])
            if real:
                controllers = self.ros.list_controllers(self.settings.service_s)
                reasons = self._gates(self.snapshot(), "calibrate", controllers=controllers)
                if reasons:
                    raise RiserError("; ".join(reasons))
                motors = tuple(row.name for row in hardware.drive_rows(self.ros.telemetry()))
            else:
                motors = tuple(axis + MOTOR_SUFFIX for axis in self.settings.enabled_axes)
            calibration.run_calibration(self.ros, motors=motors, angle_joint=self.settings.angle_joint,
                                        **self._waits())
            self._set(step=Step.HOMED)

        return self._job("calibrate", run, start=Step.HOMING, after_abort=True)

    def _switch(self, activate, deactivate):
        self._check()
        result = self.ros.switch_controllers(activate, deactivate, self.settings.switch_s)
        if not result.ok:
            raise RiserError(movement.switch_refusal_text(result, activate, deactivate))
        if PENDULUM in (*activate, *deactivate):
            self._observer.on_lifecycle("active" if PENDULUM in activate else "inactive", self._clock())

    def apply_pendulum_parameters(self):
        if not self._dev or self.snapshot().pendulum_state not in (PendulumState.VERTICAL, PendulumState.INACTIVE):
            return False

        def run():
            if self._observe(self._clock()) not in (PendulumState.VERTICAL, PendulumState.INACTIVE):
                raise RiserError("Pendulum must be vertical or inactive before applying parameters")
            doc = self._load_parameters_doc()
            mass, source = config_export.resolve_pendulum_mass(doc, self._carried_mass)
            values = config_export.pendulum_live_values(doc, mass)
            config = self._read_pendulum_configuration()
            errors = config_export.validate_pendulum_model(values, *(self._hard_bounds or (None, None)))
            if errors:
                raise RiserError("; ".join(errors))
            mode = self.settings.effective_pendulum_mode
            if config.get("mode") != mode:
                controllers = self.ros.list_controllers(self.settings.service_s)
                active = any(c.name == PENDULUM and c.state == "active" for c in controllers)
                if active:
                    self._switch([], [PENDULUM])
                results = self.ros.set_parameters(PENDULUM, {"mode": mode}, self.settings.service_s)
                if len(results) != 1 or not results[0].ok:
                    raise RiserError("pendulum mode rejected: " + "; ".join(r.reason for r in results))
                result = self.ros.configure_controller(PENDULUM, self.settings.service_s)
                if not result.ok:
                    raise RiserError(f"configure pendulum failed: {result.message}")
                if active:
                    self._switch([PENDULUM], [])
            self._check()
            result = self.ros.set_parameters_atomically(PENDULUM, values, self.settings.service_s)
            if not result.ok:
                raise RiserError(f"inverted_pendulum rejected the model parameters: {result.message}")
            self._set(subject_mass_kg=mass, mass_source=source)

        return self._job("apply_pendulum_parameters", run, after_abort=True)

    def _check(self):
        if self._worker.abort_requested():
            raise RiserError("RISER operation aborted")

    def _waits(self):
        return dict(settings=self.settings, clock=self._clock, sleep=self._sleep, abort=self._worker.abort_requested)

    def _on_job_error(self, name, exc):
        self._error(f"{name}: {exc}")
        self._set(busy=False, busy_text="")

    def _cache_controllers(self):
        if self.ros.is_connected():
            try:
                self._set(controllers=tuple((c.name, c.state) for c in self.ros.list_controllers(self.settings.service_s)))
            except RiserError as exc:
                self._error(exc)

    def _job(self, name, fn, *, start=None, fatal=False, after_abort=False):
        with self._lock:
            if self._closed or name not in self.snapshot().allowed:
                return False
            previous = self._state.step
            generation = self._generation
            self._set(busy=True, busy_text=name, **({"step": start} if start else {}))
        def run():
            try:
                self._check()
                fn()
            except Exception as exc:
                if generation == self._generation:
                    self._error(exc)
                    self._set(step=Step.ERROR if fatal else previous)
                    if fatal and self._launch_handle:
                        try:
                            self.proc.stop(self._launch_handle)
                        except RiserError as stop_error:
                            self._error(stop_error)
            finally:
                if generation == self._generation:
                    self._cache_controllers()
                    self._set(busy=False, busy_text="")
        accepted = self._worker.submit(name, run, after_abort=after_abort)
        if not accepted:
            self._set(step=previous, busy=False, busy_text="")
        return accepted

    def _load_parameters_doc(self):
        try:
            text = self._read(self.parameters_path)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise RiserError(f"cannot read Parameters file {self.parameters_path}: {exc}") from exc
        try:
            result = yaml.load(text, Loader=yaml.SafeLoader)
            if result is not None and not isinstance(result, dict):
                raise ValueError("expected a node mapping")
            return result
        except (yaml.YAMLError, ValueError) as exc:
            raise RiserError(f"invalid Parameters file {self.parameters_path}: {exc}") from exc

    def _resolve_stock(self):
        shares = {}
        for package in ("riser_bringup", "riser_human_balance"):
            self._check()
            code, output = self.proc.run(pkg_share_argv(package), self._env, self.settings.service_s)
            if code:
                raise RiserError(f"cannot resolve {package}: {output[-3000:]}")
            shares[package] = require_safe_abs_path(output.strip())
        paths = {"controllers": ("riser_bringup", "config/controllers.yaml"),
            "plot": ("riser_bringup", "config/ap_perturbation_plot.xml"),
            "pendulum": ("riser_human_balance", "config/pendulum.yaml"),
            "participant": ("riser_human_balance", "models/participant.sdf")}
        self._stock = {key: self._read(Path(shares[pkg]) / relative) for key, (pkg, relative) in paths.items()}
        merged = config_export.merge_controller_config(self._stock["controllers"], self._stock["pendulum"], self._load_parameters_doc())
        self._merged = config_export.write_merged_config(self.session_dir, merged)

    def launch(self, headless=False):
        if self._dev:
            return self._job("launch", lambda: self._connect_dev(launch=True, headless=headless),
                             start=Step.LAUNCHING, fatal=True, after_abort=True)
        def run():
            self._env = self.proc.ros_env()
            self.ros.connect(self._env)
            self._resolve_stock()
            self._check()
            self._launch_handle = bringup.start_launch(self.ros, self.proc, self._env, self._merged, headless)
            bringup.wait_launch_ready(self.ros, self._launch_handle, **self._waits())
            self._check()
            self._set(step=Step.HOMING)
            bringup.wait_homed(self.ros, **self._waits())
            self._check()
            self._set(step=Step.HOMED, attached=False)
        return self._job("launch", run, start=Step.LAUNCHING, fatal=True, after_abort=True)

    def attach(self):
        if self._dev:
            return self._job("attach", lambda: self._connect_dev(launch=False),
                             start=Step.LAUNCHING, fatal=True, after_abort=True)
        def run():
            self._env = self.proc.ros_env()
            self.ros.connect(self._env)
            self._resolve_stock()
            if not self.ros.controller_manager_available():
                raise RiserError("no running RISER found (controller_manager not reachable)")
            states = {c.name: c.state for c in self.ros.list_controllers(self.settings.service_s)}
            if states.get(PENDULUM) == "active":
                self._set(step=Step.ENGAGED, attached=True)
            else:
                bringup.attach(self.ros, **self._waits())
                self._set(step=Step.HOMING, attached=True)
                bringup.wait_homed(self.ros, **self._waits())
                self._check()
                self._set(step=Step.HOMED)
        return self._job("attach", run, start=Step.LAUNCHING, fatal=True, after_abort=True)

    def tare_empty(self):
        def run():
            bringup.tare_empty(self.ros, settings=self.settings)
            self._check()
            self._set(step=Step.EMPTY_TARED)
        return self._job("tare_empty", run)

    def spawn_participant(self):
        def run():
            dimensions = participant_sdf.dimensions_from_parameters(self._load_parameters_doc())
            text = participant_sdf.generate_participant_sdf(self._stock["participant"], dimensions)
            participant.spawn_participant(self.ros, self.proc, self._env, text, **self._waits())
            participant.wait_contact_settled(self.ros, **self._waits())
            self._check()
            self._set(step=Step.PARTICIPANT_SPAWNED)
        return self._job("spawn_participant", run)

    def weigh(self):
        def run():
            mass = participant.weigh(self.ros, settings=self.settings)
            participant.standing_tare(self.ros, settings=self.settings)
            self._check()
            self._carried_mass = mass
            self._set(subject_mass_kg=mass, mass_source="measured", step=Step.WEIGHED)
        return self._job("weigh", run)

    def _mass(self, doc):
        value = (doc or {}).get(PENDULUM, {}).get("ros__parameters", {}).get("mass", 0.)
        return config_export.pendulum_mass_for_trial(value, self._carried_mass)

    def engage(self):
        def run():
            doc = self._load_parameters_doc()
            if self._needs_reengage_setup:
                participant.standing_tare(self.ros, settings=self.settings)
                mass, source = self._mass(doc)
                self._check()
                results = self.ros.set_parameters(PENDULUM, {"mass": mass}, self.settings.service_s)
                if not results or any(not result.ok for result in results):
                    raise RiserError("pendulum mass refused: " + "; ".join(r.reason for r in results))
                result = self.ros.configure_controller(PENDULUM, self.settings.service_s)
                if not result.ok:
                    raise RiserError(f"configure pendulum failed: {result.message}")
                states = {c.name: c.state for c in self.ros.list_controllers(self.settings.service_s)}
                self._check()
                result = self.ros.switch_controllers([PENDULUM],
                    [CALIBRATION] if states.get(CALIBRATION) == "active" else [], self.settings.switch_s)
                if not result.ok:
                    raise RiserError(f"pendulum engage refused: {result.message}")
                self._set(subject_mass_kg=mass, mass_source=source)
            else:
                participant.first_engage(self.ros, self.proc, self._env, self._merged,
                    settings=self.settings, abort=self._worker.abort_requested)
            self._check()
            self._needs_reengage_setup = False
            self._set(step=Step.ENGAGED)
        return self._job("engage", run, after_abort=True)

    def _restore(self):
        if not self._stock:
            return {}
        doc = self._load_parameters_doc()
        keys = {}
        for node in ("ankle_wrench", PENDULUM):
            flat = {}
            config_export._flatten_scalars("", (doc or {}).get(node, {}).get("ros__parameters", {}), flat)
            keys[node] = tuple(flat)
        values, missing = config_export.stock_restore_values(self._stock["controllers"], self._stock["pendulum"], keys)
        for key in missing:
            self._error(f"no stock restore value for {key}")
        return values

    def abort_motion(self):
        if self._dev:
            with self._lock:
                if "abort_motion" not in self.snapshot().allowed:
                    return False
                return self._abort_dev(self._trial if self._state.step == Step.TRIAL_ACTIVE else None,
                                       "RISER motion aborted from the RISER tab")
        with self._lock:
            if "abort_motion" not in self.snapshot().allowed:
                return False
            self._generation += 1
            self._set(busy=True, busy_text="abort motion")
            context = self._trial
            if context is not None and self._state.step == Step.TRIAL_ACTIVE:
                context["aborted"] = True
                self._trial_state = replace(self._trial_state, phase="failed", error="RISER motion aborted from the RISER tab")
        def run():
            try:
                try:
                    restore = self._restore()
                except Exception as exc:
                    self._error(exc)
                    restore = {}
                for problem in abort.abort_motion(self.ros, restore, settings=self.settings):
                    self._error(problem)
                if context is not None:
                    try:
                        self._finalize_context(context, completed=False)
                    except Exception as exc:
                        self._error(exc)
                self._needs_reengage_setup = True
                self._set(step=Step.HOLDING)
            finally:
                self._cache_controllers()
                self._set(busy=False, busy_text="")
        return self._worker.submit_abort("abort motion", run)

    def return_home(self):
        def run():
            abort.return_home(self.ros, settings=self.settings)
            bringup.wait_homed(self.ros, **self._waits())
            self._check()
            self._needs_reengage_setup = True
            self._set(step=Step.WEIGHED if self._carried_mass else Step.HOMED)
        return self._job("return_home", run, start=Step.RETURNING_HOME, fatal=True, after_abort=True)

    def open_live_plot(self):
        def run():
            if self._plot_handle and self._plot_handle.poll() is None:
                return
            code, _ = self.proc.run(pkg_share_argv("plotjuggler"), self._env, self.settings.service_s)
            if code:
                raise RiserError(plotjuggler.PLOTJUGGLER_MISSING_MESSAGE)
            path = self.session_dir / "expmaster_layout.xml"
            from perturbation_ui.backend.parameters import write_atomic
            write_atomic(path, plotjuggler.build_layout_xml(self._stock["plot"]))
            self._check()
            self._plot_handle = self.proc.start("plotjuggler", plotjuggler.plotjuggler_argv(path.resolve().as_posix()), self._env)
            self._set(plot_status=plotjuggler.PLOTJUGGLER_STREAM_HINT)
        return self._job("open_live_plot", run, after_abort=True)

    def _closing_owned_simulation(self):
        return (self._closed and self.settings.backend_kind == BackendKind.GAZEBO
                and self._launch_handle is not None)

    def _stop_owned(self):
        closing_idle_attachment = self._dev and self._closed and self._launch_handle is None and self._trial is None
        if (self.ros.is_connected() and (not self._dev or self.settings.profile.has_pendulum)
                and not self._closing_owned_simulation() and not closing_idle_attachment):
            if self._dev:
                self._observe(self._clock())
                problems = abort.abort_to_vertical(self.ros, self._observer, settings=self.settings,
                    angle_joint=self.settings.angle_joint, clock=self._clock, sleep=self._sleep)
            else:
                problems = abort.abort_motion(self.ros, {}, settings=self.settings, restore_params=False)
            for problem in problems:
                self._error(problem)
        if self._trial is not None:
            try:
                if self._dev:
                    self._stop_dev_bag(self._trial, False)
                else:
                    self._finalize_context(self._trial, completed=False)
            except Exception as exc:
                self._error(exc)
        for handle in (self._plot_handle, self._launch_handle):
            if handle:
                try:
                    self.proc.stop(handle)
                except RiserError as exc:
                    self._error(exc)
        self._plot_handle = self._launch_handle = None
        self.ros.close()
        self._observer.reset()
        self._hard_bounds = None
        self._initial_robot_description = None
        self._set(step=Step.DISCONNECTED, busy=False, busy_text="", attached=False, controllers=(), motion_confirmed=False)

    def stop(self):
        with self._lock:
            if "stop" not in self.snapshot().allowed:
                return False
            self._generation += 1
            self._set(step=Step.STOPPING, busy=True, busy_text="stopping")
        return self._worker.submit_abort("stop", self._stop_owned)

    def set_ap_variable(self, name):
        if self.snapshot().step == Step.TRIAL_ACTIVE:
            message = "AP mapping cannot change during a trial"
            self._error(message)
            return (message,)
        self._set(ap_variable=name)
        return ()

    def set_bag_root(self, path):
        try:
            if self.snapshot().step == Step.TRIAL_ACTIVE:
                raise RiserError("recording folder cannot change during a trial")
            self._set(bag_root=require_safe_abs_path(path))
            return ()
        except RiserError as exc:
            self._error(exc)
            return (str(exc),)

    def channel_roles(self, metadata):
        return csv_export.channel_roles(metadata, self.snapshot().ap_variable)

    def clear_errors(self):
        self._set(errors=())

    def hardware_status(self):
        snapshot = self.snapshot()
        if self._dev:
            return (f"RISER {self.settings.profile.label}: {snapshot.step.value} | pendulum {snapshot.pendulum_state.value}",
                    snapshot.step != Step.DISCONNECTED and self.ros.is_connected())
        return f"RISER Gazebo: {snapshot.step.value}", snapshot.step != Step.DISCONNECTED and self.ros.is_connected()

    def sim_time_s(self):
        return self.ros.now_s() if self._dev else self.ros.sim_time_s()

    def trial_status(self):
        with self._lock:
            if self._dev and self._trial is not None and self._trial_state.phase in ("starting", "playing", "returning"):
                self._observe(self._clock())
                reason = self._observer.take_backend_exit()
                if reason is None and self._trial_state.phase == "playing":
                    reasons = self._gates(self._state, "run")
                    if reasons:
                        reason = "hardware: " + "; ".join(reasons)
                if reason:
                    self._abort_dev(self._trial, reason)
            return replace(self._trial_state, sim_now_s=self.sim_time_s())

    def _trial_failed(self, context, exc):
        self._error(exc)
        with self._lock:
            if self._trial is context and not context.get("aborted"):
                self._trial_state = replace(self._trial_state, phase="failed", error=str(exc))
                self._set(busy=False, busy_text="")

    def begin_trial(self, plan, metadata):
        if self._dev:
            try:
                return self._begin_dev_trial(plan, metadata)
            except Exception as exc:
                self._error(exc)
                raise RiserError(str(exc)) from exc
        try:
            with self._lock:
                snapshot = self.snapshot()
                allowed_step = snapshot.step in (Step.ENGAGED, Step.HOLDING, Step.WEIGHED)
                if not allowed_step and not (self._finishing and snapshot.step == Step.TRIAL_ACTIVE):
                    raise RiserError(f"RISER is not ready for a trial (step {snapshot.step.value}): finish the RISER tab sequence first")
                if snapshot.busy and not self._finishing:
                    raise RiserError("RISER is busy; wait for the current action")
                if not snapshot.bag_root:
                    raise RiserError("choose a recording folder in the RISER tab first")
                exported = csv_export.export_ap_torque_csv(plan, metadata,
                    csv_export.ApTorqueMapping(snapshot.ap_variable, self.settings.csv_cap_nm))
                doc = self._load_parameters_doc()
                mass, source = self._mass(doc)
                csv_path = require_safe_abs_path(csv_export.write_csv_atomic(self.session_dir, plan.index, exported))
                changes = config_export.trial_parameter_changes(doc, csv_path=csv_path,
                    sample_period_s=exported.sample_period_s, pendulum_mass=mass)
                bag_dir = unique_bag_dir(snapshot.bag_root, self.session_dir.name, plan.index,
                    self._stamp(), exists=self._exists)
                context = dict(plan=plan, csv_path=csv_path, changes=changes, bag_dir=bag_dir,
                    handle=None, finalized=False, aborted=False, peak=changes["ankle_wrench"].get("perturbation.multisine_peak_nm", 0.))
                self._trial = context
                self._finishing = False
                self._trial_state = TrialStatus(phase="preparing", sample_period_s=exported.sample_period_s,
                    sample_count=exported.sample_count, bag_dir=bag_dir)
                self._set(step=Step.TRIAL_ACTIVE, busy=True, busy_text=f"prepare trial {plan.index}",
                    subject_mass_kg=mass, mass_source=source)
            def prepare():
                try:
                    self._check()
                    states = {c.name: c.state for c in self.ros.list_controllers(self.settings.service_s)}
                    if PENDULUM not in states:
                        code, output = self.proc.run(spawner_argv(self._merged), self._env, self.settings.service_s)
                        if code:
                            raise RiserError(f"pendulum spawner exit code {code}: {output}")
                    trial.prepare_trial(self.ros, changes, settings=self.settings, abort=self._worker.abort_requested)
                    self._check()
                    context["handle"] = trial.start_recording(self.proc, self._env, bag_dir,
                        self.settings.bag_topics, settings=self.settings)
                    self._check()
                    with self._lock:
                        if self._trial is context:
                            self._trial_state = replace(self._trial_state, phase="prepared")
                            self._set(busy=False, busy_text="")
                except Exception as exc:
                    if self._worker.abort_requested() and context["handle"] is not None:
                        try:
                            self._finalize_context(context, completed=False)
                        except Exception as finalize_error:
                            self._error(finalize_error)
                    self._trial_failed(context, exc)
            if not self._worker.submit(f"prepare trial {plan.index}", prepare, after_abort=True):
                raise RiserError("RISER worker refused trial preparation")
        except Exception as exc:
            message = str(exc)
            self._error(message)
            raise RiserError(message) from exc

    def start_playback(self):
        if self._dev:
            return self._start_dev_playback()
        with self._lock:
            if self._trial_state.phase != "prepared":
                return
            context = self._trial
            self._trial_state = replace(self._trial_state, phase="starting")
        def play():
            try:
                self._check()
                started = trial.start_playback(self.ros, multisine_peak_nm=context["peak"],
                    settings=self.settings, trial_index=context["plan"].index, csv_path=context["csv_path"],
                    wall_time=datetime.now(timezone.utc).isoformat())
                self._check()
                with self._lock:
                    if self._trial is context:
                        self._trial_state = replace(self._trial_state, phase="playing", playback_started_sim_s=started)
            except Exception as exc:
                self._trial_failed(context, exc)
        if not self._worker.submit("start playback", play):
            self._trial_failed(context, RiserError("RISER worker refused playback"))

    def _finalize_context(self, context, *, completed):
        if context["handle"] is not None and not context["finalized"]:
            try:
                trial.finish_trial(self.ros, self.proc, context["handle"], context["bag_dir"],
                    completed=completed, multisine_on=context["peak"] > 0, settings=self.settings,
                    exists=self._exists, trial_index=context["plan"].index, csv_path=context["csv_path"])
                self._set(last_bag_dir=context["bag_dir"])
            finally:
                context["finalized"] = True

    def end_trial(self, *, completed):
        if self._dev:
            with self._lock:
                if not completed and self._trial is not None:
                    self._abort_dev(self._trial)
            return
        with self._lock:
            context = self._trial
            if context is None or context["finalized"]:
                return
            if not completed:
                self._generation += 1
            self._finishing = completed
        def finish():
            try:
                if not completed:
                    try:
                        restore = self._restore()
                    except Exception as exc:
                        self._error(exc)
                        restore = {}
                    for problem in abort.abort_motion(self.ros, restore, settings=self.settings):
                        self._error(problem)
                    self._needs_reengage_setup = True
                self._finalize_context(context, completed=completed)
                with self._lock:
                    if self._trial is context:
                        self._trial_state = replace(self._trial_state, phase="finished" if completed else "failed")
                        self._set(step=Step.ENGAGED if completed else Step.HOLDING, busy=False, busy_text="")
            except Exception as exc:
                self._trial_failed(context, exc)
                if not completed:
                    self._set(step=Step.HOLDING)
            finally:
                self._cache_controllers()
                if self._trial is context:
                    self._finishing = False
        submitted = (self._worker.submit("finish trial", finish) if completed else
                     self._worker.submit_abort("abort trial", finish))
        if not submitted:
            self._trial_failed(context, RiserError("RISER worker refused trial finalization"))

    def _begin_dev_trial(self, plan, metadata):
        with self._lock:
            settings = self.settings
            if not settings.profile.has_pendulum:
                raise RiserError("the mock G5 bench has no pendulum or force plates")
            real = settings.backend_kind == BackendKind.REAL
            if real and (self._file_transfer is None or not settings.robot_host or not settings.remote_csv_dir):
                raise RiserError("REAL CSV perturbations need the robot host and remote CSV folder: "
                                 "set them in the Robot connection panel (SFTP upload to the robot PC)")
            state = self.snapshot()
            if state.step not in (Step.WEIGHED, Step.ENGAGED) or state.busy:
                raise RiserError("RISER is not ready for a trial: finish the RISER tab sequence first")
            if not state.bag_root:
                raise RiserError("choose a recording folder in the RISER tab first")
            doc = self._load_parameters_doc() or {}
            mass, source = config_export.resolve_pendulum_mass(doc, self._carried_mass)
            reasons = self._gates(state, "arm", mass)
            if reasons:
                raise RiserError("ARM blocked: " + "; ".join(reasons))
            exported = csv_export.export_ap_torque_csv(plan, metadata,
                csv_export.ApTorqueMapping(state.ap_variable, settings.csv_cap_nm))
            csv_path = require_safe_abs_path(csv_export.write_csv_atomic(self.session_dir, plan.index, exported))
            bag_dir = unique_bag_dir(state.bag_root, self.session_dir.name, plan.index, self._stamp(), exists=self._exists)
            context = dict(plan=plan, csv_path=csv_path, remote_csv=None, bag_dir=bag_dir,
                           handle=None, finalized=False, aborted=False, finalize_lock=threading.Lock(),
                           peak=0.0, abort_started=False)
            self._trial = context
            self._trial_state = TrialStatus(phase="preparing", sample_period_s=exported.sample_period_s,
                                            sample_count=exported.sample_count, bag_dir=bag_dir)
            self._set(step=Step.TRIAL_ACTIVE, busy=True, busy_text=f"prepare trial {plan.index}",
                      subject_mass_kg=mass, mass_source=source)

        def prepare():
            try:
                self._check()
                destination = csv_path
                if real:
                    remote_name = f"{self.session_dir.name}_trial{plan.index:02d}.csv"
                    destination = self._file_transfer.upload(csv_path, settings.remote_csv_dir,
                                                             remote_name, settings.transfer_s)
                    context["remote_csv"] = destination
                self._check()
                controllers = self.ros.list_controllers(settings.service_s)
                reasons = self._gates(self.snapshot(), "arm", mass, controllers=controllers)
                if reasons:
                    raise RiserError("ARM blocked: " + "; ".join(reasons))
                changes = config_export.dev_trial_parameter_changes(
                    doc, csv_path=destination, sample_period_s=exported.sample_period_s, pendulum_mass=mass)
                context["peak"] = changes[ANKLE_WRENCH].get("perturbation.multisine_peak_nm", 0.0)
                trial.prepare_dev_trial(self.ros, self._observer, changes, angle_joint=settings.angle_joint,
                                        **self._waits())
                self._check()
                with context["finalize_lock"]:
                    self._check()
                    context["handle"] = trial.start_recording(self.proc, self._env, bag_dir,
                        settings.effective_bag_topics, settings=settings, use_sim_time=not real)
                self._check()
                with self._lock:
                    if self._trial is context and not context["aborted"]:
                        self._trial_state = replace(self._trial_state, phase="prepared")
                        self._set(busy=False, busy_text="")
            except Exception as exc:
                self._trial_failed(context, exc)

        if not self._worker.submit(f"prepare trial {plan.index}", prepare, after_abort=True):
            with self._lock:
                self._trial = None
                self._trial_state = TrialStatus()
                self._state = state
            raise RiserError("RISER worker refused trial preparation")

    def _start_dev_playback(self):
        with self._lock:
            if self._trial_state.phase != "prepared":
                return
            context = self._trial
            self._trial_state = replace(self._trial_state, phase="starting")

        def play():
            try:
                self._check()
                controllers = self.ros.list_controllers(self.settings.service_s)
                reasons = self._gates(self.snapshot(), "start", controllers=controllers)
                if reasons:
                    raise RiserError("START blocked: " + "; ".join(reasons))
                self._check()
                started = trial.start_pendulum_playback(self.ros, self._observer,
                    multisine_peak_nm=context["peak"], settings=self.settings,
                    trial_index=context["plan"].index, csv_path=context["csv_path"],
                    wall_time=datetime.now(timezone.utc).isoformat(), now=self._clock)
                with self._lock:
                    if self._trial is context and not context["aborted"]:
                        self._trial_state = replace(self._trial_state, phase="playing", playback_started_sim_s=started)
            except Exception as exc:
                self._trial_failed(context, exc)

        if not self._worker.submit("start playback", play):
            self._trial_failed(context, RiserError("RISER worker refused playback"))

    def _stop_dev_bag(self, context, completed):
        with context["finalize_lock"]:
            if context["handle"] is None or context["finalized"]:
                return
            context["finalized"] = True
            trial.stop_recording(self.ros, self.proc, context["handle"], context["bag_dir"],
                completed=completed and not context["aborted"], trial_index=context["plan"].index,
                csv_path=context["csv_path"], exists=self._exists, marker_warning=self._error)
        self._set(last_bag_dir=context["bag_dir"])

    def finish_playback(self):
        with self._lock:
            if self._trial_state.phase != "playing":
                return
            context = self._trial
            self._trial_state = replace(self._trial_state, phase="returning")

        def finish():
            try:
                self._check()
                if not self._dev:
                    self._finalize_context(context, completed=True)
                else:
                    if context["peak"] > 0:
                        result = self.ros.call_set_bool(f"/{ANKLE_WRENCH}/set_multisine", False, self.settings.service_s)
                        if not result.ok:
                            raise RiserError(f"stop multisine refused: {result.message}")
                    trial.return_and_settle(self.ros, self._observer, angle_joint=self.settings.angle_joint,
                                           **self._waits())
                    self._check()
                    self._stop_dev_bag(context, True)
                with self._lock:
                    if self._trial is context and not context["aborted"]:
                        self._trial_state = replace(self._trial_state, phase="finished")
                        self._set(step=Step.ENGAGED, busy=False, busy_text="")
            except Exception as exc:
                self._trial_failed(context, exc)

        if not self._worker.submit("finish playback", finish):
            self._trial_failed(context, RiserError("RISER worker refused playback finalization"))

    def _abort_dev(self, context, reason=None):
        if context is not None and (context["abort_started"] or context["finalized"]):
            return False
        self._generation += 1
        if context is not None:
            context["abort_started"] = context["aborted"] = True
            if reason:
                self._trial_state = replace(self._trial_state, phase="backend_abort", abort_reason=reason)
                self._error(reason)
        self._set(busy=True, busy_text="abort motion")

        def stop():
            try:
                self._observe(self._clock())
                for problem in abort.abort_to_vertical(
                    self.ros, self._observer, settings=self.settings, angle_joint=self.settings.angle_joint,
                    trial_index=context["plan"].index if context else None,
                    csv_path=context["csv_path"] if context else None, clock=self._clock, sleep=self._sleep,
                    cancel_settle=self._closing_owned_simulation,
                ):
                    self._error(problem)
                if context:
                    try:
                        self._stop_dev_bag(context, False)
                    except Exception as exc:
                        self._error(exc)
                with self._lock:
                    if context and not reason:
                        self._trial_state = replace(self._trial_state, phase="failed")
                    pendulum = self._observe(self._clock())
                    frame = self.ros.telemetry()
                    calibrated = frame and frame.value(self.settings.angle_joint, "valid") == 1
                    self._set(step=Step.ENGAGED if pendulum in (PendulumState.VERTICAL, PendulumState.RETURN_TO_VERTICAL)
                              else Step.HOMED if calibrated else Step.CONNECTED)
            finally:
                self._set(busy=False, busy_text="")

        if self._worker.submit_abort("abort motion", stop):
            return True
        if context:
            context["abort_started"] = context["aborted"] = False
        self._set(busy=False, busy_text="")
        self._error("RISER worker refused abort")
        return False

    def shutdown(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._generation += 1
        if not self._dev:
            self._worker.submit_abort("shutdown motion", lambda: abort.abort_motion(self.ros, {},
                settings=self.settings, restore_params=False) if self.ros.is_connected() else None)
        # An abort may still be finalizing motion and flushing the recorder.
        # Its deadline includes bounded service calls and return settling.
        timeout = self.settings.service_s + 5
        if self._dev:
            timeout = self.settings.return_settle_s + 4 * self.settings.service_s + 2 * self.settings.switch_s + 35
        self._worker.shutdown(timeout_s=timeout)
        self._stop_owned()
