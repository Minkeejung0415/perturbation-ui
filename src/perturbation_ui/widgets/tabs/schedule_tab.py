"""The Schedule tab: build and validate the Experiment Schedule (SCHED-01..05).

D-01: the Experiment Schedule is the single execution mechanism; a short check
is simply a schedule with few steps, never a separate mode. D-04: the tab
renders the Qt-free schedule editor through ``ScheduleTableModel``; no widget
owns schedule state. A loaded, replaced or cleared library starts an empty
schedule, like the Perturbations tab (D-09); a Generator edit keeps the
schedule unless the set of variables changes. A locked (running) schedule is
never cleared. D-15: ``set_locked`` is the hook the later RUNNING state uses; the
model enforces the lock and the tab presents it. Widgets never import the
concrete mock backend or the Perturbations selection model; data comes only
through ``BackendInterface.get_library_metadata``.

SCHED-08 (D-21..D-24, D-26): the schedule is an ordered list of trials. The tab
renders it as an accordion of trial headers (``ScheduleTrialList``); ONE shared
step section (toolbar + table, ``scheduleTrialBody``) is re-parented under the
expanded trial and the table model is re-targeted to that trial (T-01/T-02).
The schedule starts with zero trials and nothing is ever auto-created (T-05).
Duplicate / Delete (confirmed when the trial has steps, T-06) / Move Trial and
the header rest edit (D-23, D-24, T-13) are wired here; trial-level lock
presentation (T-10), explicit tab order, scrolling with many trials, the per-trial
step selection memory (T-15, UI-only, never in the model) and the fitted step
table height (T-12) live here too (03.1-13).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.experiment.dto import RunProgress
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.schedule import (
    ISSUE_BAD_REST,
    ISSUE_NON_INTEGRAL_REST,
    ScheduleEditor,
    schedule_step_count,
    schedule_total_duration_s,
    schedule_total_rest_s,
    total_duration_s,
)
from perturbation_ui.widgets.tabs.schedule_feedback import (
    FEEDBACK_STYLESHEET,
    REST_HINT,
    SEMANTICS_NOTE,
    ScheduleFooter,
    ScheduleIssuePanel,
    ScheduleLockedChip,
    ScheduleValidationChip,
    format_timing_note,
)
from perturbation_ui.widgets.tabs.schedule_run_strip import (
    RUN_STRIP_STYLESHEET,
    ScheduleRunStrip,
)
from perturbation_ui.widgets.tabs.schedule_table import (
    DURATION_COLUMN,
    LOCKED_TOOLTIP,
    TABLE_STYLESHEET,
    ScheduleTableModel,
    ScheduleTableView,
    format_duration_text,
)
from perturbation_ui.widgets.tabs.schedule_trials import (
    TRIAL_STYLESHEET,
    ScheduleTrialList,
    TrialView,
)
from perturbation_ui.widgets.tabs.setup_tab import STATUS_INVALID, STATUS_VALID

EMPTY_HEADING_NOT_LOADED = "No library loaded"
EMPTY_HEADING_INVALID = "Library Invalid"
EMPTY_BODY = "Load a valid perturbation library in the Setup tab to build a schedule."
NO_STEPS_HEADING = "No steps yet"
NO_STEPS_BODY = (
    "Click Add Step to build this trial. "
    "Each step sets a duration and a perturbation profile for every variable."
)
NO_TRIALS_HEADING = "No trials yet"
NO_TRIALS_BODY = (
    "Click Add Trial to start the schedule. "
    "Each trial is a list of steps with a rest time before it starts."
)
NO_STEPS_PAGE_HEIGHT = 160
NO_TRIALS_PAGE_HEIGHT = 200
MAX_VISIBLE_STEP_ROWS = 8
LOCKED_NOTE = "The schedule is locked while an experiment is running and cannot be edited."

ADD_TRIAL_TEXT = "Add Trial"
ADD_TRIAL_TOOLTIP = "Add an empty trial at the end of the schedule"
DUPLICATE_TRIAL_TEXT = "Duplicate Trial"
DELETE_TRIAL_TEXT = "Delete Trial"
MOVE_TRIAL_UP_TEXT = "Move Trial Up"
MOVE_TRIAL_DOWN_TEXT = "Move Trial Down"
DUPLICATE_TRIAL_TOOLTIP = (
    "Insert a copy of the open trial, with all its steps and its rest time, right after it"
)
DELETE_TRIAL_TOOLTIP = "Remove the open trial and all its steps from the schedule"
MOVE_TRIAL_UP_TOOLTIP = "Move the open trial earlier in the schedule"
MOVE_TRIAL_DOWN_TOOLTIP = "Move the open trial later in the schedule"
KEEP_TRIAL_TEXT = "Keep Trial"
ADD_TEXT = "Add Step"
DUPLICATE_TEXT = "Duplicate Step"
DELETE_TEXT = "Delete Step"
MOVE_UP_TEXT = "Move Step Up"
MOVE_DOWN_TEXT = "Move Step Down"
ADD_TOOLTIP = (
    "Add a step at the end of this trial. New steps start with every variable set to None."
)
DUPLICATE_TOOLTIP = "Insert a copy of the selected step right after it"
DELETE_TOOLTIP = "Remove the selected step from this trial"
MOVE_UP_TOOLTIP = "Move the selected step earlier in this trial"
MOVE_DOWN_TOOLTIP = "Move the selected step later in this trial"

_TOOLBAR_STYLESHEET = """
QPushButton#addStepButton { background: #2f6fed; color: #ffffff; border: 1px solid #2f6fed; border-radius: 3px; }
QPushButton#addStepButton:disabled { background: #e8e8e8; color: #8a8a8a; border: 1px solid #c8c8c8; }
QPushButton#duplicateStepButton, QPushButton#deleteStepButton, QPushButton#moveStepUpButton, QPushButton#moveStepDownButton, QPushButton#addStepButton { min-height: 32px; padding: 4px 12px; font-size: 12px; font-weight: 600; }
QPushButton#addTrialButton, QPushButton#duplicateTrialButton, QPushButton#deleteTrialButton, QPushButton#moveTrialUpButton, QPushButton#moveTrialDownButton { min-height: 32px; padding: 4px 12px; font-size: 12px; font-weight: 600; }
QLabel#scheduleLockedNote { background: #e8e8e8; border: 1px solid #c8c8c8; border-radius: 3px; padding: 8px 16px; color: #1a1a1a; }
QLabel#scheduleSemanticsNote, QLabel#scheduleEmptyBody, QLabel#scheduleNoStepsBody, QLabel#scheduleNoTrialsBody { color: #5c5c5c; }
QLabel#scheduleEmptyHeading, QLabel#scheduleNoStepsHeading, QLabel#scheduleNoTrialsHeading { font-size: 14px; font-weight: 600; }
"""
_TAB_STYLESHEET = (
    _TOOLBAR_STYLESHEET
    + TABLE_STYLESHEET
    + FEEDBACK_STYLESHEET
    + TRIAL_STYLESHEET
    + RUN_STRIP_STYLESHEET
)


def format_delete_trial_title(trial_number: int) -> str:
    return f"Delete Trial {trial_number}?"


def format_delete_trial_body(trial_number: int, step_count: int) -> str:
    noun = "step" if step_count == 1 else "steps"
    return (
        f"Trial {trial_number} and its {step_count} {noun} will be removed. "
        "This cannot be undone."
    )


def build_delete_trial_confirmation(
    parent: QWidget, trial_number: int, step_count: int
) -> tuple[QMessageBox, QPushButton, QPushButton]:
    """Construct (without exec) the Delete Trial confirmation; Keep Trial is the safe default."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(format_delete_trial_title(trial_number))
    box.setText(format_delete_trial_body(trial_number, step_count))
    affirm = box.addButton(DELETE_TRIAL_TEXT, QMessageBox.ButtonRole.AcceptRole)
    dismiss = box.addButton(KEEP_TRIAL_TEXT, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(dismiss)
    box.setEscapeButton(dismiss)
    return box, affirm, dismiss


def confirm_delete_trial(parent: QWidget, trial_number: int, step_count: int) -> bool:
    """Ask before removing a trial with steps; True only if Delete Trial was clicked."""
    box, affirm, _ = build_delete_trial_confirmation(parent, trial_number, step_count)
    box.exec()
    return box.clickedButton() is affirm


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
    """Schedule: trial toolbar, trial accordion with one shared step section, feedback."""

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
        # UI-only per-trial step selection memory (T-15); never part of the schedule.
        self._trial_rows: dict[int, int] = {}
        self._retargeting = False
        # Last run presentation pushed to the trial list and table (D-19: change-only updates).
        self._presented_run: tuple[int | None, ExperimentState | None] = (None, None)
        self._presented_state: ExperimentState | None = None
        self._presented_step: int | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(16)

        # Moves between Page A and the top of the trial scroll area, so it stays
        # reachable without a library (D-23) and scrolls with the schedule otherwise.
        self._run_strip = ScheduleRunStrip(backend, lambda: self._editor.schedule, self)

        container = QWidget()
        container.setObjectName("scheduleStackContainer")
        self._stack = QStackedLayout(container)
        self._stack.setObjectName("scheduleStack")
        self._stack.setContentsMargins(0, 0, 0, 0)
        root.addWidget(container)

        # Page A: no valid library.
        self._empty_heading = _plain_label(EMPTY_HEADING_NOT_LOADED, "scheduleEmptyHeading")
        self._empty_body = _plain_label(EMPTY_BODY, "scheduleEmptyBody", wrap=True)
        self._empty_page = _message_page("scheduleEmptyPage", self._empty_heading, self._empty_body)

        # Page B: content.
        self._content = QWidget()
        self._content.setObjectName("scheduleContent")
        content = QVBoxLayout(self._content)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(16)

        self._header = QWidget()
        self._header.setObjectName("scheduleHeader")
        header = QVBoxLayout(self._header)
        header.setContentsMargins(0, 0, 0, 8)
        header.setSpacing(16)
        header.addWidget(self._run_strip)

        trial_toolbar = QWidget()
        trial_toolbar.setObjectName("scheduleTrialToolbar")
        trial_bar = QHBoxLayout(trial_toolbar)
        trial_bar.setContentsMargins(0, 0, 0, 0)
        trial_bar.setSpacing(8)
        self._add_trial_button = self._make_button(
            trial_bar, "addTrialButton", ADD_TRIAL_TEXT, ADD_TRIAL_TOOLTIP
        )
        self._duplicate_trial_button = self._make_button(
            trial_bar, "duplicateTrialButton", DUPLICATE_TRIAL_TEXT, DUPLICATE_TRIAL_TOOLTIP
        )
        self._delete_trial_button = self._make_button(
            trial_bar, "deleteTrialButton", DELETE_TRIAL_TEXT, DELETE_TRIAL_TOOLTIP
        )
        self._move_trial_up_button = self._make_button(
            trial_bar, "moveTrialUpButton", MOVE_TRIAL_UP_TEXT, MOVE_TRIAL_UP_TOOLTIP
        )
        self._move_trial_down_button = self._make_button(
            trial_bar, "moveTrialDownButton", MOVE_TRIAL_DOWN_TEXT, MOVE_TRIAL_DOWN_TOOLTIP
        )
        trial_bar.addStretch(1)
        trial_bar.addSpacing(16)
        self._locked_chip = ScheduleLockedChip()
        self._chip = ScheduleValidationChip()
        trial_bar.addWidget(self._locked_chip)
        trial_bar.addWidget(self._chip)
        header.addWidget(trial_toolbar)

        self._locked_note = _plain_label(LOCKED_NOTE, "scheduleLockedNote", wrap=True)
        self._locked_note.setVisible(False)
        header.addWidget(self._locked_note)

        # The one shared step section, hosted under the expanded trial (T-02).
        self._body = QWidget()
        self._body.setObjectName("scheduleTrialBody")
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(16, 8, 0, 8)
        body_layout.setSpacing(8)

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
            (self._add_trial_button, ADD_TRIAL_TOOLTIP),
            (self._duplicate_trial_button, DUPLICATE_TRIAL_TOOLTIP),
            (self._delete_trial_button, DELETE_TRIAL_TOOLTIP),
            (self._move_trial_up_button, MOVE_TRIAL_UP_TOOLTIP),
            (self._move_trial_down_button, MOVE_TRIAL_DOWN_TOOLTIP),
            (self._add_button, ADD_TOOLTIP),
            (self._duplicate_button, DUPLICATE_TOOLTIP),
            (self._delete_button, DELETE_TOOLTIP),
            (self._move_up_button, MOVE_UP_TOOLTIP),
            (self._move_down_button, MOVE_DOWN_TOOLTIP),
        )
        bar.addStretch(1)
        body_layout.addWidget(toolbar)

        self._view = ScheduleTableView()
        self._view.setModel(self._model)
        self._no_steps_page = _message_page(
            "scheduleNoStepsPage",
            _plain_label(NO_STEPS_HEADING, "scheduleNoStepsHeading"),
            _plain_label(NO_STEPS_BODY, "scheduleNoStepsBody", wrap=True),
        )
        self._no_steps_page.setFixedHeight(NO_STEPS_PAGE_HEIGHT)
        table_container = QWidget()
        table_container.setObjectName("scheduleTableStackContainer")
        self._table_container = table_container
        self._table_stack = QStackedLayout(table_container)
        self._table_stack.setObjectName("scheduleTableStack")
        self._table_stack.setContentsMargins(0, 0, 0, 0)
        self._table_stack.addWidget(self._view)
        self._table_stack.addWidget(self._no_steps_page)
        body_layout.addWidget(table_container)

        self._semantics_note = _plain_label(SEMANTICS_NOTE, "scheduleSemanticsNote", wrap=True)
        header.addWidget(self._semantics_note)

        self._no_trials_page = _message_page(
            "scheduleNoTrialsPage",
            _plain_label(NO_TRIALS_HEADING, "scheduleNoTrialsHeading"),
            _plain_label(NO_TRIALS_BODY, "scheduleNoTrialsBody", wrap=True),
        )
        self._no_trials_page.setFixedHeight(NO_TRIALS_PAGE_HEIGHT)
        header.addWidget(self._no_trials_page)

        # One scroll area for the whole page: header, trials and issues scroll
        # together; only the summary footer stays pinned.
        self._trial_list = ScheduleTrialList()
        self._trial_list.set_body(self._body)
        self._trial_list.set_header(self._header)
        self._issue_panel = ScheduleIssuePanel()
        self._trial_list.set_trailer(self._issue_panel)
        content.addWidget(self._trial_list, 1)
        self._footer = ScheduleFooter()
        content.addWidget(self._footer)

        self._stack.addWidget(self._empty_page)
        self._stack.addWidget(self._content)

        self._add_trial_button.clicked.connect(self._on_add_trial)
        self._duplicate_trial_button.clicked.connect(self._on_duplicate_trial)
        self._delete_trial_button.clicked.connect(self._on_delete_trial)
        self._move_trial_up_button.clicked.connect(lambda: self._on_move_trial(-1))
        self._move_trial_down_button.clicked.connect(lambda: self._on_move_trial(1))
        self._trial_list.toggle_requested.connect(self._on_toggle)
        self._trial_list.rest_committed.connect(self._on_rest_committed)
        self._model.rest_rejected.connect(self._on_rest_rejected)
        self._add_button.clicked.connect(self._on_add)
        self._duplicate_button.clicked.connect(self._on_duplicate)
        self._delete_button.clicked.connect(self._on_delete)
        self._move_up_button.clicked.connect(lambda: self._on_move(-1))
        self._move_down_button.clicked.connect(lambda: self._on_move(1))
        self._model.changed.connect(self._footer.clear_hint)
        self._model.changed.connect(self._sync_feedback)
        self._model.modelReset.connect(self._sync_feedback)
        self._model.duration_rejected.connect(lambda _row: self._footer.show_hint())
        self._view.selectionModel().selectionChanged.connect(self._on_selection_changed)
        self._run_strip.arm_refused.connect(self.show_arm_issues)
        self._run_strip.acted.connect(self.refresh_run_state)
        self._run_strip.armed.connect(lambda _trial: self._sync_feedback())
        self._run_strip.armed.connect(self._on_trial_armed)
        for signal in (self._model.changed, self._model.modelReset):
            signal.connect(self._run_strip.clear_refusal)
            signal.connect(self._run_strip.refresh)

        self.refresh_from_backend()
        self._present_lock(self._editor.locked)
        # Never set_locked from run controls here: an injected locked editor stays locked.
        self._run_strip.refresh()
        self._present_run(self.backend.get_run_progress())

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

    @property
    def trial_list(self) -> ScheduleTrialList:
        return self._trial_list

    def expanded_trial(self) -> int | None:
        """0-based index of the expanded trial, or None when all are collapsed."""
        return self._model.trial_index

    def trial_step_selection(self, trial: int) -> int | None:
        """Remembered step row of a trial for this session (UI-only), or None."""
        return self._trial_rows.get(trial)

    def is_valid(self) -> bool:
        return self._model.issues == ()

    @property
    def run_strip(self) -> ScheduleRunStrip:
        return self._run_strip

    def on_library_changed(self, status: str) -> None:
        self.refresh_from_backend(status, clear_schedule=True)
        self._run_strip.clear_refusal()
        self._run_strip.refresh()

    def on_working_library_changed(self) -> None:
        """Keep the schedule while editing the session library, unless its variables change."""
        before = self._model.metadata
        after = self.backend.get_library_metadata()
        same_variables = (
            before is not None
            and after is not None
            and [v.name for v in before.variables] == [v.name for v in after.variables]
        )
        self.refresh_from_backend(STATUS_VALID, clear_schedule=not same_variables)
        self._run_strip.clear_refusal()
        self._run_strip.refresh()

    def show_arm_issues(self, issues) -> None:
        """Show an arm-time compile refusal; the next live sync replaces it (D-07)."""
        self._chip.set_valid(False)
        self._issue_panel.set_issues(issues)

    def refresh_run_state(self) -> None:
        controls = self.backend.get_run_controls()
        # The model emits changed on every set_locked, which would clear an arm refusal.
        if bool(controls.schedule_locked) != self._editor.locked:
            self.set_locked(controls.schedule_locked)
        self._run_strip.refresh()
        self._present_run(self.backend.get_run_progress())

    def refresh_run_progress(self) -> None:
        self._run_strip.refresh_progress()
        progress = self.backend.get_run_progress()
        if progress.state != self._presented_state or progress.trial_index != self._presented_run[0]:
            self._present_run(progress)
        elif progress.step_index != self._presented_step:
            self._present_markers(progress)

    def refresh_from_backend(
        self, status: str | None = None, *, clear_schedule: bool = False
    ) -> None:
        # Fetch first: a failing backend must leave the model and pages untouched.
        metadata = self.backend.get_library_metadata()
        effective = metadata if metadata is not None and status in (None, STATUS_VALID) else None
        if clear_schedule and not self._editor.locked:
            self._trial_rows.clear()
        self._model.set_metadata(effective, clear_schedule=clear_schedule)
        if effective is None:
            self._empty_heading.setText(
                EMPTY_HEADING_INVALID if status == STATUS_INVALID else EMPTY_HEADING_NOT_LOADED
            )
            self._place_run_strip(self._empty_page.layout())
            self._stack.setCurrentWidget(self._empty_page)
        else:
            self._semantics_note.setText(SEMANTICS_NOTE + "\n" + format_timing_note(effective))
            self._place_run_strip(self._header.layout())
            self._stack.setCurrentWidget(self._content)
        self._sync_feedback()

    def _place_run_strip(self, host: QVBoxLayout) -> None:
        strip = self._run_strip
        if host.indexOf(strip) == 0:
            return
        hidden = strip.isHidden()
        for layout in (self._empty_page.layout(), self._header.layout()):
            layout.removeWidget(strip)
        host.insertWidget(0, strip)
        strip.setHidden(hidden)

    def set_locked(self, locked: bool) -> None:
        locked = bool(locked)
        changed = locked != self._editor.locked
        self._model.set_locked(locked)
        self._present_lock(locked)
        if changed:
            self.locked_changed.emit(locked)

    # -- internals ----------------------------------------------------------

    def _present_run(self, progress: RunProgress) -> None:
        """Badge the armed/running trial's header and mark its steps (display only)."""
        state = progress.state
        active = (
            state in (ExperimentState.ARMED, ExperimentState.RUNNING)
            and progress.trial_index is not None
        )
        run = (progress.trial_index, state) if active else (None, None)
        if run != self._presented_run:
            self._presented_run = run
            self._trial_list.set_run_trial(*run)
        self._presented_state = state
        self._present_markers(progress)

    def _present_markers(self, progress: RunProgress) -> None:
        running = progress.state == ExperimentState.RUNNING and progress.trial_index is not None
        step = progress.step_index if running else None
        self._presented_step = step
        self._model.set_run_markers(progress.trial_index - 1 if running else None, step)

    def _on_trial_armed(self, trial: int) -> None:
        """Expand and reveal the armed trial once, at the accepted arm (D-06)."""
        index = trial - 1
        if not 0 <= index < len(self._editor.schedule.trials):
            return
        if self._model.trial_index != index:
            self._on_toggle(index)
        self._trial_list.ensure_expanded_visible()

    def _present_lock(self, locked: bool) -> None:
        self._locked_chip.setVisible(locked)
        self._locked_note.setVisible(locked)
        self._trial_list.set_locked(locked)
        for button, tooltip in self._button_tooltips:
            button.setToolTip(LOCKED_TOOLTIP if locked else tooltip)
        self._update_actions()

    def _make_button(self, bar: QHBoxLayout, name: str, text: str, tooltip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(name)
        button.setToolTip(tooltip)
        bar.addWidget(button)
        return button

    def _on_add_trial(self) -> None:
        if self._model.metadata is None or self._editor.locked:
            return
        self._retarget(self._model.add_trial)
        self._add_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def _retarget(self, operation, remap=None) -> None:
        """Run a trial-targeting model call without recording selection side effects."""
        self._retargeting = True
        try:
            operation()
            if remap is not None:
                remap()
        finally:
            self._retargeting = False
        self._apply_trial_selection()
        self._sync_feedback(reveal=True)

    def _apply_trial_selection(self) -> None:
        """Show the remembered (default first) step of the open trial, scrolled left."""
        trial = self._model.trial_index
        rows = self._model.rowCount()
        if trial is None:
            return
        self._retargeting = True
        try:
            if rows:
                row = min(self._trial_rows.get(trial, 0), rows - 1)
                self._view.select_row(row)
                self._trial_rows[trial] = row
            self._view.horizontalScrollBar().setValue(0)
        finally:
            self._retargeting = False

    def _remap_duplicate(self, trial: int) -> None:
        old = self._trial_rows
        new = {(k if k <= trial else k + 1): v for k, v in old.items()}
        if trial in old:
            new[trial + 1] = old[trial]
        self._trial_rows = new

    def _remap_delete(self, trial: int) -> None:
        self._trial_rows = {
            (k if k < trial else k - 1): v for k, v in self._trial_rows.items() if k != trial
        }

    def _remap_move(self, trial: int, other: int) -> None:
        rows = dict(self._trial_rows)
        a, b = rows.pop(trial, None), rows.pop(other, None)
        if a is not None:
            rows[other] = a
        if b is not None:
            rows[trial] = b
        self._trial_rows = rows

    def _on_duplicate_trial(self) -> None:
        trial = self._model.trial_index
        if trial is None or self._model.metadata is None or self._editor.locked:
            return
        self._retarget(
            lambda: self._model.duplicate_trial(trial), lambda: self._remap_duplicate(trial)
        )

    def _on_delete_trial(self) -> None:
        trial = self._model.trial_index
        if trial is None or self._model.metadata is None or self._editor.locked:
            return
        count = len(self._editor.schedule.trials[trial].steps)
        if count >= 1 and not confirm_delete_trial(self, trial + 1, count):
            return
        self._retarget(lambda: self._model.delete_trial(trial), lambda: self._remap_delete(trial))

    def _on_move_trial(self, delta: int) -> None:
        trial = self._model.trial_index
        if trial is None or self._model.metadata is None or self._editor.locked:
            return
        if not 0 <= trial + delta < len(self._editor.schedule.trials):
            return
        self._retarget(
            lambda: self._model.move_trial(trial, delta),
            lambda: self._remap_move(trial, trial + delta),
        )

    def _on_rest_committed(self, trial: int, text: str) -> None:
        if self._model.set_rest(trial, text):
            self._footer.clear_hint()
            self._sync_feedback()
            return
        trials = self._editor.schedule.trials
        sections = self._trial_list.sections()
        if 0 <= trial < len(trials) and trial < len(sections):
            sections[trial].rest_edit.setText(format_duration_text(trials[trial].rest_s))

    def _on_rest_rejected(self, _trial: int) -> None:
        self._footer.show_hint(REST_HINT)

    def _on_toggle(self, index: int) -> None:
        """Expand a trial, or collapse all when it is already expanded (viewing only)."""
        collapsing = index == self._model.trial_index
        self._retargeting = True
        try:
            self._model.set_trial(None if collapsing else index)
        finally:
            self._retargeting = False
        if collapsing:
            self._sync_feedback()
            return
        self._apply_trial_selection()
        self._sync_feedback(reveal=True)

    def _on_add(self) -> None:
        if (
            self._model.metadata is None
            or self._editor.locked
            or self._model.trial_index is None
        ):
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

    def _on_selection_changed(self, *_args) -> None:
        trial = self._model.trial_index
        row = self._view.selected_row()
        if not self._retargeting and trial is not None and row is not None:
            self._trial_rows[trial] = row
        self._sync_feedback()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_step_area()

    def _fit_step_area(self) -> None:
        if self._table_stack.currentWidget() is self._no_steps_page:
            height = NO_STEPS_PAGE_HEIGHT
        else:
            height = self._view.fitted_height(MAX_VISIBLE_STEP_ROWS)
        if (
            self._table_container.minimumHeight() != height
            or self._table_container.maximumHeight() != height
        ):
            self._table_container.setFixedHeight(height)

    def _rebuild_tab_order(self) -> None:
        """Chain: run strip, trial buttons, each trial's toggle + rest, the open trial's steps, issues."""
        chain: list[QWidget] = self._run_strip.focus_chain() + [
            self._add_trial_button,
            self._duplicate_trial_button,
            self._delete_trial_button,
            self._move_trial_up_button,
            self._move_trial_down_button,
        ]
        expanded = self._model.trial_index
        for i, section in enumerate(self._trial_list.sections()):
            chain += [section.toggle, section.rest_edit]
            if i == expanded:
                chain += [
                    self._add_button,
                    self._duplicate_button,
                    self._delete_button,
                    self._move_up_button,
                    self._move_down_button,
                ]
                for row in range(self._model.rowCount()):
                    for column in range(DURATION_COLUMN, self._model.columnCount()):
                        editor = self._view.editor_at(row, column)
                        if editor is not None:
                            chain.append(editor)
        chain.append(self._issue_panel.findChild(QScrollArea, "scheduleIssueScroll"))
        for first, second in zip(chain, chain[1:]):
            QWidget.setTabOrder(first, second)

    def _reveal_expanded(self) -> None:
        self._trial_list.ensure_expanded_visible()

    def _sync_feedback(self, *_args, reveal: bool = False) -> None:
        bar = self._trial_list.verticalScrollBar()
        scroll_value = bar.value()
        issues = self._model.issues
        self._chip.set_valid(not issues)
        self._issue_panel.set_issues(issues)
        schedule = self._editor.schedule
        self._footer.set_summary(
            len(schedule.trials),
            schedule_step_count(schedule),
            schedule_total_duration_s(schedule),
            schedule_total_rest_s(schedule),
        )
        self._no_trials_page.setVisible(not schedule.trials)
        # The no-trials page already says to add a trial.
        self._issue_panel.setVisible(bool(issues) and bool(schedule.trials))
        rest_kinds = (ISSUE_BAD_REST, ISSUE_NON_INTEGRAL_REST)
        views = [
            TrialView(
                len(trial.steps),
                total_duration_s(trial),
                format_duration_text(trial.rest_s),
                not self._model.trial_issues(i),
                tuple(
                    issue.format_line()
                    for issue in self._model.trial_issues(i)
                    if issue.kind in rest_kinds
                ),
            )
            for i, trial in enumerate(schedule.trials)
        ]
        self._trial_list.set_trials(views, self._model.trial_index)
        self._table_stack.setCurrentWidget(
            self._view if self._model.rowCount() else self._no_steps_page
        )
        self._fit_step_area()
        self._update_actions()
        self._rebuild_tab_order()
        inner = self._trial_list.widget()
        if inner is not None and inner.layout() is not None:
            inner.layout().activate()
        if reveal:
            self._reveal_expanded()
            QTimer.singleShot(0, self, self._reveal_expanded)
        elif bar.value() != scroll_value:
            bar.setValue(scroll_value)

    def _update_actions(self) -> None:
        editable = self._model.metadata is not None and not self._editor.locked
        trial_open = self._model.trial_index is not None
        row = self._view.selected_row()
        selected = editable and trial_open and row is not None
        expanded = self._model.trial_index
        trial_count = len(self._editor.schedule.trials)
        self._add_trial_button.setEnabled(editable)
        self._duplicate_trial_button.setEnabled(editable and expanded is not None)
        self._delete_trial_button.setEnabled(editable and expanded is not None)
        self._move_trial_up_button.setEnabled(
            editable and expanded is not None and expanded > 0
        )
        self._move_trial_down_button.setEnabled(
            editable and expanded is not None and expanded < trial_count - 1
        )
        self._add_button.setEnabled(editable and trial_open)
        self._duplicate_button.setEnabled(selected)
        self._delete_button.setEnabled(selected)
        self._move_up_button.setEnabled(selected and row > 0)
        self._move_down_button.setEnabled(selected and row < self._model.rowCount() - 1)


__all__ = [
    "ADD_TOOLTIP",
    "ADD_TRIAL_TEXT",
    "ADD_TRIAL_TOOLTIP",
    "DELETE_TOOLTIP",
    "DELETE_TRIAL_TEXT",
    "DELETE_TRIAL_TOOLTIP",
    "DUPLICATE_TRIAL_TEXT",
    "DUPLICATE_TRIAL_TOOLTIP",
    "KEEP_TRIAL_TEXT",
    "MOVE_TRIAL_DOWN_TEXT",
    "MOVE_TRIAL_DOWN_TOOLTIP",
    "MOVE_TRIAL_UP_TEXT",
    "MOVE_TRIAL_UP_TOOLTIP",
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
    "NO_TRIALS_BODY",
    "NO_TRIALS_HEADING",
    "ScheduleTab",
    "build_delete_trial_confirmation",
    "confirm_delete_trial",
    "format_delete_trial_body",
    "format_delete_trial_title",
]
