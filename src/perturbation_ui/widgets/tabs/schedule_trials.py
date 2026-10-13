"""Trial-level presentation widgets for the Schedule tab (SCHED-08).

UI-SPEC trial addendum. D-21: a trial is a list of steps plus a rest time.
D-22: one shared step body is re-parented under the expanded trial only
(T-01/T-02). D-24: the rest text is emitted raw and parsed/validated by the
model, never rounded or clamped here. D-15: locked rest edits are read-only
while the toggles stay enabled (T-10). The widgets hold no schedule state and
every label uses Qt.TextFormat.PlainText.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.preview import format_duration
from perturbation_ui.widgets.tabs.schedule_feedback import CHIP_INVALID, CHIP_VALID
from perturbation_ui.widgets.tabs.schedule_table import (
    LOCKED_TOOLTIP,
    format_duration_text,
    parse_duration_text,
)

__all__ = [
    "REST_ACCESSIBLE",
    "REST_LABEL",
    "REST_TOOLTIP",
    "RUN_BADGE_ACCESSIBLE",
    "TOGGLE_ACCESSIBLE",
    "TOGGLE_COLLAPSED",
    "TOGGLE_EXPANDED",
    "TOGGLE_TOOLTIP_COLLAPSED",
    "TOGGLE_TOOLTIP_EXPANDED",
    "TRIAL_CHIP_ACCESSIBLE",
    "TRIAL_STYLESHEET",
    "ScheduleTrialChip",
    "ScheduleTrialList",
    "ScheduleTrialSection",
    "TrialView",
    "format_trial_description",
    "format_trial_summary",
]

TOGGLE_COLLAPSED = "▶ Trial {t}"
TOGGLE_EXPANDED = "▼ Trial {t}"
TOGGLE_TOOLTIP_COLLAPSED = "Show the steps of trial {t}"
TOGGLE_TOOLTIP_EXPANDED = "Hide the steps of trial {t}"
TOGGLE_ACCESSIBLE = "Trial {t}"
REST_LABEL = "Rest (s)"
REST_TOOLTIP = (
    "Rest before trial {t} starts, in seconds, counted down after arming. "
    "Must be 0 or more and a whole number of samples."
)
REST_ACCESSIBLE = "Trial {t} rest time"
TRIAL_CHIP_ACCESSIBLE = "Trial {t} validation: {state}"
RUN_BADGE_ACCESSIBLE = "Trial {t} {state}"

TRIAL_STYLESHEET = """
QFrame#scheduleTrialHeader { background: #ffffff; border: 1px solid #c8c8c8; border-radius: 3px; }
QFrame#scheduleTrialHeader[expanded="true"] { background: #e8e8e8; border-left: 3px solid #1a1a1a; }
QToolButton#scheduleTrialToggle { border: 0; background: transparent; min-height: 32px; padding: 4px 8px; font-size: 14px; font-weight: 600; color: #1a1a1a; }
QLabel#scheduleTrialSummary { color: #1a1a1a; }
QLabel#scheduleTrialRestLabel { font-size: 12px; font-weight: 600; color: #1a1a1a; }
QLineEdit#scheduleTrialRestEdit { min-height: 32px; padding: 4px 8px; border: 1px solid #c8c8c8; border-radius: 3px; background: #ffffff; font-family: Consolas, "Courier New", monospace; }
QLineEdit#scheduleTrialRestEdit[invalid="true"] { background: #f5d6d6; border: 1px solid #b23a3a; }
QLabel#scheduleTrialChip { min-height: 24px; padding: 4px 8px; border-radius: 3px; font-size: 14px; font-weight: 600; }
QLabel#scheduleTrialChip[state="valid"] { background: #d8f0d8; color: #0d5c0d; }
QLabel#scheduleTrialChip[state="invalid"] { background: #f5d6d6; color: #8b1a1a; }
QScrollArea#scheduleTrialScroll, QWidget#scheduleTrialList { background: transparent; }
QLabel#scheduleTrialRunBadge { min-height: 24px; padding: 4px 8px; border-radius: 3px; font-size: 12px; font-weight: 600; }
QLabel#scheduleTrialRunBadge[state="armed"] { background: #fbeccb; color: #5c3d00; }
QLabel#scheduleTrialRunBadge[state="running"] { background: #1a1a1a; color: #ffffff; }
QFrame#scheduleTrialHeader[run="armed"], QFrame#scheduleTrialHeader[run="running"] { border: 1px solid #1a1a1a; }
QFrame#scheduleTrialHeader[expanded="true"][run="armed"], QFrame#scheduleTrialHeader[expanded="true"][run="running"] { border-left: 3px solid #1a1a1a; }
"""


def format_trial_summary(step_count: int, total_s: float) -> str:
    noun = "step" if step_count == 1 else "steps"
    return f"· {step_count} {noun} · {format_duration(total_s)}"


def format_trial_description(
    step_count: int, total_s: float, rest_text: str, valid: bool, expanded: bool
) -> str:
    noun = "step" if step_count == 1 else "steps"
    return (
        f"{step_count} {noun}, {format_duration_text(total_s)} seconds, "
        f"rest {rest_text} seconds, {CHIP_VALID if valid else CHIP_INVALID}, "
        f"{'expanded' if expanded else 'collapsed'}"
    )


@dataclass(frozen=True)
class TrialView:
    step_count: int
    total_s: float
    rest_text: str
    valid: bool
    rest_issue_lines: tuple[str, ...] = ()


def _set_property(widget: QWidget, name: str, value: object) -> None:
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


def _plain_label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setObjectName(name)
    return label


class ScheduleTrialChip(QLabel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scheduleTrialChip")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self._index = 0
        self._valid = False
        self._refresh()

    def set_valid(self, valid: bool) -> None:
        self._valid = valid
        self._refresh()

    def set_index(self, index: int) -> None:
        self._index = index
        self.setProperty("trial", index)
        self._refresh()

    def _refresh(self) -> None:
        text = CHIP_VALID if self._valid else CHIP_INVALID
        self.setText(text)
        self.setAccessibleName(TRIAL_CHIP_ACCESSIBLE.format(t=self._index + 1, state=text))
        _set_property(self, "state", "valid" if self._valid else "invalid")


class _Toggle(QToolButton):
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)


class _Header(QFrame):
    clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.rest_widgets: tuple[QWidget, ...] = ()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child is None or child not in self.rest_widgets:
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ScheduleTrialSection(QWidget):
    toggle_requested = Signal(int)
    rest_committed = Signal(int, str)

    def __init__(self, index: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scheduleTrialSection")
        self._index = index
        self._issue_lines: tuple[str, ...] = ()
        self._locked = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._header = _Header()
        self._header.setObjectName("scheduleTrialHeader")
        self._header.setMinimumHeight(48)
        row = QHBoxLayout(self._header)
        row.setContentsMargins(8, 8, 8, 8)
        row.setSpacing(8)

        self._toggle = _Toggle()
        self._toggle.setObjectName("scheduleTrialToggle")
        self._toggle.setAutoRaise(True)
        self._toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self._toggle.setMinimumHeight(32)
        self._summary = _plain_label("", "scheduleTrialSummary")
        self._rest_label = _plain_label(REST_LABEL, "scheduleTrialRestLabel")
        self._rest_edit = QLineEdit()
        self._rest_edit.setObjectName("scheduleTrialRestEdit")
        self._rest_edit.setFixedWidth(96)
        self._rest_edit.setMinimumHeight(32)
        self._rest_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._rest_label.setBuddy(self._rest_edit)
        self._chip = ScheduleTrialChip()
        self._run_badge = _plain_label("", "scheduleTrialRunBadge")
        self._run_badge.setVisible(False)
        self._run_state: ExperimentState | None = None

        row.addWidget(self._toggle)
        row.addWidget(self._summary)
        row.addWidget(self._run_badge)
        row.addStretch(1)
        row.addWidget(self._rest_label)
        row.addWidget(self._rest_edit)
        row.addSpacing(16)
        row.addWidget(self._chip)
        layout.addWidget(self._header)

        self._header.rest_widgets = (self._rest_edit, self._rest_label)
        self._header.clicked.connect(self._request_toggle)
        self._toggle.clicked.connect(self._request_toggle)
        self._rest_edit.editingFinished.connect(self._commit_rest)

        self._expanded = False
        self.set_index(index)

    # -- accessors ---------------------------------------------------
    @property
    def index(self) -> int:
        return self._index

    @property
    def header(self) -> QFrame:
        return self._header

    @property
    def toggle(self) -> QToolButton:
        return self._toggle

    @property
    def summary(self) -> QLabel:
        return self._summary

    @property
    def rest_label(self) -> QLabel:
        return self._rest_label

    @property
    def rest_edit(self) -> QLineEdit:
        return self._rest_edit

    @property
    def chip(self) -> ScheduleTrialChip:
        return self._chip

    @property
    def run_badge(self) -> QLabel:
        return self._run_badge

    # -- signals -----------------------------------------------------
    def _request_toggle(self) -> None:
        self.toggle_requested.emit(self._index)

    def _commit_rest(self) -> None:
        self.rest_committed.emit(self._index, self._rest_edit.text())

    # -- state -------------------------------------------------------
    def set_index(self, index: int) -> None:
        self._index = index
        for widget in (
            self,
            self._header,
            self._toggle,
            self._summary,
            self._rest_label,
            self._rest_edit,
            self._run_badge,
        ):
            widget.setProperty("trial", index)
        self._chip.set_index(index)
        self._refresh_texts()
        self._apply_rest_tooltip()
        self._refresh_run_badge()

    def set_run_state(self, state: ExperimentState | None) -> None:
        """Show the ARMED/RUNNING badge and dark header border, or clear both (None)."""
        self._run_state = state
        self._refresh_run_badge()

    def _refresh_run_badge(self) -> None:
        state = self._run_state
        if state is None:
            self._run_badge.setVisible(False)
            _set_property(self._run_badge, "state", None)
            _set_property(self._header, "run", None)
            return
        text = str(state)
        self._run_badge.setText(text)
        self._run_badge.setAccessibleName(RUN_BADGE_ACCESSIBLE.format(t=self._index + 1, state=text))
        _set_property(self._run_badge, "state", text.lower())
        _set_property(self._header, "run", text.lower())
        self._run_badge.setVisible(True)

    def _refresh_texts(self) -> None:
        t = self._index + 1
        self._toggle.setText((TOGGLE_EXPANDED if self._expanded else TOGGLE_COLLAPSED).format(t=t))
        self._toggle.setToolTip(
            (TOGGLE_TOOLTIP_EXPANDED if self._expanded else TOGGLE_TOOLTIP_COLLAPSED).format(t=t)
        )
        self._toggle.setAccessibleName(TOGGLE_ACCESSIBLE.format(t=t))
        self._rest_edit.setAccessibleName(REST_ACCESSIBLE.format(t=t))

    def set_view(self, view: TrialView, expanded: bool) -> None:
        self._expanded = expanded
        self._refresh_texts()
        self._toggle.setAccessibleDescription(
            format_trial_description(
                view.step_count, view.total_s, view.rest_text, view.valid, expanded
            )
        )
        self._summary.setText(format_trial_summary(view.step_count, view.total_s))
        _set_property(self._header, "expanded", expanded)
        _set_property(self._header, "state", "valid" if view.valid else "invalid")
        self._chip.set_valid(view.valid)
        if not self._keeps_typed_text(view.rest_text):
            self._rest_edit.setText(view.rest_text)
        self._issue_lines = tuple(view.rest_issue_lines)
        _set_property(self._rest_edit, "invalid", bool(self._issue_lines))
        self._apply_rest_tooltip()

    def _keeps_typed_text(self, stored: str) -> bool:
        if not self._rest_edit.hasFocus():
            return False
        parsed = parse_duration_text(self._rest_edit.text())
        return parsed is not None and format_duration_text(parsed) == stored

    def _apply_rest_tooltip(self) -> None:
        base = REST_TOOLTIP.format(t=self._index + 1)
        if self._locked:
            tip = LOCKED_TOOLTIP
        elif self._issue_lines:
            tip = (
                "<qt>"
                + html.escape(base)
                + "<br>"
                + "<br>".join(html.escape(line) for line in self._issue_lines)
                + "</qt>"
            )
        else:
            tip = base
        self._rest_edit.setToolTip(tip)

    def set_locked(self, locked: bool) -> None:
        self._locked = locked
        self._rest_edit.setReadOnly(locked)
        self._apply_rest_tooltip()

    def set_body(self, body: QWidget | None) -> None:
        if body is None:
            return
        layout = self.layout()
        if body.parentWidget() is self and layout.indexOf(body) >= 0:
            return
        layout.addWidget(body)


class ScheduleTrialList(QScrollArea):
    toggle_requested = Signal(int)
    rest_committed = Signal(int, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scheduleTrialScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._inner = QWidget()
        self._inner.setObjectName("scheduleTrialList")
        self._layout = QVBoxLayout(self._inner)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._layout.addStretch(1)
        self.setWidget(self._inner)
        self._sections: list[ScheduleTrialSection] = []
        self._lead = 0
        self._locked = False
        self._body: QWidget | None = None
        self._expanded: int | None = None
        self._run_trial: int | None = None
        self._run_state: ExperimentState | None = None

    def sections(self) -> tuple[ScheduleTrialSection, ...]:
        return tuple(self._sections)

    def set_body(self, body: QWidget) -> None:
        self._body = body
        self._park_body()

    def set_header(self, widget: QWidget) -> None:
        """Place ``widget`` above the first trial, inside the scrolled area."""
        self._layout.insertWidget(0, widget)
        self._lead += 1

    def set_trailer(self, widget: QWidget) -> None:
        """Place ``widget`` below the last trial, inside the scrolled area."""
        self._layout.insertWidget(self._lead + len(self._sections), widget)

    def _park_body(self) -> None:
        body = self._body
        if body is None:
            return
        if body.parentWidget() is not self._inner:
            body.setParent(self._inner)
        body.hide()

    def _grow(self) -> ScheduleTrialSection:
        section = ScheduleTrialSection(len(self._sections))
        section.toggle_requested.connect(self.toggle_requested)
        section.rest_committed.connect(self.rest_committed)
        section.set_locked(self._locked)
        self._layout.insertWidget(self._lead + len(self._sections), section)
        self._sections.append(section)
        section.show()
        return section

    def _shrink(self) -> None:
        section = self._sections.pop()
        body = self._body
        if body is not None and body.parentWidget() is section:
            self._park_body()
        self._layout.removeWidget(section)
        section.setParent(None)
        section.deleteLater()

    def set_trials(self, views: Sequence[TrialView], expanded: int | None) -> None:
        while len(self._sections) > len(views):
            self._shrink()
        while len(self._sections) < len(views):
            self._grow()
        if expanded is not None and not 0 <= expanded < len(views):
            expanded = None
        self._expanded = expanded
        for i, view in enumerate(views):
            section = self._sections[i]
            section.set_index(i)
            section.set_view(view, i == expanded)
        # Sections are reused across rebuilds, so the run badge is reapplied every time.
        self._apply_run()
        body = self._body
        if body is None:
            return
        if expanded is None:
            self._park_body()
            return
        self._sections[expanded].set_body(body)
        if body.isHidden():
            body.show()

    def set_locked(self, locked: bool) -> None:
        self._locked = locked
        for section in self._sections:
            section.set_locked(locked)

    def set_run_trial(self, trial: int | None, state: ExperimentState | None) -> None:
        """Badge the armed/running trial; ``trial`` is the 1-based number shown to the researcher."""
        if trial is None or state is None:
            trial, state = None, None
        self._run_trial = trial
        self._run_state = state
        self._apply_run()

    def _apply_run(self) -> None:
        target = None if self._run_trial is None else self._run_trial - 1
        for i, section in enumerate(self._sections):
            section.set_run_state(self._run_state if i == target else None)

    def ensure_expanded_visible(self) -> None:
        if self._expanded is None or not 0 <= self._expanded < len(self._sections):
            return
        section = self._sections[self._expanded]
        body = self._body
        if body is not None and body.isVisible():
            viewport_h = self.viewport().height()
            if section.header.height() + body.height() <= viewport_h:
                self.ensureWidgetVisible(body)
        self.ensureWidgetVisible(section.header)
