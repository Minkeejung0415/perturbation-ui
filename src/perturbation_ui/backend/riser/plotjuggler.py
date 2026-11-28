"""PlotJuggler live monitoring only; recorded bag review is outside this phase."""
import copy
import xml.etree.ElementTree as ET
from .paths import require_safe_abs_path
from .ports import RiserError
from .settings import DEFAULT_BAG_TOPICS

# ASSUMED curve naming (research A7); verify in the manual target run.
SUBJECT_MASS_CURVE = "/ankle_wrench_plot_broadcaster/dynamic_joint_states/ankle_wrench/subject_mass_kg"
LAYOUT_CURVES: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("Joint states", tuple((f"/riser/physical_joint_states/{joint}/position", color) for joint, color in
        zip(("backboard_pitch", "foot_plate_pitch", "ml_angle"), ("#1f77b4", "#d62728", "#2ca02c")))),
    ("Force plates", tuple((f"/riser/force_plates/{side}/wrench/wrench/force/z", color) for side, color in
        zip(("left", "right"), ("#1f77b4", "#d62728")))),
    ("Subject mass", ((SUBJECT_MASS_CURVE, "#2ca02c"),)),
)
PLOTJUGGLER_MISSING_MESSAGE = "PlotJuggler is not installed in WSL. Run: sudo apt install ros-jazzy-plotjuggler-ros, then press Open live plot again."
PLOTJUGGLER_STREAM_HINT = "PlotJuggler opened: if asked 'Start Streaming?', press Yes, then OK in the topic dialog."


def layout_topics(xml_text: str) -> frozenset[str]:
    topics = set()
    for curve in ET.fromstring(xml_text).findall(".//curve"):
        name = curve.get("name", "")
        matches = [topic for topic in DEFAULT_BAG_TOPICS if name.startswith(topic + "/")]
        if not matches:
            raise RiserError(f"unknown PlotJuggler curve topic: {name}")
        topics.add(max(matches, key=len))
    return frozenset(topics)


def build_layout_xml(template_text: str) -> str:
    try:
        root = ET.fromstring(template_text)
        widget = root.find("tabbed_widget")
        template = widget.find("Tab")
        if template is None:
            raise RiserError("PlotJuggler template has no Tab")
        for tab in list(widget.findall("Tab"))[1:]:
            widget.remove(tab)
        for title, curves in LAYOUT_CURVES:
            tab = copy.deepcopy(template)
            tab.set("tab_name", title)
            plot = tab.find(".//plot")
            for curve in list(plot.findall("curve")):
                plot.remove(curve)
            for name, color in curves:
                ET.SubElement(plot, "curve", name=name, color=color)
            widget.insert(len(widget.findall("Tab")), tab)
        selected = root.find("Plugins/plugin[@ID='ROS2 Topic Subscriber']/selected_topics")
        selected.set("value", ";".join(sorted(layout_topics(ET.tostring(root, encoding="unicode")))))
        return ET.tostring(root, encoding="unicode")
    except (ET.ParseError, AttributeError) as exc:
        raise RiserError(f"invalid PlotJuggler template: {exc}") from exc


def plotjuggler_argv(layout_path: str) -> list[str]:
    return ["ros2", "run", "plotjuggler", "plotjuggler", "--nosplash", "--layout", require_safe_abs_path(layout_path)]
