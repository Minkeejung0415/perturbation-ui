"""Widget tests for the Phase 3 DetailPanel.

Covers D-06 (zoom/pan + Reset View), D-07 (declared limit lines), D-12 (header),
D-13 (None state), D-14 (stats), U-02 (range includes limits), PERT-04 (exact
data) and PERT-05 (unit, sample rate, duration in the header).
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

from perturbation_ui.backend import preview
from perturbation_ui.backend.library.models import VariableInfo
from perturbation_ui.widgets.tabs.detail_panel import (
    LIMIT_COLOR,
    RESET_VIEW_TOOLTIP,
    DetailPanel,
)


@pytest.fixture
def panel(qtbot):
    p = DetailPanel()
    qtbot.addWidget(p)
    p.resize(800, 500)
    p.show()
    qtbot.waitExposed(p)
    return p


def _var(md, name):
    return next(v for v in md.variables if v.name == name)


def _plot(panel):
    return panel.findChild(pg.PlotWidget, "detailPlot")


def _curve(panel):
    return _plot(panel).getPlotItem().listDataItems()[0]


def _label(panel, name):
    return panel.findChild(QLabel, name)


def test_header_shows_metadata(panel, sample_metadata, sample_waveforms):
    v = _var(sample_metadata, "force_x")
    panel.show_selection(v, "C", sample_waveforms[("force_x", "C")], sample_metadata)
    assert panel.header_text() == "force_x · profile C · N · 100 Hz · 2.0 s · 200 samples"
    head = _label(panel, "detailHeader")
    meta = _label(panel, "detailHeaderMeta")
    assert head.text() == "force_x · profile C"
    assert meta.text() == "N · 100 Hz · 2.0 s · 200 samples"
    assert head.textFormat() == Qt.TextFormat.PlainText
    assert meta.textFormat() == Qt.TextFormat.PlainText


def test_header_none_state(panel, sample_metadata):
    panel.show_selection(_var(sample_metadata, "force_x"), None, None, sample_metadata)
    assert panel.header_text() == "force_x · None"
    assert _label(panel, "detailHeaderMeta").isHidden()


def test_detail_shows_exact_waveform(panel, sample_metadata, sample_waveforms):
    arr = sample_waveforms[("force_x", "C")]
    panel.show_selection(_var(sample_metadata, "force_x"), "C", arr, sample_metadata)
    assert np.array_equal(panel.displayed_waveform(), arr)
    x, _ = _curve(panel).getData()
    assert np.array_equal(x, preview.time_axis(200, 100.0))
    assert panel.current_variable() == "force_x"


def test_stats_text(panel, sample_metadata, sample_waveforms):
    arr = sample_waveforms[("force_x", "C")]
    panel.show_selection(_var(sample_metadata, "force_x"), "C", arr, sample_metadata)
    stats = _label(panel, "detailStats")
    assert stats.text() == preview.format_stats(arr, "N")
    assert stats.isVisible()
    zeros = sample_waveforms[("force_x", "A")]
    panel.show_selection(_var(sample_metadata, "force_x"), "A", zeros, sample_metadata)
    assert stats.text() == "min 0.00 N · max 0.00 N · |peak| 0.00 N"


def test_limit_lines_declared(panel, sample_metadata, sample_waveforms):
    panel.show_selection(
        _var(sample_metadata, "force_x"), "C", sample_waveforms[("force_x", "C")], sample_metadata
    )
    lines = panel.limit_lines()
    assert len(lines) == 2
    assert tuple(float(l.value()) for l in lines) == (-20.0, 20.0)
    for line in lines:
        assert line.pen.color().name().lower() == LIMIT_COLOR
        assert line.pen.style() == Qt.PenStyle.DashLine
        assert line.isVisible()
    assert lines[0].label.format == "min −20.00 N"
    assert lines[1].label.format == "max 20.00 N"


def test_limit_lines_absent_without_declared_limits(panel, sample_metadata, sample_waveforms):
    md = sample_metadata
    panel.show_selection(_var(md, "force_x"), "C", sample_waveforms[("force_x", "C")], md)
    shown = panel.limit_lines()
    panel.show_selection(_var(md, "force_y"), "C", sample_waveforms[("force_y", "C")], md)
    assert panel.limit_lines() == ()
    assert not any(l.isVisible() for l in shown)


def test_limit_single_max_only(panel, sample_metadata):
    v = VariableInfo("v", "N", "v.csv", ("A",), 200, None, 5.0)
    panel.show_selection(v, "A", np.zeros(200), sample_metadata)
    lines = panel.limit_lines()
    assert len(lines) == 1
    assert float(lines[0].value()) == 5.0


def test_range_includes_limits(panel, sample_metadata, sample_waveforms):
    arr = sample_waveforms[("force_x", "C")]
    panel.show_selection(_var(sample_metadata, "force_x"), "C", arr, sample_metadata)
    (x0, x1), (y0, y1) = _plot(panel).getPlotItem().getViewBox().viewRange()
    exp = preview.compute_y_range(arr, -20.0, 20.0)
    assert (y0, y1) == pytest.approx(exp, abs=1e-6)
    assert y0 <= -20.0 and y1 >= 20.0
    assert (x0, x1) == pytest.approx((0.0, 1.99), abs=1e-6)


def test_range_flat_zero_no_limits(panel, sample_metadata, sample_waveforms):
    panel.show_selection(
        _var(sample_metadata, "force_y"), "A", sample_waveforms[("force_y", "A")], sample_metadata
    )
    _, (y0, y1) = _plot(panel).getPlotItem().getViewBox().viewRange()
    assert (y0, y1) == pytest.approx((-1.0, 1.0), abs=1e-6)


def test_reset_view_restores_default(panel, qtbot, sample_metadata, sample_waveforms):
    arr = sample_waveforms[("force_x", "C")]
    panel.show_selection(_var(sample_metadata, "force_x"), "C", arr, sample_metadata)
    vb = _plot(panel).getPlotItem().getViewBox()
    default = vb.viewRange()
    vb.setRange(xRange=(0.5, 0.6), yRange=(0.1, 0.2), padding=0)
    assert vb.viewRange()[0] != pytest.approx(default[0], abs=1e-3)
    button = panel.findChild(QPushButton, "resetViewButton")
    assert button.text() == "Reset View"
    assert button.toolTip() == RESET_VIEW_TOOLTIP
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    after = vb.viewRange()
    assert after[0] == pytest.approx(default[0], abs=1e-6)
    assert after[1] == pytest.approx(default[1], abs=1e-6)


def test_zoom_pan_enabled_menu_disabled(panel, sample_metadata, sample_waveforms):
    panel.show_selection(
        _var(sample_metadata, "force_x"), "C", sample_waveforms[("force_x", "C")], sample_metadata
    )
    vb = _plot(panel).getPlotItem().getViewBox()
    assert list(vb.state["mouseEnabled"]) == [True, True]
    assert not vb.menuEnabled()


def test_none_state_clears_plot(panel, sample_metadata, sample_waveforms):
    md = sample_metadata
    v = _var(md, "force_x")
    panel.show_selection(v, "C", sample_waveforms[("force_x", "C")], md)
    panel.show_selection(v, None, None, md)
    assert panel.displayed_waveform() is None
    x, y = _curve(panel).getData()
    assert x is None or len(x) == 0
    assert panel.limit_lines() == ()
    none_label = _label(panel, "detailNoPerturbation")
    hint = _label(panel, "detailNoPerturbationHint")
    assert none_label.text() == "No perturbation" and none_label.isVisible()
    assert hint.text() == "Select a profile for force_x to preview it." and hint.isVisible()
    assert _label(panel, "detailStats").isHidden()
    assert not panel.findChild(QPushButton, "resetViewButton").isEnabled()
    # None is not zero: selecting A shows a real all-zero line.
    panel.show_selection(v, "A", sample_waveforms[("force_x", "A")], md)
    shown = panel.displayed_waveform()
    assert shown is not None and not shown.any() and len(shown) == 200
    assert panel.findChild(QPushButton, "resetViewButton").isEnabled()
    assert _plot(panel).isVisible()


def test_mismatch_raises(panel, sample_metadata, sample_waveforms):
    v = _var(sample_metadata, "force_x")
    with pytest.raises(ValueError):
        panel.show_selection(v, "C", None, sample_metadata)
    with pytest.raises(ValueError):
        panel.show_selection(v, None, sample_waveforms[("force_x", "C")], sample_metadata)


def test_plain_text_and_injection_safe(panel, sample_metadata):
    v = VariableInfo("<b>v</b>", "{x}", "v.csv", ("A",), 200, None, 5.0)
    panel.show_selection(v, "A", np.zeros(200), sample_metadata)
    for name in ("detailHeader", "detailHeaderMeta", "detailStats"):
        assert _label(panel, name).textFormat() == Qt.TextFormat.PlainText
    assert _label(panel, "detailHeader").text() == "<b>v</b> · profile A"
    line = panel.limit_lines()[0]
    assert line.label.format == "max 5.00 {{x}}"
    assert "max 5.00 {x}" in line.label.format.format()
    assert "&lt;b&gt;" in _plot(panel).getPlotItem().getAxis("left").labelText
