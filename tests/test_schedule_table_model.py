"""Tests for the Schedule table model, delegate and view (pytest-qt).

Covers SCHED-02, SCHED-03, SCHED-05, SCHED-06 and decisions D-04 (the model is
a view over the Qt-free ScheduleEditor), D-07 (columns from library metadata),
D-08 (per-variable choices, delegate holds no library knowledge), D-12 (typed
duration stored as parsed, never rounded), D-14 (library change never repairs),
D-15 (lock enforced at model level), S-03 (stale/missing markers), and the
UI-SPEC "Table implementation" decision (QTableView + QAbstractTableModel +
one QStyledItemDelegate with persistent editors).

SCHED-08 (D-21, D-22, D-24): the model is a view of ONE trial of the editor's
schedule, chosen with ``set_trial``; validation is whole-schedule and the cell
markers are the targeted trial's issues.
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
    ISSUE_BAD_REST,
    ISSUE_NO_LIBRARY,
    ISSUE_NO_TRIALS,
    ISSUE_NON_INTEGRAL_REST,
    ISSUE_NON_INTEGRAL_DURATION,
    ISSUE_MISSING_VARIABLE,
    ISSUE_UNKNOWN_PROFILE,
    ISSUE_UNKNOWN_VARIABLE,
    ExperimentSchedule,
    ScheduleEditor,
    Trial,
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
    model = ScheduleTableModel(ScheduleEditor(ExperimentSchedule((Trial(),))))
    model.set_trial(0)
    model.set_metadata(metadata)
    return model


def _steps(model):
    """The targeted trial's steps."""
    return model.editor.schedule.trials[model.trial_index].steps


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
    assert after.trials[0].steps[0].perturbations["elbow_torque"] == "C"
    assert after.trials[0].steps[0].perturbations["force_x"] is None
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
    assert _steps(model)[0].duration_s == 0.105
    kinds = [i.kind for i in _cell(model, 0, DURATION_COLUMN, ISSUES_ROLE)]
    assert ISSUE_NON_INTEGRAL_DURATION in kinds
    assert model.setData(idx, " 2.5 s ") is True
    assert _steps(model)[0].duration_s == 2.5
    assert model.setData(idx, "0") is True
    assert _steps(model)[0].duration_s == 0.0
    assert _cell(model, 0, DURATION_COLUMN, ISSUES_ROLE)
    assert model.setData(idx, "-1") is True
    assert _steps(model)[0].duration_s == -1.0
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
    assert "force_y" in _steps(model)[0].perturbations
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
    assert _steps(model)[0].perturbations["elbow_torque"] == "C"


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
    assert _steps(model)[0].perturbations["elbow_torque"] == "A"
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
    assert _steps(model)[0].duration_s == 0.105
    assert view.editor_at(0, DURATION_COLUMN).text() == "0.105"
    edit = view.editor_at(0, DURATION_COLUMN)
    edit.setText("abc")
    edit.editingFinished.emit()
    assert _steps(model)[0].duration_s == 0.105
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


# ---------------------------------------------------------------- trials (SCHED-08)


def _two_trial_model(metadata):
    """Trial 1 holds a 0.105 s step, trial 2 is valid."""
    model = ScheduleTableModel(ScheduleEditor())
    model.set_metadata(metadata)
    model.add_trial()
    model.add_step()
    model.setData(model.index(0, DURATION_COLUMN), "0.105")
    model.add_trial()
    model.add_step()
    return model


def test_rows_come_from_the_targeted_trial(sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(0)
    model.add_step()
    assert model.rowCount() == 2
    model.set_trial(1)
    assert model.rowCount() == 1
    assert model.trial_index == 1


def test_no_trial_targeted(sample_metadata):
    model = ScheduleTableModel(ScheduleEditor())
    model.set_metadata(sample_metadata)
    assert model.trial_index is None
    assert model.rowCount() == 0
    with pytest.raises(ValueError):
        model.add_step()
    model.add_trial()
    model.set_trial(None)
    assert model.trial_index is None
    assert model.rowCount() == 0
    assert model._steps() == ()


def test_set_trial_out_of_range_changes_nothing(sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(0)
    with pytest.raises(IndexError):
        model.set_trial(5)
    with pytest.raises(IndexError):
        model.set_trial(-1)
    assert model.trial_index == 0


def test_set_trial_resets_without_changed(qtbot, sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(0)
    changed = []
    model.changed.connect(lambda: changed.append(True))
    with qtbot.waitSignal(model.modelReset):
        model.set_trial(1)
    assert changed == []


def test_set_trial_retargets_inside_the_reset(sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(0)
    model.add_step()
    seen = []
    model.modelReset.connect(lambda: seen.append((model.trial_index, model.rowCount())))
    model.set_trial(1)
    assert seen == [(1, 1)]
    seen.clear()
    model.set_trial(0)
    assert seen == [(0, 2)]


def test_add_trial_retargets_inside_the_reset(sample_metadata):
    model = _two_trial_model(sample_metadata)
    seen = []
    model.modelReset.connect(lambda: seen.append((model.trial_index, model.rowCount())))
    assert model.add_trial() == 2
    assert seen == [(2, 0)]
    assert model.trial_index == 2


def test_add_trial_requires_metadata():
    model = ScheduleTableModel(ScheduleEditor())
    with pytest.raises(ValueError):
        model.add_trial()
    assert model.editor.schedule.trials == ()


def test_locked_add_trial_is_a_no_op(sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(0)
    model.set_locked(True)
    before = model.editor.schedule
    resets = []
    model.modelReset.connect(lambda: resets.append(True))
    assert model.add_trial() == 0
    assert resets == []
    assert model.editor.schedule is before
    assert model.trial_index == 0


def test_cell_markers_reflect_only_the_targeted_trial(sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(0)
    assert _cell(model, 0, DURATION_COLUMN, ISSUES_ROLE)
    assert _cell(model, 0, 0) == "1 ✕"
    model.set_trial(1)
    for column in range(model.columnCount()):
        assert _cell(model, 0, column, ISSUES_ROLE) == ()
    assert _cell(model, 0, 0) == "1"
    assert any(i.trial == 1 for i in model.issues)


def test_trial_issues(sample_metadata):
    model = _two_trial_model(sample_metadata)
    assert model.trial_issues(1) == ()
    first = model.trial_issues(0)
    assert first
    assert all(i.trial == 1 for i in first)
    assert all(i in model.issues for i in first)


def test_tooltips_show_trial_prefixed_lines(sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(0)
    tip = _cell(model, 0, DURATION_COLUMN, Qt.ItemDataRole.ToolTipRole)
    assert "Trial 1 / Step 1: 0.105 s is not a whole number of samples at 100 Hz" in tip


def test_set_metadata_keeps_trial_index(sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(0)
    model.set_metadata(None)
    assert model.trial_index == 0
    model.set_metadata(sample_metadata)
    assert model.trial_index == 0


def test_stale_trial_index_reads_as_zero_rows(sample_metadata):
    editor = ScheduleEditor(ExperimentSchedule((Trial(),)))
    model = ScheduleTableModel(editor)
    model.set_metadata(sample_metadata)
    model.set_trial(0)
    editor._schedule = ExperimentSchedule()  # the trial vanished behind the model
    assert model.rowCount() == 0
    assert model.index(0, 0).data() is None


def test_edits_land_in_the_targeted_trial_only(sample_metadata):
    model = _two_trial_model(sample_metadata)
    model.set_trial(1)
    other = model.editor.schedule.trials[0]
    model.setData(model.index(0, ELBOW), "C")
    model.setData(model.index(0, DURATION_COLUMN), "3")
    model.add_step()
    assert model.editor.schedule.trials[0] is other
    assert _steps(model)[0].perturbations["elbow_torque"] == "C"
    assert len(_steps(model)) == 2


# -- D-23, D-24 trial operations: delete_trial, duplicate_trial, move_trial, set_rest


def _trials_model(metadata, count=3, target=1):
    editor = ScheduleEditor()
    model = ScheduleTableModel(editor)
    model.set_metadata(metadata)
    for i in range(count):
        editor.add_trial()
        for _ in range(i + 1):
            editor.add_step(i, metadata)
    model.set_trial(target)
    return model


def _spy(model):
    log = {"reset": [], "changed": 0, "rest": []}

    def on_reset():
        log["reset"].append((model.trial_index, model.rowCount()))

    def on_changed():
        log["changed"] += 1

    model.modelReset.connect(on_reset)
    model.changed.connect(on_changed)
    model.rest_rejected.connect(log["rest"].append)
    return log


def test_trial_ops_retarget(sample_metadata):
    model = _trials_model(sample_metadata)
    log = _spy(model)
    assert model.duplicate_trial(1) == 2
    assert model.trial_index == 2
    assert log["reset"] == [(2, 2)] and log["changed"] == 1
    assert model.move_trial(2, -1) == 1
    assert model.trial_index == 1
    assert log["reset"][-1] == (1, 2) and len(log["reset"]) == 2
    assert model.delete_trial(1) == 1
    assert model.trial_index == 1
    assert log["reset"][-1] == (1, len(model.editor.schedule.trials[1].steps))
    last = len(model.editor.schedule.trials) - 1
    assert model.delete_trial(last) == last - 1
    assert model.trial_index == last - 1
    assert log["changed"] == 4 and len(log["reset"]) == 4


def test_delete_only_trial(qtbot, sample_metadata):
    model = _trials_model(sample_metadata, count=1, target=0)
    view = _view(qtbot, model)
    seen = []

    def on_reset():
        seen.append((model.rowCount(), model.data(model.index(0, 0))))

    model.modelReset.connect(on_reset)
    assert model.delete_trial(0) is None
    assert model.trial_index is None
    assert model.rowCount() == 0
    assert seen and all(rows == 0 for rows, _ in seen)
    assert any(i.kind == ISSUE_NO_TRIALS for i in model.issues)
    assert view.selected_row() is None


def test_stale_trial_index_reports_zero_rows(sample_metadata):
    model = _trials_model(sample_metadata, count=1, target=0)
    model.editor.delete_trial(0)
    model.revalidate()
    assert model.rowCount() == 0


def test_trial_ops_locked_or_bad(sample_metadata):
    model = _trials_model(sample_metadata)
    log = _spy(model)
    s0 = model.editor.schedule
    model.set_locked(True)
    assert model.duplicate_trial(1) == 1
    assert model.delete_trial(1) == 1
    assert model.move_trial(1, 1) == 1
    assert model.editor.schedule is s0
    assert log["reset"] == []
    model.set_locked(False)
    for call in (
        lambda: model.duplicate_trial(9),
        lambda: model.delete_trial(9),
        lambda: model.move_trial(0, -1),
    ):
        with pytest.raises(IndexError):
            call()
    assert log["reset"] == []


def test_set_rest_parses_and_stores(sample_metadata):
    model = _trials_model(sample_metadata, target=0)
    log = _spy(model)
    assert model.set_rest(0, "5.0") is True
    assert model.editor.schedule.trials[0].rest_s == 5.0
    assert log["changed"] == 1 and log["reset"] == []
    assert model.set_rest(0, " 2.0 s ") is True
    assert model.editor.schedule.trials[0].rest_s == 2.0


def test_set_rest_never_repairs(sample_metadata):
    model = _trials_model(sample_metadata, target=0)
    assert model.set_rest(0, "1.505") is True
    assert model.editor.schedule.trials[0].rest_s == 1.505
    issues = model.trial_issues(0)
    assert any(i.kind == ISSUE_NON_INTEGRAL_REST for i in issues)
    assert "Trial 1: rest time 1.505 s is not a whole number of samples at 100 Hz" in [
        i.format_line() for i in issues
    ]
    assert model.set_rest(0, "-1") is True
    assert model.editor.schedule.trials[0].rest_s == -1.0
    bad = [i for i in model.trial_issues(0) if i.kind == ISSUE_BAD_REST]
    assert bad and "rest time must be 0 s or more" in bad[0].format_line()


def test_set_rest_rejections(sample_metadata):
    model = _trials_model(sample_metadata, target=0)
    log = _spy(model)
    before = model.editor.schedule.trials[0].rest_s
    assert model.set_rest(0, "abc") is False
    assert log["rest"] == [0]
    assert model.editor.schedule.trials[0].rest_s == before
    model.set_locked(True)
    assert model.set_rest(0, "abc") is False
    assert log["rest"] == [0]
    assert model.set_rest(0, "3.0") is False
    assert model.editor.schedule.trials[0].rest_s == before
    model.set_locked(False)
    assert model.set_rest(9, "3.0") is False
    model.set_metadata(None)
    assert model.set_rest(0, "3.0") is False
    assert model.editor.schedule.trials[0].rest_s == before
