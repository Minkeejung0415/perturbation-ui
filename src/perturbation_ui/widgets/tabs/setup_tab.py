"""The Setup tab — active on launch (D-07).

Session fields (D-01) plus perturbation-library loading: the researcher picks a
library ZIP with Open Library ZIP…, then Load & Validate hands the path to the
injected `BackendInterface`. The tab never opens or parses the file itself; it
only renders the returned `LibraryLoadResult` — a VALID summary and variable
table (D-13/D-14) or the full inline INVALID issue list (D-08/D-09). Only a
genuinely unexpected exception raises a modal (D-11).

Profile IDs are always displayed from library metadata through
`format_profile_ids`; no profile set is hardcoded here (D-21).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.interface import BackendInterface

if TYPE_CHECKING:
    from perturbation_ui.backend.library.models import LibraryLoadResult, LibraryMetadata

# --- copy (02-UI-SPEC Copywriting Contract) ---------------------------------------
SESSION_TITLE = "Session"
LIBRARY_TITLE = "Perturbation Library"
STATUS_TITLE = "Library Status"
SESSION_ID_CAPTION = "Session ID"
RESEARCHER_CAPTION = "Researcher / operator"
NOTES_CAPTION = "Notes"
REQUIRED_PLACEHOLDER = "Required"
OPTIONAL_PLACEHOLDER = "Optional"
SESSION_ID_HINT = "Session ID is required before running an experiment (later)."
FILE_CAPTION = "File"
PATH_PLACEHOLDER = "No library file selected"
OPEN_LABEL = "Open Library ZIP\u2026"
LOAD_LABEL = "Load & Validate"
RELOAD_LABEL = "Reload / Validate Again"
REPLACE_LABEL = "Replace Library"
REPLACE_CONFIRM_TITLE = "Replace library?"
REPLACE_CONFIRM_BODY = "Clear the loaded library and choose a different library ZIP? Session fields are kept."
GENERATED_REPLACE_BODY = (
    "The library was saved to {name}. Replace the loaded library with it? Session fields are kept."
)
KEEP_LIBRARY_LABEL = "Keep Current Library"
DIALOG_TITLE = "Open perturbation library (.zip)"
DIALOG_FILTER = "Perturbation library (*.zip)"
EMPTY_TEXT = "No library loaded\nOpen a perturbation library .zip, then click Load & Validate."
VALIDATING_TEXT = "Extracting and validating library\u2026"
INVALID_HEADING = "Library Invalid"
NEVER_REPAIRS_TEXT = (
    "Fix the library ZIP and click Load & Validate again. "
    "The app never repairs libraries automatically."
)
VIOLATION_PREFIX = "\u2715 "
SUMMARY_SEPARATOR = " \u00b7 "
TABLE_HEADERS = ["Variable", "Unit", "Profiles", "Samples", "Source File"]
UNEXPECTED_TITLE = "Unexpected error"
UNEXPECTED_BODY = "Check the library file and try again. If the problem continues, report this error."
DISMISS_LABEL = "Dismiss"
# Phase 5 library lock (05-UI-SPEC): shared by the Setup and Generator tabs.
LIBRARY_LOCKED_TOOLTIP = "The library cannot be changed while a trial is armed or running."
SETUP_RUN_LOCKED_NOTE = "Loading or replacing the library is disabled while a trial is armed or running."
RUN_LOCKED_NOTE_STYLESHEET = (
    "QLabel#setupRunLockedNote, QLabel#generatorRunLockedNote {"
    " background: #e8e8e8; border: 1px solid #c8c8c8; border-radius: 3px;"
    " padding: 8px 16px; color: #1a1a1a;"
    "}"
)

# --- Library Status chip states and semantic fills (UI-SPEC Color) ----------------
STATUS_NOT_LOADED = "NOT LOADED"
STATUS_VALIDATING = "VALIDATING"
STATUS_VALID = "VALID"
STATUS_INVALID = "INVALID"
_CHIP_COLORS: dict[str, tuple[str, str]] = {
    STATUS_NOT_LOADED: ("#e8e8e8", "#333333"),
    STATUS_VALIDATING: ("#fff4ce", "#5c4b00"),
    STATUS_VALID: ("#d8f0d8", "#0d5c0d"),
    STATUS_INVALID: ("#f5d6d6", "#8b1a1a"),
}

_CONTENT_STYLESHEET = (
    "QGroupBox { font-size: 14px; font-weight: 600; }"
    "QGroupBox QWidget { font-size: 13px; font-weight: 400; }"
    "QLabel[fieldCaption=\"true\"] { font-size: 12px; font-weight: 600; }"
    "QHeaderView::section { font-size: 12px; font-weight: 600; }"
    "QLabel#sessionIdHint, QLabel#libraryEmptyLabel { color: #5c5c5c; }"
    "QLabel#libraryInvalidHeading { font-size: 14px; font-weight: 600; }"
    "QFrame#libraryInvalidPanel { border: 1px solid #c8c8c8; border-radius: 3px; }"
    "QLineEdit#libraryPathEdit, QLabel#violationList {"
    " font-family: Consolas, 'Courier New', monospace; font-size: 13px;"
    "}"
    + RUN_LOCKED_NOTE_STYLESHEET
)

_LOAD_BUTTON_STYLESHEET = (
    "QPushButton#loadValidateButton {"
    " background-color: #2f6fed; color: white; padding: 4px 12px;"
    " border-radius: 3px; min-height: 24px; font-weight: 600;"
    "}"
    "QPushButton#loadValidateButton:disabled {"
    " background-color: #a9bde6; color: #eeeeee;"
    "}"
)


def format_profile_ids(ids: tuple[str, ...]) -> str:
    """Render discovered profile IDs as a range (e.g. first–last) or a comma list.

    Three or more consecutive single letters in order collapse to a range;
    anything else is listed as-is so gaps stay visible to the researcher.
    """
    consecutive = (
        len(ids) >= 3
        and all(len(pid) == 1 for pid in ids)
        and all(ord(b) - ord(a) == 1 for a, b in zip(ids, ids[1:]))
    )
    if consecutive:
        return f"{ids[0]}\u2013{ids[-1]}"
    return ", ".join(ids)


def build_unexpected_error_box(parent: QWidget, exc: BaseException) -> tuple[QMessageBox, QPushButton]:
    """Construct (without exec) the D-11 critical dialog with a single Dismiss button."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(UNEXPECTED_TITLE)
    box.setText(f"{exc}\n\n{UNEXPECTED_BODY}")
    dismiss = box.addButton(DISMISS_LABEL, QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(dismiss)
    return box, dismiss


def show_unexpected_error(parent: QWidget, exc: BaseException) -> None:
    """Show the D-11 modal for a genuinely unexpected load failure."""
    box, _ = build_unexpected_error_box(parent, exc)
    box.exec()


def build_replace_confirmation(parent: QWidget) -> tuple[QMessageBox, QPushButton, QPushButton]:
    """Construct (without exec) the Replace Library confirmation; dismiss is the safe default."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(REPLACE_CONFIRM_TITLE)
    box.setText(REPLACE_CONFIRM_BODY)
    affirm = box.addButton(REPLACE_LABEL, QMessageBox.ButtonRole.AcceptRole)
    dismiss = box.addButton(KEEP_LIBRARY_LABEL, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(dismiss)
    box.setEscapeButton(dismiss)
    return box, affirm, dismiss


def confirm_replace_library(parent: QWidget) -> bool:
    """Ask before discarding the loaded library; True only if Replace Library was clicked."""
    box, affirm, _ = build_replace_confirmation(parent)
    box.exec()
    return box.clickedButton() is affirm


def build_replace_generated_confirmation(
    parent: QWidget, file_name: str
) -> tuple[QMessageBox, QPushButton, QPushButton]:
    """Construct (without exec) the confirmation for replacing a VALID library with a saved one.

    The file name is shown as plain text so a library archive name cannot inject
    rich text; dismiss is the safe default and the Escape button.
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(REPLACE_CONFIRM_TITLE)
    box.setText(GENERATED_REPLACE_BODY.format(name=file_name))
    affirm = box.addButton(REPLACE_LABEL, QMessageBox.ButtonRole.AcceptRole)
    dismiss = box.addButton(KEEP_LIBRARY_LABEL, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(dismiss)
    box.setEscapeButton(dismiss)
    return box, affirm, dismiss


def confirm_replace_generated(parent: QWidget, file_name: str) -> bool:
    """Ask before replacing the loaded library with a saved one; True only on Replace Library."""
    box, affirm, _ = build_replace_generated_confirmation(parent, file_name)
    box.exec()
    return box.clickedButton() is affirm


def _caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("fieldCaption", True)
    return label


def _group(title: str, object_name: str) -> QGroupBox:
    group = QGroupBox(title)
    group.setObjectName(object_name)
    return group


class SetupTab(QScrollArea):
    """Setup — session configuration and perturbation library loading."""

    # D-09/D-11: emitted once at the end of every load/clear attempt so dependent
    # tabs reset selections and show the empty state. Payload is a STATUS_* value
    # (VALID / INVALID / NOT LOADED), never VALIDATING.
    library_changed = Signal(str)

    def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("setupTab")
        self.backend = backend
        self._validating = False
        self._library_locked = False

        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        content.setObjectName("setupContent")
        content.setStyleSheet(_CONTENT_STYLESHEET)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(24)

        self._run_locked_note = QLabel(SETUP_RUN_LOCKED_NOTE)
        self._run_locked_note.setObjectName("setupRunLockedNote")
        self._run_locked_note.setWordWrap(True)
        self._run_locked_note.hide()
        layout.addWidget(self._run_locked_note)
        layout.addWidget(self._build_session_group())
        layout.addWidget(self._build_library_group())
        layout.addWidget(self._build_status_group())
        layout.addStretch(1)

        self.setWidget(content)
        self._unlocked_tooltips = {
            button: button.toolTip() for button in (self._open_button, self._load_button, self._replace_button)
        }

        self._set_status(STATUS_NOT_LOADED)
        self._show_region(self._empty_label)
        self._update_controls()

    # --- construction ------------------------------------------------------------

    def _build_session_group(self) -> QGroupBox:
        group = _group(SESSION_TITLE, "sessionGroup")
        form = QFormLayout(group)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(8)

        self._session_id_edit = QLineEdit()
        self._session_id_edit.setObjectName("sessionIdEdit")
        self._session_id_edit.setPlaceholderText(REQUIRED_PLACEHOLDER)

        self._session_id_hint = QLabel(SESSION_ID_HINT)
        self._session_id_hint.setObjectName("sessionIdHint")
        self._session_id_hint.setWordWrap(True)

        session_id_field = QWidget()
        session_id_layout = QVBoxLayout(session_id_field)
        session_id_layout.setContentsMargins(0, 0, 0, 0)
        session_id_layout.setSpacing(4)
        session_id_layout.addWidget(self._session_id_edit)
        session_id_layout.addWidget(self._session_id_hint)

        self._researcher_edit = QLineEdit()
        self._researcher_edit.setObjectName("researcherEdit")
        self._researcher_edit.setPlaceholderText(OPTIONAL_PLACEHOLDER)

        self._notes_edit = QTextEdit()
        self._notes_edit.setObjectName("notesEdit")
        self._notes_edit.setPlaceholderText(OPTIONAL_PLACEHOLDER)
        self._notes_edit.setAcceptRichText(False)
        self._notes_edit.setMinimumHeight(72)

        form.addRow(_caption(SESSION_ID_CAPTION), session_id_field)
        form.addRow(_caption(RESEARCHER_CAPTION), self._researcher_edit)
        form.addRow(_caption(NOTES_CAPTION), self._notes_edit)

        self._session_id_edit.textChanged.connect(self._on_session_id_changed)
        return group

    def _build_library_group(self) -> QGroupBox:
        group = _group(LIBRARY_TITLE, "libraryGroup")
        box = QVBoxLayout(group)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(8)

        path_row = QHBoxLayout()
        path_row.setSpacing(16)
        self._path_edit = QLineEdit()
        self._path_edit.setObjectName("libraryPathEdit")
        self._path_edit.setReadOnly(True)
        self._path_edit.setPlaceholderText(PATH_PLACEHOLDER)
        self._open_button = QPushButton(OPEN_LABEL)
        self._open_button.setObjectName("openLibraryButton")
        self._open_button.setMinimumHeight(32)
        path_row.addWidget(_caption(FILE_CAPTION))
        path_row.addWidget(self._path_edit, 1)
        path_row.addWidget(self._open_button)
        box.addLayout(path_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        # QPushButton treats a single "&" as a mnemonic marker and hides it.
        self._load_button = QPushButton(LOAD_LABEL.replace("&", "&&"))
        self._load_button.setObjectName("loadValidateButton")
        self._load_button.setMinimumHeight(32)
        self._load_button.setStyleSheet(_LOAD_BUTTON_STYLESHEET)
        self._replace_button = QPushButton(REPLACE_LABEL)
        self._replace_button.setObjectName("replaceLibraryButton")
        self._replace_button.setMinimumHeight(32)
        self._replace_button.setEnabled(False)
        self._replace_button.hide()
        action_row.addWidget(self._load_button)
        action_row.addWidget(self._replace_button)
        action_row.addStretch(1)
        box.addLayout(action_row)

        self._open_button.clicked.connect(self._on_open_clicked)
        self._load_button.clicked.connect(self._on_load_clicked)
        self._replace_button.clicked.connect(self._on_replace_clicked)
        return group

    def _build_status_group(self) -> QGroupBox:
        group = _group(STATUS_TITLE, "libraryStatusGroup")
        box = QVBoxLayout(group)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(8)

        chip_row = QHBoxLayout()
        self._status_chip = QLabel()
        self._status_chip.setObjectName("libraryStatusChip")
        chip_row.addWidget(self._status_chip)
        chip_row.addStretch(1)
        box.addLayout(chip_row)

        self._validating_label = QLabel(VALIDATING_TEXT)
        self._validating_label.setObjectName("libraryValidatingLabel")
        self._validating_label.hide()
        box.addWidget(self._validating_label)

        self._empty_label = QLabel(EMPTY_TEXT)
        self._empty_label.setObjectName("libraryEmptyLabel")
        self._empty_label.setWordWrap(True)
        box.addWidget(self._empty_label)

        self._invalid_panel = self._build_invalid_panel()
        box.addWidget(self._invalid_panel)

        self._summary_strip = QLabel()
        self._summary_strip.setObjectName("librarySummaryStrip")
        self._summary_strip.setTextFormat(Qt.TextFormat.PlainText)
        self._summary_strip.setWordWrap(True)
        box.addWidget(self._summary_strip)

        self._variable_table = QTableWidget(0, len(TABLE_HEADERS))
        self._variable_table.setObjectName("variableTable")
        self._variable_table.setHorizontalHeaderLabels(TABLE_HEADERS)
        self._variable_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._variable_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._variable_table.horizontalHeader().setStretchLastSection(True)
        self._variable_table.verticalHeader().setVisible(False)
        self._variable_table.setMinimumHeight(200)
        box.addWidget(self._variable_table)

        return group

    def _build_invalid_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("libraryInvalidPanel")
        box = QVBoxLayout(panel)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(8)

        heading = QLabel(INVALID_HEADING)
        heading.setObjectName("libraryInvalidHeading")
        self._issue_count_label = QLabel()
        self._issue_count_label.setObjectName("libraryIssueCount")

        # Issue text comes from archive-controlled names, so it is rendered as
        # plain text only — never interpreted as rich text or links.
        self._violation_list = QLabel()
        self._violation_list.setObjectName("violationList")
        self._violation_list.setTextFormat(Qt.TextFormat.PlainText)
        self._violation_list.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._violation_list.setWordWrap(True)

        helper = QLabel(NEVER_REPAIRS_TEXT)
        helper.setObjectName("libraryNeverRepairsHelper")
        helper.setWordWrap(True)

        box.addWidget(heading)
        box.addWidget(self._issue_count_label)
        box.addWidget(self._violation_list)
        box.addWidget(helper)
        return panel

    @property
    def status(self) -> str:
        """Current Library Status chip value (read-only)."""
        return self._status

    # --- state rendering ---------------------------------------------------------

    def _set_status(self, status: str) -> None:
        self._status = status
        background, text = _CHIP_COLORS[status]
        self._status_chip.setText(status)
        self._status_chip.setStyleSheet(
            "QLabel#libraryStatusChip {"
            f" background-color: {background}; color: {text};"
            " border: 1px solid palette(mid); border-radius: 3px;"
            " padding: 4px 8px; min-height: 16px;"
            " font-size: 16px; font-weight: 600;"
            "}"
        )

    def _show_region(self, region: QWidget | None) -> None:
        """Show exactly one result region (or none); regions are mutually exclusive."""
        self._empty_label.setVisible(region is self._empty_label)
        self._invalid_panel.setVisible(region is self._invalid_panel)
        show_valid = region is self._variable_table
        self._summary_strip.setVisible(show_valid)
        self._variable_table.setVisible(show_valid)

    def _update_controls(self) -> None:
        # Open stays disabled while VALID so the path field can never disagree
        # with the displayed results; switching libraries goes through Replace.
        valid = self._status == STATUS_VALID
        idle = not self._validating
        unlocked = not self._library_locked
        self._open_button.setEnabled(idle and not valid and unlocked)
        self._load_button.setText((RELOAD_LABEL if valid else LOAD_LABEL).replace("&", "&&"))
        self._load_button.setEnabled(bool(self._path_edit.text()) and idle and unlocked)
        self._replace_button.setVisible(valid)
        self._replace_button.setEnabled(valid and idle and unlocked)
        for button, tooltip in self._unlocked_tooltips.items():
            button.setToolTip(LIBRARY_LOCKED_TOOLTIP if self._library_locked else tooltip)

    def set_library_locked(self, locked: bool) -> None:
        """Disable every library-changing control while a trial is armed or running (D-24)."""
        self._library_locked = locked
        self._run_locked_note.setVisible(locked)
        self._update_controls()

    def _render_valid(self, metadata: LibraryMetadata) -> None:
        self._summary_strip.setText(
            SUMMARY_SEPARATOR.join(
                [
                    "Library: Valid",
                    f"Variables: {len(metadata.variables)}",
                    f"Profiles: {format_profile_ids(metadata.profiles)}",
                    f"Sample rate: {metadata.sample_rate_hz:g} Hz",
                    f"Duration: {metadata.duration_s:g} s",
                    f"Samples: {metadata.sample_count}",
                ]
            )
        )
        table = self._variable_table
        table.setRowCount(len(metadata.variables))
        for row, var in enumerate(metadata.variables):
            cells = [var.name, var.unit, format_profile_ids(var.profiles), str(var.sample_count), var.file]
            for column, text in enumerate(cells):
                table.setItem(row, column, QTableWidgetItem(text))
        self._set_status(STATUS_VALID)
        self._show_region(table)

    def _render_invalid(self, result: LibraryLoadResult) -> None:
        count = len(result.issues)
        self._issue_count_label.setText("1 issue found:" if count == 1 else f"{count} issues found:")
        self._violation_list.setText("\n".join(VIOLATION_PREFIX + i.format_line() for i in result.issues))
        self._variable_table.setRowCount(0)
        self._set_status(STATUS_INVALID)
        self._show_region(self._invalid_panel)

    # --- handlers ----------------------------------------------------------------

    def _on_session_id_changed(self, text: str) -> None:
        self._session_id_hint.setVisible(not text)

    def _on_open_clicked(self) -> None:
        if self._library_locked:
            return
        path, _ = QFileDialog.getOpenFileName(self, DIALOG_TITLE, "", DIALOG_FILTER)
        if path:
            self._path_edit.setText(path)
        self._update_controls()

    def _on_load_clicked(self) -> None:
        if self._library_locked:
            return
        path = self._path_edit.text()
        if not path or self._validating:
            return

        self._validating = True
        self._set_status(STATUS_VALIDATING)
        self._show_region(None)
        self._validating_label.show()
        self._update_controls()
        QApplication.processEvents()

        try:
            result = self.backend.load_library(path)
        except Exception as exc:
            self._variable_table.setRowCount(0)
            self._set_status(STATUS_INVALID)
            self._show_region(None)
            self._finish_validating()
            self.library_changed.emit(self._status)
            show_unexpected_error(self, exc)
            return

        if result.ok and result.metadata is not None:
            self._render_valid(result.metadata)
        else:
            self._render_invalid(result)
        self._finish_validating()
        self.library_changed.emit(self._status)

    def load_path(self, path: str) -> None:
        """Load a library archive programmatically, exactly as Load & Validate would."""
        if self._library_locked:
            return
        self._path_edit.setText(path)
        self._update_controls()
        self._on_load_clicked()

    def show_working_library(self, metadata, path: str | None, dirty: bool) -> None:
        """Render session changes; the source archive is untouched."""
        self._path_edit.setText(path or "")
        self._render_valid(metadata)
        if dirty or not path:
            self._summary_strip.setText(self._summary_strip.text() + " · Unsaved changes (session only)")
        self._update_controls()

    def show_empty_library(self) -> None:
        self._path_edit.clear()
        self._variable_table.setRowCount(0)
        self._summary_strip.clear()
        self._set_status(STATUS_NOT_LOADED)
        self._show_region(self._empty_label)
        self._update_controls()

    def load_path_replacing(self, path: str) -> bool:
        """Load `path`, asking first when a VALID library would be replaced.

        Returns False when a load is already in progress or the researcher keeps
        the current library; True once the load was attempted.
        """
        if self._library_locked or self._validating:
            return False
        if self._status == STATUS_VALID and not confirm_replace_generated(self, Path(path).name):
            return False
        self.load_path(path)
        return True

    def _on_replace_clicked(self) -> None:
        if self._library_locked or self._validating or self._status != STATUS_VALID:
            return
        if not confirm_replace_library(self):
            return

        self.backend.clear_library()
        self._path_edit.clear()
        self._variable_table.setRowCount(0)
        self._summary_strip.clear()
        self._set_status(STATUS_NOT_LOADED)
        self._show_region(self._empty_label)
        self._update_controls()
        self.library_changed.emit(self._status)
        self._on_open_clicked()

    def _finish_validating(self) -> None:
        self._validating = False
        self._validating_label.hide()
        self._update_controls()
