"""Schedule tab tests for Plan 03.1-05, adapted to trials in Plan 03.1-10.

SCHED-08 (D-21..D-24, D-26): every step-level behaviour is exercised inside the
expanded trial; the zero-trial state and the trial accordion itself are covered
in tests/test_schedule_tab_trials.py.

Covers SCHED-01/02 (manual building with the five toolbar controls, new steps
at the library duration with every variable None: D-05, S-01; no confirmation:
S-02; Add Step accent: S-04; no randomize/blocks/repeat/save/load: D-09, D-10),
SCHED-03 (columns from metadata), SCHED-04 (VALID/INVALID chip and complete
issue list), SCHED-05 / D-14 (a library change re-validates and never resets
the schedule or editor), D-15 (locked presentation over model-level
enforcement), D-01 (a quick check is just a one-step schedule) and the
03.1-UI-SPEC layout, interaction and copy contracts.
"""

from __future__ import annotations

import dataclasses
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QWidget,
)

from perturbation_ui.backend.library.models import VariableInfo
from perturbation_ui.backend.schedule import ExperimentSchedule
from perturbation_ui.widgets.tabs.schedule_feedback import DURATION_HINT, SEMANTICS_NOTE
from perturbation_ui.widgets.tabs.schedule_tab import (
    EMPTY_BODY,
    LOCKED_NOTE,
    NO_STEPS_BODY,
    ScheduleTab,
)
from perturbation_ui.widgets.tabs.schedule_table import DURATION_COLUMN, LOCKED_TOOLTIP

BUTTONS = (
    ("addStepButton", "Add Step"),
    ("duplicateStepButton", "Duplicate Step"),
    ("deleteStepButton", "Delete Step"),
    ("moveStepUpButton", "Move Step Up"),
    ("moveStepDownButton", "Move Step Down"),
)
TOOLTIPS = {
    "addStepButton": (
        "Add a step at the end of this trial. New steps start with every variable set to None."
    ),
    "duplicateStepButton": "Insert a copy of the selected step right after it",
    "deleteStepButton": "Remove the selected step from this trial",
    "moveStepUpButton": "Move the selected step earlier in this trial",
    "moveStepDownButton": "Move the selected step later in this trial",
}
TIMING_NOTE = (
    "Waveforms in this library are 2.0 s long at 100 Hz. "
    "Step durations and rest times must be a multiple of 0.01 s."
)


# --- helpers -----------------------------------------------------------------


def _make_tab(qtbot, backend, size=(1280, 800)):
    tab = ScheduleTab(backend)
    qtbot.addWidget(tab)
    tab.resize(*size)
    tab.show()
    qtbot.waitExposed(tab)
    return tab


def _child(widget, cls, name):
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _button(tab, name) -> QPushButton:
    return _child(tab, QPushButton, name)


def _label_text(tab, name) -> str:
    return _child(tab, QLabel, name).text()


def _visible(tab, name) -> bool:
    return _child(tab, QWidget, name).isVisibleTo(tab)


def _chip(tab) -> str:
    return _label_text(tab, "scheduleValidationChip")


def _summary(tab) -> str:
    return _label_text(tab, "scheduleSummary")


def _issue_text(tab) -> str:
    return _label_text(tab, "scheduleIssueList")


def _column(tab, variable) -> int:
    model = tab.table_model
    for column in range(model.columnCount()):
        if model.variable_for_column(column) == variable:
            return column
    raise AssertionError(f"no column for {variable}")


def _type_duration(tab, row, text):
    edit = tab.table_view.editor_at(row, DURATION_COLUMN)
    assert isinstance(edit, QLineEdit)
    edit.setText(text)
    edit.editingFinished.emit()


def _combo(tab, row, variable) -> QComboBox:
    combo = tab.table_view.editor_at(row, _column(tab, variable))
    assert isinstance(combo, QComboBox)
    return combo


def _choose(tab, row, variable, profile):
    combo = _combo(tab, row, variable)
    combo.setCurrentIndex(combo.findData(profile))
    combo.activated.emit(combo.currentIndex())


def _steps(tab):
    """The expanded trial's steps."""
    return tab.schedule_editor.schedule.trials[tab.expanded_trial()].steps


def _add(tab, n=1):
    if tab.expanded_trial() is None:
        _button(tab, "addTrialButton").click()
    for _ in range(n):
        _button(tab, "addStepButton").click()


def _without_profile(metadata, variable, profile):
    variables = tuple(
        dataclasses.replace(v, profiles=tuple(p for p in v.profiles if p != profile))
        if v.name == variable
        else v
        for v in metadata.variables
    )
    return dataclasses.replace(metadata, variables=variables)


def _all_texts(tab):
    texts = [lbl.text() for lbl in tab.findChildren(QLabel)]
    texts += [b.text() for b in tab.findChildren(QPushButton)]
    texts += [w.toolTip() for w in tab.findChildren(QWidget)]
    return texts


# --- empty_states ------------------------------------------------------------


def test_empty_states_heading_body_and_no_toolbar(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)

    assert _label_text(tab, "scheduleEmptyHeading") == "No library loaded"
    assert _label_text(tab, "scheduleEmptyBody") == EMPTY_BODY
    assert EMPTY_BODY == "Load a valid perturbation library in the Setup tab to build a schedule."
    assert _visible(tab, "scheduleEmptyPage")
    assert not _visible(tab, "scheduleToolbar")
    assert not _visible(tab, "scheduleContent")

    tab.on_library_changed("INVALID")
    assert _label_text(tab, "scheduleEmptyHeading") == "Library Invalid"
    assert _label_text(tab, "scheduleEmptyBody") == EMPTY_BODY


def test_empty_state_defensive_metadata_with_invalid_status(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)

    tab.on_library_changed("INVALID")  # backend still holds metadata

    assert _visible(tab, "scheduleEmptyPage")
    assert _label_text(tab, "scheduleEmptyHeading") == "Library Invalid"
    assert tab.table_model.metadata is None


@pytest.mark.parametrize("size", [(1280, 800), (700, 500)])
def test_empty_state_labels_are_not_clipped(qtbot, stub_backend, size):
    tab = _make_tab(qtbot, stub_backend, size)

    body = _child(tab, QLabel, "scheduleEmptyBody")
    heading = _child(tab, QLabel, "scheduleEmptyHeading")
    assert body.geometry().width() > 100
    assert body.geometry().height() >= body.heightForWidth(body.geometry().width())
    assert heading.geometry().height() >= heading.sizeHint().height()


# --- no_steps ----------------------------------------------------------------


def test_no_steps_page_with_valid_library(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _button(tab, "addTrialButton").click()

    assert _visible(tab, "scheduleContent")
    assert not _visible(tab, "scheduleEmptyPage")
    assert _visible(tab, "scheduleNoStepsPage")
    assert not _visible(tab, "scheduleTable")
    assert _label_text(tab, "scheduleNoStepsHeading") == "No steps yet"
    assert _label_text(tab, "scheduleNoStepsBody") == NO_STEPS_BODY
    assert NO_STEPS_BODY == (
        "Click Add Step to build this trial. "
        "Each step sets a duration and a perturbation profile for every variable."
    )
    assert _chip(tab) == "INVALID"
    assert not tab.is_valid()
    assert _summary(tab) == "1 trial · 0 steps · Total duration 0.0 s · Total rest 0.0 s"
    note = _label_text(tab, "scheduleSemanticsNote")
    assert note.startswith(SEMANTICS_NOTE)
    assert TIMING_NOTE in note


# --- toolbar -----------------------------------------------------------------


def test_toolbar_has_exactly_five_buttons_with_spec_tooltips(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _button(tab, "addTrialButton").click()
    toolbar = _child(tab, QWidget, "scheduleToolbar")

    buttons = toolbar.findChildren(QPushButton)
    assert [b.text() for b in buttons] == [text for _, text in BUTTONS]
    assert [b.objectName() for b in buttons] == [name for name, _ in BUTTONS]
    for name, tooltip in TOOLTIPS.items():
        assert _button(tab, name).toolTip() == tooltip
    banned = re.compile(r"(?i)random|block|repeat|quick|save|load")
    for button in tab.findChildren(QPushButton):
        assert not banned.search(button.text()), button.text()


# --- add_step ----------------------------------------------------------------


def test_add_step_appends_selects_and_focuses_duration(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.activateWindow()

    _add(tab)

    assert _visible(tab, "scheduleTable")
    assert not _visible(tab, "scheduleNoStepsPage")
    assert tab.table_model.rowCount() == 1
    assert tab.table_view.editor_at(0, DURATION_COLUMN).text() == "2.0"
    for variable in ("force_x", "force_y", "elbow_torque"):
        assert _combo(tab, 0, variable).currentText() == "None"
    assert _steps(tab)[0].perturbations == {
        "force_x": None,
        "force_y": None,
        "elbow_torque": None,
    }
    assert tab.table_view.selected_row() == 0
    edit = tab.table_view.editor_at(0, DURATION_COLUMN)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is edit or edit.hasFocus())
    assert _chip(tab) == "VALID"
    assert tab.is_valid()
    assert _summary(tab) == "1 trial · 1 step · Total duration 2.0 s · Total rest 0.0 s"


def test_quick_check_is_a_schedule(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)

    _add(tab)
    _type_duration(tab, 0, "1.0")
    _choose(tab, 0, "elbow_torque", "C")

    assert _chip(tab) == "VALID"
    assert _summary(tab) == "1 trial · 1 step · Total duration 1.0 s · Total rest 0.0 s"
    schedule = tab.schedule_editor.schedule
    assert isinstance(schedule, ExperimentSchedule)
    assert len(schedule.trials) == 1
    assert len(schedule.trials[0].steps) == 1
    assert schedule.trials[0].steps[0].duration_s == 1.0
    assert schedule.trials[0].steps[0].perturbations["elbow_torque"] == "C"


def test_four_step_example_schedule(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)

    _add(tab, 4)
    for row, duration in enumerate(("5.0", "2.0", "3.0", "2.0")):
        _type_duration(tab, row, duration)
    _choose(tab, 1, "force_x", "C")
    _choose(tab, 1, "elbow_torque", "A")
    _choose(tab, 2, "force_y", "B")
    _choose(tab, 3, "elbow_torque", "D")

    assert _chip(tab) == "VALID"
    assert _summary(tab) == "1 trial · 4 steps · Total duration 12.0 s · Total rest 0.0 s"
    steps = _steps(tab)
    assert [s.duration_s for s in steps] == [5.0, 2.0, 3.0, 2.0]
    assert steps[1].perturbations["force_x"] == "C"
    assert steps[1].perturbations["force_y"] is None


# --- enable_rules ------------------------------------------------------------


def test_enable_rules(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    selection_buttons = (
        "duplicateStepButton",
        "deleteStepButton",
        "moveStepUpButton",
        "moveStepDownButton",
    )

    assert _button(tab, "addTrialButton").isEnabled()
    assert not _button(tab, "addStepButton").isEnabled()  # no trial is expanded
    for name in selection_buttons:
        assert not _button(tab, name).isEnabled(), name

    _button(tab, "addTrialButton").click()
    assert _button(tab, "addStepButton").isEnabled()
    for name in selection_buttons:
        assert not _button(tab, name).isEnabled(), name

    _add(tab, 3)
    tab.table_view.select_row(None)
    assert tab.table_view.selected_row() is None
    for name in selection_buttons:
        assert not _button(tab, name).isEnabled(), name

    tab.table_view.select_row(0)
    assert _button(tab, "duplicateStepButton").isEnabled()
    assert _button(tab, "deleteStepButton").isEnabled()
    assert not _button(tab, "moveStepUpButton").isEnabled()
    assert _button(tab, "moveStepDownButton").isEnabled()

    tab.table_view.select_row(2)
    assert _button(tab, "moveStepUpButton").isEnabled()
    assert not _button(tab, "moveStepDownButton").isEnabled()

    tab.on_library_changed("INVALID")
    assert not _button(tab, "addStepButton").isEnabled()
    assert not _button(tab, "addTrialButton").isEnabled()


def test_add_disabled_without_library(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)

    assert not _button(tab, "addStepButton").isEnabled()
    assert not _button(tab, "addTrialButton").isEnabled()


# --- structural --------------------------------------------------------------


@pytest.fixture
def no_dialogs(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("no confirmation dialog may be shown (S-02)")

    for name in ("question", "warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, name, fail)
    monkeypatch.setattr(QMessageBox, "exec", fail)


def test_structural_actions_select_the_right_row(qtbot, loaded_stub_backend, no_dialogs):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab, 3)
    for row, duration in enumerate(("1.0", "2.0", "3.0")):
        _type_duration(tab, row, duration)
    _choose(tab, 1, "force_x", "B")

    tab.table_view.select_row(1)
    _button(tab, "duplicateStepButton").click()
    steps = _steps(tab)
    assert len(steps) == 4
    assert steps[2] == steps[1]
    assert tab.table_view.selected_row() == 2

    tab.table_view.select_row(1)
    _button(tab, "deleteStepButton").click()
    assert [s.duration_s for s in _steps(tab)] == [1.0, 2.0, 3.0]
    assert tab.table_view.selected_row() == 1

    tab.table_view.select_row(0)
    _button(tab, "moveStepDownButton").click()
    assert [s.duration_s for s in _steps(tab)] == [2.0, 1.0, 3.0]
    assert tab.table_view.selected_row() == 1

    _button(tab, "moveStepUpButton").click()
    assert [s.duration_s for s in _steps(tab)] == [1.0, 2.0, 3.0]
    assert tab.table_view.selected_row() == 0

    tab.table_view.select_row(2)
    _button(tab, "deleteStepButton").click()
    assert tab.table_view.selected_row() == 1
    assert _summary(tab) == "1 trial · 2 steps · Total duration 3.0 s · Total rest 0.0 s"


def test_deleting_only_step_shows_no_steps_page(qtbot, loaded_stub_backend, no_dialogs):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab)

    _button(tab, "deleteStepButton").click()

    assert _steps(tab) == ()
    assert tab.table_view.selected_row() is None
    assert _visible(tab, "scheduleNoStepsPage")
    assert not _visible(tab, "scheduleTable")
    assert _chip(tab) == "INVALID"
    assert _summary(tab) == "1 trial · 0 steps · Total duration 0.0 s · Total rest 0.0 s"


# --- invalid_duration --------------------------------------------------------


def test_invalid_duration_flags_and_hint(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab)

    _type_duration(tab, 0, "0.105")

    assert _chip(tab) == "INVALID"
    assert _visible(tab, "scheduleIssuePanel")
    assert "✕ Trial 1 / Step 1: 0.105 s is not a whole number of samples at 100 Hz" in _issue_text(tab)
    edit = tab.table_view.editor_at(0, DURATION_COLUMN)
    assert edit.property("invalid") is True
    model = tab.table_model
    assert model.data(model.index(0, 0)) == "1 ✕"
    assert not _visible(tab, "scheduleHint")

    _type_duration(tab, 0, "abc")
    assert _visible(tab, "scheduleHint")
    assert _label_text(tab, "scheduleHint") == DURATION_HINT
    assert edit.text() == "0.105"
    assert _steps(tab)[0].duration_s == 0.105

    _type_duration(tab, 0, "2.0")
    assert not _visible(tab, "scheduleHint")
    assert _chip(tab) == "VALID"
    assert not _visible(tab, "scheduleIssuePanel")


# --- library_change ----------------------------------------------------------


def test_library_change_starts_an_empty_schedule(qtbot, loaded_stub_backend, sample_metadata):
    tab = _make_tab(qtbot, loaded_stub_backend)
    editor = tab.schedule_editor
    model = tab.table_model
    _add(tab)
    _choose(tab, 0, "elbow_torque", "D")
    assert _chip(tab) == "VALID"

    loaded_stub_backend.metadata = _without_profile(sample_metadata, "elbow_torque", "D")
    tab.on_library_changed("VALID")

    assert tab.schedule_editor is editor
    assert tab.table_model is model
    assert editor.schedule.trials == ()
    assert tab.expanded_trial() is None
    assert tab.trial_step_selection(0) is None
    assert _visible(tab, "scheduleNoTrialsPage")
    assert not _visible(tab, "scheduleIssuePanel")
    assert _summary(tab) == "0 trials · 0 steps · Total duration 0.0 s · Total rest 0.0 s"


def test_library_change_with_new_variable_shows_no_stale_issues(
    qtbot, loaded_stub_backend, sample_metadata
):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab)
    extra = VariableInfo("force_z", "N", "force_z.csv", ("A",), 200, None, None)
    loaded_stub_backend.metadata = dataclasses.replace(
        sample_metadata, variables=sample_metadata.variables + (extra,)
    )

    tab.on_library_changed("VALID")

    assert tab.schedule_editor.schedule.trials == ()
    assert "force_z" not in _issue_text(tab)
    assert not _visible(tab, "scheduleIssuePanel")

    _add(tab)
    assert tab.table_model.columnCount() == 6
    assert tab.table_model.variable_for_column(5) == "force_z"
    assert _combo(tab, 0, "force_z").currentText() == "None"
    assert _chip(tab) == "VALID"


def test_library_cleared_empties_schedule(qtbot, loaded_stub_backend, sample_metadata):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab, 2)

    loaded_stub_backend.metadata = None
    tab.on_library_changed("NOT LOADED")

    assert _visible(tab, "scheduleEmptyPage")
    assert not _visible(tab, "scheduleToolbar")
    assert _label_text(tab, "scheduleEmptyHeading") == "No library loaded"
    assert tab.schedule_editor.schedule.trials == ()
    assert not tab.is_valid()

    loaded_stub_backend.metadata = sample_metadata
    tab.on_library_changed("VALID")

    assert _visible(tab, "scheduleContent")
    assert _visible(tab, "scheduleNoTrialsPage")
    assert tab.schedule_editor.schedule.trials == ()


def test_library_change_never_clears_a_locked_schedule(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab, 2)
    before = tab.schedule_editor.schedule
    tab.set_locked(True)

    tab.on_library_changed("VALID")

    assert tab.schedule_editor.schedule is before


def test_working_library_edit_keeps_schedule_unless_variables_change(
    qtbot, loaded_stub_backend, sample_metadata
):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab)
    _choose(tab, 0, "elbow_torque", "D")
    before = tab.schedule_editor.schedule

    loaded_stub_backend.metadata = _without_profile(sample_metadata, "elbow_torque", "D")
    tab.on_working_library_changed()

    assert tab.schedule_editor.schedule is before
    assert (
        "✕ Trial 1 / Step 1 / elbow_torque: profile D is not in the loaded library" in _issue_text(tab)
    )

    extra = VariableInfo("force_z", "N", "force_z.csv", ("A",), 200, None, None)
    loaded_stub_backend.metadata = dataclasses.replace(
        sample_metadata, variables=sample_metadata.variables + (extra,)
    )
    tab.on_working_library_changed()

    assert tab.schedule_editor.schedule.trials == ()
    assert not _visible(tab, "scheduleIssuePanel")


def test_issue_panel_scrolls_with_the_trials(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab)
    _type_duration(tab, 0, "0.105")

    panel = _child(tab, QWidget, "scheduleIssuePanel")
    assert _visible(tab, "scheduleIssuePanel")
    assert tab.trial_list.widget().isAncestorOf(panel)
    sections = tab.trial_list.sections()
    assert panel.geometry().top() >= sections[-1].geometry().bottom()


def test_library_fetch_failure_changes_nothing(qtbot, loaded_stub_backend, monkeypatch):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab)
    metadata = tab.table_model.metadata
    schedule = tab.schedule_editor.schedule

    def boom():
        raise RuntimeError("backend down")

    monkeypatch.setattr(loaded_stub_backend, "get_library_metadata", boom)
    with pytest.raises(RuntimeError):
        tab.on_library_changed("VALID")

    assert tab.table_model.metadata is metadata
    assert tab.schedule_editor.schedule is schedule
    assert _visible(tab, "scheduleContent")


def test_injected_editor_is_used(qtbot, loaded_stub_backend):
    from perturbation_ui.backend.schedule import ScheduleEditor

    editor = ScheduleEditor()
    tab = ScheduleTab(loaded_stub_backend, editor)
    qtbot.addWidget(tab)

    assert tab.schedule_editor is editor
    assert tab.table_model.editor is editor


# --- locked ------------------------------------------------------------------


def test_locked_presentation_both_directions(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab, 3)
    tab.table_view.select_row(1)
    seen: list[bool] = []
    tab.locked_changed.connect(seen.append)

    tab.set_locked(True)

    for name, _ in BUTTONS:
        assert not _button(tab, name).isEnabled(), name
        assert LOCKED_TOOLTIP in _button(tab, name).toolTip()
    assert not _button(tab, "addTrialButton").isEnabled()
    assert LOCKED_TOOLTIP in _button(tab, "addTrialButton").toolTip()
    assert _visible(tab, "scheduleLockedChip")
    assert _visible(tab, "scheduleLockedNote")
    assert _label_text(tab, "scheduleLockedNote") == LOCKED_NOTE
    assert LOCKED_NOTE == (
        "The schedule is locked while an experiment is running and cannot be edited."
    )
    assert tab.schedule_editor.locked
    model = tab.table_model
    assert model.setData(model.index(0, DURATION_COLUMN), "3.0") is False
    assert _steps(tab)[0].duration_s == 2.0
    assert tab.table_view.selected_row() == 1
    tab.table_view.select_row(2)
    assert tab.table_view.selected_row() == 2
    for name, _ in BUTTONS:
        assert not _button(tab, name).isEnabled(), name

    tab.set_locked(True)  # no change -> no second signal
    tab.set_locked(False)

    assert seen == [True, False]
    assert not tab.schedule_editor.locked
    assert not _visible(tab, "scheduleLockedChip")
    assert not _visible(tab, "scheduleLockedNote")
    assert tab.table_view.selected_row() == 2
    for name, tooltip in TOOLTIPS.items():
        assert _button(tab, name).toolTip() == tooltip
    assert _button(tab, "addTrialButton").isEnabled()
    assert _button(tab, "addTrialButton").toolTip() == (
        "Add an empty trial at the end of the schedule"
    )
    assert _button(tab, "addStepButton").isEnabled()
    assert _button(tab, "duplicateStepButton").isEnabled()
    assert _button(tab, "moveStepUpButton").isEnabled()
    assert not _button(tab, "moveStepDownButton").isEnabled()
    assert model.setData(model.index(0, DURATION_COLUMN), "3.0") is True


def test_locked_injected_editor_is_presented_locked(qtbot, loaded_stub_backend):
    from perturbation_ui.backend.schedule import ScheduleEditor

    editor = ScheduleEditor()
    editor.set_locked(True)
    tab = ScheduleTab(loaded_stub_backend, editor)
    qtbot.addWidget(tab)
    tab.show()
    qtbot.waitExposed(tab)

    assert _visible(tab, "scheduleLockedChip")
    assert _visible(tab, "scheduleLockedNote")
    for name, _ in BUTTONS:
        assert not _button(tab, name).isEnabled(), name
        assert _button(tab, name).toolTip() == LOCKED_TOOLTIP
    assert not _button(tab, "addTrialButton").isEnabled()
    assert _button(tab, "addTrialButton").toolTip() == LOCKED_TOOLTIP


# --- escape ------------------------------------------------------------------


def test_archive_names_render_literally(qtbot, loaded_stub_backend, sample_metadata):
    hostile = VariableInfo("<b>x</b>", "N", "x.csv", ("A", "B"), 200, None, None)
    loaded_stub_backend.metadata = dataclasses.replace(sample_metadata, variables=(hostile,))
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add(tab)
    _choose(tab, 0, "<b>x</b>", "A")

    assert tab.table_model.headerData(2, Qt.Orientation.Horizontal) == "<b>x</b>"

    loaded_stub_backend.metadata = _without_profile(loaded_stub_backend.metadata, "<b>x</b>", "A")
    tab.on_working_library_changed()

    assert "✕ Trial 1 / Step 1 / <b>x</b>: profile A is not in the loaded library" in _issue_text(tab)
    for label in tab.findChildren(QLabel):
        assert label.textFormat() == Qt.TextFormat.PlainText, label.objectName()

    loaded_stub_backend.metadata = None
    tab.on_library_changed("NOT LOADED")
    for label in tab.findChildren(QLabel):
        assert label.textFormat() == Qt.TextFormat.PlainText, label.objectName()


# --- terminology -------------------------------------------------------------


def test_terminology_never_uses_banned_words(qtbot, stub_backend, loaded_stub_backend):
    banned = ("quick test", "run list", "protocol")
    empty_tab = _make_tab(qtbot, stub_backend)
    full_tab = _make_tab(qtbot, loaded_stub_backend)
    _add(full_tab, 2)
    _type_duration(full_tab, 0, "0.105")

    states = [_all_texts(empty_tab), _all_texts(full_tab)]
    full_tab.set_locked(True)
    states.append(_all_texts(full_tab))

    for texts in states:
        for text in texts:
            assert not any(b in text.lower() for b in banned), text
