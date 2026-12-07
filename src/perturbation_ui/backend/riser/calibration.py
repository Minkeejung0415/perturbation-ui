"""Run calibration after the caller has checked the hardware gate and confirmation."""

import time

from .movement import movement_conflicts, switch_refusal_text
from .ports import LOG_ERROR, RiserError, wait_for
from .settings import CALIBRATION


def _deactivate_best_effort(ros, timeout_s):
    try:
        result = ros.switch_controllers([], [CALIBRATION], timeout_s)
        if not result.ok:
            return switch_refusal_text(result, [], [CALIBRATION])
    except RiserError as exc:
        return str(exc)
    return None


def run_calibration(ros, *, motors, angle_joint, settings,
                    clock=time.monotonic, sleep=time.sleep, abort=None):
    motors = tuple(motors)
    if not motors:
        raise RiserError("calibration requires at least one enabled motor")
    conflicts = movement_conflicts(ros.list_controllers(settings.service_s), "calibrate")
    if conflicts:
        raise RiserError("; ".join(conflicts))
    ros.drain_logs()
    if abort is not None and abort():
        raise RiserError("aborted while waiting for calibration")
    result = ros.switch_controllers([CALIBRATION], [], settings.switch_s)
    if not result.ok:
        raise RiserError(switch_refusal_text(result, [CALIBRATION], []))

    fields = ("valid", "negative_travel_m", "positive_travel_m")
    keys = [f"result.{motor}.{field}" for motor in motors for field in fields]
    last_poll = float("-inf")
    values = {}

    def calibrated():
        nonlocal last_poll, values
        for event in ros.drain_logs():
            if CALIBRATION in event.logger and (event.level >= LOG_ERROR or "Calibration stopped" in event.text):
                raise RiserError(event.text)
        now = clock()
        if now - last_poll >= 1.0:
            last_poll = now
            values = ros.get_parameters(CALIBRATION, keys, settings.service_s)
        frame = ros.telemetry()
        return (
            frame is not None and 0 <= now - frame.received_s <= settings.telemetry_stale_s
            and frame.value(angle_joint, "valid") == 1
            and all(values.get(f"result.{motor}.valid") is True for motor in motors)
        )

    try:
        wait_for(calibrated, timeout_s=settings.calibration_s, what="calibration",
                 clock=clock, sleep=sleep, abort=abort)
    except Exception as exc:
        failure = _deactivate_best_effort(ros, settings.switch_s)
        invalid = [motor for motor in motors if values.get(f"result.{motor}.valid") is not True]
        message = str(exc)
        if invalid:
            message += "; invalid motors: " + ", ".join(invalid)
        if failure:
            message += "; calibration deactivation failed: " + failure
        raise RiserError(message) from exc

    failure = _deactivate_best_effort(ros, settings.switch_s)
    if failure:
        raise RiserError(f"calibration finished but {CALIBRATION} could not be deactivated: {failure}")
    return {motor: {field: values.get(f"result.{motor}.{field}") for field in fields} for motor in motors}
