"""Participant SDF visuals only; plate-measured mass and dynamics stay stock."""
from dataclasses import dataclass
import math
import xml.etree.ElementTree as ET

LEG_RADIUS_M = 0.065
ANKLE_TO_SOLE_M = 0.08509
HEAD_RADIUS_RANGE_M = (0.06, 0.20)
PLUGIN_NAME = "riser_human_balance::HumanBalanceSystem"
PLUGIN_FILE = "libriser_human_balance.so"


@dataclass(frozen=True)
class SubjectDimensions:
    height_m: float
    leg_length_m: float
    trunk_length_m: float
    defaulted: tuple[str, ...] = ()


class ParticipantSdfError(ValueError):
    def __init__(self, *issues):
        self.issues = tuple(issues)
        super().__init__("; ".join(issues))


def dimensions_from_parameters(parameters_doc) -> SubjectDimensions:
    defaults = {"height": 1.78, "leg_length": .819, "trunk_length": .525}
    doc = parameters_doc or {}
    values, defaulted = [], []
    for key, default in defaults.items():
        node = "inverted_pendulum" if key == "height" else "expmaster_ui"
        params = doc.get(node, {}).get("ros__parameters", {})
        if key not in params:
            defaulted.append(key)
        values.append(params.get(key, default))
    return SubjectDimensions(*values, tuple(defaulted))


def _parse(text):
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ParticipantSdfError(f"invalid participant SDF: {exc}") from exc
    if root.find("model") is None:
        raise ParticipantSdfError("missing model")
    return root


def validate_participant_sdf(text: str) -> None:
    root = _parse(text)
    model = root.find("model")
    issues = []
    for name in ("body", "feet"):
        if model.find(f"link[@name='{name}']") is None:
            issues.append(f"missing link {name}")
    if model.find("joint[@name='ankle']") is None:
        issues.append("missing joint ankle")
    plugin = model.find(f"plugin[@name='{PLUGIN_NAME}']")
    if plugin is None or plugin.get("filename") != PLUGIN_FILE:
        issues.append("invalid participant plugin name or filename")
    elif plugin.findtext("pulse_nm") != "0":
        issues.append("pulse_nm must be 0")
    body = model.find("link[@name='body']")
    if body is not None:
        for name in ("left_leg", "right_leg", "torso", "head"):
            visual = body.find(f"visual[@name='{name}']")
            if visual is None or visual.find("pose") is None:
                issues.append(f"missing visual {name} or pose")
    for visual in model.findall("link/visual"):
        geometry = visual.find("geometry")
        if geometry is None:
            issues.append("missing visual geometry")
            continue
        for element in geometry.iter():
            if element.tag in ("radius", "length", "size"):
                try:
                    values = [float(v) for v in (element.text or "").split()]
                    valid = values and all(math.isfinite(v) and v > 0 for v in values)
                except ValueError:
                    valid = False
                if not valid:
                    issues.append(f"non-positive or invalid visual {element.tag}")
    if issues:
        raise ParticipantSdfError(*issues)


def generate_participant_sdf(template_text: str, dims: SubjectDimensions) -> str:
    root = _parse(template_text)
    plugin = root.find(f"model/plugin[@name='{PLUGIN_NAME}']/pulse_nm")
    if plugin is not None:
        plugin.text = "0"
    normalized = ET.tostring(root, encoding="unicode")
    validate_participant_sdf(normalized)
    for field in ("height_m", "leg_length_m", "trunk_length_m"):
        value = getattr(dims, field)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ParticipantSdfError(f"{field} must be finite and positive")
    radius = (dims.height_m - ANKLE_TO_SOLE_M - dims.leg_length_m - dims.trunk_length_m) / 2
    if not HEAD_RADIUS_RANGE_M[0] <= radius <= HEAD_RADIUS_RANGE_M[1]:
        raise ParticipantSdfError("inconsistent height, leg_length and trunk_length: head radius outside [0.06, 0.20] m")
    if dims.leg_length_m <= 2 * LEG_RADIUS_M:
        raise ParticipantSdfError("leg_length must exceed twice the leg radius")
    body = root.find("model/link[@name='body']")
    for name in ("left_leg", "right_leg", "torso", "head"):
        visual = body.find(f"visual[@name='{name}']")
        pose = visual.find("pose")
        coordinates = pose.text.split()
        if name.endswith("leg"):
            z = dims.leg_length_m / 2
            visual.find("geometry/capsule/length").text = format(dims.leg_length_m - 2 * LEG_RADIUS_M, ".6g")
        elif name == "torso":
            z = dims.leg_length_m + dims.trunk_length_m / 2
            size = visual.find("geometry/box/size")
            components = size.text.split()
            components[2] = format(dims.trunk_length_m, ".6g")
            size.text = " ".join(components)
        else:
            z = dims.leg_length_m + dims.trunk_length_m + radius
            visual.find("geometry/sphere/radius").text = format(radius, ".6g")
        coordinates[2] = format(z, ".6g")
        pose.text = " ".join(coordinates)
    output = ET.tostring(root, encoding="unicode")
    validate_participant_sdf(output)
    original = ET.fromstring(normalized)
    for path in ("model/link[@name='body']/inertial", "model/link[@name='feet']/inertial",
                 "model/joint[@name='ankle']/axis/limit", "model/plugin"):
        if ET.tostring(original.find(path)) != ET.tostring(root.find(path)):
            raise ParticipantSdfError(f"protected participant dynamics changed: {path}")
    return output
