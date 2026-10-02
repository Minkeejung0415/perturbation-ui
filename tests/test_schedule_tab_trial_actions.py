"""Trial actions, delete confirmation and rest-time editing in the Schedule tab.

Covers SCHED-08, D-21..D-24, UI-SPEC T-01 (current trial), T-06 (Delete Trial
confirmation), T-08 (rest edit in the header), T-13 (rest issue lines) and S-02
(Delete Step stays unconfirmed).
"""

from __future__ import annotations

import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QWidget,
)

from perturbation_ui.widgets.tabs import schedule_tab
from perturbation_ui.widgets.tabs.schedule_feedback import REST_HINT
from perturbation_ui.widgets.tabs.schedule_tab import (
    DELETE_TRIAL_TEXT,
    DELETE_TRIAL_TOOLTIP,
    DUPLICATE_TRIAL_TEXT,
    DUPLICATE_TRIAL_TOOLTIP,
    KEEP_TRIAL_TEXT,
    MOVE_TRIAL_DOWN_TEXT,
    MOVE_TRIAL_DOWN_TOOLTIP,
    MOVE_TRIAL_UP_TEXT,
    MOVE_TRIAL_UP_TOOLTIP,
    ScheduleTab,
    build_delete_trial_confirmation,
    format_delete_trial_body,
    format_delete_trial_title,
)
from perturbation_ui.widgets.tabs.schedule_table import DURATION_COLUMN
from perturbation_ui.widgets.tabs.schedule_trials import REST_TOOLTIP

TRIAL_BUTTONS = (
    "addTrialButton",
    "duplicateTrialButton",
    "deleteTrialButton",
    "moveTrialUpButton",
    "moveTrialDownButton",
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


def _section(tab, index):
    return tab.trial_list.sections()[index]


def _toggle(tab, index):
    return _section(tab, index).toggle


def _expand(tab, index):
    if tab.expanded_trial() != index:
        _toggle(tab, index).click()
    assert tab.expanded_trial() == index


def _trials(tab):
    return tab.schedule_editor.schedule.trials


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


def _choose(tab, row, variable, profile):
    combo = tab.table_view.editor_at(row, _column(tab, variable))
    assert isinstance(combo, QComboBox)
    combo.setCurrentIndex(combo.findData(profile))
    combo.activated.emit(combo.currentIndex())


def _rest(tab, trial, text):
    edit = _section(tab, trial).rest_edit
    edit.setFocus(Qt.FocusReason.OtherFocusReason)
    edit.setText(text)
    edit.editingFinished.emit()


def _build(tab, step_counts):
    """Add one trial per entry with that many steps (default 2.0 s steps)."""
    for count in step_counts:
        _add_trial(tab)
        _add_steps(tab, count)


class _Recorder:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def __call__(self, parent, trial_number, step_count):
        self.calls.append((trial_number, step_count))
        return self.answer


def _fail_confirm(*args, **kwargs):
    raise AssertionError("no delete confirmation may be shown")


# --- tests -------------------------------------------------------------------


def test_trial_toolbar_has_exactly_five_buttons(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    toolbar = _child(tab, QWidget, "scheduleTrialToolbar")

    buttons = toolbar.findChildren(QPushButton)

    assert [b.objectName() for b in buttons] == list(TRIAL_BUTTONS)
    assert [b.text() for b in buttons] == [
        "Add Trial",
        "Duplicate Trial",
        "Delete Trial",
        "Move Trial Up",
        "Move Trial Down",
    ]
    assert DUPLICATE_TRIAL_TEXT == "Duplicate Trial"
    assert DELETE_TRIAL_TEXT == "Delete Trial"
    assert MOVE_TRIAL_UP_TEXT == "Move Trial Up"
    assert MOVE_TRIAL_DOWN_TEXT == "Move Trial Down"
    assert buttons[1].toolTip() == DUPLICATE_TRIAL_TOOLTIP == (
        "Insert a copy of the open trial, with all its steps and its rest time, right after it"
    )
    assert buttons[2].toolTip() == DELETE_TRIAL_TOOLTIP == (
        "Remove the open trial and all its steps from the schedule"
    )
    assert buttons[3].toolTip() == MOVE_TRIAL_UP_TOOLTIP == (
        "Move the open trial earlier in the schedule"
    )
    assert buttons[4].toolTip() == MOVE_TRIAL_DOWN_TOOLTIP == (
        "Move the open trial later in the schedule"
    )
    banned = re.compile(r"random|shuffle|block|repeat|save|load|generate", re.IGNORECASE)
    for button in tab.findChildren(QPushButton):
        assert not banned.search(button.text()), button.text()


def test_enable_rules(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)

    def enabled():
        return [_button(tab, name).isEnabled() for name in TRIAL_BUTTONS]

    assert enabled() == [True, False, False, False, False]
    _add_trial(tab)
    assert enabled() == [True, True, True, False, False]
    _add_trial(tab)
    _add_trial(tab)
    _expand(tab, 0)
    assert enabled() == [True, True, True, False, True]
    _expand(tab, 2)
    assert enabled() == [True, True, True, True, False]
    _expand(tab, 1)
    assert enabled() == [True, True, True, True, True]
    _toggle(tab, 1).click()  # collapse all
    assert tab.expanded_trial() is None
    assert enabled() == [True, False, False, False, False]


def test_all_trial_buttons_disabled_without_library(qtbot, stub_backend):
    tab = _make_tab(qtbot, stub_backend)

    assert [_button(tab, name).isEnabled() for name in TRIAL_BUTTONS] == [False] * 5


def test_duplicate_trial(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add_trial(tab)
    _add_steps(tab, 2)
    _type_duration(tab, 0, "1.0")
    _type_duration(tab, 1, "2.0")
    _choose(tab, 1, "force_x", "B")
    _rest(tab, 0, "5.0")
    tab.table_view.select_row(1)

    _button(tab, "duplicateTrialButton").click()

    trials = _trials(tab)
    assert len(trials) == 2
    assert trials[1] == trials[0]
    assert trials[1].rest_s == 5.0
    assert tab.expanded_trial() == 1
    assert _toggle(tab, 1).text() == "▼ Trial 2"
    assert _toggle(tab, 0).text() == "▶ Trial 1"
    assert tab.table_view.selected_row() == 1

    _type_duration(tab, 0, "4.0")
    assert trials[0].steps[0].duration_s == 1.0
    assert _trials(tab)[0].steps[0].duration_s == 1.0
    assert _trials(tab)[1].steps[0].duration_s == 4.0


def test_delete_trial_keep_changes_nothing(qtbot, loaded_stub_backend, monkeypatch):
    recorder = _Recorder(False)
    monkeypatch.setattr(schedule_tab, "confirm_delete_trial", recorder)
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1, 1, 3])
    _expand(tab, 1)
    _add_steps(tab, 2)  # trial 2 now has 3 steps
    tab.table_view.select_row(1)
    schedule = tab.schedule_editor.schedule

    _button(tab, "deleteTrialButton").click()

    assert recorder.calls == [(2, 3)]
    assert tab.schedule_editor.schedule is schedule
    assert tab.expanded_trial() == 1
    assert tab.table_view.selected_row() == 1


def test_delete_trial_confirmed(qtbot, loaded_stub_backend, monkeypatch):
    recorder = _Recorder(True)
    monkeypatch.setattr(schedule_tab, "confirm_delete_trial", recorder)
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1, 1, 2])
    third = _trials(tab)[2]
    _expand(tab, 1)

    _button(tab, "deleteTrialButton").click()

    assert len(_trials(tab)) == 2
    assert _trials(tab)[1] == third
    assert tab.expanded_trial() == 1

    _expand(tab, 1)
    _button(tab, "deleteTrialButton").click()  # last trial deleted
    assert len(_trials(tab)) == 1
    assert tab.expanded_trial() == 0

    _button(tab, "deleteTrialButton").click()  # the only trial
    assert _trials(tab) == ()
    assert tab.expanded_trial() is None
    assert _visible(tab, "scheduleNoTrialsPage")
    assert [c[0] for c in recorder.calls] == [2, 2, 1]


def test_delete_empty_trial_is_immediate(qtbot, loaded_stub_backend, monkeypatch):
    monkeypatch.setattr(schedule_tab, "confirm_delete_trial", _fail_confirm)
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add_trial(tab)
    _add_trial(tab)

    _button(tab, "deleteTrialButton").click()

    assert len(_trials(tab)) == 1
    assert tab.expanded_trial() == 0


def test_delete_confirmation_box(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)

    box, affirm, dismiss = build_delete_trial_confirmation(tab, 2, 3)
    qtbot.addWidget(box)

    assert box.windowTitle() == "Delete Trial 2?" == format_delete_trial_title(2)
    assert box.text() == "Trial 2 and its 3 steps will be removed. This cannot be undone."
    assert affirm.text() == "Delete Trial"
    assert dismiss.text() == KEEP_TRIAL_TEXT == "Keep Trial"
    assert box.buttonRole(affirm) == QMessageBox.ButtonRole.AcceptRole
    assert box.buttonRole(dismiss) == QMessageBox.ButtonRole.RejectRole
    assert box.defaultButton() is dismiss
    assert box.escapeButton() is dismiss

    single, _, _ = build_delete_trial_confirmation(tab, 1, 1)
    qtbot.addWidget(single)
    assert single.text() == "Trial 1 and its 1 step will be removed. This cannot be undone."
    assert format_delete_trial_body(1, 1) == single.text()


def test_move_trial_keeps_selection_and_renumbers(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1, 1, 1])
    for trial, duration in enumerate(("1.0", "0.105", "3.0")):
        _expand(tab, trial)
        _type_duration(tab, 0, duration)
        _choose(tab, 0, "elbow_torque", "C")
    _expand(tab, 1)
    tab.table_view.select_row(0)

    _button(tab, "moveTrialUpButton").click()

    assert _trials(tab)[0].steps[0].duration_s == 0.105
    assert tab.expanded_trial() == 0
    assert tab.table_view.selected_row() == 0
    issues = _issue_text(tab)
    assert "✕ Trial 1 / Step 1: 0.105 s is not a whole number of samples at 100 Hz" in issues
    assert "Trial 2 /" not in issues
    assert not _button(tab, "moveTrialUpButton").isEnabled()
    assert _button(tab, "moveTrialDownButton").isEnabled()

    _button(tab, "moveTrialDownButton").click()

    assert [t.steps[0].duration_s for t in _trials(tab)] == [1.0, 0.105, 3.0]
    assert tab.expanded_trial() == 1
    assert "✕ Trial 2 / Step 1: 0.105 s is not a whole number of samples at 100 Hz" in (
        _issue_text(tab)
    )


def test_rest_valid(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1])
    _choose(tab, 0, "elbow_torque", "C")

    _rest(tab, 0, "5.0")

    assert _trials(tab)[0].rest_s == 5.0
    assert _summary(tab).endswith("Total rest 5.0 s")
    assert _section(tab, 0).chip.text() == "VALID"
    assert _chip(tab) == "VALID"


def test_rest_invalid_is_stored_and_flagged(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1])
    _choose(tab, 0, "elbow_torque", "C")
    edit = _section(tab, 0).rest_edit

    _rest(tab, 0, "1.505")

    assert _trials(tab)[0].rest_s == 1.505
    assert edit.property("invalid") is True
    tip = edit.toolTip()
    line = "Trial 1: rest time 1.505 s is not a whole number of samples at 100 Hz"
    assert tip.startswith("<qt>")
    assert REST_TOOLTIP.format(t=1) in tip
    assert line in tip
    assert "✕" not in tip
    assert "✕ " + line in _issue_text(tab)
    assert _section(tab, 0).chip.text() == "INVALID"
    assert _chip(tab) == "INVALID"

    _rest(tab, 0, "-1")

    assert _trials(tab)[0].rest_s == -1.0
    assert "Trial 1: rest time must be 0 s or more" in edit.toolTip()
    assert "✕ Trial 1: rest time must be 0 s or more" in _issue_text(tab)

    _rest(tab, 0, "2.0")

    assert edit.property("invalid") is False
    assert edit.toolTip() == REST_TOOLTIP.format(t=1)
    assert _chip(tab) == "VALID"


def test_rest_rejected_restores_and_hints(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1])
    _choose(tab, 0, "elbow_torque", "C")
    _rest(tab, 0, "5.0")

    _rest(tab, 0, "abc")

    assert _trials(tab)[0].rest_s == 5.0
    assert _section(tab, 0).rest_edit.text() == "5.0"
    hint = _child(tab, QLabel, "scheduleHint")
    assert hint.isVisibleTo(tab)
    assert hint.text() == REST_HINT

    _rest(tab, 0, "6.0")
    assert not hint.isVisibleTo(tab)

    _rest(tab, 0, "abc")
    assert hint.isVisibleTo(tab)
    _type_duration(tab, 0, "3.0")
    assert not hint.isVisibleTo(tab)


def test_rest_edit_of_collapsed_trial_changes_nothing_else(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1, 2])
    tab.table_view.select_row(1)

    _rest(tab, 0, "3.0")

    assert _trials(tab)[0].rest_s == 3.0
    assert tab.expanded_trial() == 1
    assert tab.table_view.selected_row() == 1


def test_multi_perturbation_trial(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _add_trial(tab)
    _add_steps(tab, 3)
    for row, duration in enumerate(("5.0", "2.0", "3.0")):
        _type_duration(tab, row, duration)
    _choose(tab, 1, "force_x", "C")
    _choose(tab, 1, "elbow_torque", "A")
    _rest(tab, 0, "5.0")

    section = _section(tab, 0)
    assert section.summary.text() == "· 3 steps · 10.0 s"
    assert section.rest_edit.text() == "5.0"
    assert section.chip.text() == "VALID"
    assert _chip(tab) == "VALID"
    assert _summary(tab) == "1 trial · 3 steps · Total duration 10.0 s · Total rest 5.0 s"


def test_delete_step_stays_unconfirmed(qtbot, loaded_stub_backend, monkeypatch):
    monkeypatch.setattr(schedule_tab, "confirm_delete_trial", _fail_confirm)

    def fail(*args, **kwargs):
        raise AssertionError("no dialog may be shown for Delete Step")

    monkeypatch.setattr(QMessageBox, "exec", fail)
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [2])
    tab.table_view.select_row(1)

    _button(tab, "deleteStepButton").click()

    assert len(_trials(tab)[0].steps) == 1


@pytest.mark.parametrize("name", TRIAL_BUTTONS[1:])
def test_trial_buttons_disabled_while_locked(qtbot, loaded_stub_backend, name):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1, 1])
    tab.set_locked(True)

    assert not _button(tab, name).isEnabled()
