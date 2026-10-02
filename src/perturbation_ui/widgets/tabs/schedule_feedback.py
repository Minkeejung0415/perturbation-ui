"""Feedback widgets and copy for the Schedule tab.

D-13: the issue panel lists every validation issue, specific and in order.
D-16: SEMANTICS_NOTE states how a step plays profiles shorter/longer than it.
D-14: format_kept_trials is the empty-state copy for a kept schedule.
D-24 / SCHED-08: the footer reports trials, steps, step time and rest time
separately; REST_HINT is the rest-time entry hint.
D-15: ScheduleLockedChip marks the locked presentation.
Archive-controlled names can appear in issue text, so every label uses
Qt.TextFormat.PlainText (no rich-text auto-detection).
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.library.models import LibraryMetadata
from perturbation_ui.backend.preview import format_duration, format_rate
from perturbation_ui.backend.schedule import ScheduleIssue

ISSUE_PREFIX = "✕ "
ISSUE_HEADING = "Schedule Invalid"
ISSUE_NEXT = "Fix the marked trials and steps. The app never changes a schedule automatically."
CHIP_VALID = "VALID"
CHIP_INVALID = "INVALID"
CHIP_LOCKED = "LOCKED"
SEMANTICS_NOTE = (
    "Each selected profile plays once from its start. If a step is longer than the profile, "
    "the remainder is zero; if it is shorter, the profile is cut off. "
    "A variable set to None stays at zero."
)
DURATION_HINT = "Enter the duration as a number of seconds, for example 2.0."
REST_HINT = "Enter the rest time as a number of seconds, for example 2.0."

FEEDBACK_STYLESHEET = """
QLabel#scheduleValidationChip { min-height: 24px; padding: 4px 8px; border-radius: 3px; font-size: 14px; font-weight: 600; }
QLabel#scheduleValidationChip[state="valid"] { background: #d8f0d8; color: #0d5c0d; }
QLabel#scheduleValidationChip[state="invalid"] { background: #f5d6d6; color: #8b1a1a; }
QLabel#scheduleLockedChip { min-height: 24px; padding: 4px 8px; border-radius: 3px; background: #e8e8e8; color: #333333; font-size: 14px; font-weight: 600; }
QLabel#scheduleHint { color: #5c5c5c; }
QLabel#scheduleIssueHeading { font-size: 14px; font-weight: 600; }
QFrame#scheduleIssuePanel { background: #ffffff; border: 1px solid #c8c8c8; border-radius: 3px; }
QLabel#scheduleIssueList { font-family: Consolas, "Courier New", monospace; }
"""


def format_issue_count(n: int) -> str:
    return "1 issue found:" if n == 1 else f"{n} issues found:"


def format_issue_lines(issues: Sequence[ScheduleIssue]) -> str:
    return "\n".join(ISSUE_PREFIX + i.format_line() for i in issues)


def format_summary(trial_count: int, step_count: int, total_s: float, rest_s: float) -> str:
    trials = "trial" if trial_count == 1 else "trials"
    steps = "step" if step_count == 1 else "steps"
    return (
        f"{trial_count} {trials} · {step_count} {steps} · "
        f"Total duration {format_duration(total_s)} · Total rest {format_duration(rest_s)}"
    )


def format_kept_trials(n: int) -> str:
    if n == 1:
        return "Your 1 trial is kept and will be checked against the next library you load."
    return f"Your {n} trials are kept and will be checked against the next library you load."


def format_timing_note(metadata: LibraryMetadata) -> str:
    rate = metadata.sample_rate_hz
    return (
        f"Waveforms in this library are {format_duration(metadata.duration_s)} long "
        f"at {format_rate(rate)}. Step durations and rest times must be a multiple "
        f"of {1 / rate:g} s."
    )


def _plain_label(text: str = "", name: str = "", parent: QWidget | None = None) -> QLabel:
    label = QLabel(text, parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        label.setObjectName(name)
    return label


class ScheduleIssuePanel(QFrame):
    """Complete, scrollable list of schedule validation issues."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scheduleIssuePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(4)

        self._heading = _plain_label(ISSUE_HEADING, "scheduleIssueHeading")
        self._count = _plain_label("", "scheduleIssueCount")
        self._list = _plain_label("", "scheduleIssueList")
        self._list.setWordWrap(True)
        self._list.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._next = _plain_label(ISSUE_NEXT, "scheduleIssueNext")
        self._next.setWordWrap(True)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("scheduleIssueScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setMinimumHeight(72)
        self._scroll.setMaximumHeight(160)
        self._scroll.setWidget(self._list)

        layout.addWidget(self._heading)
        layout.addWidget(self._count)
        layout.addWidget(self._scroll)
        layout.addWidget(self._next)
        self.setVisible(False)

    def set_issues(self, issues: Sequence[ScheduleIssue]) -> None:
        self._count.setText(format_issue_count(len(issues)))
        self._list.setText(format_issue_lines(issues))
        self.setVisible(bool(issues))

    def issue_text(self) -> str:
        return self._list.text()


class ScheduleValidationChip(QLabel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scheduleValidationChip")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.set_valid(False)

    def set_valid(self, valid: bool) -> None:
        text = CHIP_VALID if valid else CHIP_INVALID
        self.setText(text)
        self.setProperty("state", "valid" if valid else "invalid")
        self.setAccessibleName(f"Schedule validation: {text}")
        self.style().unpolish(self)
        self.style().polish(self)


class ScheduleLockedChip(QLabel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(CHIP_LOCKED, parent)
        self.setObjectName("scheduleLockedChip")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setVisible(False)


class ScheduleFooter(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scheduleFooter")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._hint = _plain_label(DURATION_HINT, "scheduleHint")
        self._hint.setWordWrap(True)
        self._hint.setVisible(False)
        self._summary = _plain_label(format_summary(0, 0, 0.0, 0.0), "scheduleSummary")
        layout.addWidget(self._hint, 1)
        layout.addWidget(self._summary)

    def set_summary(
        self, trial_count: int, step_count: int, total_s: float, rest_s: float
    ) -> None:
        self._summary.setText(format_summary(trial_count, step_count, total_s, rest_s))

    def show_hint(self, text: str = DURATION_HINT) -> None:
        self._hint.setText(text)
        self._hint.setVisible(True)

    def clear_hint(self) -> None:
        self._hint.setVisible(False)

    def hint_visible(self) -> bool:
        return not self._hint.isHidden()
