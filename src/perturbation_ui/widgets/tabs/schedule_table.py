"""Schedule step table: model over the Qt-free ScheduleEditor, delegate and view.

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

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont

from perturbation_ui.backend.library.models import LibraryMetadata
from perturbation_ui.backend.schedule import (
    ISSUE_BAD_DURATION,
    ISSUE_NON_INTEGRAL_DURATION,
    ScheduleEditor,
    ScheduleIssue,
    ScheduleLockedError,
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

    def __init__(self, editor: ScheduleEditor, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._editor = editor
        self._metadata: LibraryMetadata | None = None
        self._issues: tuple[ScheduleIssue, ...] = ()
        self._cell_issues: dict[tuple[int, int], tuple[ScheduleIssue, ...]] = {}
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
        return self._issues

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
            if issue.step is None:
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

    # -- model API --------------------------------------------------------

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._editor.schedule.steps)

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
        perturbations = self._editor.schedule.steps[row].perturbations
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
        step = self._editor.schedule.steps[row]
        if role == ISSUES_ROLE:
            return self._issues_at(row, column)
        if role == LOCKED_ROLE:
            return self._editor.locked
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
                self._editor.set_duration(row, parsed)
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
                self._editor.set_profile(row, variable, value)
            except ScheduleLockedError:
                return False
        self._refresh_cells()
        return True

    # -- metadata and lock -------------------------------------------------

    def set_metadata(self, metadata: LibraryMetadata | None) -> None:
        """Re-render against new metadata; never touches the schedule (D-14)."""
        self.beginResetModel()
        self._metadata = metadata
        self.revalidate()
        self.endResetModel()
        self.changed.emit()

    def set_locked(self, locked: bool) -> None:
        self._editor.set_locked(locked)
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)
        self._refresh_cells()

    # -- structural operations ----------------------------------------------

    def _structural(self, call):
        """Run an editor call; only on success reset the model and revalidate."""
        result = call()
        self.beginResetModel()
        self.revalidate()
        self.endResetModel()
        self.changed.emit()
        return result

    def add_step(self) -> int:
        if self._metadata is None:
            raise ValueError("a valid library is required to add a step")
        metadata = self._metadata
        try:
            return self._structural(lambda: self._editor.add_step(metadata))
        except ScheduleLockedError:
            return max(self.rowCount() - 1, 0)

    def delete_step(self, row: int) -> int | None:
        try:
            self._structural(lambda: self._editor.delete_step(row))
        except ScheduleLockedError:
            return row
        remaining = self.rowCount()
        return min(row, remaining - 1) if remaining else None

    def duplicate_step(self, row: int) -> int:
        try:
            return self._structural(lambda: self._editor.duplicate_step(row))
        except ScheduleLockedError:
            return row

    def move_step(self, row: int, delta: int) -> int:
        try:
            return self._structural(lambda: self._editor.move_step(row, delta))
        except ScheduleLockedError:
            return row


__all__ = [
    "CHOICES_ROLE",
    "ISSUES_ROLE",
    "LOCKED_ROLE",
    "TABLE_STYLESHEET",
    "ScheduleTableModel",
    "format_duration_text",
    "parse_duration_text",
]
