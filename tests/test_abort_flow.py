"""End-to-end ABORT and ERROR in the real app (STATE-06, STATE-02, SCHED-09, D-12..D-15).

MainWindow runs on a MockBackend with an injected FakeClock. The schedule (2
trials x 3 steps, every step playing force_x profile B) is built through the
Schedule tab. Time moves only through ``fake_clock.advance`` and
``window.run_controller.tick()``. ``inject_fault`` and ``commanded_output`` are
MockBackend test hooks, used here and never by widgets.
"""

from __future__ import annotations

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QMessageBox, QPushButton

from perturbation_ui.backend.experiment.session import Outcome
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow
from perturbation_ui.widgets.tabs.schedule_table import FIRST_VARIABLE_COLUMN

S = ExperimentState
VARIABLE = "force_x"
# force_x profile A is all zeros in the sample library; B is a non-zero sine.
PROFILE = "B"
REST_S = 1.0


@pytest.fixture(autouse=True)
def no_blocking_dialogs(monkeypatch):
    """Any modal dialog a test did not expect fails the test instead of blocking it."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected modal dialog: {args!r}")

    monkeypatch.setattr(QMessageBox, "exec", refuse)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", refuse)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", refuse)


@pytest.fixture
def backend(fake_clock):
    return MockBackend(clock=fake_clock)


@pytest.fixture
def window(qtbot, backend, sample_library_zip):
    win = MainWindow(backend)
    qtbot.addWidget(win)
    win.tabs.setCurrentWidget(win._schedule_tab)
    win.show()
    qtbot.waitExposed(win)
    win.activateWindow()
    qtbot.waitUntil(win.isActiveWindow)
    win._setup_tab.load_path(str(sample_library_zip))
    assert backend.get_experiment_state() is S.READY
    _build_schedule(win)
    return win


def _child(widget, cls, name):
    found = widget.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _build_schedule(window):
    tab = window._schedule_tab
    _child(tab, QPushButton, "addTrialButton").click()
    for _ in range(3):
        _child(tab, QPushButton, "addStepButton").click()
    model = tab.table_model
    names = [v.name for v in window.backend.get_library_metadata().variables]
    column = FIRST_VARIABLE_COLUMN + names.index(VARIABLE)
    for row in range(3):
        assert model.setData(model.index(row, column), PROFILE) is True
    rest = tab.trial_list.sections()[0].rest_edit
    rest.setText(f"{REST_S}")
    rest.editingFinished.emit()
    _child(tab, QPushButton, "duplicateTrialButton").click()
    trials = tab.schedule_editor.schedule.trials
    assert len(trials) == 2
    for trial in trials:
        assert trial.rest_s == REST_S
        assert len(trial.steps) == 3
        assert all(step.perturbations[VARIABLE] == PROFILE for step in trial.steps)
    assert tab.is_valid()


def _strip(window):
    return window._schedule_tab.run_strip


def _banner(window, key) -> QLabel:
    return _child(window.status_banner, QLabel, f"{key}Value")


def _text(widget, name) -> str:
    return _child(widget, QLabel, name).text()


def _strip_button(window, name) -> QPushButton:
    return _child(_strip(window), QPushButton, name)


def _step(window, fake_clock, seconds):
    fake_clock.advance(seconds)
    window.run_controller.tick()


def _arm(window):
    _strip_button(window, "runArmButton").click()
    assert window.backend.get_experiment_state() is S.ARMED


def _run_to_nonzero_sample(window, fake_clock):
    """Arm, start, then stop at the first sample where force_x is non-zero."""
    _arm(window)
    _step(window, fake_clock, 3.0 + REST_S)
    assert window.backend.get_experiment_state() is S.RUNNING
    wave = np.asarray(window.backend.get_waveform(VARIABLE, PROFILE))
    index = int(np.flatnonzero(wave)[0])
    rate = window.backend.get_library_metadata().sample_rate_hz
    _step(window, fake_clock, (index + 0.5) / rate)
    assert window.backend.get_experiment_state() is S.RUNNING
    return index


def _click_abort(qtbot, window):
    button = window.status_banner.abort_button
    assert button.isEnabled()
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def _enabled_strip_buttons(window):
    return [b.objectName() for b in _strip(window).findChildren(QPushButton) if b.isEnabled()]


def test_abort_from_setup_tab_while_running(qtbot, window, fake_clock):
    backend = window.backend
    _run_to_nonzero_sample(window, fake_clock)
    window.tabs.setCurrentWidget(window._setup_tab)
    assert window.status_banner.isVisible()
    before = backend.commanded_output()
    assert any(value != 0.0 for value in before.values())

    _click_abort(qtbot, window)

    assert backend.get_experiment_state() is S.ABORTED
    assert all(value == 0.0 for value in backend.commanded_output().values())
    experiment = _banner(window, "experiment")
    assert experiment.text() == "ABORTED"
    assert experiment.property("state") == "aborted"
    assert not window.status_banner.abort_button.isEnabled()
    strip = _strip(window)
    assert _text(strip, "runStatusHeading") == "Trial 1 aborted"
    assert _text(strip, "runStatusDetail").startswith("Stopped at Step 1 of 3, ")
    assert _enabled_strip_buttons(window) == ["runAcknowledgeButton"]
    assert not window._schedule_tab.schedule_editor.locked
    assert not window.run_controller.is_ticking
    setup = window._setup_tab
    assert _child(setup, QPushButton, "replaceLibraryButton").isEnabled()
    assert _child(setup, QLabel, "setupRunLockedNote").isHidden()
    records = backend.get_session_records()
    assert len(records) == 1
    assert records[0].outcome is Outcome.ABORTED


def test_abort_never_hands_focus_to_acknowledge(qtbot, window, fake_clock):
    _run_to_nonzero_sample(window, fake_clock)
    abort = window.status_banner.abort_button
    abort.setFocus(Qt.FocusReason.OtherFocusReason)
    qtbot.waitUntil(abort.hasFocus)

    _click_abort(qtbot, window)

    assert window.backend.get_experiment_state() is S.ABORTED
    assert QApplication.focusWidget() is not _strip_button(window, "runAcknowledgeButton")


def test_abort_while_armed(qtbot, window, fake_clock):
    _arm(window)
    _step(window, fake_clock, REST_S / 2)
    assert window.backend.get_experiment_state() is S.ARMED

    _click_abort(qtbot, window)

    strip = _strip(window)
    assert _banner(window, "experiment").text() == "ABORTED"
    assert _text(strip, "runStatusHeading") == "Trial 1 aborted"
    assert _text(strip, "runStatusDetail") == (
        "Stopped during the rest countdown. Nothing was played. "
        "Output was set to zero. Acknowledge to continue."
    )
    _strip_button(window, "runAcknowledgeButton").click()
    assert window.backend.get_experiment_state() is S.READY
    assert _banner(window, "experiment").text() == "READY"
    assert _child(strip, QLabel, "runStatusHeading").text() == "Ready"
    picker = strip.picker
    assert picker.currentIndex() == 0
    assert picker.currentText() == "Trial 1 · aborted"


def test_error_via_dev_hook(qtbot, window, fake_clock):
    backend = window.backend
    _arm(window)
    _step(window, fake_clock, 3.0 + REST_S)
    assert backend.get_experiment_state() is S.RUNNING
    assert backend.inject_fault("simulated fault")
    _step(window, fake_clock, 0.1)

    strip = _strip(window)
    assert _banner(window, "experiment").text() == "ERROR"
    assert _banner(window, "experiment").property("state") == "error"
    assert not window.status_banner.abort_button.isEnabled()
    assert _text(strip, "runStatusHeading") == "Trial 1 stopped by an error"
    assert _text(strip, "runErrorReason") == "simulated fault"
    assert _text(strip, "runStatusDetail") == "Output was set to zero. Acknowledge to continue."
    assert all(value == 0.0 for value in backend.commanded_output().values())
    assert _enabled_strip_buttons(window) == ["runAcknowledgeButton"]

    _strip_button(window, "runAcknowledgeButton").click()
    assert backend.get_experiment_state() is S.READY
    assert _banner(window, "experiment").text() == "READY"


def test_abort_after_end_without_tick(qtbot, window, fake_clock):
    backend = window.backend
    _arm(window)
    _step(window, fake_clock, 3.0 + REST_S)
    assert backend.get_experiment_state() is S.RUNNING
    fake_clock.advance(60.0)

    _click_abort(qtbot, window)

    assert backend.get_experiment_state() is S.ABORTED
    assert _banner(window, "experiment").text() == "ABORTED"
    record = backend.get_session_records()[-1]
    assert record.outcome is Outcome.ABORTED
    assert record.samples_played == record.plan.sample_count


def test_library_change_after_complete_shows_notice(qtbot, window, fake_clock, sample_library_zip):
    _arm(window)
    _step(window, fake_clock, 3.0 + REST_S)
    _step(window, fake_clock, 60.0)
    _step(window, fake_clock, REST_S)
    _step(window, fake_clock, 60.0)
    assert window.backend.get_experiment_state() is S.COMPLETE
    assert _text(_strip(window), "runSessionText") == "Completed 2 of 2 trials · 2 attempts"

    window._setup_tab.load_path(str(sample_library_zip))

    assert window.backend.get_experiment_state() is S.READY
    assert _text(_strip(window), "runSessionText") == "Session reset because the library changed."
    assert window._schedule_tab.schedule_editor.schedule.trials == ()
    _build_schedule(window)
    _arm(window)
    assert _text(_strip(window), "runSessionText") == "No trials run yet"
