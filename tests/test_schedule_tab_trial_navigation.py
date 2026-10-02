"""Trial lock presentation, keyboard order, scrolling, step memory and table height.

Covers SCHED-08, SCHED-05, D-14, D-15, D-24, UI-SPEC T-10 (locked trials), T-12
(step table height), T-15 (per-trial step selection memory) and the Keyboard row.
"""

from __future__ import annotations

import dataclasses

from PySide6.QtCore import QItemSelection, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QWidget,
)

from perturbation_ui.backend.schedule import (
    ExperimentSchedule,
    ScheduleEditor,
    ScheduleStep,
    Trial,
)
from perturbation_ui.widgets.tabs import schedule_tab
from perturbation_ui.widgets.tabs.schedule_tab import (
    ADD_TRIAL_TOOLTIP,
    DELETE_TRIAL_TOOLTIP,
    DUPLICATE_TRIAL_TOOLTIP,
    MOVE_TRIAL_DOWN_TOOLTIP,
    MOVE_TRIAL_UP_TOOLTIP,
    ScheduleTab,
)
from perturbation_ui.widgets.tabs.schedule_table import (
    DURATION_COLUMN,
    FIRST_VARIABLE_COLUMN,
    LOCKED_TOOLTIP,
)
from perturbation_ui.widgets.tabs.schedule_trials import REST_TOOLTIP

TRIAL_BUTTONS = (
    "addTrialButton",
    "duplicateTrialButton",
    "deleteTrialButton",
    "moveTrialUpButton",
    "moveTrialDownButton",
)
STEP_BUTTONS = (
    "addStepButton",
    "duplicateStepButton",
    "deleteStepButton",
    "moveStepUpButton",
    "moveStepDownButton",
)
TRIAL_TOOLTIPS = (
    ADD_TRIAL_TOOLTIP,
    DUPLICATE_TRIAL_TOOLTIP,
    DELETE_TRIAL_TOOLTIP,
    MOVE_TRIAL_UP_TOOLTIP,
    MOVE_TRIAL_DOWN_TOOLTIP,
)


# --- helpers -----------------------------------------------------------------


def _show(qtbot, tab, size=(1280, 800)):
    qtbot.addWidget(tab)
    tab.resize(*size)
    tab.show()
    qtbot.waitExposed(tab)
    return tab


def _make_tab(qtbot, backend, size=(1280, 800)):
    return _show(qtbot, ScheduleTab(backend), size)


def _child(widget, cls, name):
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _button(tab, name) -> QPushButton:
    return _child(tab, QPushButton, name)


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


def _build(tab, step_counts):
    for count in step_counts:
        _button(tab, "addTrialButton").click()
        for _ in range(count):
            _button(tab, "addStepButton").click()


def _type_duration(tab, row, text):
    edit = tab.table_view.editor_at(row, DURATION_COLUMN)
    assert isinstance(edit, QLineEdit)
    edit.setText(text)
    edit.editingFinished.emit()


def _scroll(tab) -> QScrollArea:
    return _child(tab, QScrollArea, "scheduleTrialScroll")


def _header_in_viewport(tab, index) -> bool:
    scroll = _scroll(tab)
    header = _section(tab, index).header
    top = header.mapTo(scroll.viewport(), header.rect().topLeft()).y()
    bottom = top + header.height()
    return top >= 0 and bottom <= scroll.viewport().height()


def _many_variable_metadata(sample_metadata, count=12):
    template = sample_metadata.variables[0]
    variables = tuple(
        dataclasses.replace(template, name=f"v{i:02d}", profiles=("A", "B", "C"))
        for i in range(1, count + 1)
    )
    return dataclasses.replace(sample_metadata, variables=variables)


def _locked_tab_with_two_trials(qtbot, backend):
    steps = tuple(ScheduleStep(2.0, {"force_x": None}) for _ in range(2))
    schedule = ExperimentSchedule(
        (Trial(steps=steps, rest_s=5.0), Trial(steps=steps, rest_s=5.0))
    )
    editor = ScheduleEditor(schedule)
    tab = _show(qtbot, ScheduleTab(backend, editor))
    return tab, editor, schedule


# --- lock --------------------------------------------------------------------


def test_lock_presents_trial_controls_both_directions(qtbot, loaded_stub_backend):
    tab, editor, schedule = _locked_tab_with_two_trials(qtbot, loaded_stub_backend)
    _expand(tab, 0)

    tab.set_locked(True)

    for name in TRIAL_BUTTONS:
        assert not _button(tab, name).isEnabled(), name
        assert _button(tab, name).toolTip() == LOCKED_TOOLTIP
    for section in tab.trial_list.sections():
        assert section.rest_edit.isReadOnly()
        assert section.rest_edit.toolTip() == LOCKED_TOOLTIP
        assert not section.rest_edit.toolTip().startswith("<qt>")
        assert section.toggle.isEnabled()
    assert _child(tab, QLabel, "scheduleLockedChip").isVisibleTo(tab)

    _toggle(tab, 1).click()
    assert tab.expanded_trial() == 1
    assert editor.schedule is schedule

    tab._on_add_trial()
    tab._on_duplicate_trial()
    tab._on_delete_trial()
    tab._on_move_trial(1)
    assert editor.schedule is schedule

    rest = _section(tab, 1).rest_edit
    rest.setText("9.0")
    rest.editingFinished.emit()
    assert editor.schedule is schedule
    assert _trials(tab)[1].rest_s == 5.0
    assert not _child(tab, QWidget, "scheduleHint").isVisibleTo(tab)

    tab.set_locked(False)

    for name, tip in zip(TRIAL_BUTTONS, TRIAL_TOOLTIPS):
        assert _button(tab, name).toolTip() == tip
    for i, section in enumerate(tab.trial_list.sections()):
        assert not section.rest_edit.isReadOnly()
        assert section.rest_edit.toolTip() == REST_TOOLTIP.format(t=i + 1)
    assert _button(tab, "addTrialButton").isEnabled()
    assert _button(tab, "duplicateTrialButton").isEnabled()
    assert _button(tab, "moveTrialUpButton").isEnabled()
    assert not _button(tab, "moveTrialDownButton").isEnabled()


def test_lock_with_rest_issue(qtbot, loaded_stub_backend):
    schedule = ExperimentSchedule((Trial(steps=(), rest_s=-1.0),))
    tab = _show(qtbot, ScheduleTab(loaded_stub_backend, ScheduleEditor(schedule)))
    edit = _section(tab, 0).rest_edit

    tab.set_locked(True)
    assert edit.toolTip() == LOCKED_TOOLTIP
    assert edit.property("invalid") is True

    tab.set_locked(False)
    assert edit.toolTip().startswith("<qt>")
    assert "Trial 1: rest time must be 0 s or more" in edit.toolTip()
    assert "✕" not in edit.toolTip()


def test_lock_new_trial_section(qtbot, loaded_stub_backend):
    schedule = ExperimentSchedule((Trial(), Trial(), Trial()))
    editor = ScheduleEditor(schedule)
    editor.set_locked(True)
    tab = _show(qtbot, ScheduleTab(loaded_stub_backend, editor))

    sections = tab.trial_list.sections()
    assert len(sections) == 3
    for section in sections:
        assert section.rest_edit.isReadOnly()
        assert section.rest_edit.toolTip() == LOCKED_TOOLTIP


# --- tab order ---------------------------------------------------------------


def _chain(tab, start, allowed):
    order = []
    widget = start
    while True:
        if widget in allowed:
            order.append(widget)
        widget = widget.nextInFocusChain()
        if widget is start:
            break
    return order


def _expected_order(tab, expanded, rows):
    expected = [_button(tab, name) for name in TRIAL_BUTTONS]
    for i, section in enumerate(tab.trial_list.sections()):
        expected += [section.toggle, section.rest_edit]
        if i == expanded:
            expected += [_button(tab, name) for name in STEP_BUTTONS]
            view = tab.table_view
            for row in range(rows):
                for column in range(DURATION_COLUMN, view.model().columnCount()):
                    expected.append(view.editor_at(row, column))
    expected.append(_child(tab, QScrollArea, "scheduleIssueScroll"))
    return expected


def test_tab_order(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [0, 2, 0])
    _expand(tab, 1)
    assert len(_trials(tab)[1].steps) == 2

    expected = _expected_order(tab, 1, 2)
    order = _chain(tab, _button(tab, "addTrialButton"), set(expected))
    assert order == expected

    _expand(tab, 2)
    expected = _expected_order(tab, 2, len(_trials(tab)[2].steps))
    order = _chain(tab, _button(tab, "addTrialButton"), set(expected))
    assert order == expected

    _button(tab, "addTrialButton").click()
    new = _section(tab, 3)
    order = _chain(tab, _button(tab, "addTrialButton"), {new.toggle, new.rest_edit})
    assert order == [new.toggle, new.rest_edit]


def test_space_and_enter_toggle(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1, 1])
    _toggle(tab, 1).click()
    assert tab.expanded_trial() is None
    toggle = _toggle(tab, 0)
    toggle.setFocus()
    qtbot.waitUntil(toggle.hasFocus)

    qtbot.keyClick(toggle, Qt.Key.Key_Space)
    assert tab.expanded_trial() == 0

    toggle = _toggle(tab, 0)
    qtbot.keyClick(toggle, Qt.Key.Key_Return)
    assert tab.expanded_trial() is None


# --- scrolling ---------------------------------------------------------------


def test_scroll_into_view(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend, size=(1280, 600))
    _build(tab, [1] * 12)
    _toggle(tab, 11).click()
    assert tab.expanded_trial() is None
    scroll = _scroll(tab)

    _toggle(tab, 11).click()
    assert tab.expanded_trial() == 11
    qtbot.waitUntil(lambda: scroll.verticalScrollBar().value() > 0)
    qtbot.waitUntil(lambda: _header_in_viewport(tab, 11))

    _button(tab, "addTrialButton").click()
    assert len(_trials(tab)) == 13
    qtbot.waitUntil(lambda: _header_in_viewport(tab, 12))

    _button(tab, "moveTrialUpButton").click()
    assert tab.expanded_trial() == 11
    qtbot.waitUntil(lambda: _header_in_viewport(tab, 11))


def test_scroll_preserved(qtbot, loaded_stub_backend, sample_metadata):
    tab = _make_tab(qtbot, loaded_stub_backend, size=(1280, 600))
    _build(tab, [3] * 10)
    _expand(tab, 7)
    scroll = _scroll(tab)
    bar = scroll.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 1)
    bar.setValue(bar.maximum() // 2)
    value = bar.value()
    assert value > 0

    tab.table_view.selectionModel().selectionChanged.emit(QItemSelection(), QItemSelection())
    assert bar.value() == value

    _type_duration(tab, 0, "4.0")
    assert bar.value() == value

    loaded_stub_backend.metadata = dataclasses.replace(
        sample_metadata,
        variables=tuple(
            dataclasses.replace(v, profiles=tuple(p for p in v.profiles if p != "D"))
            for v in sample_metadata.variables
        ),
    )
    tab.refresh_from_backend()
    assert bar.value() == value
    assert tab.expanded_trial() == 7


# --- step selection memory ---------------------------------------------------


def test_step_memory(qtbot, loaded_stub_backend, sample_metadata, monkeypatch):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [3, 3])
    _expand(tab, 0)
    tab.table_view.select_row(2)
    assert tab.trial_step_selection(0) == 2

    _expand(tab, 1)
    assert tab.table_view.selected_row() == 2  # the last added step was selected
    tab.table_view.select_row(1)
    assert tab.trial_step_selection(1) == 1

    _expand(tab, 0)
    assert tab.table_view.selected_row() == 2
    assert tab.table_view.horizontalScrollBar().value() == 0
    assert tab.trial_step_selection(0) == 2

    _button(tab, "duplicateTrialButton").click()
    assert tab.expanded_trial() == 1
    assert tab.trial_step_selection(1) == 2
    assert tab.trial_step_selection(2) == 1

    tab.table_view.select_row(0)
    _button(tab, "moveTrialDownButton").click()
    assert tab.expanded_trial() == 2
    assert tab.trial_step_selection(2) == 0
    assert tab.trial_step_selection(1) == 1

    monkeypatch.setattr(schedule_tab, "confirm_delete_trial", lambda *a, **k: True)
    _expand(tab, 1)
    _button(tab, "deleteTrialButton").click()
    assert len(_trials(tab)) == 2
    assert tab.trial_step_selection(1) == 0
    assert tab.trial_step_selection(2) is None

    _expand(tab, 0)
    tab.table_view.select_row(1)
    loaded_stub_backend.metadata = dataclasses.replace(
        sample_metadata, variables=sample_metadata.variables[:2]
    )
    tab.refresh_from_backend()
    assert tab.expanded_trial() == 0
    assert tab.trial_step_selection(0) == 1
    assert tab.trial_step_selection(1) == 0


# --- table height ------------------------------------------------------------


def _container_height(tab) -> int:
    return _child(tab, QWidget, "scheduleTableStackContainer").height()


def test_table_height(qtbot, loaded_stub_backend):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [0])
    view = tab.table_view
    frame = 2 * view.frameWidth()

    assert _container_height(tab) == 160
    assert _child(tab, QWidget, "scheduleNoStepsPage").isVisibleTo(tab)
    assert view.fitted_height() == 32 + 40 + frame

    _button(tab, "addStepButton").click()
    assert _container_height(tab) == 32 + 40 + frame
    for _ in range(7):
        _button(tab, "addStepButton").click()
    assert _container_height(tab) == 32 + 320 + frame
    for _ in range(2):
        _button(tab, "addStepButton").click()
    assert _container_height(tab) == 32 + 320 + frame
    qtbot.waitUntil(lambda: view.verticalScrollBar().maximum() > 0)


def test_table_height_horizontal_scroll(
    qtbot, loaded_stub_backend, sample_metadata
):
    tab = _make_tab(qtbot, loaded_stub_backend)
    _build(tab, [1])
    view = tab.table_view
    frame = 2 * view.frameWidth()
    assert _container_height(tab) == 32 + 40 + frame
    assert view.horizontalHeader().length() <= view.viewport().width()

    loaded_stub_backend.metadata = _many_variable_metadata(sample_metadata)
    tab.refresh_from_backend()

    assert view.horizontalHeader().length() > view.viewport().width()
    bar = view.horizontalScrollBar().sizeHint().height()
    assert _container_height(tab) == 32 + 40 + frame + bar
    assert isinstance(view.editor_at(0, FIRST_VARIABLE_COLUMN), QComboBox)


def test_step_selection_defaults_to_first_step(qtbot, loaded_stub_backend):
    tab, _editor, _schedule = _locked_tab_with_two_trials(qtbot, loaded_stub_backend)
    assert tab.trial_step_selection(0) is None

    _toggle(tab, 0).click()

    assert tab.table_view.selected_row() == 0
    assert tab.trial_step_selection(0) == 0
