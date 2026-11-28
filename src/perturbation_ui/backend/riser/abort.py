"""Best-effort motion abort holds current pose; returning home is separate."""
from .ports import RiserError
from .settings import PENDULUM, CALIBRATION, ANKLE_WRENCH, ANKLE_CONSUMERS


def abort_motion(ros, restore, *, settings, restore_params=True) -> tuple[str, ...]:
    problems = []

    def attempt(name, operation):
        try:
            result = operation()
            if hasattr(result, "ok") and not result.ok:
                problems.append(f"{name}: {result.message}")
            elif isinstance(result, tuple):
                for item in result:
                    if hasattr(item, "ok") and not item.ok:
                        problems.append(f"{name}.{item.name}: {item.reason}")
            return result
        except Exception as exc:
            problems.append(f"{name}: {exc}")
            return None

    attempt("stop multisine", lambda: ros.call_set_bool("/ankle_wrench/set_multisine", False, settings.service_s))
    controllers = attempt("read controllers", lambda: ros.list_controllers(settings.service_s))
    active = {c.name for c in controllers or () if c.state == "active"}
    # If the controller query failed, still try the primary stop operation.
    if controllers is None or PENDULUM in active:
        attempt("deactivate pendulum", lambda: ros.switch_controllers(
            activate=[], deactivate=[PENDULUM], timeout_s=settings.switch_s))
    if not restore_params:
        return tuple(problems)
    chain = [c for c in (*reversed(ANKLE_CONSUMERS), ANKLE_WRENCH) if c in active]
    if chain:
        attempt("deactivate wrench chain", lambda: ros.switch_controllers([], chain, settings.switch_s))
    for node in (ANKLE_WRENCH, PENDULUM):
        if node in restore:
            attempt(f"restore {node}", lambda node=node: ros.set_parameters(node, restore[node], settings.service_s))
    for node in (ANKLE_WRENCH, PENDULUM):
        attempt(f"configure {node}", lambda node=node: ros.configure_controller(node, settings.service_s))
    attempt("activate wrench", lambda: ros.switch_controllers([ANKLE_WRENCH], [], settings.switch_s))
    consumers = [c for c in ANKLE_CONSUMERS if c in active]
    if consumers:
        attempt("activate consumers", lambda: ros.switch_controllers(consumers, [], settings.switch_s))
    return tuple(problems)


def return_home(ros, *, settings) -> None:
    states = {c.name: c.state for c in ros.list_controllers(settings.service_s)}
    if states.get(PENDULUM) == "active":
        raise RiserError("deactivate the pendulum (Abort RISER motion) before returning home")
    if states.get(CALIBRATION) == "active":
        raise RiserError("calibration_controller is already active")
    result = ros.switch_controllers([CALIBRATION], [], settings.switch_s)
    if not result.ok:
        raise RiserError(f"return to home refused: {result.message}")
