"""Run strip session controls: Reset Session, its confirmation, and session notices (D-09, D-11, D-22, D-24)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QComboBox, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from perturbation_ui.backend.experiment.dto import RunProgress, compute_run_controls
from perturbation_ui.backend.experiment.session import Outcome, TrialRecord
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.schedule import ExperimentSchedule, Trial
from perturbation_ui.widgets.tabs import schedule_run_strip
from perturbation_ui.widgets.tabs.schedule_run_strip import (
    ScheduleRunStrip,
    build_reset_session_confirmation,
    format_reset_confirmation,
)

S = ExperimentState
RESET_TOOLTIP = "Clear all recorded attempts and go back to Trial 1. The schedule is not changed."


@pytest.fixture(autouse=True)
def no_blocking_dialogs(monkeypatch):
    """Any modal dialog a test did not expect fails the test instead of blocking it."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected modal dialog: {args!r}")

    monkeypatch.setattr(QMessageBox, "exec", refuse)


# --- pure helpers -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "attempts, trials, text",
    [
        (3, 2, "This clears 3 recorded attempts across 2 trials and goes back to Trial 1. The schedule is not changed."),
        (1, 1, "This clears 1 recorded attempt across 1 trial and goes back to Trial 1. The schedule is not changed."),
        (2, 1, "This clears 2 recorded attempts across 1 trial and goes back to Trial 1. The schedule is not changed."),
    ],
)
def test_format_reset_confirmation(attempts, trials, text):
    assert format_reset_confirmation(attempts, trials) == text


def test_build_reset_confirmation(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    box, affirm, dismiss = build_reset_session_confirmation(parent, 3, 2)
    assert box.windowTitle() == "Reset session?"
    assert box.text() == format_reset_confirmation(3, 2)
    assert affirm.text() == "Reset Session"
    assert dismiss.text() == "Keep Session"
    assert box.buttonRole(affirm) == QMessageBox.ButtonRole.AcceptRole
    assert box.buttonRole(dismiss) == QMessageBox.ButtonRole.RejectRole
    assert box.defaultButton() is dismiss
    assert box.escapeButton() is dismiss


# --- widget on a StubBackend ------------------------------------------------------------------


def _progress(state, **kw):
    base = dict(
        state=state,
        trial_index=None,
        trial_count=None,
        step_index=None,
        step_count=None,
        elapsed_s=0.0,
        trial_duration_s=0.0,
        rest_s=None,
        rest_remaining_s=None,
        samples_played=0,
        sample_count=0,
        library_reset_notice=False,
    )
    base.update(kw)
    return RunProgress(**base)


def _record(trial, outcome=Outcome.COMPLETE, attempt=1):
    plan = SimpleNamespace(sample_count=200, sample_rate_hz=100.0, steps=(SimpleNamespace(end=200),))
    return TrialRecord(trial, attempt, plan, 0.0, 1.0, 3.0, outcome, 200)


class _Provider:
    def __init__(self, schedule):
        self.schedule = schedule

    def __call__(self):
        return self.schedule


def _host(qtbot, backend, schedule):
    provider = _Provider(schedule)
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    strip = ScheduleRunStrip(backend, provider, host)
    layout.addWidget(strip)
    host.resize(1000, 320)
    host.show()
    qtbot.waitExposed(host)
    strip.provider = provider
    strip.host = host
    return strip


def _stub_strip(qtbot, backend, state, *, records=(), trials=2, progress=None):
    backend.experiment_state = state
    backend.session_records = tuple(records)
    backend.run_controls = compute_run_controls(state, library_present=True, has_attempts=bool(records))
    if progress is None and state in (S.ARMED, S.RUNNING):
        progress = _progress(state, trial_index=1, trial_count=trials, rest_s=1.0, rest_remaining_s=1.0)
    backend.run_progress = progress if progress is not None else _progress(state)
    return _host(qtbot, backend, ExperimentSchedule(tuple(Trial() for _ in range(trials))))


def _w(strip, cls, name):
    found = strip.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _reset(strip) -> QPushButton:
    return _w(strip, QPushButton, "runResetButton")


ONE = (_record(1),)


@pytest.mark.parametrize(
    "state, records, enabled, tooltip",
    [
        (S.READY, ONE, True, RESET_TOOLTIP),
        (S.COMPLETE, ONE, True, RESET_TOOLTIP),
        (S.READY, (), False, "No attempts to reset."),
        (S.COMPLETE, (), False, "No attempts to reset."),
        (S.ARMED, ONE, False, "Not available while a trial is armed or running."),
        (S.RUNNING, ONE, False, "Not available while a trial is armed or running."),
        (S.ABORTED, ONE, False, "Acknowledge the aborted trial first."),
        (S.ERROR, ONE, False, "Acknowledge the error first."),
    ],
)
def test_reset_button_matrix(qtbot, stub_backend, state, records, enabled, tooltip):
    strip = _stub_strip(qtbot, stub_backend, state, records=records)
    reset = _reset(strip)
    assert reset.text() == "Reset Session"
    assert reset.isEnabled() is enabled
    assert reset.isEnabled() == stub_backend.run_controls.can_reset_session
    assert reset.toolTip() == tooltip
    assert not reset.autoDefault()
    assert reset.minimumWidth() >= 140


def test_reset_button_is_last_after_the_stretch(qtbot, stub_backend):
    strip = _stub_strip(qtbot, stub_backend, S.READY, records=ONE)
    row = _w(strip, QWidget, "runControlsRow").layout()
    last = row.itemAt(row.count() - 1)
    assert last.widget() is _reset(strip)
    kinds = [
        "widget" if row.itemAt(i).widget() is not None else "spacer" for i in range(row.count())
    ]
    acknowledge = [row.itemAt(i).widget() for i in range(row.count())].index(
        _w(strip, QPushButton, "runAcknowledgeButton")
    )
    assert "spacer" in kinds[acknowledge + 1 : -1]


def test_reset_kept_does_not_reset(qtbot, stub_backend, monkeypatch):
    calls = []
    monkeypatch.setattr(
        schedule_run_strip, "confirm_reset_session", lambda *a: calls.append(a[1:]) or False
    )
    strip = _stub_strip(qtbot, stub_backend, S.READY, records=(_record(1), _record(2), _record(1, attempt=2)))
    _reset(strip).click()
    assert calls == [(3, 2)]
    assert stub_backend.reset_calls == 0


def test_ready_copy_already_run(qtbot, stub_backend):
    strip = _stub_strip(qtbot, stub_backend, S.READY, records=(_record(1),), trials=1)
    assert _w(strip, QLabel, "runStatusDetail").text() == (
        "Arm All Trials runs the full schedule again and records new attempts."
    )


# --- flows on a MockBackend ---------------------------------------------------------------------


@pytest.fixture
def mock_strip(qtbot, fake_clock, sample_library_zip, schedule_factory):
    backend = MockBackend(clock=fake_clock)
    assert backend.load_library(str(sample_library_zip)).ok
    names = [v.name for v in backend.get_library_metadata().variables]
    schedule = schedule_factory(names, trials=2, steps=1, step_s=0.5, rest_s=0.0, profile="B")
    strip = _host(qtbot, backend, schedule)
    strip.backend_ = backend
    strip.zip_path = str(sample_library_zip)
    return strip


def _complete_trial_one(strip, clock):
    _w(strip, QPushButton, "runArmButton").click()
    clock.advance(3.0)
    strip.backend_.advance()
    for _ in range(2):
        strip.backend_.advance()
        clock.advance(1.0)
        strip.backend_.advance()
    assert strip.backend_.get_experiment_state() is S.COMPLETE
    strip.refresh()


def test_reset_confirmed(qtbot, mock_strip, fake_clock, monkeypatch):
    strip = mock_strip
    _complete_trial_one(strip, fake_clock)
    picker = _w(strip, QComboBox, "runTrialPicker")
    assert picker.currentText() == "Trial 2 · complete"
    calls = []
    monkeypatch.setattr(
        schedule_run_strip, "confirm_reset_session", lambda *a: calls.append(a[1:]) or True
    )
    acted = []
    strip.acted.connect(lambda: acted.append(1))

    _reset(strip).click()

    assert calls == [(2, 2)]
    assert strip.backend_.get_session_records() == ()
    assert strip.backend_.get_experiment_state() is S.READY
    assert picker.currentIndex() == 0
    assert picker.currentText() == "Trial 1 · not run"
    assert _w(strip, QLabel, "runSessionText").text() == "No trials run yet"
    assert not _reset(strip).isEnabled()
    assert acted == [1]


def test_reset_returns_manual_choice_to_trial_one(qtbot, mock_strip, fake_clock, monkeypatch):
    strip = mock_strip
    _complete_trial_one(strip, fake_clock)
    picker = _w(strip, QComboBox, "runTrialPicker")
    picker.setCurrentIndex(1)
    monkeypatch.setattr(schedule_run_strip, "confirm_reset_session", lambda *a: True)
    _reset(strip).click()
    assert picker.currentIndex() == 0
    assert _w(strip, QPushButton, "runArmButton").text() == "Arm All Trials"


def test_reset_kept_with_mock_backend(qtbot, mock_strip, fake_clock, monkeypatch):
    strip = mock_strip
    _complete_trial_one(strip, fake_clock)
    records = strip.backend_.get_session_records()
    monkeypatch.setattr(schedule_run_strip, "confirm_reset_session", lambda *a: False)
    _reset(strip).click()
    assert strip.backend_.get_session_records() == records
    assert strip.backend_.get_experiment_state() is S.COMPLETE


def test_library_reset_notice(qtbot, mock_strip, fake_clock):
    strip = mock_strip
    _complete_trial_one(strip, fake_clock)
    strip.backend_.load_library(strip.zip_path)
    strip.refresh()
    session = _w(strip, QLabel, "runSessionText")
    assert session.text() == "Session reset because the library changed."

    _w(strip, QPushButton, "runArmButton").click()
    assert strip.backend_.get_experiment_state() is S.ARMED
    assert session.text() != "Session reset because the library changed."
    assert session.text() == "No trials run yet"
