"""Configuration before the real-time boundary; ankle_wrench plays the CSV."""
import os.path
import time
from datetime import datetime, timezone
from .commands import BAG_READY_PATTERNS, bag_record_argv, bag_finalized
from perturbation_ui.backend.robot_session import PendulumState
from .ports import RiserError, TrialMarkerError, wait_for
from .movement import ankle_consumers, movement_conflicts, switch_refusal_text
from .pendulum import feed_from_port
from .settings import ACTIVATE_PENDULUM_SRV, RETURN_TO_HOME_SRV, HOME_POSITION_PARAM
from .settings import PENDULUM, ANKLE_WRENCH, CALIBRATION, JSB, WRENCH_STATE_BCAST, WRENCH_PLOT_BCAST, ANKLE_CONSUMERS

DEACTIVATE_ORDER = (PENDULUM, WRENCH_PLOT_BCAST, WRENCH_STATE_BCAST, JSB, ANKLE_WRENCH)


def prepare_trial(ros, changes, *, settings, abort=None):
    def check():
        if abort is not None and abort():
            raise RiserError("trial preparation aborted")

    def switch(activate, deactivate):
        check()
        result = ros.switch_controllers(activate, deactivate, settings.switch_s)
        if not result.ok:
            raise RiserError(f"switch_controller refused: {result.message}")

    check()
    states = {c.name: c.state for c in ros.list_controllers(settings.service_s)}
    active = {n for n, state in states.items() if state == "active"}
    deactivate = [n for n in DEACTIVATE_ORDER if n in active]
    if deactivate:
        switch([], deactivate)
    for node in (ANKLE_WRENCH, PENDULUM):
        check()
        values = changes.get(node, {})
        results = ros.set_parameters(node, values, settings.service_s)
        if len(results) != len(values):
            raise RiserError(f"{node}: parameter response count mismatch")
        for result in results:
            if not result.ok:
                raise RiserError(f"{node} rejected {result.name}: {result.reason}")
    for node in (ANKLE_WRENCH, PENDULUM):
        check()
        result = ros.configure_controller(node, settings.service_s)
        if not result.ok:
            raise RiserError(f"configure {node} failed: {result.message}")
    switch([ANKLE_WRENCH], [])
    consumers = [n for n in ANKLE_CONSUMERS if n in active]
    if consumers:
        switch(consumers, [])
    check()
    result = ros.call_set_bool("/ankle_wrench/tare", False, settings.service_s)
    if not result.ok:
        raise RiserError(f"standing tare refused: {result.message}")
    switch([PENDULUM], [CALIBRATION] if CALIBRATION in active else [])


def start_recording(proc, env, bag_dir, topics, *, settings, use_sim_time=True):
    handle = proc.start("rosbag_trial", bag_record_argv(bag_dir, topics, use_sim_time=use_sim_time), env)
    try:
        for pattern in BAG_READY_PATTERNS:
            if handle.poll() is not None:
                raise RiserError(f"rosbag recorder exit code {handle.poll()}: " + " | ".join(handle.output_tail()))
            if handle.wait_for_output(pattern, settings.bag_ready_s / len(BAG_READY_PATTERNS)):
                if handle.poll() is None:
                    return handle
        if handle.poll() is not None:
            raise RiserError(f"rosbag recorder exit code {handle.poll()}: " + " | ".join(handle.output_tail()))
        raise RiserError(f"rosbag recorder did not start listening within {settings.bag_ready_s:g} s")
    except Exception:
        proc.stop(handle)
        raise


def trial_event_payload(event, *, trial_index, sim_time_s, wall_time, csv_path):
    return {"event": event, "trial": trial_index, "sim_time_s": sim_time_s,
            "wall_time": wall_time, "csv_path": csv_path}


def start_playback(ros, *, multisine_peak_nm, settings, trial_index, csv_path, wall_time):
    result = ros.call_trigger("/ankle_wrench/play_perturbation", settings.service_s)
    if not result.ok:
        raise RiserError(f"play_perturbation refused: {result.message}")
    started = ros.sim_time_s()
    if multisine_peak_nm > 0:
        result = ros.call_set_bool("/ankle_wrench/set_multisine", True, settings.service_s)
        if not result.ok:
            raise RiserError(f"set_multisine refused: {result.message}")
    ros.publish_trial_event(trial_event_payload("playback_started", trial_index=trial_index,
        sim_time_s=started, wall_time=wall_time, csv_path=csv_path))
    return started


def finish_trial(ros, proc, handle, bag_dir, *, completed, multisine_on, settings,
                 exists=os.path.exists, trial_index=None, csv_path=None):
    problems = []
    try:
        if multisine_on:
            result = ros.call_set_bool("/ankle_wrench/set_multisine", False, settings.service_s)
            if not result.ok:
                problems.append(f"stop multisine refused: {result.message}")
    except Exception as exc:
        problems.append(str(exc))
    try:
        payload = trial_event_payload("trial_finished", trial_index=trial_index,
            sim_time_s=ros.sim_time_s(), wall_time=datetime.now(timezone.utc).isoformat(), csv_path=csv_path)
        ros.publish_trial_event(dict(payload, completed=completed))
    except Exception as exc:
        problems.append(str(exc))
    finally:
        proc.stop(handle)
    if not bag_finalized(bag_dir, exists=exists):
        problems.append(f"recording not finalized: metadata.yaml missing in {bag_dir}")
    if problems:
        raise RiserError("; ".join(problems))
    return bag_dir

def prepare_dev_trial(ros, observer, changes, *, settings, angle_joint,
                      clock=time.monotonic, sleep=time.sleep, abort=None):
    def check():
        if abort and abort():
            raise RiserError("trial preparation aborted")

    def switch(activate, deactivate):
        check()
        result = ros.switch_controllers(activate, deactivate, settings.switch_s)
        if not result.ok:
            raise RiserError(switch_refusal_text(result, activate, deactivate))
        if PENDULUM in (*activate, *deactivate):
            observer.on_lifecycle("active" if PENDULUM in activate else "inactive", clock())

    check()
    controllers = ros.list_controllers(settings.service_s)
    reasons = movement_conflicts(controllers, "arm")
    if reasons:
        raise RiserError("; ".join(reasons))
    if HOME_POSITION_PARAM in changes.get(PENDULUM, {}):
        raise RiserError("the UI never writes home_position_rad")
    home = ros.get_parameters(PENDULUM, [HOME_POSITION_PARAM], settings.service_s)
    if HOME_POSITION_PARAM not in home:
        raise RiserError("inverted_pendulum has no home_position_rad parameter: "
                         "attach to riser-control a6e1541 or later")
    if abs(float(home[HOME_POSITION_PARAM])) > 1e-9:
        raise RiserError(f"inverted_pendulum home_position_rad is {float(home[HOME_POSITION_PARAM]):g} rad; "
                         "the UI settle check requires 0 - reset it before trials")
    active = {ctrl.name for ctrl in controllers if ctrl.state == "active"}
    consumers = ankle_consumers(controllers)
    if PENDULUM in active:
        switch([], [PENDULUM])
    if ANKLE_WRENCH in active or consumers:
        switch([], [*consumers, *([ANKLE_WRENCH] if ANKLE_WRENCH in active else [])])
    check()
    values = changes[ANKLE_WRENCH]
    results = ros.set_parameters(ANKLE_WRENCH, values, settings.service_s)
    if len(results) != len(values):
        raise RiserError("ankle_wrench: parameter response count mismatch")
    for result in results:
        if not result.ok:
            raise RiserError(f"ankle_wrench rejected {result.name}: {result.reason}")
    check()
    result = ros.configure_controller(ANKLE_WRENCH, settings.service_s)
    if not result.ok:
        raise RiserError(f"configure ankle_wrench failed: {result.message}")
    switch([ANKLE_WRENCH], [])
    if consumers:
        switch(list(consumers), [])
    check()
    result = ros.call_set_bool(f"/{ANKLE_WRENCH}/tare", False, settings.service_s)
    if not result.ok:
        raise RiserError(f"standing tare refused: {result.message}")
    check()
    result = ros.set_parameters_atomically(PENDULUM, changes[PENDULUM], settings.service_s)
    if not result.ok:
        raise RiserError(f"inverted_pendulum rejected the model parameters: {result.message}")
    switch([PENDULUM], [])
    return_and_settle(ros, observer, settings=settings, angle_joint=angle_joint,
                      clock=clock, sleep=sleep, abort=abort)


def start_pendulum_playback(ros, observer, *, multisine_peak_nm, settings,
                           trial_index, csv_path, wall_time, now):
    clock = now if callable(now) else lambda: now
    state = observer.state(clock())
    if state != PendulumState.VERTICAL:
        raise RiserError(f"pendulum is {state.value}; START needs VERTICAL")
    ros.wait_for_trial_recorder()
    result = ros.call_trigger(ACTIVATE_PENDULUM_SRV, settings.service_s)
    observer.on_request_result("activate_pendulum", result.ok, clock())
    if not result.ok:
        raise RiserError(f"activate_pendulum refused (pendulum {state.value})")
    result = ros.call_trigger(f"/{ANKLE_WRENCH}/play_perturbation", settings.service_s)
    if not result.ok:
        raise RiserError(f"play_perturbation refused: {result.message}")
    started = ros.now_s()
    if multisine_peak_nm > 0:
        result = ros.call_set_bool(f"/{ANKLE_WRENCH}/set_multisine", True, settings.service_s)
        if not result.ok:
            raise RiserError(f"set_multisine refused: {result.message}")
    ros.publish_trial_event(trial_event_payload("playback_started", trial_index=trial_index,
        sim_time_s=started, wall_time=wall_time, csv_path=csv_path))
    return started


def return_and_settle(ros, observer, *, settings, angle_joint,
                      clock=time.monotonic, sleep=time.sleep, abort=None, request=True):
    state = feed_from_port(observer, ros, angle_joint=angle_joint, now=clock())
    if state == PendulumState.INACTIVE or observer.settled(clock()):
        return
    if request and state in (PendulumState.PENDULUM_ACTIVE, PendulumState.VERTICAL):
        result = ros.call_trigger(RETURN_TO_HOME_SRV, settings.service_s)
        observer.on_request_result("return_to_home", result.ok, clock())
        if not result.ok:
            raise RiserError(f"return_to_home refused (pendulum {state.value})")

    def settled():
        feed_from_port(observer, ros, angle_joint=angle_joint, now=clock())
        return observer.settled(clock())

    try:
        wait_for(settled, timeout_s=settings.return_settle_s, what="pendulum settling",
                 clock=clock, sleep=sleep, abort=abort)
    except RiserError as exc:
        sample = observer.angle()
        detail = "no angle sample" if sample is None else f"angle={sample[0]:.9g} rad, velocity={sample[1]:.9g} rad/s"
        raise RiserError(f"pendulum did not settle at vertical: {exc} ({detail})") from exc


def stop_recording(ros, proc, handle, bag_dir, *, completed, trial_index, csv_path,
                   exists=os.path.exists, now=None, marker_warning=None):
    marker_error = None
    try:
        payload = trial_event_payload("trial_finished", trial_index=trial_index,
            sim_time_s=ros.now_s(), wall_time=now or datetime.now(timezone.utc).isoformat(), csv_path=csv_path)
        ros.publish_trial_event(dict(payload, completed=completed))
    except TrialMarkerError as exc:
        marker_error = exc
    finally:
        proc.stop(handle)
    if not bag_finalized(bag_dir, exists=exists):
        raise RiserError(f"recording not finalized: metadata.yaml missing in {bag_dir}")
    if marker_error is not None:
        if marker_warning is None:
            raise marker_error
        marker_warning(f"Recording saved, but trial {trial_index} finish marker is unconfirmed: {marker_error}. "
                       "Check the saved bag before using the marker.")
    return bag_dir


def finish_with_return(ros, proc, handle, bag_dir, observer, *, completed, multisine_on,
                       settings, angle_joint, trial_index=None, csv_path=None,
                       clock=time.monotonic, sleep=time.sleep, abort=None, exists=os.path.exists):
    problems = []
    if multisine_on:
        try:
            result = ros.call_set_bool(f"/{ANKLE_WRENCH}/set_multisine", False, settings.service_s)
            if not result.ok:
                problems.append(f"stop multisine refused: {result.message}")
        except Exception as exc:
            problems.append(str(exc))
    try:
        return_and_settle(ros, observer, settings=settings, angle_joint=angle_joint,
                          clock=clock, sleep=sleep, abort=abort)
    except Exception as exc:
        problems.append(str(exc))
    try:
        stop_recording(ros, proc, handle, bag_dir, completed=completed and not problems,
                       trial_index=trial_index, csv_path=csv_path, exists=exists)
    except Exception as exc:
        problems.append(str(exc))
    if problems:
        raise RiserError("; ".join(problems))
    return bag_dir
