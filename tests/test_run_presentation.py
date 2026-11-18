"""Running presentation in the schedule list (SCHED-09, STATE-02, D-06, D-19).

The armed/running trial's header carries a run badge and a dark border; while
RUNNING, the open trial's Step cells mark done / playing / upcoming steps. The
markers change only when the step index changes, never on every tick, and the
armed trial is expanded and revealed exactly once, at the ARMED transition.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton

from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.schedule import ScheduleEditor
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.schedule_tab import ScheduleTab
from perturbation_ui.widgets.tabs.schedule_table import (
    DURATION_COLUMN,
    STEP_COLUMN,
    ScheduleTableModel,
    ScheduleTableView,
)
from perturbation_ui.widgets.tabs.schedule_trials import (
    TRIAL_STYLESHEET,
    ScheduleTrialList,
    TrialView,
)

_S = ExperimentState
DISPLAY = Qt.ItemDataRole.DisplayRole
FOREGROUND = Qt.ItemDataRole.ForegroundRole
BACKGROUND = Qt.ItemDataRole.BackgroundRole
TOOLTIP = Qt.ItemDataRole.ToolTipRole


@pytest.fixture(autouse=True)
def no_blocking_dialogs(monkeypatch):
    """Any modal dialog a test did not expect fails the test instead of blocking it."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected modal dialog: {args!r}")

    monkeypatch.setattr(QMessageBox, "exec", refuse)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", refuse)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", refuse)


# -- trial list badge ---------------------------------------------------------


def _views(n=3):
    return [TrialView(1, 2.0, "0.0", True) for _ in range(n)]


def _list(qtbot, n=3):
    lst = ScheduleTrialList()
    qtbot.addWidget(lst)
    lst.resize(800, 400)
    lst.set_trials(_views(n), None)
    lst.show()
    return lst


def _badge(section):
    return section.run_badge


def _visible_badges(lst):
    return [i for i, s in enumerate(lst.sections()) if not _badge(s).isHidden()]


def test_badge_hidden_by_default(qtbot):
    lst = _list(qtbot)
    for section in lst.sections():
        badge = _badge(section)
        assert badge.objectName() == "scheduleTrialRunBadge"
        assert badge.isHidden()
        assert not section.header.property("run")


def test_set_run_trial_armed_then_running(qtbot):
    lst = _list(qtbot)
    lst.set_run_trial(2, _S.ARMED)
    assert _visible_badges(lst) == [1]
    section = lst.sections()[1]
    badge = _badge(section)
    assert badge.text() == "ARMED"
    assert badge.property("state") == "armed"
    assert badge.property("trial") == 1
    assert badge.accessibleName() == "Trial 2 ARMED"
    assert section.header.property("run") == "armed"
    for other in (lst.sections()[0], lst.sections()[2]):
        assert not other.header.property("run")

    lst.set_run_trial(2, _S.RUNNING)
    assert _visible_badges(lst) == [1]
    assert badge.text() == "RUNNING"
    assert badge.property("state") == "running"
    assert section.header.property("run") == "running"

    lst.set_run_trial(None, None)
    assert _visible_badges(lst) == []
    for s in lst.sections():
        assert not s.header.property("run")
        assert not _badge(s).property("state")


def test_run_trial_survives_set_trials(qtbot):
    lst = _list(qtbot)
    lst.set_run_trial(2, _S.RUNNING)
    lst.set_trials(_views(3), 0)
    assert _visible_badges(lst) == [1]
    assert lst.sections()[1].header.property("run") == "running"
    # A shrink and regrow never leaves a stale badge on a reused section.
    lst.set_trials(_views(1), None)
    assert _visible_badges(lst) == []
    lst.set_trials(_views(3), None)
    assert _visible_badges(lst) == [1]


def test_stylesheet_has_run_rules():
    assert 'QLabel#scheduleTrialRunBadge[state="armed"]' in TRIAL_STYLESHEET
    assert 'QLabel#scheduleTrialRunBadge[state="running"]' in TRIAL_STYLESHEET
    assert 'scheduleTrialRunBadge[state="armed"]' in TRIAL_STYLESHEET
    assert 'scheduleTrialHeader[run="running"]' in TRIAL_STYLESHEET
    assert 'scheduleTrialHeader[run="armed"]' in TRIAL_STYLESHEET


# -- table model markers --------------------------------------------------------


def _model(qtbot, sample_metadata, steps=(3, 2)):
    editor = ScheduleEditor()
    for count in steps:
        trial = editor.add_trial()
        for _ in range(count):
            editor.add_step(trial, sample_metadata)
    model = ScheduleTableModel(editor)
    model.set_metadata(sample_metadata)
    model.set_trial(0)
    return model


def _step_cells(model, role=DISPLAY):
    return [model.index(r, STEP_COLUMN).data(role) for r in range(model.rowCount())]


def _color(value):
    return None if value is None else value.name()


def test_step_markers_roles(qtbot, sample_metadata):
    model = _model(qtbot, sample_metadata)
    model.set_run_markers(0, 2)
    assert _step_cells(model) == ["✓ 1", "▶ 2", "3"]
    assert _color(model.index(0, STEP_COLUMN).data(FOREGROUND)) == "#5c5c5c"
    assert model.index(0, STEP_COLUMN).data(BACKGROUND) is None
    assert _color(model.index(1, STEP_COLUMN).data(BACKGROUND)) == "#1a1a1a"
    assert _color(model.index(1, STEP_COLUMN).data(FOREGROUND)) == "#ffffff"
    assert model.index(1, STEP_COLUMN).data(TOOLTIP) == "Step 2 is playing"
    assert model.index(2, STEP_COLUMN).data(BACKGROUND) is None
    assert model.index(2, STEP_COLUMN).data(FOREGROUND) is None

    model.set_run_markers(None, None)
    assert _step_cells(model) == ["1", "2", "3"]
    assert model.index(1, STEP_COLUMN).data(BACKGROUND) is None


def test_playing_tooltip_wins_over_locked_tooltip_for_that_cell_only(qtbot, sample_metadata):
    model = _model(qtbot, sample_metadata)
    model.set_locked(True)
    model.set_run_markers(0, 1)
    assert model.index(0, STEP_COLUMN).data(TOOLTIP) == "Step 1 is playing"
    assert "locked" in model.index(1, STEP_COLUMN).data(TOOLTIP)


def test_markers_only_for_open_trial(qtbot, sample_metadata):
    model = _model(qtbot, sample_metadata)
    model.set_run_markers(1, 2)
    assert _step_cells(model) == ["1", "2", "3"]
    # Switching the open trial to the running one shows the markers on read.
    model.set_trial(1)
    assert _step_cells(model) == ["✓ 1", "▶ 2"]
    model.set_trial(0)
    assert _step_cells(model) == ["1", "2", "3"]


def test_selected_playing_cell_keeps_inverse_fill(qtbot, sample_metadata):
    model = _model(qtbot, sample_metadata)
    view = ScheduleTableView()
    qtbot.addWidget(view)
    view.setModel(model)
    view.resize(900, 300)
    view.show()
    qtbot.waitExposed(view)
    model.set_run_markers(0, 2)
    view.select_row(1)
    rect = view.visualRect(model.index(1, STEP_COLUMN))
    image = view.viewport().grab().toImage()
    dpr = image.devicePixelRatio()

    def pixel(x, y):
        return image.pixelColor(int(x * dpr), int(y * dpr))

    # Right of the 3px selected-step bar, away from the centered text.
    sample = pixel(rect.x() + 8, rect.y() + 4)
    assert sample.lightness() < 60, sample.name()
    bar = pixel(rect.x() + 1, rect.center().y())
    assert bar.name() == "#1a1a1a"


def test_set_run_markers_emits_only_on_change(qtbot, sample_metadata):
    model = _model(qtbot, sample_metadata)
    spy = QSignalSpy(model.dataChanged)
    model.set_run_markers(0, 2)
    assert spy.count() == 1
    top_left, bottom_right = spy.at(0)[0], spy.at(0)[1]
    assert top_left.column() == STEP_COLUMN and bottom_right.column() == STEP_COLUMN
    assert top_left.row() == 0 and bottom_right.row() == model.rowCount() - 1
    model.set_run_markers(0, 2)
    assert spy.count() == 1
    model.set_run_markers(0, 3)
    assert spy.count() == 2


# -- Schedule tab wiring ----------------------------------------------------------

# Trial 2 has 3 steps of 0.5 s and a 1.0 s rest; trials 1 and 3 have one step each.
_TRIALS = ((1, 0.0), (3, 1.0), (1, 0.0))


@pytest.fixture
def run_tab(qtbot, fake_clock, sample_library_zip):
    backend = MockBackend(clock=fake_clock)
    assert backend.load_library(str(sample_library_zip)).ok
    metadata = backend.get_library_metadata()
    editor = ScheduleEditor()
    for steps, rest in _TRIALS:
        trial = editor.add_trial()
        for i in range(steps):
            editor.add_step(trial, metadata)
            editor.set_duration(trial, i, 0.5)
        editor.set_rest(trial, rest)
    tab = ScheduleTab(backend, editor=editor)
    qtbot.addWidget(tab)
    tab.resize(1000, 800)
    tab.show()
    qtbot.waitExposed(tab)
    assert tab.is_valid()
    return tab


def _arm_trial_2(tab):
    strip = tab.run_strip
    # Exercise the display for a specific backend trial independently of full-schedule UI arming.
    assert tab.backend.arm_trial(tab.schedule_editor.schedule, 2).ok
    strip.armed.emit(2)
    tab.refresh_run_state()
    assert tab.backend.get_experiment_state() == _S.ARMED


def _advance(tab, clock, seconds, *, full=False):
    clock.advance(seconds)
    tab.backend.advance()
    if full:
        tab.refresh_run_state()
    tab.refresh_run_progress()


def _tab_badges(tab):
    return {
        i: s.run_badge.text()
        for i, s in enumerate(tab.trial_list.sections())
        if not s.run_badge.isHidden()
    }


def _toggle(tab, trial):
    tab.trial_list.sections()[trial].toggle.click()


def test_arm_expands_and_reveals_armed_trial_once(run_tab, fake_clock, monkeypatch):
    tab = run_tab
    _toggle(tab, 0)
    assert tab.expanded_trial() == 0
    reveals = []
    original = tab.trial_list.ensure_expanded_visible

    def spy():
        reveals.append(tab.expanded_trial())
        original()

    monkeypatch.setattr(tab.trial_list, "ensure_expanded_visible", spy)
    _arm_trial_2(tab)
    assert tab.expanded_trial() == 1
    assert 1 in reveals

    _toggle(tab, 2)
    assert tab.expanded_trial() == 2
    tab.refresh_run_state()
    tab.refresh_run_progress()
    _advance(tab, fake_clock, 1.0, full=True)
    assert tab.backend.get_experiment_state() == _S.RUNNING
    _advance(tab, fake_clock, 0.6, full=True)
    assert tab.expanded_trial() == 2


def test_arm_keeps_already_open_armed_trial_expanded(run_tab):
    tab = run_tab
    _toggle(tab, 1)
    _arm_trial_2(tab)
    assert tab.expanded_trial() == 1


def test_badge_follows_state(run_tab, fake_clock):
    tab = run_tab
    assert _tab_badges(tab) == {}
    _arm_trial_2(tab)
    assert _tab_badges(tab) == {1: "ARMED"}
    assert tab.trial_list.sections()[1].header.property("run") == "armed"
    _advance(tab, fake_clock, 1.0, full=True)
    assert _tab_badges(tab) == {1: "RUNNING"}
    assert tab.trial_list.sections()[1].header.property("run") == "running"
    _advance(tab, fake_clock, 2.0, full=True)
    assert tab.backend.get_experiment_state() == _S.COMPLETE
    assert _tab_badges(tab) == {}
    assert not tab.trial_list.sections()[1].header.property("run")


def test_markers_follow_steps(run_tab, fake_clock):
    tab = run_tab
    model = tab.table_model
    _arm_trial_2(tab)
    assert tab.expanded_trial() == 1
    assert _step_cells(model) == ["1", "2", "3"]
    _advance(tab, fake_clock, 1.0, full=True)
    _advance(tab, fake_clock, 0.2)
    assert _step_cells(model) == ["▶ 1", "2", "3"]
    _advance(tab, fake_clock, 0.5)
    assert _step_cells(model) == ["✓ 1", "▶ 2", "3"]
    assert model.index(1, STEP_COLUMN).data(TOOLTIP) == "Step 2 is playing"
    _advance(tab, fake_clock, 2.0, full=True)
    assert tab.backend.get_experiment_state() == _S.COMPLETE
    assert _step_cells(model) == ["1", "2", "3"]


def test_markers_follow_steps_through_progress_refresh_only(run_tab, fake_clock):
    """A state change seen first by the progress refresh still updates badge and markers."""
    tab = run_tab
    _arm_trial_2(tab)
    _advance(tab, fake_clock, 1.2)
    assert _tab_badges(tab) == {1: "RUNNING"}
    assert _step_cells(tab.table_model) == ["▶ 1", "2", "3"]


def test_no_marker_churn_within_step(run_tab, fake_clock, monkeypatch):
    tab = run_tab
    model = tab.table_model
    _arm_trial_2(tab)
    _advance(tab, fake_clock, 1.0, full=True)
    assert _step_cells(model) == ["▶ 1", "2", "3"]
    spy = QSignalSpy(model.dataChanged)
    calls = []
    original = model.set_run_markers

    def counting(*args):
        calls.append(args)
        original(*args)

    monkeypatch.setattr(model, "set_run_markers", counting)
    for _ in range(10):
        _advance(tab, fake_clock, 0.02)
    assert _step_cells(model) == ["▶ 1", "2", "3"]
    assert spy.count() == 0
    assert calls == []
    _advance(tab, fake_clock, 0.4)
    assert _step_cells(model) == ["✓ 1", "▶ 2", "3"]
    assert len(calls) == 1


def test_markers_hidden_when_other_trial_open(run_tab, fake_clock):
    tab = run_tab
    model = tab.table_model
    _arm_trial_2(tab)
    _advance(tab, fake_clock, 1.0, full=True)
    _advance(tab, fake_clock, 0.7)
    _toggle(tab, 0)
    assert tab.expanded_trial() == 0
    assert _step_cells(model) == ["1"]
    _toggle(tab, 1)
    assert tab.expanded_trial() == 1
    assert _step_cells(model) == ["✓ 1", "▶ 2", "3"]


def test_app_presents_run_without_manual_refresh(qtbot, fake_clock, sample_library_zip):
    window = MainWindow(MockBackend(clock=fake_clock))
    qtbot.addWidget(window)
    tab = window._schedule_tab
    window.tabs.setCurrentWidget(tab)
    window.show()
    qtbot.waitExposed(window)
    window._setup_tab.load_path(str(sample_library_zip))
    tab.findChild(QPushButton, "addTrialButton").click()
    add_step = tab.findChild(QPushButton, "addStepButton")
    add_step.click()
    add_step.click()
    model = tab.table_model
    for row in range(2):
        assert model.setData(model.index(row, DURATION_COLUMN), "0.5")
    tab.trial_list.sections()[0].toggle.click()
    assert tab.expanded_trial() is None

    tab.run_strip.arm_button.click()
    assert tab.expanded_trial() == 0
    assert _tab_badges(tab) == {0: "ARMED"}
    fake_clock.advance(3.0)
    window.run_controller.tick()
    assert _tab_badges(tab) == {0: "RUNNING"}
    assert _step_cells(model) == ["▶ 1", "2"]
    fake_clock.advance(0.6)
    window.run_controller.tick()
    assert _step_cells(model) == ["✓ 1", "▶ 2"]
    fake_clock.advance(1.0)
    window.run_controller.tick()
    assert _tab_badges(tab) == {}
    assert _step_cells(model) == ["1", "2"]
