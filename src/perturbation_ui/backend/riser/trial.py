"""Configuration before the real-time boundary; ankle_wrench plays the CSV."""
import os.path
from datetime import datetime, timezone
from .commands import BAG_READY_PATTERNS, bag_record_argv, bag_finalized
from .ports import RiserError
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


def start_recording(proc, env, bag_dir, topics, *, settings):
    handle = proc.start("rosbag_trial", bag_record_argv(bag_dir, topics), env)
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
