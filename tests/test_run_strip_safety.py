"""Run strip safety controls: Disarm, Acknowledge and the ABORTED/ERROR presentation.

Matrix and copy tests drive a StubBackend whose RunControls come from
``compute_run_controls`` (D-04); the flow tests use a MockBackend on a FakeClock
so abort positions and error reasons come from real TrialRecords (D-12..D-15).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QVBoxLayout, QWidget

from perturbation_ui.backend.experiment.dto import ArmResult, RunProgress, compute_run_controls
from perturbation_ui.backend.experiment.session import Outcome, TrialRecord
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.schedule import ExperimentSchedule, Trial
from perturbation_ui.widgets.tabs.schedule_run_strip import ScheduleRunStrip, abort_position

S = ExperimentState
LATCHED_DETAIL = "Output was set to zero. Acknowledge to continue."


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


def _active_progress(state, trial):
    if state is S.ARMED:
        return _progress(state, trial_index=trial, trial_count=2, rest_s=1.0, rest_remaining_s=1.0)
    return _progress(
        state,
        trial_index=trial,
        trial_count=2,
        step_index=1,
        step_count=1,
        elapsed_s=0.5,
        trial_duration_s=2.0,
        rest_s=0.0,
        samples_played=50,
        sample_count=200,
    )


class _Provider:
    def __init__(self, schedule):
        self.schedule = schedule

    def __call__(self):
        return self.schedule


def _set(backend, state, *, records=(), progress=None, library_present=True):
    backend.experiment_state = state
    backend.session_records = tuple(records)
    backend.run_controls = compute_run_controls(
        state, library_present=library_present, has_attempts=bool(records)
    )
    backend.run_progress = progress if progress is not None else _progress(state)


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
    strip.host = host  # qtbot keeps only a weak reference
    return strip


def _stub_strip(qtbot, backend, state, *, trials=2, records=(), progress=None):
    _set(backend, state, records=records, progress=progress)
    return _host(qtbot, backend, ExperimentSchedule(tuple(Trial() for _ in range(trials))))


def _w(strip, cls, name):
    found = strip.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _text(strip, name):
    return _w(strip, QLabel, name).text()


def _button(strip, name) -> QPushButton:
    return _w(strip, QPushButton, name)


def _focused(widget) -> bool:
    return widget.hasFocus() or QApplication.focusWidget() is widget


def _activate(qtbot, strip):
    strip.host.activateWindow()
    qtbot.waitUntil(strip.host.isActiveWindow)


def _record(trial=1, *, outcome=Outcome.ABORTED, started=True, samples=73, ends=(50, 150), reason=None):
    steps = tuple(SimpleNamespace(end=end) for end in ends)
    plan = SimpleNamespace(sample_count=ends[-1] if ends else 0, sample_rate_hz=100.0, steps=steps)
    return TrialRecord(
        trial_index=trial,
        attempt_number=1,
        plan=plan,
        armed_at=0.0,
        started_at=1.0 if started else None,
        ended_at=2.0,
        outcome=outcome,
        samples_played=samples if started else 0,
        error_reason=reason,
    )


# --- control matrix and tooltips (StubBackend) ---------------------------------------


@pytest.mark.parametrize("state", [S.READY, S.ARMED, S.RUNNING, S.COMPLETE, S.ABORTED, S.ERROR])
def test_control_matrix(qtbot, stub_backend, state):
    progress = _active_progress(state, 1) if state in (S.ARMED, S.RUNNING) else None
    strip = _stub_strip(qtbot, stub_backend, state, progress=progress)
    controls = stub_backend.run_controls
    assert _button(strip, "runDisarmButton").isEnabled() == controls.can_disarm
    assert _button(strip, "runAcknowledgeButton").isEnabled() == controls.can_acknowledge
    assert _button(strip, "runArmButton").isEnabled() == controls.can_arm
    assert _w(strip, QComboBox, "runTrialPicker").isEnabled() == controls.can_arm
    if state in (S.ABORTED, S.ERROR):
        enabled = [b.objectName() for b in strip.findChildren(QPushButton) if b.isEnabled()]
        assert enabled == ["runAcknowledgeButton"]
        assert not _w(strip, QComboBox, "runTrialPicker").isEnabled()


def test_buttons_follow_arm_in_controls_row(qtbot, stub_backend):
    strip = _stub_strip(qtbot, stub_backend, S.READY)
    row = _w(strip, QWidget, "runControlsRow").layout()
    names = [row.itemAt(i).widget().objectName() for i in range(row.count()) if row.itemAt(i).widget()]
    assert names[:5] == [
        "runTrialCaption",
        "runTrialPicker",
        "runArmButton",
        "runDisarmButton",
        "runAcknowledgeButton",
    ]
    for name in ("runDisarmButton", "runAcknowledgeButton"):
        assert not _button(strip, name).autoDefault()


def test_disarm_text_and_tooltips(qtbot, stub_backend):
    strip = _stub_strip(qtbot, stub_backend, S.ARMED, progress=_active_progress(S.ARMED, 2))
    disarm = _button(strip, "runDisarmButton")
    assert disarm.text() == "Disarm Trial 2"
    assert disarm.toolTip() == "Cancel arming and return to Ready. Nothing is recorded."

    _set(stub_backend, S.RUNNING, progress=_active_progress(S.RUNNING, 2))
    strip.refresh()
    assert not disarm.isEnabled()
    assert disarm.toolTip() == "A running trial cannot be disarmed. Use ABORT to stop it."

    _set(stub_backend, S.READY)
    strip.refresh()
    assert disarm.text() == "Disarm Trial"
    assert disarm.toolTip() == "Nothing is armed."


@pytest.mark.parametrize(
    "state, tooltip",
    [
        (S.ABORTED, "Clear the aborted state. Returns to Ready, or to Idle if no valid library is loaded."),
        (S.ERROR, "Clear the error. Returns to Ready, or to Idle if no valid library is loaded."),
        (S.READY, "Nothing to acknowledge."),
        (S.COMPLETE, "Nothing to acknowledge."),
    ],
)
def test_acknowledge_tooltips(qtbot, stub_backend, state, tooltip):
    strip = _stub_strip(qtbot, stub_backend, state)
    acknowledge = _button(strip, "runAcknowledgeButton")
    assert acknowledge.text() == "Acknowledge"
    assert acknowledge.toolTip() == tooltip


@pytest.mark.parametrize(
    "state, tooltip",
    [(S.ABORTED, "Acknowledge the aborted trial first."), (S.ERROR, "Acknowledge the error first.")],
)
def test_arm_tooltips_latched(qtbot, stub_backend, state, tooltip):
    strip = _stub_strip(qtbot, stub_backend, state)
    assert _button(strip, "runArmButton").toolTip() == tooltip


# --- abort_position (pure) ------------------------------------------------------------


def test_abort_position_pure():
    assert abort_position(_record(started=False)) is None
    assert abort_position(_record(samples=73)) == (2, 2, 0.73)
    assert abort_position(_record(samples=0)) == (1, 2, 0.0)
    assert abort_position(_record(samples=150)) == (2, 2, 1.5)


# --- latched copy (StubBackend records) -------------------------------------------------


def _alert(strip):
    return _w(strip, QWidget, "runStatusBlock").property("tone") == "alert"


def test_aborted_copy_from_record(qtbot, stub_backend):
    strip = _stub_strip(qtbot, stub_backend, S.ABORTED, records=(_record(samples=73),))
    assert _text(strip, "runStatusHeading") == "Trial 1 aborted"
    assert _text(strip, "runStatusDetail") == (
        "Stopped at Step 2 of 2, 0.7 s into the trial. Output was set to zero. Acknowledge to continue."
    )
    assert _alert(strip)
    assert _w(strip, QLabel, "runErrorReason").isHidden()


@pytest.mark.parametrize(
    "state, heading", [(S.ABORTED, "Trial aborted"), (S.ERROR, "Trial stopped by an error")]
)
def test_latched_copy_without_record(qtbot, stub_backend, state, heading):
    strip = _stub_strip(qtbot, stub_backend, state)
    assert _text(strip, "runStatusHeading") == heading
    assert _text(strip, "runStatusDetail") == LATCHED_DETAIL
    assert _alert(strip)
    assert _w(strip, QLabel, "runErrorReason").isHidden()


def test_latched_copy_ignores_record_with_other_outcome(qtbot, stub_backend):
    strip = _stub_strip(qtbot, stub_backend, S.ERROR, records=(_record(outcome=Outcome.COMPLETE),))
    assert _text(strip, "runStatusHeading") == "Trial stopped by an error"


# --- flows on a MockBackend ---------------------------------------------------------------


@pytest.fixture
def mock_strip(qtbot, fake_clock, sample_library_zip, schedule_factory):
    backend = MockBackend(clock=fake_clock)
    assert backend.load_library(str(sample_library_zip)).ok
    names = [v.name for v in backend.get_library_metadata().variables]
    schedule = schedule_factory(names, trials=2, steps=2, step_s=0.5, rest_s=1.0, profile="B")
    strip = _host(qtbot, backend, schedule)
    strip.backend_ = backend
    return strip


def _arm(strip):
    _button(strip, "runArmButton").click()
    assert strip.backend_.get_experiment_state() is S.ARMED


def _run_to(strip, clock, seconds):
    clock.advance(1.0)
    strip.backend_.advance()
    assert strip.backend_.get_experiment_state() is S.RUNNING
    clock.advance(seconds)
    strip.backend_.advance()


def test_aborted_copy_during_step(mock_strip, fake_clock):
    strip = mock_strip
    _arm(strip)
    _run_to(strip, fake_clock, 0.62)
    assert strip.backend_.abort()
    strip.refresh()
    record = strip.backend_.get_session_records()[-1]
    step, steps, seconds = abort_position(record)
    assert (step, steps) == (2, 2)
    assert _text(strip, "runStatusHeading") == "Trial 1 aborted"
    assert _text(strip, "runStatusDetail") == (
        f"Stopped at Step {step} of {steps}, 0.6 s into the trial. "
        "Output was set to zero. Acknowledge to continue."
    )
    assert _alert(strip)
    assert strip.current_page().objectName() == "runMessagePage"


def test_aborted_copy_during_rest(mock_strip, fake_clock):
    strip = mock_strip
    _arm(strip)
    fake_clock.advance(0.4)
    strip.backend_.advance()
    assert strip.backend_.abort()
    strip.refresh()
    assert _text(strip, "runStatusHeading") == "Trial 1 aborted"
    assert _text(strip, "runStatusDetail") == (
        "Stopped during the rest countdown. Nothing was played. "
        "Output was set to zero. Acknowledge to continue."
    )
    assert _alert(strip)


def test_error_copy(mock_strip, fake_clock):
    strip = mock_strip
    _arm(strip)
    _run_to(strip, fake_clock, 0.2)
    assert strip.backend_.inject_fault("simulated fault")
    strip.refresh()
    assert _text(strip, "runStatusHeading") == "Trial 1 stopped by an error"
    reason = _w(strip, QLabel, "runErrorReason")
    assert reason.isVisible()
    assert reason.text() == "simulated fault"
    assert reason.textFormat() == Qt.TextFormat.PlainText
    assert reason.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
    assert _text(strip, "runStatusDetail") == LATCHED_DETAIL
    assert _alert(strip)


def test_error_reason_hidden_after_acknowledge(mock_strip, fake_clock):
    strip = mock_strip
    _arm(strip)
    _run_to(strip, fake_clock, 0.2)
    strip.backend_.inject_fault("simulated fault")
    strip.refresh()
    _button(strip, "runAcknowledgeButton").click()
    assert _w(strip, QLabel, "runErrorReason").isHidden()
    assert _text(strip, "runStatusHeading") == "Ready"


def test_disarm_click_flow(qtbot, mock_strip):
    strip = mock_strip
    _activate(qtbot, strip)
    _arm(strip)
    acted = []
    strip.acted.connect(lambda: acted.append(1))
    _button(strip, "runDisarmButton").click()
    assert strip.backend_.get_experiment_state() is S.READY
    assert strip.backend_.get_session_records() == ()
    assert acted == [1]
    qtbot.waitUntil(lambda: _focused(_button(strip, "runArmButton")))


def test_acknowledge_click_flow(qtbot, mock_strip, fake_clock):
    strip = mock_strip
    _activate(qtbot, strip)
    _arm(strip)
    strip.backend_.abort()
    strip.refresh()
    acted = []
    strip.acted.connect(lambda: acted.append(1))
    _button(strip, "runAcknowledgeButton").click()
    assert strip.backend_.get_experiment_state() is S.READY
    assert acted == [1]
    qtbot.waitUntil(lambda: _focused(_button(strip, "runArmButton")))


def test_acknowledge_without_library_goes_idle(qtbot, mock_strip):
    strip = mock_strip
    _arm(strip)
    strip.backend_.abort()
    strip.backend_.clear_library()
    strip.refresh()
    assert strip.isVisible()
    _button(strip, "runAcknowledgeButton").click()
    assert strip.backend_.get_experiment_state() is S.IDLE
    assert not strip.isVisible()


def test_abort_does_not_move_focus(qtbot, mock_strip):
    strip = mock_strip
    _activate(qtbot, strip)
    _arm(strip)
    disarm = _button(strip, "runDisarmButton")
    disarm.setFocus(Qt.FocusReason.OtherFocusReason)
    qtbot.waitUntil(lambda: _focused(disarm))
    strip.backend_.abort()
    strip.refresh()
    focus = QApplication.focusWidget()
    assert focus is not _button(strip, "runAcknowledgeButton")
    assert focus is None or focus is disarm or not strip.isAncestorOf(focus)


def test_arm_moves_focus_to_disarm(qtbot, mock_strip):
    strip = mock_strip
    _activate(qtbot, strip)
    _arm(strip)
    qtbot.waitUntil(lambda: _focused(_button(strip, "runDisarmButton")))


def test_refused_arm_keeps_focus_on_arm(qtbot, stub_backend):
    stub_backend.arm_result = ArmResult(False, (), "state")
    strip = _stub_strip(qtbot, stub_backend, S.READY)
    _activate(qtbot, strip)
    _button(strip, "runArmButton").click()
    qtbot.waitUntil(lambda: _focused(_button(strip, "runArmButton")))


def test_focus_chain_order(qtbot, stub_backend):
    strip = _stub_strip(qtbot, stub_backend, S.READY)
    assert strip.focus_chain() == [
        _w(strip, QComboBox, "runTrialPicker"),
        _button(strip, "runArmButton"),
        _button(strip, "runDisarmButton"),
        _button(strip, "runAcknowledgeButton"),
        _button(strip, "runResetButton"),
    ]
