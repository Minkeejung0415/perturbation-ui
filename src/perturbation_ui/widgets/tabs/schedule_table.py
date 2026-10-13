"""Schedule step table: model over the Qt-free ScheduleEditor, delegate and view.

SCHED-08 (D-21, D-22): the model is a view of ONE trial of the editor's schedule,
chosen with ``set_trial``; every editor call passes that trial index. Validation
is whole-schedule (``issues``); the cell markers are the targeted trial's issues
and ``trial_issues`` serves the per-trial header chips.

D-04: ``ScheduleTableModel`` is a view over ``ScheduleEditor``. ``data()``
always reads ``editor.schedule`` and ``setData()`` routes through the editor, so
no widget ever holds a selection. D-07/D-08: columns and per-variable choices
are generated only from ``LibraryMetadata`` (SCHED-03); the delegate holds no
library knowledge and builds editors purely from model roles. D-12: a typed
duration is stored exactly as parsed, never rounded. D-14: ``set_metadata``
never touches the schedule; stale/missing values are rendered and reported,
never repaired. D-15: the lock is enforced by the editor (the model catches
``ScheduleLockedError``) and presented in flags and editors.

Table implementation (UI-SPEC final decision): ``QTableView`` +
``QAbstractTableModel`` + one ``QStyledItemDelegate`` with persistent editors
(``openPersistentEditor`` on every Duration and variable cell) instead of
per-cell widgets set with ``setCellWidget``.
"""

from __future__ import annotations

import html
import math
import re

from collections.abc import Callable

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QModelIndex,
    QObject,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHeaderView,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QWidget,
)

from perturbation_ui.backend.library.models import LibraryMetadata
from perturbation_ui.backend.schedule import (
    ISSUE_BAD_DURATION,
    ISSUE_NON_INTEGRAL_DURATION,
    ScheduleEditor,
    ScheduleIssue,
    ScheduleLockedError,
    ScheduleStep,
    validate_schedule,
)

STEP_COLUMN = 0
DURATION_COLUMN = 1
FIRST_VARIABLE_COLUMN = 2

CHOICES_ROLE = Qt.ItemDataRole.UserRole + 1
ISSUES_ROLE = Qt.ItemDataRole.UserRole + 2
LOCKED_ROLE = Qt.ItemDataRole.UserRole + 3

HEADER_STEP = "Step"
HEADER_DURATION = "Duration (s)"
DURATION_HEADER_TOOLTIP = (
    "How long this step lasts, in seconds. "
    "Must be greater than 0 and a whole number of samples."
)
NONE_TEXT = "None"
STALE_SUFFIX = " (not in library)"
NOT_SET_TEXT = "— not set"
ISSUE_MARK = " ✕"
COMBO_TOOLTIP = "Perturbation profile for {variable} in step {n}"
COMBO_ACCESSIBLE = "Step {n}, {variable} profile"
DURATION_TOOLTIP = "Duration of step {n} in seconds"
DURATION_ACCESSIBLE = "Step {n} duration"
LOCKED_TOOLTIP = "The schedule is locked while an experiment is running"
DONE_STEP_TEXT_COLOR = "#5c5c5c"
PLAYING_STEP_BG = "#1a1a1a"
PLAYING_STEP_FG = "#ffffff"
DONE_MARK = "✓ "
PLAYING_MARK = "▶ "
PLAYING_TOOLTIP = "Step {n} is playing"
_MARKER_ROLES = [
    Qt.ItemDataRole.DisplayRole,
    Qt.ItemDataRole.ForegroundRole,
    Qt.ItemDataRole.BackgroundRole,
    Qt.ItemDataRole.ToolTipRole,
]

_ISSUE_COLOR = "#8b1a1a"
_DURATION_KINDS = (ISSUE_BAD_DURATION, ISSUE_NON_INTEGRAL_DURATION)

TABLE_STYLESHEET = """
QTableView#scheduleTable { background: #ffffff; gridline-color: #e0e0e0; border: 1px solid #c8c8c8; }
QHeaderView::section { background: #f5f5f5; border: 0; border-bottom: 1px solid #c8c8c8; padding: 4px 8px; font-size: 12px; font-weight: 600; }
QTableView#scheduleTable::item:selected { background: #e8e8e8; color: #1a1a1a; }
QComboBox#scheduleCellCombo { min-height: 32px; min-width: 120px; padding: 4px 8px; border: 1px solid #c8c8c8; border-radius: 3px; background: #f5f5f5; }
QComboBox#scheduleCellCombo[active="true"] { background: #ffffff; }
QLineEdit#scheduleDurationEdit { min-height: 32px; padding: 4px 8px; border: 1px solid #c8c8c8; border-radius: 3px; background: #ffffff; font-family: Consolas, "Courier New", monospace; }
QComboBox#scheduleCellCombo[invalid="true"], QLineEdit#scheduleDurationEdit[invalid="true"] { background: #f5d6d6; border: 1px solid #b23a3a; }
"""

_DURATION_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


def format_duration_text(value: object) -> str:
    """Finite real -> shortest faithful text with a decimal point; else str()."""
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    ):
        text = f"{value:.10g}"
        if "." not in text and "e" not in text:
            text += ".0"
        return text
    return str(value)


def parse_duration_text(text: str) -> float | None:
    """Plain decimal with optional trailing 's'; None when unparsable."""
    cleaned = text.strip()
    if cleaned.endswith("s"):
        cleaned = cleaned[:-1].strip()
    if not _DURATION_RE.match(cleaned):
        return None
    value = float(cleaned)
    return value if math.isfinite(value) else None


class ScheduleTableModel(QAbstractTableModel):
    """Table view of ``ScheduleEditor.schedule`` with metadata-driven columns."""

    changed = Signal()
    duration_rejected = Signal(int)
    rest_rejected = Signal(int)

    def __init__(self, editor: ScheduleEditor, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._editor = editor
        self._trial: int | None = None
        self._metadata: LibraryMetadata | None = None
        self._issues: tuple[ScheduleIssue, ...] = ()
        self._cell_issues: dict[tuple[int, int], tuple[ScheduleIssue, ...]] = {}
        # Run markers are matched against the open trial on read, so set_trial keeps them.
        self._run_trial: int | None = None
        self._playing_step: int | None = None
        font = QFont("Consolas")
        font.setFamilies(["Consolas", "Courier New"])
        font.setStyleHint(QFont.StyleHint.Monospace)
        self._mono = font
        self.revalidate()

    # -- properties -----------------------------------------------------

    @property
    def editor(self) -> ScheduleEditor:
        return self._editor

    @property
    def metadata(self) -> LibraryMetadata | None:
        return self._metadata

    @property
    def issues(self) -> tuple[ScheduleIssue, ...]:
        """Whole-schedule issues (every trial)."""
        return self._issues

    @property
    def trial_index(self) -> int | None:
        """The targeted trial; None means no trial is open (0 rows)."""
        return self._trial

    def trial_issues(self, index: int) -> tuple[ScheduleIssue, ...]:
        return tuple(i for i in self._issues if i.trial == index + 1)

    def _steps(self) -> tuple[ScheduleStep, ...]:
        """The targeted trial's steps; () for no trial or a stale index."""
        trials = self._editor.schedule.trials
        if self._trial is None or not 0 <= self._trial < len(trials):
            return ()
        return trials[self._trial].steps

    def variable_for_column(self, column: int) -> str | None:
        if self._metadata is None:
            return None
        pos = column - FIRST_VARIABLE_COLUMN
        if 0 <= pos < len(self._metadata.variables):
            return self._metadata.variables[pos].name
        return None

    def _variable_info(self, column: int):
        if self._metadata is None:
            return None
        pos = column - FIRST_VARIABLE_COLUMN
        if 0 <= pos < len(self._metadata.variables):
            return self._metadata.variables[pos]
        return None

    # -- validation index -----------------------------------------------

    def revalidate(self) -> None:
        self._issues = validate_schedule(self._editor.schedule, self._metadata)
        columns: dict[str, int] = {}
        if self._metadata is not None:
            columns = {
                v.name: FIRST_VARIABLE_COLUMN + i
                for i, v in enumerate(self._metadata.variables)
            }
        index: dict[tuple[int, int], list[ScheduleIssue]] = {}
        for issue in self._issues:
            if issue.step is None or self._trial is None or issue.trial != self._trial + 1:
                continue
            row = issue.step - 1
            index.setdefault((row, STEP_COLUMN), []).append(issue)
            if issue.kind in _DURATION_KINDS:
                index.setdefault((row, DURATION_COLUMN), []).append(issue)
            elif issue.variable in columns:
                index.setdefault((row, columns[issue.variable]), []).append(issue)
        self._cell_issues = {k: tuple(v) for k, v in index.items()}

    def _issues_at(self, row: int, column: int) -> tuple[ScheduleIssue, ...]:
        return self._cell_issues.get((row, column), ())

    # -- run markers --------------------------------------------------------

    def set_run_markers(self, trial: int | None, playing_step: int | None) -> None:
        """Mark done/playing steps of ``trial`` (0-based); ``playing_step`` is 1-based."""
        if trial is None or playing_step is None:
            trial, playing_step = None, None
        old_trial = self._run_trial
        if (trial, playing_step) == (old_trial, self._playing_step):
            return
        self._run_trial = trial
        self._playing_step = playing_step
        rows = self.rowCount()
        if rows and self._trial is not None and self._trial in (old_trial, trial):
            self.dataChanged.emit(
                self.index(0, STEP_COLUMN), self.index(rows - 1, STEP_COLUMN), _MARKER_ROLES
            )

    def _run_marker(self, row: int) -> str | None:
        """'done', 'playing' or None (upcoming, or no markers on the open trial)."""
        if self._playing_step is None or self._trial is None or self._run_trial != self._trial:
            return None
        playing_row = self._playing_step - 1
        if row < playing_row:
            return "done"
        if row == playing_row:
            return "playing"
        return None

    # -- model API --------------------------------------------------------

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._steps())

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        extra = len(self._metadata.variables) if self._metadata is not None else 0
        return FIRST_VARIABLE_COLUMN + extra

    def headerData(  # noqa: N802
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            if section == STEP_COLUMN:
                return HEADER_STEP
            if section == DURATION_COLUMN:
                return HEADER_DURATION
            return self.variable_for_column(section)
        if role == Qt.ItemDataRole.ToolTipRole:
            if section == DURATION_COLUMN:
                return DURATION_HEADER_TOOLTIP
            info = self._variable_info(section)
            if info is not None:
                return f"<qt>{html.escape(info.name)} ({html.escape(info.unit)})</qt>"
        return None

    def _variable_state(self, row: int, column: int):
        """(kind, value) where kind is 'missing', 'none', 'ok' or 'stale'."""
        info = self._variable_info(column)
        if info is None:
            return "missing", None
        perturbations = self._steps()[row].perturbations
        if info.name not in perturbations:
            return "missing", None
        value = perturbations[info.name]
        if value is None:
            return "none", None
        if isinstance(value, str) and value in info.profiles:
            return "ok", value
        return "stale", value

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= self.rowCount():
            return None
        row, column = index.row(), index.column()
        step = self._steps()[row]
        if role == ISSUES_ROLE:
            return self._issues_at(row, column)
        if role == LOCKED_ROLE:
            return self._editor.locked
        marker = self._run_marker(row) if column == STEP_COLUMN else None
        if marker is not None:
            return self._marker_data(marker, row, role)
        if role == Qt.ItemDataRole.ToolTipRole:
            if self._editor.locked:
                return f"<qt>{LOCKED_TOOLTIP}</qt>"
            issues = self._issues_at(row, column)
            if issues:
                lines = "<br>".join(html.escape(i.format_line()) for i in issues)
                return f"<qt>{lines}</qt>"
            return None
        if column == STEP_COLUMN:
            has_issue = bool(self._issues_at(row, STEP_COLUMN))
            if role == Qt.ItemDataRole.DisplayRole:
                return f"{row + 1}{ISSUE_MARK}" if has_issue else str(row + 1)
            if role == Qt.ItemDataRole.ForegroundRole and has_issue:
                return QColor(_ISSUE_COLOR)
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return int(Qt.AlignmentFlag.AlignCenter)
            if role == Qt.ItemDataRole.FontRole:
                return self._mono
            return None
        if column == DURATION_COLUMN:
            if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
                return format_duration_text(step.duration_s)
            return None
        info = self._variable_info(column)
        if info is None:
            return None
        if role == CHOICES_ROLE:
            return (None, *info.profiles)
        kind, value = self._variable_state(row, column)
        if role == Qt.ItemDataRole.DisplayRole:
            if kind == "missing":
                return NOT_SET_TEXT
            if kind == "none":
                return NONE_TEXT
            if kind == "stale":
                return f"{value}{STALE_SUFFIX}"
            return value
        if role == Qt.ItemDataRole.EditRole:
            return value
        return None

    def _marker_data(self, marker: str, row: int, role: int):
        playing = marker == "playing"
        n = row + 1
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{PLAYING_MARK if playing else DONE_MARK}{n}"
        if role == Qt.ItemDataRole.ForegroundRole:
            return QColor(PLAYING_STEP_FG if playing else DONE_STEP_TEXT_COLOR)
        if role == Qt.ItemDataRole.BackgroundRole:
            return QColor(PLAYING_STEP_BG) if playing else None
        if role == Qt.ItemDataRole.ToolTipRole:
            if playing:
                return PLAYING_TOOLTIP.format(n=n)
            return f"<qt>{LOCKED_TOOLTIP}</qt>" if self._editor.locked else None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.FontRole:
            return self._mono
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if (
            index.column() != STEP_COLUMN
            and self._metadata is not None
            and not self._editor.locked
        ):
            base |= Qt.ItemFlag.ItemIsEditable
        return base

    def _refresh_cells(self) -> None:
        self.revalidate()
        if self.rowCount() > 0:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(self.rowCount() - 1, self.columnCount() - 1),
            )
        self.changed.emit()

    def setData(  # noqa: N802
        self, index: QModelIndex, value, role: int = Qt.ItemDataRole.EditRole
    ) -> bool:
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        row, column = index.row(), index.column()
        if row >= self.rowCount() or column == STEP_COLUMN or self._metadata is None:
            return False
        if column == DURATION_COLUMN:
            parsed = parse_duration_text(value) if isinstance(value, str) else None
            if parsed is None:
                self.duration_rejected.emit(row)
                self.dataChanged.emit(index, index)
                return False
            try:
                self._editor.set_duration(self._trial, row, parsed)
            except ScheduleLockedError:
                return False
        else:
            variable = self.variable_for_column(column)
            info = self._variable_info(column)
            if variable is None or info is None:
                return False
            if value is not None and value not in info.profiles:
                return False
            try:
                self._editor.set_profile(self._trial, row, variable, value)
            except ScheduleLockedError:
                return False
        self._refresh_cells()
        return True

    # -- metadata and lock -------------------------------------------------

    def set_metadata(
        self, metadata: LibraryMetadata | None, *, clear_schedule: bool = False
    ) -> None:
        """Re-render against new metadata; ``clear_schedule`` starts an empty schedule.

        A locked (running) schedule is never cleared.
        """
        self.beginResetModel()
        if clear_schedule and not self._editor.locked:
            self._editor.clear()
            self._trial = None
        self._metadata = metadata
        self.revalidate()
        self.endResetModel()
        self.changed.emit()

    def set_locked(self, locked: bool) -> None:
        self._editor.set_locked(locked)
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)
        self._refresh_cells()

    # -- structural operations ----------------------------------------------

    def _structural(self, call, retarget: Callable[[object], int | None] | None = None):
        """Run an editor call; only on success reset the model and revalidate.

        The optional ``retarget`` picks the new trial index from the call's
        result. It is applied between begin/endResetModel and before
        revalidation so views and ``modelReset`` slots already see the new
        target and its rows.
        """
        result = call()
        self.beginResetModel()
        if retarget is not None:
            self._trial = retarget(result)
        self.revalidate()
        self.endResetModel()
        self.changed.emit()
        return result

    def set_trial(self, index: int | None) -> None:
        """Target one trial (or none). Viewing is not editing: no ``changed``."""
        if index is not None and not 0 <= index < len(self._editor.schedule.trials):
            raise IndexError(f"trial index {index} is out of range")
        self.beginResetModel()
        self._trial = index
        self.revalidate()
        self.endResetModel()

    def add_trial(self) -> int | None:
        """Append an empty trial and target it; returns the targeted index."""
        if self._metadata is None:
            raise ValueError("a valid library is required to add a trial")
        try:
            return self._structural(self._editor.add_trial, retarget=lambda new: new)
        except ScheduleLockedError:
            return self._trial

    def duplicate_trial(self, trial: int) -> int:
        """Copy a trial after itself and target the copy."""
        try:
            return self._structural(
                lambda: self._editor.duplicate_trial(trial), retarget=lambda new: new
            )
        except ScheduleLockedError:
            return self._trial

    def delete_trial(self, trial: int) -> int | None:
        """Delete a trial; target the trial now at that position, else the last."""

        def target(_result: object) -> int | None:
            count = len(self._editor.schedule.trials)
            if trial < count:
                return trial
            return count - 1 if count else None

        try:
            self._structural(lambda: self._editor.delete_trial(trial), retarget=target)
        except ScheduleLockedError:
            return self._trial
        return self._trial

    def move_trial(self, trial: int, delta: int) -> int:
        """Swap a trial with its neighbour and target the moved trial."""
        try:
            return self._structural(
                lambda: self._editor.move_trial(trial, delta), retarget=lambda new: new
            )
        except ScheduleLockedError:
            return self._trial

    def set_rest(self, trial: int, text: str) -> bool:
        """Parse typed rest text and store it as parsed (D-24); never resets rows."""
        if self._metadata is None or self._editor.locked:
            return False
        if not 0 <= trial < len(self._editor.schedule.trials):
            return False
        parsed = parse_duration_text(text) if isinstance(text, str) else None
        if parsed is None:
            self.rest_rejected.emit(trial)
            return False
        try:
            self._editor.set_rest(trial, parsed)
        except ScheduleLockedError:
            return False
        self._refresh_cells()
        return True

    def _require_trial(self) -> int:
        if self._trial is None:
            raise ValueError("no trial is open")
        return self._trial

    def add_step(self) -> int:
        if self._metadata is None:
            raise ValueError("a valid library is required to add a step")
        trial = self._require_trial()
        metadata = self._metadata
        try:
            return self._structural(lambda: self._editor.add_step(trial, metadata))
        except ScheduleLockedError:
            return max(self.rowCount() - 1, 0)

    def delete_step(self, row: int) -> int | None:
        trial = self._require_trial()
        try:
            self._structural(lambda: self._editor.delete_step(trial, row))
        except ScheduleLockedError:
            return row
        remaining = self.rowCount()
        return min(row, remaining - 1) if remaining else None

    def duplicate_step(self, row: int) -> int:
        trial = self._require_trial()
        try:
            return self._structural(lambda: self._editor.duplicate_step(trial, row))
        except ScheduleLockedError:
            return row

    def move_step(self, row: int, delta: int) -> int:
        trial = self._require_trial()
        try:
            return self._structural(lambda: self._editor.move_step(trial, row, delta))
        except ScheduleLockedError:
            return row


class _Marker:
    """Sentinel item data for the stale / not-set marker entry."""


def _set_property(widget: QWidget, name: str, value: object) -> None:
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


class ScheduleDelegate(QStyledItemDelegate):
    """One delegate for the whole table; editors are built from model roles."""

    def __init__(self, view: QTableView) -> None:
        super().__init__(view)
        self._view = view

    def createEditor(  # noqa: N802
        self, parent: QWidget, option: QStyleOptionViewItem, index: QModelIndex
    ) -> QWidget | None:
        if index.column() == STEP_COLUMN:
            return None
        if index.column() == DURATION_COLUMN:
            edit = QLineEdit(parent)
            edit.setObjectName("scheduleDurationEdit")
            edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            edit.editingFinished.connect(lambda e=edit: self.commitData.emit(e))
            edit.installEventFilter(self)
            return edit
        combo = QComboBox(parent)
        combo.setObjectName("scheduleCellCombo")
        combo.activated.connect(lambda _i, c=combo: self.commitData.emit(c))
        combo.installEventFilter(self)
        return combo

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.FocusIn and isinstance(obj, QWidget):
            row = obj.property("step")
            if isinstance(row, int) and hasattr(self._view, "select_row"):
                if self._view.selected_row() != row:
                    self._view.select_row(row)
        return super().eventFilter(obj, event)

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        row = index.row()
        locked = bool(index.data(LOCKED_ROLE))
        issues = index.data(ISSUES_ROLE) or ()
        editable = bool(model.flags(index) & Qt.ItemFlag.ItemIsEditable)
        _set_property(editor, "step", row)
        _set_property(editor, "invalid", bool(issues))
        extra = ""
        if issues:
            extra = "<br>" + "<br>".join(html.escape(i.format_line()) for i in issues)
        if isinstance(editor, QLineEdit):
            self._set_duration_data(editor, index)
            editor.setReadOnly(not editable)
            if locked:
                tip = f"<qt>{LOCKED_TOOLTIP}</qt>"
            else:
                tip = f"<qt>{DURATION_TOOLTIP.format(n=row + 1)}{extra}</qt>"
            editor.setToolTip(tip)
            editor.setAccessibleName(DURATION_ACCESSIBLE.format(n=row + 1))
        elif isinstance(editor, QComboBox):
            variable = model.headerData(index.column(), Qt.Orientation.Horizontal) or ""
            _set_property(editor, "variable", variable)
            self._set_combo_data(editor, index)
            editor.setEnabled(editable)
            if locked:
                tip = f"<qt>{LOCKED_TOOLTIP}</qt>"
            else:
                tip = (
                    "<qt>"
                    + COMBO_TOOLTIP.format(variable=html.escape(variable), n=row + 1)
                    + extra
                    + "</qt>"
                )
            editor.setToolTip(tip)
            editor.setAccessibleName(COMBO_ACCESSIBLE.format(variable=variable, n=row + 1))

    @staticmethod
    def _set_duration_data(edit: QLineEdit, index: QModelIndex) -> None:
        stored = index.data(Qt.ItemDataRole.EditRole)
        if edit.hasFocus():
            current = parse_duration_text(edit.text())
            if current is not None and format_duration_text(current) == stored:
                return
        if edit.text() != stored:
            edit.setText(stored)

    @staticmethod
    def _set_combo_data(combo: QComboBox, index: QModelIndex) -> None:
        choices = index.data(CHOICES_ROLE) or (None,)
        value = index.data(Qt.ItemDataRole.EditRole)
        display = index.data(Qt.ItemDataRole.DisplayRole)
        entries: list[tuple[str, object]] = [
            (NONE_TEXT if c is None else c, c) for c in choices
        ]
        selected = None
        if display == NOT_SET_TEXT:
            entries.append((NOT_SET_TEXT, _Marker()))
            selected = len(entries) - 1
        elif value is not None and value not in choices:
            entries.append((f"{value}{STALE_SUFFIX}", _Marker()))
            selected = len(entries) - 1
        else:
            selected = choices.index(value)
        current = [
            (combo.itemText(i), isinstance(combo.itemData(i), _Marker))
            for i in range(combo.count())
        ]
        wanted = [(text, isinstance(data, _Marker)) for text, data in entries]
        blocked = combo.blockSignals(True)
        try:
            if current != wanted or any(
                combo.itemData(i) != entries[i][1]
                for i in range(len(entries))
                if not isinstance(entries[i][1], _Marker)
            ):
                combo.clear()
                for text, data in entries:
                    combo.addItem(text, data)
            combo.setCurrentIndex(selected)
        finally:
            combo.blockSignals(blocked)
        _set_property(combo, "active", value is not None and display != NOT_SET_TEXT)

    def setModelData(  # noqa: N802
        self, editor: QWidget, model: QAbstractTableModel, index: QModelIndex
    ) -> None:
        if isinstance(editor, QComboBox):
            data = editor.currentData()
            if isinstance(data, _Marker):
                return
            model.setData(index, data)
        elif isinstance(editor, QLineEdit):
            model.setData(index, editor.text())

    def paint(  # noqa: A003
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        if index.column() == STEP_COLUMN and index.data(Qt.ItemDataRole.BackgroundRole) is not None:
            # The selected-item stylesheet background would hide the playing cell's inverse fill.
            unselected = QStyleOptionViewItem(option)
            unselected.state &= ~QStyle.StateFlag.State_Selected
            super().paint(painter, unselected, index)
        else:
            super().paint(painter, option, index)
        if index.column() == STEP_COLUMN and option.state & QStyle.StateFlag.State_Selected:
            painter.save()
            painter.fillRect(
                option.rect.x(), option.rect.y(), 3, option.rect.height(), QColor("#1a1a1a")
            )
            painter.restore()


class ScheduleTableView(QTableView):
    """Table with always-visible persistent editors on Duration/variable cells."""

    _ROW_HEIGHT = 40
    _HEADER_HEIGHT = 32
    _STEP_WIDTH = 64
    _DURATION_WIDTH = 112
    _VARIABLE_WIDTH = 136

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scheduleTable")
        self.setStyleSheet(TABLE_STYLESHEET)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(self._ROW_HEIGHT)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        header = self.horizontalHeader()
        header.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        header.setFixedHeight(self._HEADER_HEIGHT)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self._saved: tuple[int | None, int, int] = (None, 0, 0)

    def setModel(self, model: ScheduleTableModel) -> None:  # noqa: N802
        previous = self.model()
        if isinstance(previous, ScheduleTableModel):
            previous.modelAboutToBeReset.disconnect(self._remember_state)
            previous.modelReset.disconnect(self._restore_state)
        super().setModel(model)
        if not isinstance(self.itemDelegate(), ScheduleDelegate):
            self.setItemDelegate(ScheduleDelegate(self))
        model.modelAboutToBeReset.connect(self._remember_state)
        model.modelReset.connect(self._restore_state)
        self._configure_columns()
        self._open_editors()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.model() is not None:
            self._configure_columns()

    def selected_row(self) -> int | None:
        selection = self.selectionModel()
        if selection is None:
            return None
        indexes = selection.selectedIndexes()
        return indexes[0].row() if indexes else None

    def select_row(self, row: int | None) -> None:
        if row is None:
            self.clearSelection()
            return
        self.selectRow(row)
        self.scrollTo(self.model().index(row, 0))

    def editor_at(self, row: int, column: int) -> QWidget | None:
        return self.indexWidget(self.model().index(row, column))

    def fitted_height(self, max_rows: int = 8) -> int:
        """Height that shows 1..max_rows rows exactly (T-12), plus the horizontal bar if needed."""
        rows = min(max(self.model().rowCount(), 1), max_rows)
        height = self._HEADER_HEIGHT + self._ROW_HEIGHT * rows + 2 * self.frameWidth()
        if self.horizontalHeader().length() > self.viewport().width():
            height += self.horizontalScrollBar().sizeHint().height()
        return height

    def variable_column_width(self) -> int:
        """Equal share of the remaining width, never below the 136px minimum."""
        count = self.model().columnCount() - FIRST_VARIABLE_COLUMN
        if count <= 0:
            return self._VARIABLE_WIDTH
        remaining = self.viewport().width() - self._STEP_WIDTH - self._DURATION_WIDTH
        return max(self._VARIABLE_WIDTH, remaining // count)

    def _configure_columns(self) -> None:
        self.setColumnWidth(STEP_COLUMN, self._STEP_WIDTH)
        self.setColumnWidth(DURATION_COLUMN, self._DURATION_WIDTH)
        width = self.variable_column_width()
        for column in range(FIRST_VARIABLE_COLUMN, self.model().columnCount()):
            self.setColumnWidth(column, width)

    def _open_editors(self) -> None:
        model = self.model()
        for row in range(model.rowCount()):
            for column in range(DURATION_COLUMN, model.columnCount()):
                self.openPersistentEditor(model.index(row, column))

    def _remember_state(self) -> None:
        self._saved = (
            self.selected_row(),
            self.horizontalScrollBar().value(),
            self.verticalScrollBar().value(),
        )

    def _restore_state(self) -> None:
        row, horizontal, vertical = self._saved
        self._configure_columns()
        self._open_editors()
        self.executeDelayedItemsLayout()
        self.horizontalScrollBar().setValue(horizontal)
        self.verticalScrollBar().setValue(vertical)
        count = self.model().rowCount()
        if row is not None and count:
            self.selectRow(min(row, count - 1))
        else:
            self.clearSelection()


__all__ = [
    "CHOICES_ROLE",
    "DONE_MARK",
    "DONE_STEP_TEXT_COLOR",
    "ISSUES_ROLE",
    "LOCKED_ROLE",
    "PLAYING_MARK",
    "PLAYING_STEP_BG",
    "PLAYING_STEP_FG",
    "PLAYING_TOOLTIP",
    "TABLE_STYLESHEET",
    "ScheduleDelegate",
    "ScheduleTableModel",
    "ScheduleTableView",
    "format_duration_text",
    "parse_duration_text",
]
