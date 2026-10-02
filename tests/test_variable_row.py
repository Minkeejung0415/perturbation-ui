"""VariableRow / MiniPlot contract tests for Plan 03-04.

Covers D-01 (profile dropdown), D-02 (starts at None), D-03 (only the variable's
own profiles), D-04 (row layout and click-to-focus), D-06 (static minis),
D-08 (explicit mini y-range, no limits), D-13 (None vs all-zero), PERT-01 and
PERT-03 (mini shows exactly the given array).
"""

from __future__ import annotations

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QLabel

from perturbation_ui.backend.library.models import VariableInfo
from perturbation_ui.backend.preview import compute_y_range, time_axis
from perturbation_ui.widgets.tabs.variable_row import MiniPlot, VariableRow


def _var(sample_metadata, name):
    return next(v for v in sample_metadata.variables if v.name == name)


def _row(qtbot, info, fs=100.0):
    row = VariableRow(info, fs)
    qtbot.addWidget(row)
    return row


def _shown(qtbot, row):
    row.show()
    qtbot.waitExposed(row)
    return row


def _no_pert(row):
    return row.findChild(QLabel, "miniNoPerturbation")


def _curve(row):
    items = row.findChild(MiniPlot).getPlotItem().listDataItems()
    return items[0]


def test_combo_lists_none_then_variable_profiles(qtbot, sample_metadata):
    row = _row(qtbot, _var(sample_metadata, "elbow_torque"))
    combo = row.combo
    assert combo.objectName() == "profileCombo"
    assert [combo.itemText(i) for i in range(combo.count())] == ["None", "A", "C", "D"]
    assert [combo.itemData(i) for i in range(combo.count())] == [None, "A", "C", "D"]
    assert combo.currentIndex() == 0
    assert combo.toolTip() == "<qt>Preview profile for elbow_torque</qt>"
    assert combo.accessibleName() == "elbow_torque profile"


def test_combo_tooltip_escapes_variable_name():
    info = VariableInfo("<b>x</b>", "u", "v.csv", ("A",), 10)
    row = VariableRow(info, 10.0)
    assert "&lt;b&gt;x&lt;/b&gt;" in row.combo.toolTip()
    assert "<b>x</b>" not in row.combo.toolTip()


def test_combo_not_hardcoded_letters():
    info = VariableInfo("v", "u", "v.csv", ("Q", "Z"), 10)
    row = VariableRow(info, 10.0)
    assert [row.combo.itemText(i) for i in range(row.combo.count())] == ["None", "Q", "Z"]


def test_mini_none_default(qtbot, sample_metadata):
    row = _shown(qtbot, _row(qtbot, _var(sample_metadata, "force_x")))
    label = _no_pert(row)
    assert label.text() == "No perturbation"
    assert label.isVisibleTo(row)
    assert not row.findChild(MiniPlot).isVisibleTo(row)
    assert row.mini_waveform() is None
    assert row.selected_profile() is None


def test_mini_exact_data(qtbot, sample_metadata, sample_waveforms):
    row = _shown(qtbot, _row(qtbot, _var(sample_metadata, "force_x")))
    vals = sample_waveforms[("force_x", "C")]
    row.set_selection("C", vals)
    assert np.array_equal(row.mini_waveform(), vals)
    assert row.findChild(MiniPlot).isVisibleTo(row)
    assert not _no_pert(row).isVisibleTo(row)
    assert np.allclose(_curve(row).xData, time_axis(200, 100.0))
    assert row.combo.currentData() == "C"
    yr = row.findChild(MiniPlot).getPlotItem().getViewBox().viewRange()[1]
    assert yr == pytest.approx(list(compute_y_range(vals)))


def test_mini_flat_vs_none(qtbot, sample_metadata, sample_waveforms):
    row = _shown(qtbot, _row(qtbot, _var(sample_metadata, "force_x")))
    zeros = sample_waveforms[("force_x", "A")]
    row.set_selection("A", zeros)
    got = row.mini_waveform()
    assert got is not None and len(got) == 200 and not np.any(got)
    assert row.findChild(MiniPlot).isVisibleTo(row)
    yr = row.findChild(MiniPlot).getPlotItem().getViewBox().viewRange()[1]
    assert yr == pytest.approx([-1.0, 1.0])
    row.set_selection(None, None)
    assert row.mini_waveform() is None
    assert _no_pert(row).isVisibleTo(row)


def test_mini_static(qtbot, sample_metadata):
    row = _row(qtbot, _var(sample_metadata, "force_x"))
    plot = row.findChild(MiniPlot)
    vb = plot.getPlotItem().getViewBox()
    assert vb.state["mouseEnabled"] == [False, False]
    assert vb.menuEnabled() is False
    pi = plot.getPlotItem()
    assert not pi.getAxis("left").isVisible()
    assert not pi.getAxis("bottom").isVisible()


def test_set_selection_mismatch_raises(qtbot, sample_metadata, sample_waveforms):
    row = _row(qtbot, _var(sample_metadata, "elbow_torque"))
    arr = sample_waveforms[("force_x", "C")]
    with pytest.raises(ValueError):
        row.set_selection("C", None)
    with pytest.raises(ValueError):
        row.set_selection(None, arr)
    with pytest.raises(ValueError):
        row.set_selection("B", arr)


def test_activated_signal_user_only(qtbot, sample_metadata, sample_waveforms):
    row = _row(qtbot, _var(sample_metadata, "force_x"))
    got = []
    row.profile_activated.connect(lambda v, p: got.append((v, p)))
    row.set_selection("B", sample_waveforms[("force_x", "B")])
    assert got == []
    idx = row.combo.findData("C")
    row.combo.setCurrentIndex(idx)
    with qtbot.waitSignal(row.profile_activated) as blocker:
        row.combo.activated.emit(idx)
    assert blocker.args == ["force_x", "C"]
    assert got == [("force_x", "C")]
    row.combo.setCurrentIndex(0)
    row.combo.activated.emit(0)
    assert got[-1] == ("force_x", None)


def _press(widget, pos=QPoint(2, 2)):
    ev = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(pos),
        QPointF(widget.mapToGlobal(pos)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, ev)


def test_focus_requested_from_row_parts(qtbot, sample_metadata):
    row = _shown(qtbot, _row(qtbot, _var(sample_metadata, "force_x")))
    targets = [
        row,
        row.findChild(QLabel, "variableRowName"),
        row.findChild(QLabel, "variableRowUnit"),
        row.findChild(MiniPlot),
    ]
    for t in targets:
        with qtbot.waitSignal(row.focus_requested, timeout=1000) as b:
            if t is row:
                qtbot.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
            elif isinstance(t, QLabel):
                qtbot.mouseClick(row, Qt.MouseButton.LeftButton, pos=t.geometry().center())
            else:
                qtbot.mouseClick(t.viewport(), Qt.MouseButton.LeftButton)
        assert b.args == ["force_x"]


def test_focus_requested_from_combo_press(qtbot, sample_metadata):
    row = _shown(qtbot, _row(qtbot, _var(sample_metadata, "force_x")))
    with qtbot.waitSignal(row.focus_requested, timeout=1000) as b:
        _press(row.combo)
    assert b.args == ["force_x"]


def test_focus_state(qtbot, sample_metadata):
    row = _row(qtbot, _var(sample_metadata, "force_x"))
    row.set_focused(True)
    assert row.property("focused") is True
    assert row.is_focused()
    assert row.toolTip() == "Showing in detail view"
    assert row.accessibleDescription() == "Showing in detail view"
    row.set_focused(False)
    assert row.property("focused") is False
    assert row.accessibleDescription() == ""


def test_accessible_name(qtbot, sample_metadata, sample_waveforms):
    row = _row(qtbot, _var(sample_metadata, "force_x"))
    assert row.accessibleName() == "force_x, N, None"
    row.set_selection("C", sample_waveforms[("force_x", "C")])
    assert row.accessibleName() == "force_x, N, C"


def test_plain_text_labels(qtbot):
    info = VariableInfo("<b>x</b>", "<i>u</i>", "x.csv", ("A",), 10)
    row = _row(qtbot, info)
    name = row.findChild(QLabel, "variableRowName")
    unit = row.findChild(QLabel, "variableRowUnit")
    assert name.textFormat() == Qt.TextFormat.PlainText
    assert unit.textFormat() == Qt.TextFormat.PlainText
    assert name.text() == "<b>x</b>"
    assert unit.text() == "<i>u</i>"


def test_layout_order(qtbot, sample_metadata):
    row = _shown(qtbot, _row(qtbot, _var(sample_metadata, "force_x")))
    xs = [
        row.findChild(QLabel, "variableRowName").x(),
        row.findChild(QLabel, "variableRowUnit").x(),
        row.combo.x(),
        row.findChild(MiniPlot).parentWidget().x(),
    ]
    assert xs == sorted(xs) and len(set(xs)) == 4
