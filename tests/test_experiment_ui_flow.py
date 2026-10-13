"""End-to-end tracer in the real app: Arm -> ARMED -> RUNNING -> COMPLETE (STATE-02, SCHED-09).

MainWindow runs on a MockBackend with an injected FakeClock; time moves only
through ``fake_clock.advance`` and ``window.run_controller.tick()``, so the run
is deterministic. The banner and run strip must follow every transition with
no manual refresh call (D-19), and the schedule is locked in the model while a
trial is armed or running (D-10, STATE-05).
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.schedule import ScheduleEditor, ScheduleLockedError
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.schedule_tab import ScheduleTab
from perturbation_ui.widgets.tabs.schedule_table import DURATION_COLUMN


@pytest.fixture
def window(qtbot, fake_clock):
    win = MainWindow(MockBackend(clock=fake_clock))
    qtbot.addWidget(win)
    win.tabs.setCurrentWidget(win._schedule_tab)
    win.show()
    qtbot.waitExposed(win)
    return win


def _banner(window, key) -> str:
    label = window.status_banner.findChild(QLabel, f"{key}Value")
    assert label is not None
    return label.text()


def _tab(window) -> ScheduleTab:
    return window._schedule_tab


def _child(widget, cls, name):
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _text(widget, name) -> str:
    return _child(widget, QLabel, name).text()


def _strip(window):
    return _tab(window).run_strip


def _load(window, sample_library_zip):
    window._setup_tab.load_path(str(sample_library_zip))


def _add_trial_with_step(tab):
    _child(tab, QPushButton, "addTrialButton").click()
    _child(tab, QPushButton, "addStepButton").click()


def _rest(tab, trial, text):
    edit = tab.trial_list.sections()[trial].rest_edit
    edit.setFocus(Qt.FocusReason.OtherFocusReason)
    edit.setText(text)
    edit.editingFinished.emit()


def _arm(window):
    button = _child(_strip(window), QPushButton, "runArmButton")
    assert button.isEnabled()
    button.click()


def _step(window, fake_clock, seconds):
    fake_clock.advance(seconds)
    window.run_controller.tick()


def test_tracer_two_trials_to_all_complete(window, fake_clock, sample_library_zip):
    tab = _tab(window)
    strip = _strip(window)
    assert not strip.isVisible()
    assert _banner(window, "experiment") == "IDLE"

    _load(window, sample_library_zip)
    assert _banner(window, "experiment") == "READY"
    assert strip.isVisible()

    _add_trial_with_step(tab)
    _add_trial_with_step(tab)
    _rest(tab, 0, "1.0")
    trials = tab.schedule_editor.schedule.trials
    assert len(trials) == 2 and trials[0].rest_s == 1.0
    assert tab.is_valid()
    assert _child(strip, QPushButton, "runArmButton").text() == "Arm Trial 1"

    _arm(window)
    assert _banner(window, "experiment") == "ARMED"
    assert _banner(window, "trial") == "1"
    assert tab.schedule_editor.locked
    assert _child(tab, QLabel, "scheduleLockedChip").isVisible()
    assert not _child(tab, QPushButton, "addTrialButton").isEnabled()
    assert _text(strip, "runCountdownValue") == "1.0 s"
    assert window.run_controller.is_ticking

    _step(window, fake_clock, 1.0)
    assert _banner(window, "experiment") == "RUNNING"
    assert _banner(window, "recording") == "RECORDING"
    assert _text(strip, "runProgressText").startswith("Trial 1 of 2 · Step 1 of 1 ·")
    assert tab.schedule_editor.locked

    _step(window, fake_clock, 2.0)
    assert _banner(window, "experiment") == "COMPLETE"
    assert _banner(window, "trial") == "—"
    assert _text(strip, "runStatusHeading") == "Trial 1 complete"
    assert not tab.schedule_editor.locked
    assert not _child(tab, QLabel, "scheduleLockedChip").isVisible()
    assert _child(tab, QPushButton, "addTrialButton").isEnabled()
    assert not window.run_controller.is_ticking

    assert _child(strip, QPushButton, "runArmButton").text() == "Arm Trial 2"
    _arm(window)
    assert _banner(window, "experiment") == "ARMED"
    assert _banner(window, "trial") == "2"
    _step(window, fake_clock, 0.0)
    assert _banner(window, "experiment") == "RUNNING"
    assert _text(strip, "runProgressText").startswith("Trial 2 of 2 · Step 1 of 1 ·")
    _step(window, fake_clock, 2.0)
    assert _banner(window, "experiment") == "COMPLETE"
    assert _text(strip, "runStatusHeading") == "All trials complete"
    assert _text(strip, "runSessionText") == "Completed 2 of 2 trials · 2 attempts"


def test_quick_check_one_step_rest_zero(window, fake_clock, sample_library_zip):
    _load(window, sample_library_zip)
    _add_trial_with_step(_tab(window))
    _arm(window)
    assert _banner(window, "experiment") == "ARMED"
    assert _text(_strip(window), "runCountdownValue") == "0.0 s"
    window.run_controller.tick()
    assert _banner(window, "experiment") == "RUNNING"
    _step(window, fake_clock, 2.0)
    assert _banner(window, "experiment") == "COMPLETE"
    assert _text(_strip(window), "runStatusHeading") == "All trials complete"


def test_arm_refused_shows_compile_issues(window, fake_clock, sample_library_zip):
    tab = _tab(window)
    _load(window, sample_library_zip)
    _add_trial_with_step(tab)
    model = tab.table_model
    assert model.setData(model.index(0, DURATION_COLUMN), "0.015") is True
    assert not tab.is_valid()

    _arm(window)
    assert _banner(window, "experiment") == "READY"
    strip = _strip(window)
    assert _text(strip, "runStatusHeading") == "Trial 1 was not armed"
    panel = _child(tab, QWidget, "scheduleIssuePanel")
    assert panel.isVisible()
    assert _text(tab, "scheduleIssueList").strip()
    assert not tab.schedule_editor.locked
    assert not window.run_controller.is_ticking


def test_refusal_clears_on_schedule_edit(window, fake_clock, sample_library_zip):
    tab = _tab(window)
    _load(window, sample_library_zip)
    _add_trial_with_step(tab)
    model = tab.table_model
    model.setData(model.index(0, DURATION_COLUMN), "0.015")
    _arm(window)
    assert _text(_strip(window), "runStatusHeading") == "Trial 1 was not armed"
    model.setData(model.index(0, DURATION_COLUMN), "2.0")
    assert _text(_strip(window), "runStatusHeading") == "Ready"


def test_lock_blocks_model_edits_while_running(window, fake_clock, sample_library_zip):
    tab = _tab(window)
    _load(window, sample_library_zip)
    _add_trial_with_step(tab)
    _arm(window)
    window.run_controller.tick()
    assert _banner(window, "experiment") == "RUNNING"
    with pytest.raises(ScheduleLockedError):
        tab.schedule_editor.add_trial()
    model = tab.table_model
    assert model.setData(model.index(0, DURATION_COLUMN), "1.0") is False
    assert tab.schedule_editor.schedule.trials[0].steps[0].duration_s == 2.0


def test_scheduletab_with_locked_editor_stays_locked(qtbot, stub_backend):
    editor = ScheduleEditor()
    editor.set_locked(True)
    tab = ScheduleTab(stub_backend, editor=editor)
    qtbot.addWidget(tab)
    assert tab.schedule_editor.locked
    assert not _child(tab, QLabel, "scheduleLockedChip").isHidden()


def test_strip_scrolls_with_schedule_and_stays_on_empty_page(window, sample_library_zip):
    tab = _tab(window)
    strip = _strip(window)
    empty = _child(tab, QWidget, "scheduleEmptyPage")
    assert empty.isAncestorOf(strip)

    _load(window, sample_library_zip)
    scroll = _child(tab, QWidget, "scheduleTrialScroll")
    header = _child(tab, QWidget, "scheduleHeader")
    assert scroll.isAncestorOf(strip)
    assert header.layout().indexOf(strip) == 0
    assert strip.isVisible()

    window.backend.clear_library()
    tab.on_library_changed("NOT LOADED")
    assert empty.isAncestorOf(strip)
    assert empty.layout().indexOf(strip) == 0


def test_strip_precedes_schedule_in_tab_order(window, sample_library_zip):
    tab = _tab(window)
    _load(window, sample_library_zip)
    _add_trial_with_step(tab)
    strip = _strip(window)
    chain = strip.focus_chain()
    picker, arm, last = chain[0], chain[1], chain[-1]
    assert picker.nextInFocusChain() is arm or arm in _focus_walk(picker, 3)
    for first, second in zip(chain, chain[1:]):
        assert second in _focus_walk(first, 3)
    assert _child(tab, QPushButton, "addTrialButton") in _focus_walk(last, 3)


def _focus_walk(start, n):
    out, widget = [], start
    for _ in range(n):
        widget = widget.nextInFocusChain()
        out.append(widget)
    return out


def test_setup_load_updates_banner_without_manual_refresh(window, sample_library_zip):
    assert _banner(window, "experiment") == "IDLE"
    _load(window, sample_library_zip)
    assert _banner(window, "experiment") == "READY"


def test_no_start_control(window):
    for button in window.findChildren(QPushButton):
        assert "start" not in button.text().lower()
