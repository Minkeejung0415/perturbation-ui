"""ScheduleRunStrip: picker, Arm Trial N and the per-state display (05-UI-SPEC "Run strip").

The pure formatting helpers are tested without Qt; the widget is driven by a
StubBackend whose run_controls / run_progress / session_records are set per
test, so every rendered string comes from backend DTOs (D-04).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.experiment.dto import (
    ARM_REFUSED_BAD_INDEX,
    ARM_REFUSED_NO_TRIALS,
    ARM_REFUSED_STATE,
    ArmResult,
    RunProgress,
    compute_run_controls,
)
from perturbation_ui.backend.experiment.session import Outcome, TrialRecord
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.schedule import ExperimentSchedule, ScheduleIssue, Trial
from perturbation_ui.widgets.tabs.schedule_run_strip import (
    ScheduleRunStrip,
    default_trial,
    format_countdown,
    format_elapsed,
    format_picker_entry,
    format_progress_text,
    format_session_line,
)

S = ExperimentState


# --- pure helpers --------------------------------------------------------------


def _record(trial, attempt=1, outcome=Outcome.COMPLETE, samples=200, rate=100.0):
    plan = SimpleNamespace(sample_count=200, sample_rate_hz=rate, steps=())
    return TrialRecord(
        trial_index=trial,
        attempt_number=attempt,
        plan=plan,
        armed_at=0.0,
        started_at=1.0,
        ended_at=3.0,
        outcome=outcome,
        samples_played=samples,
    )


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


@pytest.mark.parametrize(
    "seconds, text", [(4.11, "4.2 s"), (0.05, "0.1 s"), (0.0, "0.0 s"), (5.0, "5.0 s"), (1.0, "1.0 s")]
)
def test_format_countdown_rounds_up(seconds, text):
    assert format_countdown(seconds) == text


@pytest.mark.parametrize("seconds, text", [(12.46, "12.4"), (40.0, "40.0"), (0.3, "0.3"), (2.0, "2.0")])
def test_format_elapsed_floors(seconds, text):
    assert format_elapsed(seconds) == text


def test_format_progress_text():
    progress = _progress(
        S.RUNNING,
        trial_index=2,
        trial_count=5,
        step_index=3,
        step_count=8,
        elapsed_s=12.46,
        trial_duration_s=40.0,
    )
    assert format_progress_text(progress) == "Trial 2 of 5 · Step 3 of 8 · 12.4 s / 40.0 s"


def test_format_progress_text_missing_fields_is_empty():
    assert format_progress_text(_progress(S.ARMED, trial_index=1, trial_count=2)) == ""


def test_format_picker_entry():
    records = (
        _record(1),
        _record(2, outcome=Outcome.ABORTED),
        _record(4),
        _record(4, attempt=2),
    )
    assert format_picker_entry(3, records) == "Trial 3 · not run"
    assert format_picker_entry(2, records) == "Trial 2 · aborted"
    assert format_picker_entry(1, records) == "Trial 1 · complete"
    assert format_picker_entry(4, records) == "Trial 4 · complete · 2 attempts"


def test_format_picker_entry_latest_outcome_when_never_complete():
    records = (_record(1, outcome=Outcome.ABORTED), _record(1, attempt=2, outcome=Outcome.ERROR))
    assert format_picker_entry(1, records) == "Trial 1 · error · 2 attempts"


def test_format_session_line():
    assert format_session_line((), 5) == "No trials run yet"
    assert format_session_line((_record(1),), 5) == "Completed 1 of 5 trials · 1 attempt"
    records = (_record(1, outcome=Outcome.ABORTED), _record(1, attempt=2))
    assert format_session_line(records, 5) == "Completed 1 of 5 trials · 2 attempts"


def test_default_trial():
    assert default_trial((), 3) == 1
    assert default_trial((_record(1),), 3) == 2
    assert default_trial((_record(1), _record(2), _record(3)), 3) == 3
    assert default_trial((), 0) == 1


# --- widget ----------------------------------------------------------------------


def _schedule(n):
    return ExperimentSchedule(tuple(Trial() for _ in range(n)))


class _Provider:
    def __init__(self, n):
        self.schedule = _schedule(n)

    def __call__(self):
        return self.schedule


def _set(backend, state, *, records=(), progress=None):
    backend.experiment_state = state
    backend.session_records = tuple(records)
    backend.run_controls = compute_run_controls(
        state, library_present=True, has_attempts=bool(records)
    )
    backend.run_progress = progress if progress is not None else _progress(state)


def _strip(qtbot, backend, trials=2, state=S.READY, **kw):
    if state is not None:
        _set(backend, state, **kw)
    provider = _Provider(trials)
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    strip = ScheduleRunStrip(backend, provider, host)
    layout.addWidget(strip)
    host.resize(900, 300)
    host.show()
    qtbot.waitExposed(host)
    strip.provider = provider
    strip.host = host  # qtbot keeps only a weak reference
    return strip


def _w(strip, cls, name):
    found = strip.findChild(cls, name)
    assert found is not None, f"missing {cls.__name__} #{name}"
    return found


def _text(strip, name):
    return _w(strip, QLabel, name).text()


def _arm(strip) -> QPushButton:
    return _w(strip, QPushButton, "runArmButton")


def _picker(strip) -> QComboBox:
    return _w(strip, QComboBox, "runTrialPicker")


def _page(strip) -> str:
    return strip.current_page().objectName()


def _tone(strip) -> str:
    return _w(strip, QWidget, "runStatusBlock").property("tone")


def test_hidden_in_idle(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, state=S.IDLE)
    assert not strip.isVisible()


def test_hidden_for_unknown_state_text(qtbot, stub_backend):
    stub_backend.experiment_state = "N/A (mock)"
    stub_backend.run_progress = None
    strip = _strip(qtbot, stub_backend, state=None)
    assert not strip.isVisible()


@pytest.mark.parametrize("state", [S.READY, S.ARMED, S.RUNNING, S.COMPLETE])
def test_visible_in_run_states(qtbot, stub_backend, state):
    strip = _strip(qtbot, stub_backend, state=state)
    assert strip.isVisible()


def test_plain_string_state_is_coerced(qtbot, stub_backend):
    _set(stub_backend, S.READY)
    stub_backend.experiment_state = "READY"
    stub_backend.run_progress = _progress("READY")
    strip = _strip(qtbot, stub_backend, state=None)
    assert strip.isVisible()
    assert _text(strip, "runStatusHeading") == "Ready"


def test_ready_two_trials(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, trials=2)
    picker = _picker(strip)
    assert [picker.itemText(i) for i in range(picker.count())] == [
        "Trial 1 · not run",
        "Trial 2 · not run",
    ]
    assert picker.itemData(0) == 0 and picker.itemData(1) == 1
    assert picker.currentIndex() == 0
    assert picker.isEnabled()
    assert picker.accessibleName() == "Trial to arm"
    assert _arm(strip).text() == "Arm All Trials"
    assert _arm(strip).isEnabled()
    assert _arm(strip).toolTip() == (
        "Confirm and run every trial in order after a 3-second countdown, preserving trial rest periods."
    )
    assert _page(strip) == "runMessagePage"
    assert _text(strip, "runStatusHeading") == "Ready"
    assert _text(strip, "runStatusDetail") == "Arm All Trials to confirm and run the full schedule from Trial 1."
    assert _tone(strip) == "neutral"
    assert _text(strip, "runSessionText") == "No trials run yet"


def test_ready_no_trials(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, trials=0)
    assert _arm(strip).text() == "Arm All Trials"
    assert not _arm(strip).isEnabled()
    assert _arm(strip).toolTip() == "Add a trial to the schedule first."
    assert not _picker(strip).isEnabled()
    assert _text(strip, "runStatusDetail") == "Add a trial to the schedule to arm it."


def test_ready_target_already_ran(qtbot, stub_backend):
    records = (_record(1, outcome=Outcome.ABORTED),)
    strip = _strip(qtbot, stub_backend, trials=2, records=records)
    assert _arm(strip).text() == "Arm All Trials"
    assert _text(strip, "runStatusDetail") == (
        "Arm All Trials runs the full schedule again and records new attempts."
    )


def test_click_arm_calls_backend_with_snapshot(qtbot, stub_backend):
    stub_backend.arm_result = ArmResult(True, (), None, 1)
    strip = _strip(qtbot, stub_backend)
    acted, armed = [], []
    strip.acted.connect(lambda: acted.append(1))
    strip.armed.connect(armed.append)
    _arm(strip).click()
    assert stub_backend.arm_calls == [(strip.provider.schedule, 1)]
    assert armed == [1]
    assert acted == [1]


def _issue(n):
    return ScheduleIssue("bad_duration", f"problem {n}", step=1, trial=1)


@pytest.mark.parametrize("count, phrase", [(2, "2 issues"), (1, "1 issue")])
def test_arm_refused_compile(qtbot, stub_backend, count, phrase):
    issues = tuple(_issue(i) for i in range(count))
    stub_backend.arm_result = ArmResult(False, issues, None)
    strip = _strip(qtbot, stub_backend)
    refused, armed = [], []
    strip.arm_refused.connect(refused.append)
    strip.armed.connect(armed.append)
    _arm(strip).click()
    assert refused == [issues]
    assert armed == []
    assert _page(strip) == "runMessagePage"
    assert _text(strip, "runStatusHeading") == "Trial 1 was not armed"
    assert _text(strip, "runStatusDetail") == (
        f"The schedule has {phrase}. Fix them in the list below, then arm again."
    )
    assert _tone(strip) == "alert"


@pytest.mark.parametrize(
    "reason, detail",
    [
        (ARM_REFUSED_NO_TRIALS, "Add a trial to the schedule to arm it."),
        (ARM_REFUSED_BAD_INDEX, "Trial 1 is not in the schedule."),
        (ARM_REFUSED_STATE, "Arming is not available in the current state."),
    ],
)
def test_arm_refused_other_reasons(qtbot, stub_backend, reason, detail):
    stub_backend.arm_result = ArmResult(False, (), reason)
    strip = _strip(qtbot, stub_backend)
    refused = []
    strip.arm_refused.connect(refused.append)
    _arm(strip).click()
    assert refused == []
    assert _text(strip, "runStatusHeading") == "Trial 1 was not armed"
    assert _text(strip, "runStatusDetail") == detail
    assert _tone(strip) == "alert"


def test_clear_refusal_restores_ready_copy(qtbot, stub_backend):
    stub_backend.arm_result = ArmResult(False, (_issue(1),), None)
    strip = _strip(qtbot, stub_backend)
    _arm(strip).click()
    strip.clear_refusal()
    strip.refresh()
    assert _text(strip, "runStatusHeading") == "Ready"
    assert _tone(strip) == "neutral"


def test_hidden_picker_does_not_change_full_schedule_arm(qtbot, stub_backend):
    stub_backend.arm_result = ArmResult(True, (), None, 2)
    strip = _strip(qtbot, stub_backend, trials=2)
    _picker(strip).setCurrentIndex(1)
    assert _arm(strip).text() == "Arm All Trials"
    assert _text(strip, "runStatusDetail") == "Arm All Trials to confirm and run the full schedule from Trial 1."
    _arm(strip).click()
    assert stub_backend.arm_calls[-1][1] == 1


def test_manual_choice_survives_unchanged_refresh(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, trials=3)
    _picker(strip).setCurrentIndex(2)
    strip.refresh_progress()
    strip.refresh()
    assert _picker(strip).currentIndex() == 2
    assert _arm(strip).text() == "Arm All Trials"


def test_manual_choice_resets_when_records_change(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, trials=3)
    _picker(strip).setCurrentIndex(2)
    _set(stub_backend, S.READY, records=(_record(1),))
    strip.refresh()
    assert _picker(strip).currentIndex() == 1
    assert _arm(strip).text() == "Arm All Trials"


def test_manual_choice_resets_when_trial_count_changes(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, trials=3)
    _picker(strip).setCurrentIndex(2)
    strip.provider.schedule = _schedule(4)
    strip.refresh()
    assert _picker(strip).count() == 4
    assert _picker(strip).currentIndex() == 0


def test_armed_page(qtbot, stub_backend):
    progress = _progress(S.ARMED, trial_index=1, trial_count=2, rest_s=1.0, rest_remaining_s=1.0)
    strip = _strip(qtbot, stub_backend, state=S.ARMED, progress=progress)
    assert _page(strip) == "runArmedPage"
    assert _text(strip, "runCountdownCaption") == "Trial 1 starts in"
    assert _text(strip, "runCountdownValue") == "1.0 s"
    assert _text(strip, "runArmedHint") == (
        "All trials run automatically in order. Disarm cancels the countdown; ABORT stops the sequence."
    )
    assert not _picker(strip).isEnabled()
    assert not _arm(strip).isEnabled()
    assert _arm(strip).toolTip() == "Trial 1 is already armed."
    assert _w(strip, QLabel, "runCountdownValue").accessibleName() == "Rest countdown"


def test_armed_countdown_updates_on_refresh_progress(qtbot, stub_backend):
    progress = _progress(S.ARMED, trial_index=1, trial_count=2, rest_s=5.0, rest_remaining_s=5.0)
    strip = _strip(qtbot, stub_backend, state=S.ARMED, progress=progress)
    stub_backend.run_progress = _progress(
        S.ARMED, trial_index=1, trial_count=2, rest_s=5.0, rest_remaining_s=4.11
    )
    strip.refresh_progress()
    assert _text(strip, "runCountdownValue") == "4.2 s"


def _running(elapsed=0.5):
    return _progress(
        S.RUNNING,
        trial_index=1,
        trial_count=2,
        step_index=1,
        step_count=1,
        elapsed_s=elapsed,
        trial_duration_s=2.0,
        rest_s=0.0,
        samples_played=int(elapsed * 100),
        sample_count=200,
    )


def test_running_page(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, state=S.RUNNING, progress=_running(0.5))
    assert _page(strip) == "runProgressPage"
    assert _text(strip, "runProgressText") == "Trial 1 of 2 · Step 1 of 1 · 0.5 s / 2.0 s"
    bar = _w(strip, QProgressBar, "runProgressBar")
    assert (bar.minimum(), bar.maximum(), bar.value()) == (0, 1000, 250)
    assert not bar.isTextVisible()
    assert bar.accessibleName() == "Trial progress"
    assert _arm(strip).toolTip() == "A trial is running."


def test_refresh_progress_updates_without_rebuilding_picker(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, state=S.RUNNING, progress=_running(0.5))
    picker = _picker(strip)
    rebuilt = []
    picker.model().modelReset.connect(lambda: rebuilt.append(1))
    picker.model().rowsInserted.connect(lambda *a: rebuilt.append(1))
    picker.model().rowsRemoved.connect(lambda *a: rebuilt.append(1))
    stub_backend.run_progress = _running(1.5)
    strip.refresh_progress()
    assert _text(strip, "runProgressText") == "Trial 1 of 2 · Step 1 of 1 · 1.5 s / 2.0 s"
    assert _w(strip, QProgressBar, "runProgressBar").value() == 750
    assert rebuilt == []


def test_refresh_progress_rerenders_on_state_change(qtbot, stub_backend):
    progress = _progress(S.ARMED, trial_index=1, trial_count=2, rest_s=1.0, rest_remaining_s=0.2)
    strip = _strip(qtbot, stub_backend, state=S.ARMED, progress=progress)
    _set(stub_backend, S.RUNNING, progress=_running(0.0))
    strip.refresh_progress()
    assert _page(strip) == "runProgressPage"


def test_complete_one_of_two(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend, state=S.COMPLETE, records=(_record(1),))
    assert _page(strip) == "runMessagePage"
    assert _text(strip, "runStatusHeading") == "Trial 1 complete"
    assert _text(strip, "runStatusDetail") == "Attempt 1 · 2.0 s recorded · 1 of 2 trials complete"
    assert _tone(strip) == "ok"
    assert _arm(strip).isEnabled()
    assert _arm(strip).text() == "Arm All Trials"
    assert _text(strip, "runSessionText") == "Completed 1 of 2 trials · 1 attempt"


def test_complete_all_trials(qtbot, stub_backend):
    records = (_record(1), _record(2))
    strip = _strip(qtbot, stub_backend, state=S.COMPLETE, records=records)
    assert _text(strip, "runStatusHeading") == "All trials complete"
    assert _text(strip, "runStatusDetail") == "Trial 2 finished · attempt 1 · 2.0 s recorded"
    assert _tone(strip) == "ok"
    assert _arm(strip).isEnabled()
    assert _arm(strip).text() == "Arm All Trials"
    assert _text(strip, "runSessionText") == "Completed 2 of 2 trials · 2 attempts"


def test_session_reset_notice(qtbot, stub_backend):
    _set(stub_backend, S.READY, progress=_progress(S.READY, library_reset_notice=True))
    strip = _strip(qtbot, stub_backend, state=None)
    assert _text(strip, "runSessionText") == "Session reset because the library changed."


@pytest.mark.parametrize(
    "state, heading", [(S.ABORTED, "Trial aborted"), (S.ERROR, "Trial stopped by an error")]
)
def test_latched_states_render_alert_message(qtbot, stub_backend, state, heading):
    strip = _strip(qtbot, stub_backend, state=state)
    assert strip.isVisible()
    assert _page(strip) == "runMessagePage"
    assert _text(strip, "runStatusHeading") == heading
    assert _tone(strip) == "alert"
    assert not _arm(strip).isEnabled()


def test_focus_chain_and_auto_default(qtbot, stub_backend):
    strip = _strip(qtbot, stub_backend)
    assert strip.focus_chain() == [
        _picker(strip),
        _arm(strip),
        _w(strip, QPushButton, "runDisarmButton"),
        _w(strip, QPushButton, "runAcknowledgeButton"),
        _w(strip, QPushButton, "runResetButton"),
    ]
    for button in strip.findChildren(QPushButton):
        assert not button.autoDefault()
