"""Walking-slice tests for the trial-level Schedule tab (SCHED-08).

Covers D-21 (the schedule is an ordered list of trials; a row is a step, never a
trial), D-22 (one shared step section under the expanded trial: T-01, T-02),
D-24 (aggregated issues with Trial/Step prefixes, per-trial chips, library
change keeps every trial), D-26 / T-05 (zero trials at start, nothing
auto-created), T-04 (focus moves to Add Step after Add Trial) and the
03.1-UI-SPEC "Trial Level" copy contract.
"""

from __future__ import annotations

import dataclasses

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from perturbation_ui.widgets.tabs.schedule_tab import (
    ADD_TRIAL_TEXT,
    ADD_TRIAL_TOOLTIP,
    NO_STEPS_BODY,
    NO_TRIALS_BODY,
    NO_TRIALS_HEADING,
    ScheduleTab,
)
from perturbation_ui.widgets.tabs.schedule_table import DURATION_COLUMN

EMPTY_FOOTER = "0 trials · 0 steps · Total duration 0.0 s · Total rest 0.0 s"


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


def _section(tab, index):
    return tab.trial_list.sections()[index]


def _toggle(tab, index):
    return _section(tab, index).toggle


def _expand(tab, index):
    if tab.expanded_trial() != index:
        _toggle(tab, index).click()
    assert tab.expanded_trial() == index


def _steps(tab):
    return tab.schedule_editor.schedule.trials[tab.expanded_trial()].steps


def _add_trial(tab):
    _button(tab, "addTrialButton").click()


def _add_steps(tab, n=1):
    for _ in range(n):
        _button(tab, "addStepButton").click()


def _type_duration(tab, row, text):
    edit = tab.table_view.editor_at(row, DURATION_COLUMN)
    assert isinstance(edit, QLineEdit)
    edit.setText(text)
    edit.editingFinished.emit()


def _column(tab, variable) -> int:
    model = tab.table_model
    for column in range(model.columnCount()):
        if model.variable_for_column(column) == variable:
            return column
    raise AssertionError(f"no column for {variable}")


def _combo(tab, row, variable) -> QComboBox:
    combo = tab.table_view.editor_at(row, _column(tab, variable))
    assert isinstance(combo, QComboBox)
    return combo


def _choose(tab, row, variable, profile):
    combo = _combo(tab, row, variable)
    combo.setCurrentIndex(combo.findData(profile))
    combo.activated.emit(combo.currentIndex())


def _without_profile(metadata, variable, profile):
    variables = tuple(
        dataclasses.replace(v, profiles=tuple(p for p in v.profiles if p != profile))
        if v.name == variable
        else v
        for v in metadata.variables
    )
    return dataclasses.replace(metadata, variables=variables)


# --- tests -------------------------------------------------------------------


def test_no_trials_page(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)

    assert _visible(tab, "scheduleContent")
    assert _visible(tab, "scheduleNoTrialsPage")
    assert not _visible(tab, "scheduleTrialScroll")
    assert _label_text(tab, "scheduleNoTrialsHeading") == "No trials yet"
    assert NO_TRIALS_HEADING == "No trials yet"
    assert _label_text(tab, "scheduleNoTrialsBody") == NO_TRIALS_BODY
    assert NO_TRIALS_BODY == (
        "Click Add Trial to start the schedule. "
        "Each trial is a list of steps with a rest time before it starts."
    )
    assert _chip(tab) == "INVALID"
    assert not tab.is_valid()
    assert _issue_text(tab) == "✕ Schedule: add at least one trial"
    assert _summary(tab) == EMPTY_FOOTER
    assert tab.expanded_trial() is None
    assert tab.schedule_editor.schedule.trials == ()  # nothing auto-created
    assert not _visible(tab, "scheduleTrialBody")
    assert not _visible(tab, "addStepButton")
    add = _button(tab, "addTrialButton")
    assert add.text() == ADD_TRIAL_TEXT == "Add Trial"
    assert add.toolTip() == ADD_TRIAL_TOOLTIP == "Add an empty trial at the end of the schedule"
    assert add.isEnabled()


def test_add_trial(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.activateWindow()

    _add_trial(tab)

    assert tab.schedule_editor.schedule.trials[0].steps == ()
    assert tab.schedule_editor.schedule.trials[0].rest_s == 0.0
    assert tab.expanded_trial() == 0
    section = _section(tab, 0)
    assert section.toggle.text() == "▼ Trial 1"
    assert section.summary.text() == "· 0 steps · 0.0 s"
    assert section.chip.text() == "INVALID"
    assert section.rest_edit.text() == "0.0"
    assert _visible(tab, "scheduleNoStepsPage")
    assert not _visible(tab, "scheduleTable")
    assert _label_text(tab, "scheduleNoStepsHeading") == "No steps yet"
    assert _label_text(tab, "scheduleNoStepsBody") == NO_STEPS_BODY
    assert "✕ Trial 1: add at least one step" in _issue_text(tab)
    assert _child(tab, QWidget, "scheduleTrialBody").parentWidget() is section
    assert _visible(tab, "scheduleTrialBody")
    add_step = _button(tab, "addStepButton")
    assert add_step.isVisibleTo(tab)
    qtbot.waitUntil(lambda: add_step.hasFocus() or QApplication.focusWidget() is add_step)


def test_happy_path(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add_trial(tab)
    _add_steps(tab)
    _choose(tab, 0, "elbow_torque", "C")

    section = _section(tab, 0)
    assert section.summary.text() == "· 1 step · 2.0 s"
    assert section.chip.text() == "VALID"
    assert _chip(tab) == "VALID"
    assert tab.is_valid()
    assert _summary(tab) == "1 trial · 1 step · Total duration 2.0 s · Total rest 0.0 s"
    assert not _visible(tab, "scheduleIssuePanel")
    assert not _visible(tab, "scheduleNoTrialsPage")


def test_two_trials_share_one_step_section(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add_trial(tab)
    _add_steps(tab)
    _choose(tab, 0, "elbow_torque", "C")
    first = tab.schedule_editor.schedule.trials[0]
    body = _child(tab, QWidget, "scheduleTrialBody")

    _add_trial(tab)

    assert tab.expanded_trial() == 1
    assert _toggle(tab, 0).text() == "▶ Trial 1"
    assert _toggle(tab, 1).text() == "▼ Trial 2"
    assert body.parentWidget() is _section(tab, 1)
    assert tab.table_model.rowCount() == 0

    _add_steps(tab)
    _type_duration(tab, 0, "4.0")
    _choose(tab, 0, "force_x", "A")
    assert tab.schedule_editor.schedule.trials[0] is first  # edits never leak
    assert _steps(tab)[0].duration_s == 4.0
    assert _summary(tab) == "2 trials · 2 steps · Total duration 6.0 s · Total rest 0.0 s"

    _toggle(tab, 0).click()
    assert tab.expanded_trial() == 0
    assert _toggle(tab, 0).text() == "▼ Trial 1"
    assert _toggle(tab, 1).text() == "▶ Trial 2"
    assert body.parentWidget() is _section(tab, 0)
    assert tab.table_model.rowCount() == 1
    assert _steps(tab)[0].perturbations["elbow_torque"] == "C"

    chip_before, issues_before = _chip(tab), _issue_text(tab)
    schedule_before = tab.schedule_editor.schedule
    _toggle(tab, 0).click()  # collapse all
    assert tab.expanded_trial() is None
    assert not body.isVisibleTo(tab)
    assert not _visible(tab, "addStepButton")
    assert not _visible(tab, "deleteStepButton")
    assert _toggle(tab, 0).text() == "▶ Trial 1"
    assert _chip(tab) == chip_before
    assert _issue_text(tab) == issues_before
    assert tab.schedule_editor.schedule is schedule_before  # viewing is not editing


def test_aggregated_issues_survive_collapse(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add_trial(tab)
    _add_steps(tab)
    _add_trial(tab)
    _add_steps(tab)
    _type_duration(tab, 0, "0.105")

    line = "✕ Trial 2 / Step 1: 0.105 s is not a whole number of samples at 100 Hz"
    assert line in _issue_text(tab)
    assert _section(tab, 0).chip.text() == "VALID"
    assert _section(tab, 1).chip.text() == "INVALID"
    assert _chip(tab) == "INVALID"

    _toggle(tab, 1).click()  # collapse all
    assert tab.expanded_trial() is None
    assert line in _issue_text(tab)
    assert _section(tab, 1).chip.text() == "INVALID"
    assert _chip(tab) == "INVALID"
    assert _visible(tab, "scheduleIssuePanel")


def test_library_change_keeps_every_trial(qtbot, loaded_stub_backend, sample_metadata):
    tab = _make_tab(qtbot, loaded_stub_backend)
    editor = tab.schedule_editor
    _add_trial(tab)
    _add_steps(tab)
    _add_trial(tab)
    _add_steps(tab)
    _choose(tab, 0, "elbow_torque", "D")
    assert _chip(tab) == "VALID"
    before = editor.schedule

    loaded_stub_backend.metadata = _without_profile(sample_metadata, "elbow_torque", "D")
    tab.on_library_changed("VALID")

    assert tab.schedule_editor is editor
    assert editor.schedule is before
    assert tab.expanded_trial() == 1
    assert _section(tab, 0).chip.text() == "VALID"
    assert _section(tab, 1).chip.text() == "INVALID"
    assert _chip(tab) == "INVALID"
    assert (
        "✕ Trial 2 / Step 1 / elbow_torque: profile D is not in the loaded library"
        in _issue_text(tab)
    )

    loaded_stub_backend.metadata = None
    tab.on_library_changed("NOT LOADED")

    assert _visible(tab, "scheduleEmptyPage")
    assert _label_text(tab, "scheduleEmptyKeptSteps") == (
        "Your 2 trials are kept and will be checked against the next library you load."
    )
    assert editor.schedule is before

    loaded_stub_backend.metadata = sample_metadata
    tab.on_library_changed("VALID")

    assert editor.schedule is before
    assert tab.expanded_trial() == 1
    assert _chip(tab) == "VALID"
    assert _section(tab, 1).chip.text() == "VALID"


def test_row_is_never_called_a_trial(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add_trial(tab)
    _add_steps(tab, 2)
    model = tab.table_model

    assert model.headerData(0, Qt.Orientation.Horizontal) == "Step"
    for row in range(model.rowCount()):
        for column in range(1, model.columnCount()):
            editor = tab.table_view.editor_at(row, column)
            assert editor.accessibleName().startswith("Step "), editor.accessibleName()


def test_body_stays_hosted_across_syncs(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    tab.activateWindow()
    _add_trial(tab)
    _add_steps(tab, 2)
    _expand(tab, 0)
    body = _child(tab, QWidget, "scheduleTrialBody")
    parent = body.parentWidget()
    combo = _combo(tab, 1, "force_x")
    combo.setFocus(Qt.FocusReason.OtherFocusReason)
    qtbot.waitUntil(combo.hasFocus)

    _choose(tab, 1, "force_x", "B")  # triggers a full sync

    assert body.parentWidget() is parent
    assert body.isVisibleTo(tab)
    assert _visible(tab, "scheduleToolbar")
    assert _combo(tab, 1, "force_x").hasFocus()

    _type_duration(tab, 0, "3.0")  # another full sync

    assert body.parentWidget() is parent
    assert body.isVisibleTo(tab)
    assert _visible(tab, "scheduleToolbar")
    assert _steps(tab)[0].duration_s == 3.0
    assert _steps(tab)[1].perturbations["force_x"] == "B"


def test_toggling_is_viewing_not_editing(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add_trial(tab)
    _add_steps(tab)
    _add_trial(tab)
    before = tab.schedule_editor.schedule
    changed = []
    tab.table_model.changed.connect(lambda: changed.append(True))

    _toggle(tab, 0).click()
    _toggle(tab, 1).click()
    _toggle(tab, 1).click()

    assert changed == []
    assert tab.schedule_editor.schedule is before
    assert tab.expanded_trial() is None


def test_add_trial_disabled_without_library(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)

    assert not _button(tab, "addTrialButton").isEnabled()
    _button(tab, "addTrialButton").click()  # a disabled button does nothing
    assert tab.schedule_editor.schedule.trials == ()


def test_add_trial_disabled_while_locked(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)

    assert _button(tab, "addTrialButton").isEnabled()
    tab.set_locked(True)
    assert not _button(tab, "addTrialButton").isEnabled()
    _button(tab, "addTrialButton").click()  # a disabled button does nothing
    assert tab.schedule_editor.schedule.trials == ()
    tab.set_locked(False)
    assert _button(tab, "addTrialButton").isEnabled()
