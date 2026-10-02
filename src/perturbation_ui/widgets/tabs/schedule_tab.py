"""The Schedule tab: build and validate the Experiment Schedule (SCHED-01..05).

D-01: the Experiment Schedule is the single execution mechanism; a short check
is simply a schedule with few steps, never a separate mode. D-04: the tab
renders the Qt-free schedule editor through ``ScheduleTableModel``; no widget
owns schedule state. D-14: a library change re-renders and re-validates the
same editor and never resets it, deliberately unlike the Perturbations tab
(D-09 there). D-15: ``set_locked`` is the hook the later RUNNING state uses; the
model enforces the lock and the tab presents it. Widgets never import the
concrete mock backend or the Perturbations selection model; data comes only
through ``BackendInterface.get_library_metadata``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.schedule import ScheduleEditor, total_duration_s
from perturbation_ui.widgets.tabs.schedule_feedback import (
    FEEDBACK_STYLESHEET,
    SEMANTICS_NOTE,
    ScheduleFooter,
    ScheduleIssuePanel,
    ScheduleLockedChip,
    ScheduleValidationChip,
    format_kept_steps,
    format_timing_note,
)
from perturbation_ui.widgets.tabs.schedule_table import (
    DURATION_COLUMN,
    LOCKED_TOOLTIP,
    TABLE_STYLESHEET,
    ScheduleTableModel,
    ScheduleTableView,
)
from perturbation_ui.widgets.tabs.setup_tab import STATUS_INVALID, STATUS_VALID

EMPTY_HEADING_NOT_LOADED = "No library loaded"
EMPTY_HEADING_INVALID = "Library Invalid"
EMPTY_BODY = "Load a valid perturbation library in the Setup tab to build a schedule."
NO_STEPS_HEADING = "No steps yet"
NO_STEPS_BODY = (
    "Click Add Step to build the schedule. "
    "Each step sets a duration and a perturbation profile for every variable."
)
LOCKED_NOTE = "The schedule is locked while an experiment is running and cannot be edited."

ADD_TEXT = "Add Step"
DUPLICATE_TEXT = "Duplicate Step"
DELETE_TEXT = "Delete Step"
MOVE_UP_TEXT = "Move Step Up"
MOVE_DOWN_TEXT = "Move Step Down"
ADD_TOOLTIP = (
    "Add a step at the end of the schedule. New steps start with every variable set to None."
)
DUPLICATE_TOOLTIP = "Insert a copy of the selected step right after it"
DELETE_TOOLTIP = "Remove the selected step from the schedule"
MOVE_UP_TOOLTIP = "Move the selected step earlier in the schedule"
MOVE_DOWN_TOOLTIP = "Move the selected step later in the schedule"

_TOOLBAR_STYLESHEET = """
QPushButton#addStepButton { background: #2f6fed; color: #ffffff; border: 1px solid #2f6fed; border-radius: 3px; }
QPushButton#addStepButton:disabled { background: #e8e8e8; color: #8a8a8a; border: 1px solid #c8c8c8; }
QPushButton#duplicateStepButton, QPushButton#deleteStepButton, QPushButton#moveStepUpButton, QPushButton#moveStepDownButton, QPushButton#addStepButton { min-height: 32px; padding: 4px 12px; font-size: 12px; font-weight: 600; }
QLabel#scheduleLockedNote { background: #e8e8e8; border: 1px solid #c8c8c8; border-radius: 3px; padding: 8px 16px; color: #1a1a1a; }
QLabel#scheduleSemanticsNote, QLabel#scheduleEmptyBody, QLabel#scheduleEmptyKeptSteps, QLabel#scheduleNoStepsBody { color: #5c5c5c; }
QLabel#scheduleEmptyHeading, QLabel#scheduleNoStepsHeading { font-size: 14px; font-weight: 600; }
"""
_TAB_STYLESHEET = _TOOLBAR_STYLESHEET + TABLE_STYLESHEET + FEEDBACK_STYLESHEET


def _plain_label(text: str, name: str, *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    return label


def _centered_row(label: QLabel) -> QHBoxLayout:
    # Center via side stretches rather than an alignment flag: an aligned item
    # gets its minimumSizeHint height, which clips word-wrapped text.
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(label, 100)
    row.addStretch(1)
    return row


def _message_page(name: str, heading: QLabel, *bodies: QLabel) -> QWidget:
    page = QWidget()
    page.setObjectName(name)
    layout = QVBoxLayout(page)
    layout.setSpacing(8)
    layout.addStretch(1)
    heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(heading)
    for body in bodies:
        body.setMaximumWidth(420)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addLayout(_centered_row(body))
    layout.addStretch(1)
    return page


class ScheduleTab(QWidget):
    """Schedule: toolbar, step table, validation feedback and footer."""

    locked_changed = Signal(bool)

    def __init__(
        self,
        backend: BackendInterface,
        editor: ScheduleEditor | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.backend = backend
        self.setObjectName("scheduleTab")
        self.setStyleSheet(_TAB_STYLESHEET)

        self._editor = editor if editor is not None else ScheduleEditor()
        self._model = ScheduleTableModel(self._editor, self)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)

        container = QWidget()
        container.setObjectName("scheduleStackContainer")
        self._stack = QStackedLayout(container)
        self._stack.setObjectName("scheduleStack")
        self._stack.setContentsMargins(0, 0, 0, 0)
        root.addWidget(container)

        # Page A: no valid library.
        self._empty_heading = _plain_label(EMPTY_HEADING_NOT_LOADED, "scheduleEmptyHeading")
        self._empty_body = _plain_label(EMPTY_BODY, "scheduleEmptyBody", wrap=True)
        self._kept_steps = _plain_label("", "scheduleEmptyKeptSteps", wrap=True)
        self._kept_steps.setVisible(False)
        self._empty_page = _message_page(
            "scheduleEmptyPage", self._empty_heading, self._empty_body, self._kept_steps
        )

        # Page B: content.
        self._content = QWidget()
        self._content.setObjectName("scheduleContent")
        content = QVBoxLayout(self._content)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(16)

        toolbar = QWidget()
        toolbar.setObjectName("scheduleToolbar")
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        self._add_button = self._make_button(bar, "addStepButton", ADD_TEXT, ADD_TOOLTIP)
        self._duplicate_button = self._make_button(
            bar, "duplicateStepButton", DUPLICATE_TEXT, DUPLICATE_TOOLTIP
        )
        self._delete_button = self._make_button(
            bar, "deleteStepButton", DELETE_TEXT, DELETE_TOOLTIP
        )
        self._move_up_button = self._make_button(
            bar, "moveStepUpButton", MOVE_UP_TEXT, MOVE_UP_TOOLTIP
        )
        self._move_down_button = self._make_button(
            bar, "moveStepDownButton", MOVE_DOWN_TEXT, MOVE_DOWN_TOOLTIP
        )
        self._button_tooltips = (
            (self._add_button, ADD_TOOLTIP),
            (self._duplicate_button, DUPLICATE_TOOLTIP),
            (self._delete_button, DELETE_TOOLTIP),
            (self._move_up_button, MOVE_UP_TOOLTIP),
            (self._move_down_button, MOVE_DOWN_TOOLTIP),
        )
        bar.addStretch(1)
        bar.addSpacing(16)
        self._locked_chip = ScheduleLockedChip()
        self._chip = ScheduleValidationChip()
        bar.addWidget(self._locked_chip)
        bar.addWidget(self._chip)
        content.addWidget(toolbar)

        self._locked_note = _plain_label(LOCKED_NOTE, "scheduleLockedNote", wrap=True)
        self._locked_note.setVisible(False)
        content.addWidget(self._locked_note)

        table_group = QVBoxLayout()
        table_group.setSpacing(8)
        self._semantics_note = _plain_label(SEMANTICS_NOTE, "scheduleSemanticsNote", wrap=True)
        table_group.addWidget(self._semantics_note)

        self._view = ScheduleTableView()
        self._view.setModel(self._model)
        self._no_steps_page = _message_page(
            "scheduleNoStepsPage",
            _plain_label(NO_STEPS_HEADING, "scheduleNoStepsHeading"),
            _plain_label(NO_STEPS_BODY, "scheduleNoStepsBody", wrap=True),
        )
        table_container = QWidget()
        table_container.setObjectName("scheduleTableStackContainer")
        self._table_stack = QStackedLayout(table_container)
        self._table_stack.setObjectName("scheduleTableStack")
        self._table_stack.setContentsMargins(0, 0, 0, 0)
        self._table_stack.addWidget(self._view)
        self._table_stack.addWidget(self._no_steps_page)
        table_group.addWidget(table_container, 1)
        content.addLayout(table_group, 1)

        self._issue_panel = ScheduleIssuePanel()
        self._footer = ScheduleFooter()
        content.addWidget(self._issue_panel)
        content.addWidget(self._footer)

        self._stack.addWidget(self._empty_page)
        self._stack.addWidget(self._content)

        self._add_button.clicked.connect(self._on_add)
        self._duplicate_button.clicked.connect(self._on_duplicate)
        self._delete_button.clicked.connect(self._on_delete)
        self._move_up_button.clicked.connect(lambda: self._on_move(-1))
        self._move_down_button.clicked.connect(lambda: self._on_move(1))
        self._model.changed.connect(self._footer.clear_hint)
        self._model.changed.connect(self._sync_feedback)
        self._model.modelReset.connect(self._sync_feedback)
        self._model.duration_rejected.connect(lambda _row: self._footer.show_hint())
        self._view.selectionModel().selectionChanged.connect(self._sync_feedback)

        self.refresh_from_backend()
        self._present_lock(self._editor.locked)

    # -- public API ---------------------------------------------------------

    @property
    def schedule_editor(self) -> ScheduleEditor:
        return self._editor

    @property
    def table_model(self) -> ScheduleTableModel:
        return self._model

    @property
    def table_view(self) -> ScheduleTableView:
        return self._view

    def is_valid(self) -> bool:
        return self._model.issues == ()

    def on_library_changed(self, status: str) -> None:
        self.refresh_from_backend(status)

    def refresh_from_backend(self, status: str | None = None) -> None:
        # Fetch first: a failing backend must leave the model and pages untouched.
        metadata = self.backend.get_library_metadata()
        effective = metadata if metadata is not None and status in (None, STATUS_VALID) else None
        self._model.set_metadata(effective)
        if effective is None:
            self._empty_heading.setText(
                EMPTY_HEADING_INVALID if status == STATUS_INVALID else EMPTY_HEADING_NOT_LOADED
            )
            count = len(self._editor.schedule.steps)
            self._kept_steps.setText(format_kept_steps(count) if count else "")
            self._kept_steps.setVisible(count > 0)
            self._stack.setCurrentWidget(self._empty_page)
        else:
            self._semantics_note.setText(SEMANTICS_NOTE + "\n" + format_timing_note(effective))
            self._stack.setCurrentWidget(self._content)
        self._sync_feedback()

    def set_locked(self, locked: bool) -> None:
        locked = bool(locked)
        changed = locked != self._editor.locked
        self._model.set_locked(locked)
        self._present_lock(locked)
        if changed:
            self.locked_changed.emit(locked)

    # -- internals ----------------------------------------------------------

    def _present_lock(self, locked: bool) -> None:
        self._locked_chip.setVisible(locked)
        self._locked_note.setVisible(locked)
        for button, tooltip in self._button_tooltips:
            button.setToolTip(LOCKED_TOOLTIP if locked else tooltip)
        self._update_actions()

    def _make_button(self, bar: QHBoxLayout, name: str, text: str, tooltip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(name)
        button.setToolTip(tooltip)
        bar.addWidget(button)
        return button

    def _on_add(self) -> None:
        if self._model.metadata is None or self._editor.locked:
            return
        row = self._model.add_step()
        self._view.select_row(row)
        edit = self._view.editor_at(row, DURATION_COLUMN)
        if edit is not None:
            edit.setFocus(Qt.FocusReason.OtherFocusReason)

    def _on_duplicate(self) -> None:
        row = self._view.selected_row()
        if row is not None:
            self._view.select_row(self._model.duplicate_step(row))

    def _on_delete(self) -> None:
        row = self._view.selected_row()
        if row is not None:
            self._view.select_row(self._model.delete_step(row))

    def _on_move(self, delta: int) -> None:
        row = self._view.selected_row()
        if row is not None and 0 <= row + delta < self._model.rowCount():
            self._view.select_row(self._model.move_step(row, delta))

    def _sync_feedback(self, *_args) -> None:
        issues = self._model.issues
        self._chip.set_valid(not issues)
        self._issue_panel.set_issues(issues)
        schedule = self._editor.schedule
        self._footer.set_summary(len(schedule.steps), total_duration_s(schedule))
        self._table_stack.setCurrentWidget(
            self._view if schedule.steps else self._no_steps_page
        )
        self._update_actions()

    def _update_actions(self) -> None:
        editable = self._model.metadata is not None and not self._editor.locked
        row = self._view.selected_row()
        selected = editable and row is not None
        self._add_button.setEnabled(editable)
        self._duplicate_button.setEnabled(selected)
        self._delete_button.setEnabled(selected)
        self._move_up_button.setEnabled(selected and row > 0)
        self._move_down_button.setEnabled(selected and row < self._model.rowCount() - 1)


__all__ = [
    "ADD_TOOLTIP",
    "DELETE_TOOLTIP",
    "DUPLICATE_TOOLTIP",
    "EMPTY_BODY",
    "EMPTY_HEADING_INVALID",
    "EMPTY_HEADING_NOT_LOADED",
    "LOCKED_NOTE",
    "LOCKED_TOOLTIP",
    "MOVE_DOWN_TOOLTIP",
    "MOVE_UP_TOOLTIP",
    "NO_STEPS_BODY",
    "NO_STEPS_HEADING",
    "ScheduleTab",
]
