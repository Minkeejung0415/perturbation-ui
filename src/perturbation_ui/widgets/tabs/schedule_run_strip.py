"""Confirm and arm the full schedule, display countdown/rest/progress, and stop safely.

Enablement comes from BackendInterface. The strip owns no clock; the host
refreshes state and progress. Trial-level formatting helpers remain available
for displaying existing session records.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.experiment.dto import (
    ARM_REFUSED_BAD_INDEX,
    ARM_REFUSED_NO_TRIALS,
    ArmResult,
    RunProgress,
)
from perturbation_ui.backend.experiment.session import (
    Outcome,
    TrialRecord,
    next_incomplete_trial,
)
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.schedule import ExperimentSchedule

_S = ExperimentState


def build_arm_confirmation(parent: QWidget, count: int) -> tuple[QMessageBox, QPushButton, QPushButton]:
    box = QMessageBox(parent)
    box.setWindowTitle("Run all trials?")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setIcon(QMessageBox.Icon.Question)
    box.setText(f"Run all {count} trials in order from Trial 1? A 3-second countdown begins after arming, followed by each trial's rest period. ABORT stops the entire sequence.")
    affirm = box.addButton("Arm All Trials", QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    return box, affirm, cancel


def confirm_arm_schedule(parent: QWidget, count: int) -> bool:
    box, affirm, _ = build_arm_confirmation(parent, count)
    box.exec()
    return box.clickedButton() is affirm

PICKER_CAPTION = "Trial"
PICKER_ENTRY = "Trial {n} · {status}"
PICKER_ATTEMPTS = " · {k} attempts"
STATUS_COMPLETE = "complete"
STATUS_NOT_RUN = "not run"
PICKER_TOOLTIP = "Choose which trial to arm. By default this is the next trial that has not completed."
PICKER_TOOLTIP_DISABLED = "The trial can only be chosen while the experiment is Ready or Complete."
PICKER_ACCESSIBLE_NAME = "Trial to arm"
ARM_TEXT = "Arm All Trials"
ARM_TEXT_NO_TRIALS = "Arm All Trials"
ARM_TOOLTIP = (
    "Confirm and run every trial in order after a 3-second countdown, preserving trial rest periods."
)
ARM_TOOLTIP_ARMED = "Trial {n} is already armed."
ARM_TOOLTIP_RUNNING = "A trial is running."
ARM_TOOLTIP_ABORTED = "Acknowledge the aborted trial first."
ARM_TOOLTIP_ERROR = "Acknowledge the error first."
ARM_TOOLTIP_NO_TRIALS = "Add a trial to the schedule first."
DISARM_TEXT = "Disarm Trial {n}"
DISARM_TEXT_NOTHING_ARMED = "Disarm Trial"
DISARM_TOOLTIP = "Cancel arming and return to Ready. Nothing is recorded."
DISARM_TOOLTIP_RUNNING = "A running trial cannot be disarmed. Use ABORT to stop it."
DISARM_TOOLTIP_NOTHING_ARMED = "Nothing is armed."
ACKNOWLEDGE_TEXT = "Acknowledge"
ACKNOWLEDGE_TOOLTIP_ABORTED = (
    "Clear the aborted state. Returns to Ready, or to Idle if no valid library is loaded."
)
ACKNOWLEDGE_TOOLTIP_ERROR = (
    "Clear the error. Returns to Ready, or to Idle if no valid library is loaded."
)
ACKNOWLEDGE_TOOLTIP_NOTHING = "Nothing to acknowledge."
RESET_TEXT = "Reset Session"
RESET_TOOLTIP = "Clear all recorded attempts and go back to Trial 1. The schedule is not changed."
RESET_TOOLTIP_NO_ATTEMPTS = "No attempts to reset."
RESET_TOOLTIP_ACTIVE = "Not available while a trial is armed or running."
RESET_CONFIRM_TITLE = "Reset session?"
RESET_CONFIRM_BODY = (
    "This clears {attempts} across {trials} and goes back to Trial 1. The schedule is not changed."
)
RESET_CONFIRM_TEXT = "Reset Session"
KEEP_SESSION_TEXT = "Keep Session"

SESSION_EMPTY = "No trials run yet"
SESSION_LINE = "Completed {m} of {t} trials · {k}"
SESSION_RESET = "Session reset because the library changed."

READY_HEADING = "Ready"
READY_NEXT = "Arm All Trials to confirm and run the full schedule from Trial 1."
READY_RERUN = "Arm All Trials runs the full schedule again and records new attempts."
READY_NO_TRIALS = "Add a trial to the schedule to arm it."
COMPLETE_HEADING = "Trial {n} complete"
COMPLETE_DETAIL = "Attempt {k} · {d} s recorded · {m} of {t} trials complete"
ALL_COMPLETE_HEADING = "All trials complete"
ALL_COMPLETE_DETAIL = "Trial {n} finished · attempt {k} · {d} s recorded"
REFUSED_HEADING = "Trial {n} was not armed"
REFUSED_ISSUES = "The schedule has {issues}. Fix them in the list below, then arm again."
REFUSED_NO_TRIALS = "Add a trial to the schedule to arm it."
REFUSED_BAD_INDEX = "Trial {n} is not in the schedule."
REFUSED_STATE = "Arming is not available in the current state."
LATCHED_DETAIL = "Output was set to zero. Acknowledge to continue."
ABORTED_HEADING = "Trial {n} aborted"
ABORTED_STEP_DETAIL = "Stopped at Step {s} of {S}, {e} s into the trial. " + LATCHED_DETAIL
ABORTED_REST_DETAIL = "Stopped during the rest countdown. Nothing was played. " + LATCHED_DETAIL
ERROR_HEADING = "Trial {n} stopped by an error"
# A library-change session reset cleared the latched attempt's record (05-UI-SPEC planner addition).
ABORTED_HEADING_NO_RECORD = "Trial aborted"
ERROR_HEADING_NO_RECORD = "Trial stopped by an error"

COUNTDOWN_CAPTION = "Trial {n} starts in"
COUNTDOWN_VALUE = "{t} s"
COUNTDOWN_ACCESSIBLE_NAME = "Rest countdown"
COUNTDOWN_DESCRIPTION = "Trial {n} starts in {s} s"
ARMED_HINT = "All trials run automatically in order. Disarm cancels the countdown; ABORT stops the sequence."
PROGRESS_TEXT = "Trial {t} of {T} · Step {s} of {S} · {e} s / {d} s"
PROGRESS_ACCESSIBLE_NAME = "Trial progress"
STATUS_ACCESSIBLE_NAME = "Run status"

TONE_NEUTRAL = "neutral"
TONE_OK = "ok"
TONE_ALERT = "alert"
PROGRESS_MAX = 1000

RUN_STRIP_STYLESHEET = """
QFrame#scheduleRunStrip { background: #ffffff; border: 1px solid #c8c8c8; border-radius: 3px; }
QPushButton#runArmButton, QPushButton#runDisarmButton, QPushButton#runAcknowledgeButton, QPushButton#runResetButton { min-height: 32px; padding: 4px 12px; font-size: 12px; font-weight: 600; }
QPushButton#runArmButton { min-width: 120px; }
QPushButton#runDisarmButton { min-width: 140px; }
QPushButton#runResetButton { min-width: 140px; }
QPushButton#runArmButton:disabled, QPushButton#runDisarmButton:disabled, QPushButton#runAcknowledgeButton:disabled, QPushButton#runResetButton:disabled { background: #e8e8e8; color: #8a8a8a; border: 1px solid #c8c8c8; }
QComboBox#runTrialPicker { min-height: 32px; min-width: 200px; padding: 4px 8px; border: 1px solid #c8c8c8; border-radius: 3px; background: #ffffff; }
QLabel#runTrialCaption { font-size: 12px; font-weight: 600; color: #1a1a1a; }
QFrame#runStatusBlock[tone="neutral"] { background: transparent; border: 0; }
QFrame#runStatusBlock[tone="ok"] { background: #d8f0d8; border: 0; border-radius: 3px; }
QFrame#runStatusBlock[tone="alert"] { background: #f5d6d6; border: 1px solid #b23a3a; border-radius: 3px; }
QFrame#runStatusBlock { padding: 8px 16px; }
QLabel#runStatusHeading { font-size: 14px; font-weight: 600; color: #1a1a1a; }
QFrame#runStatusBlock[tone="ok"] QLabel { color: #0d5c0d; }
QFrame#runStatusBlock[tone="alert"] QLabel { color: #8b1a1a; }
QLabel#runErrorReason { font-family: Consolas, "Courier New", monospace; }
QWidget#runArmedPage { background: #e8e8e8; border: 1px solid #c8c8c8; border-radius: 3px; }
QLabel#runCountdownCaption { font-size: 14px; font-weight: 600; color: #1a1a1a; }
QLabel#runCountdownValue { font-family: Consolas, "Courier New", monospace; font-size: 28px; font-weight: 600; color: #1a1a1a; min-width: 120px; }
QLabel#runArmedHint, QLabel#runSessionText { color: #5c5c5c; }
QLabel#runProgressText { font-family: Consolas, "Courier New", monospace; color: #1a1a1a; }
QProgressBar#runProgressBar { border: 0; background: #e0e0e0; border-radius: 3px; min-height: 8px; max-height: 8px; }
QProgressBar#runProgressBar::chunk { background: #1a1a1a; border-radius: 3px; }
"""


# -- pure helpers (no Qt) ------------------------------------------------------


def format_countdown(seconds: float) -> str:
    """Rest remaining, rounded up to the tenth (``4.11`` -> ``4.2 s``)."""
    tenths = max(0, math.ceil(max(0.0, seconds) * 10 - 1e-6))
    return COUNTDOWN_VALUE.format(t=f"{tenths / 10:.1f}")


def format_elapsed(seconds: float) -> str:
    """Seconds floored to the tenth, guarded so exact totals do not drop a tenth."""
    tenths = max(0, math.floor(max(0.0, seconds) * 10 + 1e-9))
    return f"{tenths / 10:.1f}"


def format_progress_text(progress: RunProgress) -> str:
    fields = (progress.trial_index, progress.trial_count, progress.step_index, progress.step_count)
    if any(value is None for value in fields):
        return ""
    return PROGRESS_TEXT.format(
        t=progress.trial_index,
        T=progress.trial_count,
        s=progress.step_index,
        S=progress.step_count,
        e=format_elapsed(progress.elapsed_s),
        d=format_elapsed(progress.trial_duration_s),
    )


def _attempts(records: Sequence[TrialRecord], trial: int) -> list[TrialRecord]:
    return [r for r in records if r.trial_index == trial]


def format_picker_entry(trial: int, records: Sequence[TrialRecord]) -> str:
    attempts = _attempts(records, trial)
    if any(r.outcome is Outcome.COMPLETE for r in attempts):
        status = STATUS_COMPLETE
    elif attempts:
        status = str(attempts[-1].outcome).lower()
    else:
        status = STATUS_NOT_RUN
    text = PICKER_ENTRY.format(n=trial, status=status)
    if len(attempts) >= 2:
        text += PICKER_ATTEMPTS.format(k=len(attempts))
    return text


def _completed_trials(records: Sequence[TrialRecord], trial_count: int) -> int:
    return len(
        {
            r.trial_index
            for r in records
            if r.outcome is Outcome.COMPLETE and 1 <= r.trial_index <= trial_count
        }
    )


def format_session_line(records: Sequence[TrialRecord], trial_count: int) -> str:
    if not records:
        return SESSION_EMPTY
    k = len(records)
    attempts = "1 attempt" if k == 1 else f"{k} attempts"
    return SESSION_LINE.format(m=_completed_trials(records, trial_count), t=trial_count, k=attempts)


def format_reset_confirmation(attempts: int, trials: int) -> str:
    attempt_text = "1 recorded attempt" if attempts == 1 else f"{attempts} recorded attempts"
    trial_text = "1 trial" if trials == 1 else f"{trials} trials"
    return RESET_CONFIRM_BODY.format(attempts=attempt_text, trials=trial_text)


def default_trial(records: Sequence[TrialRecord], trial_count: int) -> int:
    """1-based next incomplete trial; the last trial when all are complete; 1 with none."""
    if trial_count <= 0:
        return 1
    nxt = next_incomplete_trial(records, trial_count)
    return trial_count if nxt is None else nxt


def _coerce_state(value: object) -> ExperimentState | None:
    if isinstance(value, ExperimentState):
        return value
    try:
        return ExperimentState(value)
    except (ValueError, TypeError):
        return None


def _record_seconds(record: TrialRecord) -> str:
    return format_elapsed(record.samples_played / record.plan.sample_rate_hz)


def abort_position(record: TrialRecord) -> tuple[int, int, float] | None:
    """(1-based step, step count, seconds into the trial) where it stopped; None if it never started.

    Uses the executor's step rule: the step containing ``samples_played``,
    clamped to the last step at or after the end.
    """
    if record.started_at is None:
        return None
    plan = record.plan
    ends = [step.end for step in plan.steps]
    if not ends:
        return None
    position = bisect.bisect_right(ends, record.samples_played)
    step = min(position, len(ends) - 1) + 1
    return step, len(ends), record.samples_played / plan.sample_rate_hz


def latched_copy(
    state: ExperimentState, records: Sequence[TrialRecord]
) -> tuple[str, str, str | None]:
    """Heading, detail and error reason for ABORTED / ERROR from the latest record."""
    aborted = state is _S.ABORTED
    outcome = Outcome.ABORTED if aborted else Outcome.ERROR
    record = records[-1] if records else None
    if record is None or record.outcome is not outcome:
        heading = ABORTED_HEADING_NO_RECORD if aborted else ERROR_HEADING_NO_RECORD
        return heading, LATCHED_DETAIL, None
    if not aborted:
        return ERROR_HEADING.format(n=record.trial_index), LATCHED_DETAIL, record.error_reason
    position = abort_position(record)
    if position is None:
        detail = ABORTED_REST_DETAIL
    else:
        step, steps, seconds = position
        detail = ABORTED_STEP_DETAIL.format(s=step, S=steps, e=format_elapsed(seconds))
    return ABORTED_HEADING.format(n=record.trial_index), detail, None


# -- widget ----------------------------------------------------------------------


def _plain_label(text: str, name: str, *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    return label


def _run_button(text: str, name: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    # Enter in another field must never trigger a run control.
    button.setAutoDefault(False)
    return button


def build_reset_session_confirmation(
    parent: QWidget, attempts: int, trials: int
) -> tuple[QMessageBox, QPushButton, QPushButton]:
    """Construct (without exec) the Reset Session confirmation; Keep Session is the safe default."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(RESET_CONFIRM_TITLE)
    box.setText(format_reset_confirmation(attempts, trials))
    affirm = box.addButton(RESET_CONFIRM_TEXT, QMessageBox.ButtonRole.AcceptRole)
    dismiss = box.addButton(KEEP_SESSION_TEXT, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(dismiss)
    box.setEscapeButton(dismiss)
    return box, affirm, dismiss


def confirm_reset_session(parent: QWidget, attempts: int, trials: int) -> bool:
    """Ask before clearing the session; True only if Reset Session was clicked."""
    box, affirm, _ = build_reset_session_confirmation(parent, attempts, trials)
    box.exec()
    return box.clickedButton() is affirm


def _apply_enabled(pairs: Sequence[tuple[QWidget, bool]]) -> None:
    # Disable before enabling: a focused control that becomes disabled hands
    # focus to the next enabled one, which must never be a just-enabled
    # Acknowledge (a held Enter/Space after ABORT, T-05-31).
    for widget, enabled in pairs:
        if not enabled:
            widget.setEnabled(False)
    for widget, enabled in pairs:
        if enabled:
            widget.setEnabled(True)


class ScheduleRunStrip(QFrame):
    """Picker, Arm Trial N and the READY / ARMED / RUNNING / COMPLETE display."""

    acted = Signal()
    armed = Signal(int)
    arm_refused = Signal(object)

    def __init__(
        self,
        backend: BackendInterface,
        schedule_provider: Callable[[], ExperimentSchedule],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.backend = backend
        self._schedule_provider = schedule_provider
        self.setObjectName("scheduleRunStrip")

        self._rendered_state: ExperimentState | None = None
        self._refusal: tuple[int, ArmResult] | None = None
        self._manual: int | None = None
        self._choice_key: tuple[int, int] | None = None
        self._populating = False
        self._countdown_second: int | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        controls = QWidget()
        controls.setObjectName("runControlsRow")
        self._controls_layout = QHBoxLayout(controls)
        self._controls_layout.setContentsMargins(0, 0, 0, 0)
        self._controls_layout.setSpacing(8)
        self._caption = _plain_label(PICKER_CAPTION, "runTrialCaption")
        self._picker = QComboBox()
        self._picker.setObjectName("runTrialPicker")
        self._picker.setAccessibleName(PICKER_ACCESSIBLE_NAME)
        self._caption.setBuddy(self._picker)
        self._arm_block = ""
        self._arm_button = _run_button(ARM_TEXT_NO_TRIALS, "runArmButton")
        self._disarm_button = _run_button(DISARM_TEXT_NOTHING_ARMED, "runDisarmButton")
        self._acknowledge_button = _run_button(ACKNOWLEDGE_TEXT, "runAcknowledgeButton")
        # Far right, away from Arm, so a stray click cannot slide onto it (D2).
        self._reset_button = _run_button(RESET_TEXT, "runResetButton")
        self._reset_button.setMinimumWidth(140)
        self._controls_layout.addWidget(self._caption)
        self._controls_layout.addWidget(self._picker)
        self._caption.hide()
        self._picker.hide()
        self._controls_layout.addWidget(self._arm_button)
        self._controls_layout.addWidget(self._disarm_button)
        self._controls_layout.addWidget(self._acknowledge_button)
        self._controls_layout.addStretch(1)
        self._controls_layout.addSpacing(16)
        self._controls_layout.addWidget(self._reset_button)
        root.addWidget(controls)

        display = QWidget()
        display.setObjectName("runDisplay")
        display.setMinimumHeight(64)
        self._display = QStackedLayout(display)
        self._display.setObjectName("runDisplayStack")
        self._display.setContentsMargins(0, 0, 0, 0)

        self._message_page = QWidget()
        self._message_page.setObjectName("runMessagePage")
        message = QVBoxLayout(self._message_page)
        message.setContentsMargins(0, 0, 0, 0)
        self._status_block = QFrame()
        self._status_block.setObjectName("runStatusBlock")
        self._status_block.setAccessibleName(STATUS_ACCESSIBLE_NAME)
        self._status_block.setProperty("tone", TONE_NEUTRAL)
        block = QVBoxLayout(self._status_block)
        block.setContentsMargins(0, 0, 0, 0)
        block.setSpacing(4)
        self._heading = _plain_label("", "runStatusHeading")
        self._detail = _plain_label("", "runStatusDetail", wrap=True)
        self._error_reason = _plain_label("", "runErrorReason", wrap=True)
        self._error_reason.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._error_reason.setVisible(False)
        block.addWidget(self._heading)
        block.addWidget(self._error_reason)
        block.addWidget(self._detail)
        message.addWidget(self._status_block)
        message.addStretch(1)

        self._armed_page = QWidget()
        self._armed_page.setObjectName("runArmedPage")
        self._armed_page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        armed = QVBoxLayout(self._armed_page)
        armed.setContentsMargins(16, 16, 16, 16)
        armed.setSpacing(8)
        countdown_row = QHBoxLayout()
        self._countdown_caption = _plain_label("", "runCountdownCaption")
        self._countdown_value = _plain_label("", "runCountdownValue")
        self._countdown_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._countdown_value.setAccessibleName(COUNTDOWN_ACCESSIBLE_NAME)
        countdown_row.addWidget(self._countdown_caption)
        countdown_row.addStretch(1)
        countdown_row.addWidget(self._countdown_value)
        self._armed_hint = _plain_label("", "runArmedHint", wrap=True)
        armed.addLayout(countdown_row)
        armed.addWidget(self._armed_hint)

        self._progress_page = QWidget()
        self._progress_page.setObjectName("runProgressPage")
        progress = QVBoxLayout(self._progress_page)
        progress.setContentsMargins(0, 0, 0, 0)
        progress.setSpacing(8)
        self._progress_text = _plain_label("", "runProgressText")
        self._progress_bar = QProgressBar()
        self._progress_bar.setObjectName("runProgressBar")
        self._progress_bar.setRange(0, PROGRESS_MAX)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setAccessibleName(PROGRESS_ACCESSIBLE_NAME)
        progress.addWidget(self._progress_text)
        progress.addWidget(self._progress_bar)
        progress.addStretch(1)

        self._display.addWidget(self._message_page)
        self._display.addWidget(self._armed_page)
        self._display.addWidget(self._progress_page)
        root.addWidget(display)

        self._session_text = _plain_label("", "runSessionText")
        root.addWidget(self._session_text)

        self._picker.currentIndexChanged.connect(self._on_picker_changed)
        self._arm_button.clicked.connect(self._on_arm)
        self._disarm_button.clicked.connect(self._on_disarm)
        self._acknowledge_button.clicked.connect(self._on_acknowledge)
        self._reset_button.clicked.connect(self._on_reset)
        self.refresh()

    # -- public API -------------------------------------------------------------

    @property
    def picker(self) -> QComboBox:
        return self._picker

    @property
    def arm_button(self) -> QPushButton:
        return self._arm_button

    def current_page(self) -> QWidget:
        return self._display.currentWidget()

    @property
    def disarm_button(self) -> QPushButton:
        return self._disarm_button

    @property
    def acknowledge_button(self) -> QPushButton:
        return self._acknowledge_button

    @property
    def reset_button(self) -> QPushButton:
        return self._reset_button

    def focus_chain(self) -> list[QWidget]:
        return [
            self._picker,
            self._arm_button,
            self._disarm_button,
            self._acknowledge_button,
            self._reset_button,
        ]

    def clear_refusal(self) -> None:
        self._refusal = None

    def refresh(self) -> None:
        progress = self.backend.get_run_progress()
        controls = self.backend.get_run_controls()
        records = tuple(self.backend.get_session_records())
        count = len(self._schedule_provider().trials)
        state = _coerce_state(progress.state)
        if state is not self._rendered_state:
            self._refusal = None
            self._rendered_state = state
        self.setVisible(state is not None and state is not _S.IDLE)

        key = (len(records), count)
        if key != self._choice_key:
            self._manual = None
            self._choice_key = key
        self._populate_picker(state, progress, records, count)

        can_arm = bool(controls.can_arm) and count > 0 and not self._arm_block
        can_disarm = bool(controls.can_disarm)
        can_acknowledge = bool(controls.can_acknowledge)
        can_reset = bool(controls.can_reset_session)
        _apply_enabled(
            (
                (self._picker, can_arm),
                (self._arm_button, can_arm),
                (self._disarm_button, can_disarm),
                (self._acknowledge_button, can_acknowledge),
                (self._reset_button, can_reset),
            )
        )
        self._picker.setToolTip(PICKER_TOOLTIP if can_arm else PICKER_TOOLTIP_DISABLED)
        target = self._target()
        self._arm_button.setText(ARM_TEXT.format(n=target) if target else ARM_TEXT_NO_TRIALS)
        self._arm_button.setToolTip(self._arm_block or self._arm_tooltip(state, progress, target, can_arm))
        armed = progress.trial_index if state is _S.ARMED else None
        self._disarm_button.setText(
            DISARM_TEXT.format(n=armed) if armed is not None else DISARM_TEXT_NOTHING_ARMED
        )
        self._disarm_button.setToolTip(self._disarm_tooltip(state, can_disarm))
        self._acknowledge_button.setToolTip(self._acknowledge_tooltip(state, can_acknowledge))
        self._reset_button.setToolTip(self._reset_tooltip(state, can_reset))

        self._render_display(state, progress, records, count, target)
        if progress.library_reset_notice:
            self._session_text.setText(SESSION_RESET)
        else:
            self._session_text.setText(format_session_line(records, count))

    def refresh_progress(self) -> None:
        progress = self.backend.get_run_progress()
        state = _coerce_state(progress.state)
        if state is not self._rendered_state:
            self.refresh()
            return
        if state in (_S.ARMED, _S.RUNNING) and progress.rest_remaining_s is not None:
            self._show_countdown(progress)
            self._display.setCurrentWidget(self._armed_page)
        elif state is _S.RUNNING:
            self._show_running(progress)
            self._display.setCurrentWidget(self._progress_page)

    # -- internals ----------------------------------------------------------------

    def _populate_picker(
        self,
        state: ExperimentState | None,
        progress: RunProgress,
        records: tuple[TrialRecord, ...],
        count: int,
    ) -> None:
        entries = [format_picker_entry(i + 1, records) for i in range(count)]
        if state in (_S.ARMED, _S.RUNNING) and progress.trial_index is not None:
            selected = progress.trial_index - 1
        elif self._manual is not None and self._manual < count:
            selected = self._manual
        else:
            selected = default_trial(records, count) - 1
        selected = min(max(selected, 0), count - 1) if count else -1
        self._populating = True
        try:
            current = [self._picker.itemText(i) for i in range(self._picker.count())]
            if current != entries:
                self._picker.clear()
                for i, text in enumerate(entries):
                    self._picker.addItem(text, i)
            self._picker.setCurrentIndex(selected)
        finally:
            self._populating = False

    def _target(self) -> int | None:
        data = self._picker.currentData()
        return None if data is None else int(data) + 1

    def _arm_tooltip(
        self,
        state: ExperimentState | None,
        progress: RunProgress,
        target: int | None,
        can_arm: bool,
    ) -> str:
        if can_arm and target is not None:
            return ARM_TOOLTIP.format(n=target)
        if state in (_S.ARMED, _S.RUNNING) and progress.rest_remaining_s is not None:
            n = progress.trial_index if progress.trial_index is not None else target
            return ARM_TOOLTIP_ARMED.format(n=n)
        if state is _S.RUNNING:
            return ARM_TOOLTIP_RUNNING
        if state is _S.ABORTED:
            return ARM_TOOLTIP_ABORTED
        if state is _S.ERROR:
            return ARM_TOOLTIP_ERROR
        if target is None:
            return ARM_TOOLTIP_NO_TRIALS
        return ARM_TOOLTIP.format(n=target)

    @staticmethod
    def _disarm_tooltip(state: ExperimentState | None, can_disarm: bool) -> str:
        if can_disarm:
            return DISARM_TOOLTIP
        if state is _S.RUNNING:
            return DISARM_TOOLTIP_RUNNING
        return DISARM_TOOLTIP_NOTHING_ARMED

    @staticmethod
    def _acknowledge_tooltip(state: ExperimentState | None, can_acknowledge: bool) -> str:
        if can_acknowledge and state is _S.ABORTED:
            return ACKNOWLEDGE_TOOLTIP_ABORTED
        if can_acknowledge and state is _S.ERROR:
            return ACKNOWLEDGE_TOOLTIP_ERROR
        return ACKNOWLEDGE_TOOLTIP_NOTHING

    @staticmethod
    def _reset_tooltip(state: ExperimentState | None, can_reset: bool) -> str:
        if can_reset:
            return RESET_TOOLTIP
        if state in (_S.ARMED, _S.RUNNING):
            return RESET_TOOLTIP_ACTIVE
        if state is _S.ABORTED:
            return ARM_TOOLTIP_ABORTED
        if state is _S.ERROR:
            return ARM_TOOLTIP_ERROR
        return RESET_TOOLTIP_NO_ATTEMPTS

    def _render_display(
        self,
        state: ExperimentState | None,
        progress: RunProgress,
        records: tuple[TrialRecord, ...],
        count: int,
        target: int | None,
    ) -> None:
        if state is _S.ARMED:
            n = progress.trial_index
            self._countdown_caption.setText(COUNTDOWN_CAPTION.format(n=n))
            self._armed_hint.setText(ARMED_HINT.format(n=n))
            self._countdown_second = None
            self._show_countdown(progress)
            self._display.setCurrentWidget(self._armed_page)
            return
        if state is _S.RUNNING:
            self._show_running(progress)
            self._display.setCurrentWidget(self._progress_page)
            return
        self._display.setCurrentWidget(self._message_page)
        if self._refusal is not None and state in (_S.READY, _S.COMPLETE):
            n, result = self._refusal
            self._set_message(REFUSED_HEADING.format(n=n), self._refusal_detail(n, result), TONE_ALERT)
        elif state is _S.READY:
            self._set_message(READY_HEADING, self._ready_detail(records, target), TONE_NEUTRAL)
        elif state is _S.COMPLETE and records:
            self._set_message(*self._complete_copy(records, count), TONE_OK)
        elif state in (_S.ABORTED, _S.ERROR):
            heading, detail, reason = latched_copy(state, records)
            self._set_message(heading, detail, TONE_ALERT, reason=reason)
        else:
            self._set_message("", "", TONE_NEUTRAL)

    @staticmethod
    def _ready_detail(records: tuple[TrialRecord, ...], target: int | None) -> str:
        if target is None:
            return READY_NO_TRIALS
        if _attempts(records, target):
            return READY_RERUN.format(n=target)
        return READY_NEXT.format(n=target)

    @staticmethod
    def _complete_copy(records: tuple[TrialRecord, ...], count: int) -> tuple[str, str]:
        last = records[-1]
        seconds = _record_seconds(last)
        if count > 0 and next_incomplete_trial(records, count) is None:
            return (
                ALL_COMPLETE_HEADING,
                ALL_COMPLETE_DETAIL.format(n=last.trial_index, k=last.attempt_number, d=seconds),
            )
        return (
            COMPLETE_HEADING.format(n=last.trial_index),
            COMPLETE_DETAIL.format(
                k=last.attempt_number, d=seconds, m=_completed_trials(records, count), t=count
            ),
        )

    @staticmethod
    def _refusal_detail(n: int, result: ArmResult) -> str:
        if result.issues:
            k = len(result.issues)
            return REFUSED_ISSUES.format(issues="1 issue" if k == 1 else f"{k} issues")
        if result.reason == ARM_REFUSED_NO_TRIALS:
            return REFUSED_NO_TRIALS
        if result.reason == ARM_REFUSED_BAD_INDEX:
            return REFUSED_BAD_INDEX.format(n=n)
        return REFUSED_STATE

    def _set_message(
        self, heading: str, detail: str, tone: str, *, reason: str | None = None
    ) -> None:
        self._heading.setText(heading)
        self._error_reason.setText(reason or "")
        self._error_reason.setVisible(bool(reason))
        self._detail.setText(detail)
        self._detail.setVisible(bool(detail))
        self._status_block.setAccessibleDescription(f"{heading} {detail}".strip())
        if self._status_block.property("tone") != tone:
            self._status_block.setProperty("tone", tone)
            self._status_block.style().unpolish(self._status_block)
            self._status_block.style().polish(self._status_block)

    def _show_countdown(self, progress: RunProgress) -> None:
        startup = progress.startup_remaining_s > 0
        remaining = progress.startup_remaining_s if startup else (progress.rest_remaining_s or 0.0)
        self._countdown_caption.setText("Experiment starts in" if startup else COUNTDOWN_CAPTION.format(n=progress.trial_index))
        self._armed_hint.setText(ARMED_HINT if progress.state is _S.ARMED else "Rest before the next trial. ABORT stops the sequence.")
        self._countdown_value.setText(format_countdown(remaining))
        second = math.ceil(max(0.0, remaining) - 1e-6)
        if second != self._countdown_second:
            self._countdown_second = second
            self._countdown_value.setAccessibleDescription(
                COUNTDOWN_DESCRIPTION.format(n=progress.trial_index, s=second)
            )

    def _show_running(self, progress: RunProgress) -> None:
        self._progress_text.setText(format_progress_text(progress))
        total = progress.trial_duration_s
        fraction = min(1.0, max(0.0, progress.elapsed_s / total)) if total > 0 else 0.0
        self._progress_bar.setValue(round(fraction * PROGRESS_MAX))

    def _on_picker_changed(self, index: int) -> None:
        if self._populating or index < 0:
            return
        self._manual = index
        self.refresh()

    def set_arm_block(self, reason: str) -> None:
        self._arm_block = reason
        self.refresh()

    def _on_arm(self) -> None:
        if self._arm_block or not self.backend.get_run_controls().can_arm:
            return
        # Focus first: a pending cell edit commits now, so it is in the snapshot
        # and its model change cannot clear the refusal shown below.
        self._arm_button.setFocus(Qt.FocusReason.OtherFocusReason)
        schedule = self._schedule_provider()
        if not schedule.trials or not confirm_arm_schedule(self, len(schedule.trials)):
            return
        target = 1
        result = self.backend.arm_schedule(schedule)
        if result.ok:
            self._refusal = None
            self.armed.emit(target)
        else:
            self._refusal = (target, result)
            if result.issues:
                self.arm_refused.emit(result.issues)
        self.refresh()
        if result.ok:
            self._focus(self._disarm_button)
        self.acted.emit()

    def _on_disarm(self) -> None:
        self.backend.disarm()
        self.refresh()
        self._focus(self._arm_button)
        self.acted.emit()

    def _on_acknowledge(self) -> None:
        self.backend.acknowledge()
        self.refresh()
        # IDLE hides the strip; focus goes nowhere special then (D-15, D-20).
        if not self.isHidden():
            self._focus(self._arm_button)
        self.acted.emit()

    def _on_reset(self) -> None:
        records = tuple(self.backend.get_session_records())
        attempts = len(records)
        trials = len({r.trial_index for r in records})
        # Looked up through the module so tests can replace the dialog.
        if not confirm_reset_session(self, attempts, trials):
            return
        self.backend.reset_session()
        self._manual = None
        self.refresh()
        self.acted.emit()

    @staticmethod
    def _focus(button: QPushButton) -> None:
        if button.isEnabled():
            button.setFocus(Qt.FocusReason.OtherFocusReason)


__all__ = [
    "RUN_STRIP_STYLESHEET",
    "ScheduleRunStrip",
    "abort_position",
    "build_reset_session_confirmation",
    "confirm_reset_session",
    "default_trial",
    "format_countdown",
    "format_elapsed",
    "format_picker_entry",
    "format_progress_text",
    "format_reset_confirmation",
    "format_session_line",
    "latched_copy",
]
