"""Pre-check movement claims. Callers attempt each switch once."""

from collections.abc import Iterable

from .ports import CallResult, ControllerInfo
from .settings import (
    ANKLE_WRENCH, CALIBRATION, G5_PLOT, JSB, PENDULUM, PROFILE_SUFFIX,
    WRENCH_PLOT_BCAST, WRENCH_STATE_BCAST,
)

PURPOSES = ("calibrate", "arm", "start")


def movement_conflicts(controllers: Iterable[ControllerInfo], purpose: str) -> tuple[str, ...]:
    if purpose not in PURPOSES:
        raise ValueError(f"Unknown movement purpose: {purpose}")
    reasons = []
    for controller in sorted(controllers, key=lambda item: item.name):
        if controller.state != "active":
            continue
        name = controller.name
        if name.endswith(PROFILE_SUFFIX):
            reasons.append(f"{name} is active and moves an axis: deactivate it (g5_console) before {purpose}")
        elif name == CALIBRATION and purpose != "calibrate":
            reasons.append(f"{name} is still active: wait for calibration to finish")
        elif name == PENDULUM and purpose == "calibrate":
            reasons.append(f"{name} is active: it must be inactive before calibration")
        elif name not in {PENDULUM, CALIBRATION, ANKLE_WRENCH} and controller.claimed_interfaces:
            interfaces = ", ".join(controller.claimed_interfaces)
            reasons.append(f"{name} claims {interfaces}: only one movement at a time")
    return tuple(reasons)


def ankle_consumers(controllers: Iterable[ControllerInfo]) -> tuple[str, ...]:
    broadcasters = {JSB, G5_PLOT, WRENCH_STATE_BCAST, WRENCH_PLOT_BCAST}
    return tuple(sorted(
        controller.name for controller in controllers
        if controller.state == "active"
        and controller.name not in {ANKLE_WRENCH, PENDULUM}
        and (controller.name in broadcasters or any(
            interface.startswith(f"{ANKLE_WRENCH}/")
            for interface in controller.required_state_interfaces
        ))
    ))


def switch_refusal_text(result: CallResult, activate: Iterable[str], deactivate: Iterable[str]) -> str:
    message = result.message or "no message from controller_manager"
    return f"switch_controller refused (activate [{', '.join(activate)}], deactivate [{', '.join(deactivate)}]): {message}"
