"""Visual-only participant generation preserves the simulated dynamics."""
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from perturbation_ui.backend.riser.participant_sdf import (
    ParticipantSdfError, SubjectDimensions, dimensions_from_parameters,
    generate_participant_sdf, validate_participant_sdf,
)

TEMPLATE = (Path(__file__).parent / "fixtures/riser/participant.sdf").read_text()
DIMS = SubjectDimensions(1.70, 0.819, 0.525)


def test_generated_model_valid():
    validate_participant_sdf(generate_participant_sdf(TEMPLATE, DIMS))


def test_visual_dimensions():
    model = ET.fromstring(generate_participant_sdf(TEMPLATE, DIMS)).find("model")
    body = model.find("link[@name='body']")
    for name, y in (("left_leg", .127), ("right_leg", -.127)):
        visual = body.find(f"visual[@name='{name}']")
        assert float(visual.findtext("geometry/capsule/length")) == pytest.approx(.689)
        assert list(map(float, visual.findtext("pose").split()))[:3] == pytest.approx([0, y, .4095])
    torso = body.find("visual[@name='torso']")
    assert list(map(float, torso.findtext("geometry/box/size").split())) == pytest.approx([.18, .39, .525])
    assert float(torso.findtext("pose").split()[2]) == pytest.approx(1.0815)
    head = body.find("visual[@name='head']")
    radius = (1.70 - .08509 - .819 - .525) / 2
    assert float(head.findtext("geometry/sphere/radius")) == pytest.approx(radius)
    assert float(head.findtext("pose").split()[2]) == pytest.approx(.819 + .525 + radius, abs=6e-6)


def test_dynamics_unchanged():
    original = ET.fromstring(TEMPLATE)
    generated = ET.fromstring(generate_participant_sdf(TEMPLATE, DIMS))
    for path in ("model/link[@name='body']/inertial", "model/link[@name='feet']/inertial",
                 "model/joint/axis/limit", "model/plugin"):
        assert ET.tostring(original.find(path)) == ET.tostring(generated.find(path))


def test_pulse_disabled():
    output = generate_participant_sdf(TEMPLATE.replace("<pulse_nm>0", "<pulse_nm>18"), DIMS)
    assert ET.fromstring(output).findtext("model/plugin/pulse_nm") == "0"


@pytest.mark.parametrize("height", [1.0, 3.0])
def test_inconsistent_lengths(height):
    with pytest.raises(ParticipantSdfError, match="height.*leg_length.*trunk_length"):
        generate_participant_sdf(TEMPLATE, SubjectDimensions(height, .819, .525))


@pytest.mark.parametrize("field", ["height_m", "leg_length_m", "trunk_length_m"])
@pytest.mark.parametrize("value", [0, -1, float("nan"), float("inf")])
def test_invalid_length(field, value):
    values = dict(height_m=1.70, leg_length_m=.819, trunk_length_m=.525)
    values[field] = value
    with pytest.raises(ParticipantSdfError, match=field.removesuffix("_m")):
        generate_participant_sdf(TEMPLATE, SubjectDimensions(**values))


@pytest.mark.parametrize("path, message", [("link[@name='body']", "body"),
    ("link[@name='feet']", "feet"), ("joint[@name='ankle']", "ankle")])
def test_missing_structure(path, message):
    root = ET.fromstring(TEMPLATE)
    model = root.find("model")
    model.remove(model.find(path))
    with pytest.raises(ParticipantSdfError, match=message):
        validate_participant_sdf(ET.tostring(root, encoding="unicode"))


@pytest.mark.parametrize("attribute", ["name", "filename"])
def test_wrong_plugin(attribute):
    root = ET.fromstring(TEMPLATE)
    root.find("model/plugin").set(attribute, "wrong")
    with pytest.raises(ParticipantSdfError, match="plugin"):
        validate_participant_sdf(ET.tostring(root, encoding="unicode"))


def test_invalid_pulse_and_size():
    with pytest.raises(ParticipantSdfError, match="pulse_nm"):
        validate_participant_sdf(TEMPLATE.replace("<pulse_nm>0", "<pulse_nm>1"))
    with pytest.raises(ParticipantSdfError, match="visual"):
        validate_participant_sdf(TEMPLATE.replace("<radius>0.065", "<radius>0"))


def test_parameter_dimensions_and_defaults():
    dims = dimensions_from_parameters({})
    assert (dims.height_m, dims.leg_length_m, dims.trunk_length_m) == (1.78, .819, .525)
    assert set(dims.defaulted) == {"height", "leg_length", "trunk_length"}
    dims = dimensions_from_parameters({"inverted_pendulum": {"ros__parameters": {"height": 1.7}},
        "expmaster_ui": {"ros__parameters": {"leg_length": .8, "trunk_length": .5}}})
    assert dims == SubjectDimensions(1.7, .8, .5)
