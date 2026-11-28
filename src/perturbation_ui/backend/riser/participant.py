"""Participant workflow: pulse-free SDF, plate weighing, one engage switch."""
import math
import time
from .commands import spawn_participant_argv, spawner_argv
from .bringup import platform_settled
from .ports import RiserError, wait_for
from .settings import RiserSettings, PENDULUM, CALIBRATION

SPAWN_PITCH_TOL_RAD = .01
SPAWN_VEL_TOL_RAD_S = .005
JOINT_SAMPLE_TIMEOUT_S = 5.0


def settled_pitch(ros, *, clock=time.monotonic, sleep=time.sleep, abort=None):
    sample = None
    def fresh():
        nonlocal sample
        sample = ros.physical_joint("foot_plate_pitch")
        now = ros.sim_time_s()
        return (sample is not None and now is not None and sample.sim_time_s is not None
                and 0 <= now - sample.sim_time_s <= JOINT_SAMPLE_TIMEOUT_S)
    try:
        wait_for(fresh, timeout_s=JOINT_SAMPLE_TIMEOUT_S, what="foot plate feedback",
            clock=clock, sleep=sleep, abort=abort)
    except RiserError as exc:
        raise RiserError(f"no /riser/physical_joint_states sample for foot_plate_pitch: {exc}") from exc
    if not math.isfinite(sample.position) or abs(sample.position) > SPAWN_PITCH_TOL_RAD:
        raise RiserError(f"foot plate not flat ({sample.position:.4f} rad)")
    if not math.isfinite(sample.velocity) or abs(sample.velocity) > SPAWN_VEL_TOL_RAD_S:
        raise RiserError("foot plate is moving; wait for it to settle")
    return sample.position


def spawn_participant(ros, proc, env, sdf_text, *, settings=RiserSettings(), **waits):
    pitch = settled_pitch(ros, **waits)
    code, output = proc.run(spawn_participant_argv(sdf_text, pitch), env, settings.service_s)
    if code or "already exists" in output.lower():
        hint = "; relaunch RISER to spawn again" if "already exists" in output.lower() else ""
        raise RiserError(f"participant spawn exit code {code}: {output[-3000:]}{hint}")


def wait_contact_settled(ros, *, settings=RiserSettings(), clock=time.monotonic, sleep=time.sleep, abort=None):
    since = None
    def settled():
        nonlocal since
        if not platform_settled(ros):
            since = None
            return False
        now = ros.sim_time_s()
        if since is None or now < since:
            since = now
        return now - since >= settings.settle_hold_sim_s
    wait_for(settled, timeout_s=settings.homing_s, what="participant contact settling",
        clock=clock, sleep=sleep, abort=abort)


def weigh(ros, *, settings=RiserSettings()):
    result = ros.call_trigger("/ankle_wrench/measure_mass", settings.service_s)
    if not result.ok:
        raise RiserError(f"weighing refused: {result.message}")
    mass = ros.get_parameters("ankle_wrench", ["subject_mass_kg"], settings.service_s).get("subject_mass_kg")
    if isinstance(mass, bool) or not isinstance(mass, (int, float)) or not math.isfinite(mass) or mass <= 0:
        raise RiserError(f"measured subject mass is invalid: {mass!r}")
    return float(mass)


def standing_tare(ros, *, settings=RiserSettings()):
    result = ros.call_set_bool("/ankle_wrench/tare", False, settings.service_s)
    if not result.ok:
        raise RiserError(f"standing tare refused: {result.message}")


def first_engage(ros, proc, env, merged_path, *, settings=RiserSettings(), abort=None):
    states = {c.name: c.state for c in ros.list_controllers(settings.service_s)}
    if states.get(CALIBRATION) != "active":
        raise RiserError("calibration_controller must be active until the engage switch")
    if PENDULUM not in states:
        code, output = proc.run(spawner_argv(merged_path), env, settings.service_s)
        if code:
            raise RiserError(f"pendulum spawner exit code {code}: {output[-3000:]}")
    states = {c.name: c.state for c in ros.list_controllers(settings.service_s)}
    if abort is not None and abort():
        raise RiserError("pendulum engage aborted")
    if states.get(CALIBRATION) != "active" or states.get(PENDULUM) != "inactive":
        raise RiserError("calibration_controller must be active until the engage switch; pendulum must be inactive")
    result = ros.switch_controllers([PENDULUM], [CALIBRATION], settings.switch_s)
    if not result.ok:
        raise RiserError(f"pendulum engage refused: {result.message}")
