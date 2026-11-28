from pathlib import Path
import xml.etree.ElementTree as ET
import pytest
from perturbation_ui.backend.riser.plotjuggler import (
    build_layout_xml, layout_topics, plotjuggler_argv, SUBJECT_MASS_CURVE,
    PLOTJUGGLER_MISSING_MESSAGE, PLOTJUGGLER_STREAM_HINT,
)
from perturbation_ui.backend.riser.paths import PathError
from perturbation_ui.backend.riser.settings import DEFAULT_BAG_TOPICS

TEMPLATE = (Path(__file__).parent / "fixtures/riser/ap_perturbation_plot.xml").read_text()


def layout():
    return ET.fromstring(build_layout_xml(TEMPLATE))


def test_four_tabs():
    assert [t.get("tab_name") for t in layout().findall("tabbed_widget/Tab")] == [
        "AP ankle torque", "Joint states", "Force plates", "Subject mass"]


def test_first_tab_unchanged():
    assert ET.tostring(layout().find("tabbed_widget/Tab")) == ET.tostring(ET.fromstring(TEMPLATE).find("tabbed_widget/Tab"))


def test_joint_curves():
    curves = layout().findall("tabbed_widget/Tab")[1].findall(".//curve")
    assert [c.get("name") for c in curves] == [f"/riser/physical_joint_states/{name}/position" for name in ("backboard_pitch", "foot_plate_pitch", "ml_angle")]


def test_force_curves():
    curves = layout().findall("tabbed_widget/Tab")[2].findall(".//curve")
    assert [c.get("name") for c in curves] == [f"/riser/force_plates/{side}/wrench/wrench/force/z" for side in ("left", "right")]


def test_mass_curve():
    assert layout().findall("tabbed_widget/Tab")[3].find(".//curve").get("name") == SUBJECT_MASS_CURVE


def test_selected_topics_match_curves():
    text = build_layout_xml(TEMPLATE)
    topics = layout_topics(text)
    assert topics == frozenset(layout().find("Plugins/plugin/selected_topics").get("value").split(";"))
    assert topics <= set(DEFAULT_BAG_TOPICS)
    assert len(topics) == 6


def test_stream_settings_and_copy():
    assert layout().find("Plugins/plugin/use_header_stamp").get("value") == "true"
    assert layout().find("use_relative_time_offset").get("enabled") == "1"
    assert layout().find("previouslyLoaded_Streamer").get("name") == "ROS2 Topic Subscriber"
    assert len(ET.fromstring(TEMPLATE).findall("tabbed_widget/Tab")) == 1


def test_launch_and_help():
    assert plotjuggler_argv("/home/u/layout.xml") == ["ros2", "run", "plotjuggler", "plotjuggler", "--nosplash", "--layout", "/home/u/layout.xml"]
    with pytest.raises(PathError):
        plotjuggler_argv("relative.xml")
    assert "sudo apt install ros-jazzy-plotjuggler-ros" in PLOTJUGGLER_MISSING_MESSAGE
    assert "Start Streaming?" in PLOTJUGGLER_STREAM_HINT
