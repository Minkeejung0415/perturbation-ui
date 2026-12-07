"""Interpret RISER hardware telemetry and explain experiment gate refusals."""

from dataclasses import dataclass
import math
import re

from perturbation_ui.backend.robot_session import DriveRow, PendulumState
from .ports import TelemetryFrame
from .settings import ANKLE_WRENCH, G5_PLOT_TOPIC, MOTOR_SUFFIX, BackendKind, KindProfile

HOST_FAULT_TEXT = {
    1: "I/O, sync or command error",
    2: "cycle interval exceeded",
    3: "feedback lost / acquisition timeout",
    4: "unexpected drive disable",
    5: "drive fault",
    6: "invalid feedback",
    7: "travel limit",
    8: "speed limit",
    9: "mode mismatch",
}


def host_fault_text(code: float | None) -> str:
    if code is None or code == 0:
        return ""
    return HOST_FAULT_TEXT.get(code, "unknown host fault")


def drive_rows(frame: TelemetryFrame | None) -> tuple[DriveRow, ...]:
    if frame is None:
        return ()
    fields = ("ready", "feedback_valid", "host_fault", "fault_code", "discovered",
              "reverse_limit", "forward_limit", "position")
    return tuple(
        DriveRow(name, host_fault_text=host_fault_text(values.get("host_fault")),
                 **{field: values.get(field) for field in fields})
        for name, values in sorted(frame.interfaces.items())
        if name.endswith(MOTOR_SUFFIX) and "ready" in values
    )


def commissioning_disabled_from_description(text: str | None) -> bool | None:
    values = re.findall(r'<param\s+name="commissioning_disabled"\s*>\s*([^<]*?)\s*</param>', text or "")
    if not values:
        return None
    parsed = {{"1": True, "true": True, "0": False, "false": False}.get(v.lower()) for v in values}
    return parsed.pop() if len(parsed) == 1 else None


@dataclass(frozen=True)
class GateInputs:
    purpose: str
    profile: KindProfile
    frame: TelemetryFrame | None
    now: float
    stale_s: float
    angle_joint: str | None
    commissioning_disabled: bool | None
    motion_confirmed: bool
    pendulum_state: PendulumState = PendulumState.UNKNOWN
    mass_kg: float | None = None
    movement_conflicts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.purpose not in {"calibrate", "arm", "start", "run"}:
            raise ValueError(f"Unknown hardware gate purpose: {self.purpose}")


def gate_reasons(inputs: GateInputs) -> tuple[str, ...]:
    reasons = []
    frame = inputs.frame
    purpose = inputs.purpose
    real = inputs.profile.kind == BackendKind.REAL

    if frame is None:
        reasons.append(f"no hardware telemetry received from {G5_PLOT_TOPIC}")
    elif not 0 <= inputs.now - frame.received_s <= inputs.stale_s:
        reasons.append("hardware telemetry is stale")

    if purpose != "run":
        if not inputs.profile.has_pendulum:
            if purpose == "calibrate":
                reasons.append("calibration is not available on the mock G5 bench")
            else:
                reasons.append("the mock G5 bench has no pendulum or force plates")
        if inputs.commissioning_disabled is True:
            reasons.append("motion inhibited: commissioning_disabled=1 (the operator must relaunch with motion enabled)")
        elif real and inputs.commissioning_disabled is None:
            reasons.append("commissioning state unknown (no /robot_description)")
        if real and not inputs.motion_confirmed:
            reasons.append("real-robot motion not confirmed by the researcher")

    if frame is not None:
        drives = drive_rows(frame)
        if not drives:
            reasons.append("no enabled drive reports state")
        for drive in drives:
            if drive.ready != 2:
                value = "unknown" if drive.ready is None else f"{drive.ready:g}"
                reasons.append(f"{drive.name}: not operation-enabled (ready={value})")
            if drive.feedback_valid != 1:
                reasons.append(f"{drive.name}: feedback not valid")
            if drive.host_fault is None or not math.isfinite(drive.host_fault):
                if inputs.profile.host_fault_required:
                    kind = "REAL" if real else inputs.profile.kind.value
                    reasons.append(f"{drive.name}: host_fault not reported ({kind} fails closed)")
            elif drive.host_fault:
                fault = f"{drive.name}: host fault {drive.host_fault:g} ({drive.host_fault_text})"
                code = drive.fault_code
                if code and math.isfinite(code):
                    fault += f", drive fault code 0x{int(code):04X}"
                reasons.append(fault)

    if purpose != "calibrate" and inputs.profile.has_pendulum and frame is not None:
        if inputs.angle_joint is None or frame.value(inputs.angle_joint, "valid") != 1:
            reasons.append(f"{inputs.angle_joint or 'angle joint'}: not calibrated (valid != 1)")
        if frame.value(ANKLE_WRENCH, "valid") != 1:
            reasons.append("ankle_wrench: force plates not valid")

    if purpose in {"arm", "start"}:
        mass = inputs.mass_kg
        if mass is None or not math.isfinite(mass) or mass <= 0:
            reasons.append("subject mass must be > 0 (weigh the subject or enter a mass)")
        state = inputs.pendulum_state
        if state == PendulumState.UNKNOWN:
            reasons.append("pendulum state unknown")
        elif purpose == "start" and state != PendulumState.VERTICAL:
            reasons.append(f"pendulum is {state.value}; START needs VERTICAL")
        elif purpose == "arm" and state in {PendulumState.PENDULUM_ACTIVE, PendulumState.RETURN_TO_VERTICAL}:
            reasons.append(f"pendulum is {state.value}; wait for VERTICAL")

    if purpose != "run":
        reasons.extend(inputs.movement_conflicts)
    return tuple(reasons)
