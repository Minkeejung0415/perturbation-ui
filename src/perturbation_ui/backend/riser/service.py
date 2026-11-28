"""Non-real-time RISER session orchestration over injected ROS/process ports."""
from dataclasses import replace
from datetime import datetime, timezone
import os
from pathlib import Path
import threading
import time
import uuid
import yaml

from perturbation_ui.backend.robot_session import RobotSessionSnapshot, SessionStep as Step
from . import bringup, participant, abort, config_export, participant_sdf, plotjuggler, csv_export
from .commands import pkg_share_argv, spawner_argv
from .paths import require_safe_abs_path, session_cache_dir
from .ports import RiserError
from .settings import PENDULUM, CALIBRATION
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


class RiserService:
    def __init__(self, settings, ros, proc, *, parameters_path, session_dir=None, worker=None,
                 clock=time.monotonic, sleep=time.sleep, read_text=None, stamp=None):
        self.settings, self.ros, self.proc = settings, ros, proc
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

    def _set(self, **changes):
        with self._lock:
            self._state = replace(self._state, **changes)

    def _error(self, message):
        with self._lock:
            self._state = replace(self._state, errors=(*self._state.errors, str(message))[-50:])

    def snapshot(self):
        with self._lock:
            state = self._state
            allowed = ALLOWED_ACTIONS[state.step]
            if state.busy:
                allowed = allowed & {"abort_motion", "stop"}
            return replace(state, allowed=frozenset(allowed), sim_time_s=self.ros.sim_time_s(),
                log_tail=self._launch_handle.output_tail(50) if self._launch_handle else state.log_tail)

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
        return self._job("launch", run, start=Step.LAUNCHING, fatal=True)

    def attach(self):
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
        return self._job("attach", run, start=Step.LAUNCHING, fatal=True)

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
        with self._lock:
            if "abort_motion" not in self.snapshot().allowed:
                return False
            self._generation += 1
            self._set(busy=True, busy_text="abort motion")
        def run():
            try:
                try:
                    restore = self._restore()
                except Exception as exc:
                    self._error(exc)
                    restore = {}
                for problem in abort.abort_motion(self.ros, restore, settings=self.settings):
                    self._error(problem)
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

    def _stop_owned(self):
        if self.ros.is_connected():
            for problem in abort.abort_motion(self.ros, {}, settings=self.settings, restore_params=False):
                self._error(problem)
        for handle in (self._plot_handle, self._launch_handle):
            if handle:
                try:
                    self.proc.stop(handle)
                except RiserError as exc:
                    self._error(exc)
        self._plot_handle = self._launch_handle = None
        self.ros.close()
        self._set(step=Step.DISCONNECTED, busy=False, busy_text="", attached=False, controllers=())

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
        return f"RISER Gazebo: {snapshot.step.value}", snapshot.step != Step.DISCONNECTED and self.ros.is_connected()

    def shutdown(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._generation += 1
        self._worker.submit_abort("shutdown motion", lambda: abort.abort_motion(self.ros, {},
            settings=self.settings, restore_params=False) if self.ros.is_connected() else None)
        self._worker.shutdown(timeout_s=self.settings.service_s + 5)
        self._stop_owned()
