"""MainWindow-level Schedule integration tests for Plan 03.1-06.

Covers UISH-01 / D-06 (the Schedule tab sits at index 2 of the shell),
SCHED-05 / D-14 (Setup's library_changed re-validates the kept schedule and
never resets it), PERT-07 / D-19 (browsing in the Perturbations tab never
feeds the schedule) and D-01 (no separate quick-test path exists in src).
SCHED-08 (D-21, D-24): the schedule is an ordered list of trials; steps are
built inside the expanded trial and every trial is kept across library changes.
"""

from __future__ import annotations

import dataclasses
import pathlib

from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QWidget

from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.perturbations_tab import PerturbationsTab
from perturbation_ui.widgets.tabs.schedule_tab import ScheduleTab
from perturbation_ui.widgets.tabs.schedule_table import DURATION_COLUMN
from perturbation_ui.widgets.tabs.setup_tab import SetupTab

SRC_ROOT = pathlib.Path(__file__).parent.parent / "src" / "perturbation_ui"


# --- helpers -----------------------------------------------------------------


def _window(qtbot, backend):
    window = MainWindow(backend)
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    qtbot.waitExposed(window)
    return (
        window,
        window.findChild(SetupTab),
        window.findChild(PerturbationsTab),
        window.findChild(ScheduleTab),
    )


def _visible(widget, cls, name) -> bool:
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found.isVisibleTo(widget)


def _column(schedule, variable) -> int:
    model = schedule.table_model
    for column in range(model.columnCount()):
        if model.variable_for_column(column) == variable:
            return column
    raise AssertionError(f"no column for {variable}")


def _type_duration(schedule, row, text):
    edit = schedule.table_view.editor_at(row, DURATION_COLUMN)
    assert isinstance(edit, QLineEdit)
    edit.setText(text)
    edit.editingFinished.emit()


def _combo(schedule, row, variable) -> QComboBox:
    combo = schedule.table_view.editor_at(row, _column(schedule, variable))
    assert isinstance(combo, QComboBox)
    return combo


def _choose(schedule, row, variable, profile):
    combo = _combo(schedule, row, variable)
    combo.setCurrentIndex(combo.findData(profile))
    combo.activated.emit(combo.currentIndex())


def _add(schedule, n=1):
    if schedule.expanded_trial() is None:
        schedule.findChild(QWidget, "addTrialButton").click()
    button = schedule.findChild(QWidget, "addStepButton")
    for _ in range(n):
        button.click()


def _activate(row, profile):
    row.combo.setCurrentIndex(row.combo.findData(profile))
    row.combo.activated.emit(row.combo.currentIndex())


def _without_profile(metadata, variable, profile):
    variables = tuple(
        dataclasses.replace(v, profiles=tuple(p for p in v.profiles if p != profile))
        if v.name == variable
        else v
        for v in metadata.variables
    )
    return dataclasses.replace(metadata, variables=variables)


# --- tests -------------------------------------------------------------------


def test_e2e_build_and_flag(qtbot, loaded_stub_backend, sample_metadata):
    window, setup, _perturbations, schedule = _window(qtbot, loaded_stub_backend)
    assert isinstance(schedule, ScheduleTab)
    setup.library_changed.emit("VALID")
    window.tabs.setCurrentWidget(schedule)

    _add(schedule, 2)
    _choose(schedule, 1, "elbow_torque", "D")
    assert schedule.is_valid()
    editor = schedule.schedule_editor

    loaded_stub_backend.metadata = _without_profile(sample_metadata, "elbow_torque", "D")
    setup.library_changed.emit("VALID")

    assert not schedule.is_valid()
    assert schedule.schedule_editor is editor
    steps = editor.schedule.trials[0].steps
    assert len(steps) == 2
    assert steps[1].perturbations["elbow_torque"] == "D"

    loaded_stub_backend.metadata = sample_metadata
    setup.library_changed.emit("VALID")

    assert schedule.is_valid()
    assert len(schedule.schedule_editor.schedule.trials[0].steps) == 2


def test_e2e_cleared(qtbot, loaded_stub_backend):
    window, setup, perturbations, schedule = _window(qtbot, loaded_stub_backend)
    setup.library_changed.emit("VALID")
    window.tabs.setCurrentWidget(schedule)
    _add(schedule, 2)
    before = schedule.schedule_editor.schedule

    loaded_stub_backend.metadata = None
    setup.library_changed.emit("NOT LOADED")

    assert _visible(schedule, QWidget, "scheduleEmptyPage")
    assert _visible(schedule, QLabel, "scheduleEmptyKeptSteps")
    assert schedule.schedule_editor.schedule is before
    assert len(before.trials) == 1
    assert len(before.trials[0].steps) == 2
    assert not schedule.is_valid()
    assert _visible(perturbations, QLabel, "perturbationsEmptyHeading")
    assert perturbations.rows() == ()


def test_browser_never_feeds_schedule(qtbot, loaded_stub_backend):
    window, setup, perturbations, schedule = _window(qtbot, loaded_stub_backend)
    setup.library_changed.emit("VALID")
    window.tabs.setCurrentWidget(schedule)
    _add(schedule)
    _type_duration(schedule, 0, "1.0")
    before = schedule.schedule_editor.schedule
    snapshot = dataclasses.replace(before)

    window.tabs.setCurrentWidget(perturbations)
    _activate(perturbations.row("force_x"), "C")
    assert perturbations.row("force_x").combo.currentData() == "C"

    after = schedule.schedule_editor.schedule
    assert after is before
    assert after == snapshot
    assert after.trials[0].steps[0].perturbations == {
        "force_x": None,
        "force_y": None,
        "elbow_torque": None,
    }


def test_no_quick_test_path_in_src():
    offenders = []
    for path in SRC_ROOT.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        if "quicktest" in text or "quick_test" in text:
            offenders.append(path.relative_to(SRC_ROOT).as_posix())
    assert offenders == []
