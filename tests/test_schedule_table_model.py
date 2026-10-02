"""Tests for the Schedule table model, delegate and view (pytest-qt).

Covers SCHED-02, SCHED-03, SCHED-05, SCHED-06 and decisions D-04 (the model is
a view over the Qt-free ScheduleEditor), D-07 (columns from library metadata),
D-08 (per-variable choices, delegate holds no library knowledge), D-12 (typed
duration stored as parsed, never rounded), D-14 (library change never repairs),
D-15 (lock enforced at model level), S-03 (stale/missing markers), and the
UI-SPEC "Table implementation" decision (QTableView + QAbstractTableModel +
one QStyledItemDelegate with persistent editors).
"""

from __future__ import annotations

import ast
import dataclasses
import pathlib

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit

from perturbation_ui.backend.library.models import VariableInfo
from perturbation_ui.backend.schedule import (
    ISSUE_NO_LIBRARY,
    ISSUE_NON_INTEGRAL_DURATION,
    ISSUE_MISSING_VARIABLE,
    ISSUE_UNKNOWN_PROFILE,
    ISSUE_UNKNOWN_VARIABLE,
    ScheduleEditor,
)
from perturbation_ui.widgets.tabs.schedule_table import (
    CHOICES_ROLE,
    DURATION_COLUMN,
    FIRST_VARIABLE_COLUMN,
    ISSUES_ROLE,
    LOCKED_ROLE,
    LOCKED_TOOLTIP,
    ScheduleTableModel,
    ScheduleTableView,
    format_duration_text,
)

ELBOW = 4  # column of the third variable of sample_metadata


def _model(metadata):
    model = ScheduleTableModel(ScheduleEditor())
    model.set_metadata(metadata)
    return model


def _view(qtbot, model):
    view = ScheduleTableView()
    view.setModel(model)
    qtbot.addWidget(view)
    view.resize(1200, 600)
    view.show()
    qtbot.waitExposed(view)
    return view


def _variant(metadata, variables):
    return dataclasses.replace(metadata, variables=tuple(variables))


def _vars_without(metadata, name, replacement=None):
    out = []
    for v in metadata.variables:
        if v.name == name:
            if replacement is not None:
                out.append(replacement)
        else:
            out.append(v)
    return out


def _header(model, column, role=Qt.ItemDataRole.DisplayRole):
    return model.headerData(column, Qt.Orientation.Horizontal, role)


def _cell(model, row, column, role=Qt.ItemDataRole.DisplayRole):
    return model.data(model.index(row, column), role)


def _editable(model, row, column):
    return bool(model.flags(model.index(row, column)) & Qt.ItemFlag.ItemIsEditable)


# ---------------------------------------------------------------- columns


def test_columns_follow_metadata(sample_metadata):
    model = _model(sample_metadata)
    assert model.columnCount() == 5
    assert [_header(model, c) for c in range(5)] == [
        "Step",
        "Duration (s)",
        "force_x",
        "force_y",
        "elbow_torque",
    ]
    two = _variant(
        sample_metadata,
        [
            VariableInfo("a", "N", "a.csv", ("A",), 200),
            VariableInfo("b", "N", "b.csv", ("A",), 200),
        ],
    )
    model.set_metadata(two)
    assert [_header(model, c) for c in range(model.columnCount())] == [
        "Step",
        "Duration (s)",
        "a",
        "b",
    ]
    model.set_metadata(None)
    assert model.columnCount() == 2


# ---------------------------------------------------------------- choices


def test_choices_are_per_variable(sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    assert _cell(model, 0, ELBOW, CHOICES_ROLE) == (None, "A", "C", "D")
    assert _cell(model, 0, FIRST_VARIABLE_COLUMN, CHOICES_ROLE) == (None, "A", "B", "C")
    other = _variant(sample_metadata, [VariableInfo("q", "N", "q.csv", ("Q", "Z"), 200)])
    model.set_metadata(other)
    assert _cell(model, 0, FIRST_VARIABLE_COLUMN, CHOICES_ROLE) == (None, "Q", "Z")


# ---------------------------------------------------------------- display


def test_display_values(sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    assert _cell(model, 0, 0) == "1"
    assert _cell(model, 0, DURATION_COLUMN) == "2.0"
    assert _cell(model, 0, ELBOW) == "None"
    model.setData(model.index(0, ELBOW), "C")
    assert _cell(model, 0, ELBOW) == "C"
    model.setData(model.index(0, ELBOW), "D")
    no_d = _variant(
        sample_metadata,
        _vars_without(
            sample_metadata,
            "elbow_torque",
            VariableInfo("elbow_torque", "Nm", "e.csv", ("A", "C"), 200),
        ),
    )
    model.set_metadata(no_d)
    assert _cell(model, 0, ELBOW) == "D (not in library)"
    grown = _variant(
        sample_metadata,
        [*sample_metadata.variables, VariableInfo("force_z", "N", "z.csv", ("A",), 200)],
    )
    model.set_metadata(grown)
    assert _cell(model, 0, 5) == "— not set"
    assert format_duration_text(0.105) == "0.105"
    assert format_duration_text(5) == "5.0"


# ---------------------------------------------------------------- set_profile


def test_set_profile_strict(sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    before = model.editor.schedule
    assert model.setData(model.index(0, ELBOW), "C") is True
    after = model.editor.schedule
    assert after.steps[0].perturbations["elbow_torque"] == "C"
    assert after.steps[0].perturbations["force_x"] is None
    assert model.setData(model.index(0, ELBOW), "B") is False
    assert model.editor.schedule is after
    assert model.setData(model.index(0, ELBOW), None) is True
    assert before is not after


# ---------------------------------------------------------------- duration


def test_duration_parsing_stores_as_typed(sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    idx = model.index(0, DURATION_COLUMN)
    assert model.setData(idx, "0.105") is True
    assert model.editor.schedule.steps[0].duration_s == 0.105
    kinds = [i.kind for i in _cell(model, 0, DURATION_COLUMN, ISSUES_ROLE)]
    assert ISSUE_NON_INTEGRAL_DURATION in kinds
    assert model.setData(idx, " 2.5 s ") is True
    assert model.editor.schedule.steps[0].duration_s == 2.5
    assert model.setData(idx, "0") is True
    assert model.editor.schedule.steps[0].duration_s == 0.0
    assert _cell(model, 0, DURATION_COLUMN, ISSUES_ROLE)
    assert model.setData(idx, "-1") is True
    assert model.editor.schedule.steps[0].duration_s == -1.0
    assert _cell(model, 0, DURATION_COLUMN, ISSUES_ROLE)


@pytest.mark.parametrize("text", ["abc", "", "nan", "inf", "1_0", "1,5"])
def test_duration_rejects_unparsable(qtbot, sample_metadata, text):
    model = _model(sample_metadata)
    model.add_step()
    before = model.editor.schedule
    with qtbot.waitSignal(model.duration_rejected) as blocker:
        assert model.setData(model.index(0, DURATION_COLUMN), text) is False
    assert blocker.args == [0]
    assert model.editor.schedule is before


# ---------------------------------------------------------------- step_mark


def test_step_mark_shows_cross_for_issue_rows(sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    model.add_step()
    model.setData(model.index(1, DURATION_COLUMN), "0")
    assert _cell(model, 0, 0) == "1"
    assert _cell(model, 1, 0) == "2 ✕"
    color = _cell(model, 1, 0, Qt.ItemDataRole.ForegroundRole)
    assert QColor(color) == QColor("#8b1a1a")
    assert _cell(model, 1, 0, ISSUES_ROLE)


# ---------------------------------------------------------------- library_change


def test_library_change_never_repairs(sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    model.add_step()
    model.setData(model.index(0, ELBOW), "D")
    before = model.editor.schedule

    no_d = _variant(
        sample_metadata,
        _vars_without(
            sample_metadata,
            "elbow_torque",
            VariableInfo("elbow_torque", "Nm", "e.csv", ("A", "C"), 200),
        ),
    )
    model.set_metadata(no_d)
    assert model.editor.schedule is before
    assert any(i.kind == ISSUE_UNKNOWN_PROFILE and i.step == 1 for i in model.issues)

    grown = _variant(
        sample_metadata,
        [*sample_metadata.variables, VariableInfo("force_z", "N", "z.csv", ("A",), 200)],
    )
    model.set_metadata(grown)
    assert model.editor.schedule is before
    assert model.columnCount() == 6
    assert _cell(model, 0, 5) == "— not set"
    missing = [i for i in model.issues if i.kind == ISSUE_MISSING_VARIABLE]
    assert len(missing) == 2

    no_y = _variant(sample_metadata, _vars_without(sample_metadata, "force_y"))
    model.set_metadata(no_y)
    assert model.editor.schedule is before
    assert "force_y" not in [_header(model, c) for c in range(model.columnCount())]
    assert "force_y" in model.editor.schedule.steps[0].perturbations
    assert any(i.kind == ISSUE_UNKNOWN_VARIABLE for i in model.issues)

    model.set_metadata(sample_metadata)
    assert model.issues == ()
    assert model.editor.schedule is before


# ---------------------------------------------------------------- no_library


def test_no_library_state(sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    model.set_metadata(None)
    assert [i.kind for i in model.issues] == [ISSUE_NO_LIBRARY]
    assert model.rowCount() == 1
    for c in range(model.columnCount()):
        assert not _editable(model, 0, c)
    with pytest.raises(ValueError):
        model.add_step()
    before = model.editor.schedule
    assert model.setData(model.index(0, DURATION_COLUMN), "3") is False
    assert model.editor.schedule is before


# ---------------------------------------------------------------- locked


def test_locked_blocks_edits(sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    assert _editable(model, 0, DURATION_COLUMN)
    model.set_locked(True)
    before = model.editor.schedule
    assert model.editor.locked is True
    assert _cell(model, 0, DURATION_COLUMN, LOCKED_ROLE) is True
    for c in range(model.columnCount()):
        assert not _editable(model, 0, c)
    assert model.setData(model.index(0, DURATION_COLUMN), "3") is False
    assert model.setData(model.index(0, ELBOW), "C") is False
    assert model.editor.schedule is before
    for c in range(model.columnCount()):
        assert LOCKED_TOOLTIP in _cell(model, 0, c, Qt.ItemDataRole.ToolTipRole)
    model.set_locked(False)
    assert _cell(model, 0, DURATION_COLUMN, Qt.ItemDataRole.ToolTipRole) is None
    assert _editable(model, 0, DURATION_COLUMN)
    assert _editable(model, 0, ELBOW)
    assert _cell(model, 0, ELBOW, LOCKED_ROLE) is False


# ---------------------------------------------------------------- structural


def test_structural_ops_reset_and_return_rows(qtbot, sample_metadata):
    model = _model(sample_metadata)

    def op(fn, *args):
        with qtbot.waitSignals([model.modelReset, model.changed]):
            return fn(*args)

    assert op(model.add_step) == 0
    assert op(model.add_step) == 1
    assert op(model.duplicate_step, 0) == 1
    assert model.rowCount() == 3
    assert op(model.move_step, 1, 1) == 2
    assert op(model.delete_step, 2) == 1
    assert op(model.delete_step, 0) == 0
    assert op(model.delete_step, 0) is None
    assert model.rowCount() == 0


def test_structural_failure_leaves_model_untouched(qtbot, sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    before = model.editor.schedule
    resets = []
    model.modelReset.connect(lambda: resets.append(True))
    with pytest.raises(IndexError):
        model.delete_step(5)
    model.set_locked(True)
    assert model.duplicate_step(0) == 0
    assert model.move_step(0, 1) == 0
    assert model.delete_step(0) == 0
    assert resets == []
    assert model.editor.schedule is before


# ---------------------------------------------------------------- delegate_editors


def test_delegate_editors_present(qtbot, sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    view = _view(qtbot, model)
    edit = view.editor_at(0, DURATION_COLUMN)
    assert isinstance(edit, QLineEdit)
    assert not isinstance(edit, QAbstractSpinBox)
    assert edit.objectName() == "scheduleDurationEdit"
    combo = view.editor_at(0, ELBOW)
    assert isinstance(combo, QComboBox)
    assert combo.objectName() == "scheduleCellCombo"
    assert [combo.itemText(i) for i in range(combo.count())] == ["None", "A", "C", "D"]
    assert [combo.itemData(i) for i in range(combo.count())] == [None, "A", "C", "D"]
    assert combo.property("step") == 0
    assert combo.property("variable") == "elbow_torque"
    assert combo.property("active") is False
    assert combo.property("invalid") is False
    assert "Perturbation profile for elbow_torque in step 1" in combo.toolTip()
    assert combo.accessibleName() == "Step 1, elbow_torque profile"
    assert "Duration of step 1 in seconds" in edit.toolTip()
    assert edit.accessibleName() == "Step 1 duration"
    combo.setCurrentIndex(2)
    combo.activated.emit(2)
    assert view.editor_at(0, ELBOW).property("active") is True


def test_commit_on_activated(qtbot, sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    view = _view(qtbot, model)
    combo = view.editor_at(0, ELBOW)
    combo.setCurrentIndex(2)
    combo.activated.emit(2)
    assert model.editor.schedule.steps[0].perturbations["elbow_torque"] == "C"


def test_marker_entries(qtbot, sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    model.setData(model.index(0, ELBOW), "D")
    view = _view(qtbot, model)
    no_d = _variant(
        sample_metadata,
        _vars_without(
            sample_metadata,
            "elbow_torque",
            VariableInfo("elbow_torque", "Nm", "e.csv", ("A", "C"), 200),
        ),
    )
    model.set_metadata(no_d)
    combo = view.editor_at(0, ELBOW)
    assert combo.itemText(combo.count() - 1) == "D (not in library)"
    assert combo.currentText() == "D (not in library)"
    assert combo.property("invalid") is True
    combo.setCurrentIndex(1)
    combo.activated.emit(1)
    assert model.editor.schedule.steps[0].perturbations["elbow_torque"] == "A"
    combo = view.editor_at(0, ELBOW)
    assert [combo.itemText(i) for i in range(combo.count())] == ["None", "A", "C"]
    # missing key
    grown = _variant(
        sample_metadata,
        [*sample_metadata.variables, VariableInfo("force_z", "N", "z.csv", ("A",), 200)],
    )
    model.set_metadata(grown)
    combo = view.editor_at(0, 5)
    assert combo.currentText() == "— not set"


def test_duration_editor_commit(qtbot, sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    view = _view(qtbot, model)
    edit = view.editor_at(0, DURATION_COLUMN)
    edit.setText("0.105")
    edit.editingFinished.emit()
    assert model.editor.schedule.steps[0].duration_s == 0.105
    assert view.editor_at(0, DURATION_COLUMN).text() == "0.105"
    edit = view.editor_at(0, DURATION_COLUMN)
    edit.setText("abc")
    edit.editingFinished.emit()
    assert model.editor.schedule.steps[0].duration_s == 0.105
    assert view.editor_at(0, DURATION_COLUMN).text() == "0.105"


def test_in_place_updates(qtbot, sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    view = _view(qtbot, model)
    edit = view.editor_at(0, DURATION_COLUMN)
    combo = view.editor_at(0, ELBOW)
    model.setData(model.index(0, ELBOW), "C")
    assert view.editor_at(0, DURATION_COLUMN) is edit
    assert view.editor_at(0, ELBOW) is combo
    assert combo.currentText() == "C"


def test_locked_editors(qtbot, sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    view = _view(qtbot, model)
    model.set_locked(True)
    combo = view.editor_at(0, ELBOW)
    edit = view.editor_at(0, DURATION_COLUMN)
    assert not combo.isEnabled()
    assert edit.isReadOnly()
    assert LOCKED_TOOLTIP in combo.toolTip()
    assert LOCKED_TOOLTIP in edit.toolTip()
    model.set_locked(False)
    assert combo.isEnabled()
    assert not edit.isReadOnly()
    assert "Perturbation profile for elbow_torque in step 1" in combo.toolTip()
    assert "Duration of step 1 in seconds" in edit.toolTip()


# ---------------------------------------------------------------- view_state


def test_view_state_and_selection(qtbot, sample_metadata):
    model = _model(sample_metadata)
    for _ in range(30):
        model.add_step()
    view = _view(qtbot, model)
    assert view.objectName() == "scheduleTable"
    assert view.verticalHeader().isHidden()
    assert view.selectionBehavior() == view.SelectionBehavior.SelectRows
    assert view.selectionMode() == view.SelectionMode.SingleSelection
    view.select_row(25)
    assert view.selected_row() == 25
    bar = view.verticalScrollBar()
    bar.setValue(bar.maximum())
    value = bar.value()
    assert value > 0
    model.set_metadata(sample_metadata)
    assert view.selected_row() == 25
    assert view.verticalScrollBar().value() == value
    view.select_row(None)
    assert view.selected_row() is None
    view.editor_at(3, DURATION_COLUMN).setFocus()
    qtbot.waitUntil(lambda: view.selected_row() == 3)


def test_view_state_column_widths(qtbot, sample_metadata):
    model = _model(sample_metadata)
    model.add_step()
    view = _view(qtbot, model)
    assert view.columnWidth(0) == 64
    assert view.columnWidth(DURATION_COLUMN) == 112
    wide = view.columnWidth(FIRST_VARIABLE_COLUMN)
    assert wide > 136
    assert view.columnWidth(ELBOW) == wide
    view.resize(400, 600)
    qtbot.waitUntil(lambda: view.columnWidth(FIRST_VARIABLE_COLUMN) == 136)
    assert view.horizontalScrollBar().maximum() > 0


# ---------------------------------------------------------------- escape


def test_escape_archive_names(qtbot, sample_metadata):
    nasty = _variant(
        sample_metadata, [VariableInfo("<b>x</b>", "N<i>", "x.csv", ("A",), 200)]
    )
    model = _model(nasty)
    model.add_step()
    assert _header(model, FIRST_VARIABLE_COLUMN) == "<b>x</b>"
    tip = _header(model, FIRST_VARIABLE_COLUMN, Qt.ItemDataRole.ToolTipRole)
    assert "&lt;b&gt;x&lt;/b&gt;" in tip
    assert tip.startswith("<qt>")
    view = _view(qtbot, model)
    combo = view.editor_at(0, FIRST_VARIABLE_COLUMN)
    assert "&lt;b&gt;x&lt;/b&gt;" in combo.toolTip()
    assert "<b>x</b>" in combo.accessibleName()


# ---------------------------------------------------------------- no_hardcoding


def test_no_hardcoding_of_variables_or_profiles():
    path = (
        pathlib.Path(__file__).parent.parent
        / "src"
        / "perturbation_ui"
        / "widgets"
        / "tabs"
        / "schedule_table.py"
    )
    tree = ast.parse(path.read_text(encoding="utf-8"))
    banned = {"force_x", "force_y", "elbow_torque", *"ABCDEF"}
    hits = [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in banned
    ]
    assert hits == []
