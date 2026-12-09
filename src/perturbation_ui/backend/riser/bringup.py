"""Port-based launch, homing and empty-platform tare steps."""
import math
import time
from .commands import legacy_launch_argv
from .ports import RiserError, LOG_ERROR, wait_for
from .spawner_lock import (
    SpawnerLockError, check_spawner_lock_free, check_spawner_wait_markers, spawner_lock_held,
)
from .settings import RiserSettings, LAUNCH_READY_CONTROLLERS, CALIBRATION, BackendKind, KindProfile, PENDULUM, ANKLE_WRENCH

HOME_DONE_TEXT = "bottom_actuator: home commanded"
CAL_FAILURE_MARKERS = ("Calibration stopped", "Missing interface")
# Gazebo publishes /clock and physical joint states independently. The joint
# message can arrive first, ahead of the latest locally received /clock tick.
GAZEBO_JOINT_CLOCK_LEAD_S = .05
SETTLE_GATES = {"foot_plate_pitch": (.01, .005), "backboard_pitch": (.02, .005)}


def start_launch(ros, proc, env, merged_path, headless=False, *, lock_held=spawner_lock_held):
    if ros.controller_manager_available():
        raise RiserError("RISER is already running: use Attach (only one launch at a time)")
    check_spawner_lock_free(env, lock_held)
    return proc.start("riser_launch", legacy_launch_argv(merged_path, headless), env)


def wait_launch_ready(ros, handle=None, *, settings=RiserSettings(), clock=time.monotonic,
                      sleep=time.sleep, abort=None):
    controllers = ()
    missing = set(LAUNCH_READY_CONTROLLERS)
    def ready():
        nonlocal controllers, missing
        if handle is not None and handle.poll() is not None:
            raise RiserError(f"RISER launch exit code {handle.poll()}: " + " | ".join(handle.output_tail()))
        check_spawner_wait_markers(handle)
        if not ros.controller_manager_available():
            return False
        controllers = ros.list_controllers(settings.service_s)
        active = {c.name for c in controllers if c.state == "active"}
        missing = set(LAUNCH_READY_CONTROLLERS) - active
        return ros.sim_time_s() is not None and not missing
    try:
        wait_for(ready, timeout_s=settings.launch_ready_s, what="RISER launch readiness",
            clock=clock, sleep=sleep, abort=abort)
    except SpawnerLockError:
        raise
    except RiserError as exc:
        raise RiserError(f"{exc}; controllers not active: {', '.join(sorted(missing))}") from exc
    return controllers


def attach(ros, *, settings=RiserSettings(), **waits):
    if not ros.controller_manager_available():
        raise RiserError("no running RISER found (controller_manager not reachable)")
    return wait_launch_ready(ros, settings=settings, **waits)


def platform_settled(ros):
    now = ros.sim_time_s()
    if now is None or not math.isfinite(now):
        return False
    for name, (position, velocity) in SETTLE_GATES.items():
        sample = ros.physical_joint(name)
        if (sample is None or sample.sim_time_s is None
                or not -GAZEBO_JOINT_CLOCK_LEAD_S <= now - sample.sim_time_s <= 5
                or not math.isfinite(sample.position) or not math.isfinite(sample.velocity)
                or abs(sample.position) > position or abs(sample.velocity) > velocity):
            return False
    return True


def wait_homed(ros, *, settings=RiserSettings(), clock=time.monotonic, sleep=time.sleep, abort=None):
    home_seen = False
    held_since = None
    def homed():
        nonlocal home_seen, held_since
        for log in ros.drain_logs():
            if CALIBRATION in log.logger:
                if log.level >= LOG_ERROR or any(marker in log.text for marker in CAL_FAILURE_MARKERS):
                    raise RiserError(log.text)
                home_seen |= HOME_DONE_TEXT in log.text
        now = ros.sim_time_s()
        if not home_seen or not platform_settled(ros):
            held_since = None
            return False
        if held_since is None or now < held_since:
            held_since = now
        return now - held_since >= settings.settle_hold_sim_s
    try:
        wait_for(homed, timeout_s=settings.homing_s, what="homing", clock=clock, sleep=sleep, abort=abort)
    except RiserError as exc:
        if not home_seen and "timed out" in str(exc):
            raise RiserError(f"{exc}; check /rosout for calibration_controller home logs") from exc
        raise


def tare_empty(ros, *, settings=RiserSettings()):
    result = ros.call_set_bool("/ankle_wrench/tare", True, settings.service_s)
    if not result.ok:
        raise RiserError(f"empty tare refused: {result.message}")


def stop_launch(proc, handle):
    if handle is not None:
        proc.stop(handle)

def start_kind_launch(ros, proc, env, argv, *, profile: KindProfile, lock_held=spawner_lock_held):
    if not profile.launches:
        raise RiserError(f"{profile.label} supports Attach only")
    if ros.controller_manager_available():
        raise RiserError("RISER is already running: use Attach (only one launch at a time)")
    check_spawner_lock_free(env, lock_held)
    return proc.start("riser_launch", argv, env)


def wait_kind_ready(ros, profile: KindProfile, handle=None, *, settings,
                    clock=time.monotonic, sleep=time.sleep, abort=None):
    controllers = ()
    not_active = profile.active_at_ready
    not_loaded = profile.loaded_at_ready

    def ready():
        nonlocal controllers, not_active, not_loaded
        if handle is not None and (exit_code := handle.poll()) is not None:
            raise RiserError(f"RISER launch exit code {exit_code}: " + " | ".join(handle.output_tail()))
        check_spawner_wait_markers(handle)
        if not ros.controller_manager_available():
            return False
        try:
            controllers = ros.list_controllers(settings.service_s)
        except RiserError as exc:
            if handle is None or "timed out" not in str(exc):
                raise
            return False  # A launching manager can advertise before it answers.

        not_active = profile.active_at_ready - {c.name for c in controllers if c.state == "active"}
        not_loaded = profile.loaded_at_ready - {c.name for c in controllers}
        return not not_active and not not_loaded and (
            profile.time_mode != "sim" or ros.sim_time_s() is not None
        )

    try:
        wait_for(ready, timeout_s=settings.launch_ready_s, what="RISER launch readiness",
                 clock=clock, sleep=sleep, abort=abort)
    except SpawnerLockError:
        raise
    except RiserError as exc:
        message = f"{exc}; not active: {', '.join(sorted(not_active))}; not loaded: {', '.join(sorted(not_loaded))}"
        if profile.kind == BackendKind.REAL and ({PENDULUM, ANKLE_WRENCH} & (not_active | not_loaded)):
            message += "; confirm the real launch loads the motion controllers (control.launch.py with calibrate:=true, or commissioning enabled) and force_plates:=true"
        raise RiserError(message) from exc
    return controllers
