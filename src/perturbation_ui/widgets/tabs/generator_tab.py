"""The Generator tab: build a perturbation library from typed parameters.

A researcher defines variables, chooses one sample rate and duration, generates
waveforms from typed parameters, previews each and keeps it as the variable's
next profile letter. The tab edits an in-memory draft (`DraftLibrary`) and
publishes session changes through the main window; validation and all signal
synthesis live in the Qt-free `backend.generator` package, so the tab only
collects text and renders the issues it gets back (D-05, D-21). Nothing is
clipped, snapped or rounded: a problem is listed and nothing is added.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QModelIndex, QRect, QSize, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedLayout,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.generator import draft as draft_model
from perturbation_ui.backend.generator import signals, validation
from perturbation_ui.backend.generator.draft import DraftLibrary, DraftProfile, DraftVariable
from perturbation_ui.backend.generator.validation import GeneratorIssue, format_number
from perturbation_ui.backend.generator.writer import (
    LibraryWriteError,
    ensure_zip_suffix,
    open_for_extend,
    write_library_zip,
)
from perturbation_ui.backend.preview import format_duration, format_rate
from perturbation_ui.widgets.tabs.detail_panel import DetailPanel
from perturbation_ui.widgets.tabs.generator_form import SignalForm
from perturbation_ui.widgets.tabs.schedule_feedback import ISSUE_PREFIX, format_issue_count
from perturbation_ui.widgets.tabs.setup_tab import (
    LIBRARY_LOCKED_TOOLTIP,
    RUN_LOCKED_NOTE_STYLESHEET,
    format_profile_ids,
)

# --- copy (03.2-UI-SPEC Copywriting Contract) --------------------------------------
GENERATE_TEXT = "Generate"
SAVE_LOAD_LABEL = "Save & Load"
ADD_VARIABLE_TEXT = "Add Variable"
SETTINGS_TITLE = "Library Settings"
VARIABLES_TITLE = "Variables"
PROFILES_TITLE = "Profiles"
SIGNAL_TITLE = "Signal"
PREVIEW_TITLE = "Preview"
SAMPLE_RATE_CAPTION = "Sample rate (Hz)"
DURATION_CAPTION = "Duration (s)"
SOURCE_NEW = "New library (not saved yet)"
SOURCE_SAVED = "Saved as {name}"
SOURCE_EXTENDING = "Extending {name}"
SOURCE_DIRTY_SUFFIX = " · unsaved changes"
SETTINGS_LOCKED_NOTE = "Delete all profiles to change the sample rate or duration."
OPEN_DIALOG_TITLE = "Open perturbation library to extend (.zip)"
LIBRARY_NOT_OPENED = "Library Not Opened"
OPEN_NEXT_TEXT = "Only a valid library can be extended. Fix the library ZIP or choose another one."
TABLE_HEADERS = ["Variable", "Unit", "Min", "Max", "Profiles"]
EMPTY_CELL = "—"
NAME_CAPTION = "Name"
UNIT_CAPTION = "Unit"
MIN_CAPTION = "Min (optional)"
MAX_CAPTION = "Max (optional)"
NAME_PLACEHOLDER = "e.g. force_x"
UNIT_PLACEHOLDER = "e.g. N"
LIMIT_PLACEHOLDER = "No limit"
NAME_HINT = (
    "Letters, digits and _ only; must not start with a digit. "
    "Each variable becomes {name}.csv in the library."
)
NO_VARIABLES_HEADING = "No variables yet"
NO_VARIABLES_BODY = "Add a variable below. Each variable becomes one CSV file in the library."
NO_PROFILES_BODY = "No profiles yet. Choose a signal type, set its parameters and click Generate."
NO_VARIABLE_SELECTED_BODY = "Select a variable to see its profiles."
PREVIEW_EMPTY_HEADING = "Nothing to preview"
PREVIEW_EMPTY_BODY = "Generate a signal or select a profile to preview it."
TARGET_NONE = "Target: none — add or select a variable"
TARGET_FULL = "Target: {variable} · all 26 letters used"
GENERATE_TOOLTIP_NO_VARIABLE = "Add or select a variable first"
GENERATE_TOOLTIP = "Generate this signal and add it to {variable} as profile {letter}"
SAVE_LOAD_TOOLTIP = "Save the draft as a library ZIP, then load it in the app"
ADD_VARIABLE_TOOLTIP = "Add a variable with this name, unit and optional limits"
SIGNAL_NOT_GENERATED = "Signal Not Generated"
VARIABLE_NOT_ADDED = "Variable Not Added"
LIBRARY_NOT_SAVED = "Library Not Saved"
NEXT_GENERATE = (
    "Change the marked values and click Generate again. "
    "Nothing is clipped, snapped or rounded automatically."
)
NEXT_ADD_VARIABLE = "Change the marked values and click Add Variable again."
NEXT_SAVE = "Fix the listed problems and click Save & Load again."
RATE_HINT = "Enter the sample rate as a number of hertz, for example 1000."
DURATION_HINT = "Enter the duration as a number of seconds, for example 2.0."
STATUS_ADDED = "Added {variable} profile {letter} · {description}"
STATUS_SAVED = "Saved to {path}"
STATUS_SAVED_LOADED = "Saved to {path} and loaded"
STATUS_SAVED_NOT_LOADED = "Saved to {path} (not loaded)"
STATUS_SAVED_LOAD_FAILED = "Saved to {path}, but loading failed. See the Setup tab."
SAVE_DIALOG_TITLE = "Save perturbation library (.zip)"
DIALOG_FILTER = "Perturbation library (*.zip)"
DEFAULT_SAVE_NAME = "generated_library.zip"
OVERWRITE_TITLE = "Overwrite file?"
OVERWRITE_BODY = "{name} already exists. Overwrite it?"
OVERWRITE_TEXT = "Overwrite"
OVERWRITE_CANCEL_TEXT = "Cancel"
GENERATOR_RUN_LOCKED_NOTE = "The library cannot be edited while a trial is armed or running."

# Outcome of handing a saved library to the Setup tab (reported back by the main window).
LOAD_OUTCOME_LOADED = "loaded"
LOAD_OUTCOME_DECLINED = "declined"
LOAD_OUTCOME_FAILED = "failed"

# --- field names carried by GeneratorIssue.field -----------------------------------
_SETTINGS_FIELDS = {"sample_rate": "sampleRateEdit", "duration": "durationEdit"}
_ADD_FORM_FIELDS = {
    "name": "variableNameEdit",
    "unit": "variableUnitEdit",
    "min": "variableMinEdit",
    "max": "variableMaxEdit",
}

_PROFILE_ROLE = Qt.ItemDataRole.UserRole
_MIN_TABLE_ROWS = 3
_MAX_TABLE_ROWS = 6
_ROW_HEIGHT = 32

# UI-SPEC "Stylesheet" block.
_TAB_STYLESHEET = """
QPushButton#generateButton { background: #2f6fed; color: #ffffff; border: 1px solid #2f6fed; border-radius: 3px; }
QPushButton#generateButton:disabled { background: #e8e8e8; color: #8a8a8a; border: 1px solid #c8c8c8; }
QPushButton#generateButton, QPushButton#saveLoadButton, QPushButton#newLibraryButton, QPushButton#openExtendButton, QPushButton#addVariableButton, QPushButton#updateVariableButton, QPushButton#deleteVariableButton, QPushButton#deleteProfileButton { min-height: 32px; padding: 4px 12px; font-size: 12px; font-weight: 600; }
QGroupBox { font-size: 14px; font-weight: 600; }
QWidget#generatorContent { font-size: 13px; font-weight: 400; }
QGroupBox QWidget { font-size: 13px; font-weight: 400; }
QLabel[fieldCaption="true"] { font-size: 12px; font-weight: 600; }
QLineEdit#sampleRateEdit, QLineEdit#durationEdit, QLineEdit#variableMinEdit, QLineEdit#variableMaxEdit, QLineEdit#paramEdit { min-height: 32px; padding: 4px 8px; border: 1px solid #c8c8c8; border-radius: 3px; background: #ffffff; font-family: Consolas, "Courier New", monospace; }
QLineEdit#variableNameEdit, QLineEdit#variableUnitEdit { min-height: 32px; padding: 4px 8px; border: 1px solid #c8c8c8; border-radius: 3px; background: #ffffff; }
QLineEdit#sampleRateEdit[readOnly="true"], QLineEdit#durationEdit[readOnly="true"] { background: #f5f5f5; }
QLineEdit[invalid="true"] { background: #f5d6d6; border: 1px solid #b23a3a; }
QComboBox#signalTypeCombo, QComboBox#amplitudeModeCombo { min-height: 32px; padding: 4px 8px; border: 1px solid #c8c8c8; border-radius: 3px; background: #ffffff; }
QTableWidget#generatorVariableTable { background: #ffffff; gridline-color: #e0e0e0; border: 1px solid #c8c8c8; }
QTableWidget#generatorVariableTable::item:selected { background: #e8e8e8; color: #1a1a1a; }
QHeaderView::section { background: #f5f5f5; border: 0; border-bottom: 1px solid #c8c8c8; padding: 4px 8px; font-size: 12px; font-weight: 600; }
QListWidget#generatorProfileList { background: #ffffff; border: 1px solid #c8c8c8; font-family: Consolas, "Courier New", monospace; }
QListWidget#generatorProfileList::item { min-height: 32px; padding: 0 8px; border-left: 3px solid transparent; }
QListWidget#generatorProfileList::item:selected { background: #e8e8e8; color: #1a1a1a; border-left: 3px solid #1a1a1a; }
QLabel#generatorSettingsNote, QLabel#generatorSettingsHint, QLabel#variableNameHint, QLabel#generatorNoVariablesBody, QLabel#generatorNoProfilesLabel, QLabel#generatorTimingLabel, QLabel#signalHint, QLabel#generatorPreviewEmptyBody, QLabel#generatorSummaryLabel { color: #5c5c5c; }
QLabel#generatorSettingsIssues { color: #8b1a1a; font-family: Consolas, "Courier New", monospace; }
QLabel#generatorNoVariablesHeading, QLabel#generatorPreviewEmptyHeading, QLabel#generatorIssueHeading { font-size: 14px; font-weight: 600; }
QFrame#generatorIssuePanel { background: #ffffff; border: 1px solid #c8c8c8; border-radius: 3px; }
QLabel#generatorIssueList, QLabel#sampleCountLabel { font-family: Consolas, "Courier New", monospace; }
"""


# --- lossless settings text --------------------------------------------------------


def format_rate_setting(value: float) -> str:
    """Sample rate text that parses back to exactly ``value`` ("1000", "1234.5678")."""
    text = repr(float(value))
    return text[:-2] if text.endswith(".0") else text


def format_duration_setting(value: float) -> str:
    """Duration text that parses back to exactly ``value`` ("2.0", "1.953125")."""
    return repr(float(value))


def build_overwrite_confirmation(
    parent: QWidget, file_name: str
) -> tuple[QMessageBox, QPushButton, QPushButton]:
    """Construct (without exec) the overwrite confirmation; Cancel is the safe default.

    Shown only when ``.zip`` was appended to a name whose ``.zip`` file already
    exists, a case the native save dialog cannot warn about (D-03).
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(OVERWRITE_TITLE)
    box.setText(OVERWRITE_BODY.format(name=file_name))
    affirm = box.addButton(OVERWRITE_TEXT, QMessageBox.ButtonRole.AcceptRole)
    dismiss = box.addButton(OVERWRITE_CANCEL_TEXT, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(dismiss)
    box.setEscapeButton(dismiss)
    return box, affirm, dismiss


def confirm_overwrite(parent: QWidget, file_name: str) -> bool:
    """Ask before overwriting an existing file; True only on Overwrite."""
    box, affirm, _ = build_overwrite_confirmation(parent, file_name)
    box.exec()
    return box.clickedButton() is affirm


def _confirmation(parent: QWidget, title: str, body: str, accept: str, keep: str) -> tuple[QMessageBox, QPushButton, QPushButton]:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(title)
    box.setText(body)
    affirm = box.addButton(accept, QMessageBox.ButtonRole.AcceptRole)
    dismiss = box.addButton(keep, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(dismiss)
    box.setEscapeButton(dismiss)
    return box, affirm, dismiss


def build_delete_profile_confirmation(parent: QWidget, letter: str, variable: str, description: str, from_file: bool) -> tuple[QMessageBox, QPushButton, QPushButton]:
    body = f"Profile {letter} of {variable} ({description}) will be removed from the draft. This cannot be undone."
    if from_file:
        body += " The original file is not changed unless you save over it."
    return _confirmation(parent, f"Delete profile {letter}?", body, "Delete Profile", "Keep Profile")


def confirm_delete_profile(parent: QWidget, letter: str, variable: str, description: str, from_file: bool) -> bool:
    box, affirm, _ = build_delete_profile_confirmation(parent, letter, variable, description, from_file)
    box.exec()
    return box.clickedButton() is affirm


def build_delete_variable_confirmation(parent: QWidget, name: str, profile_count: int) -> tuple[QMessageBox, QPushButton, QPushButton]:
    noun = "profile" if profile_count == 1 else "profiles"
    return _confirmation(parent, f"Delete variable {name}?", f"{name} and its {profile_count} {noun} will be removed from the draft. This cannot be undone.", "Delete Variable", "Keep Variable")


def confirm_delete_variable(parent: QWidget, name: str, profile_count: int) -> bool:
    box, affirm, _ = build_delete_variable_confirmation(parent, name, profile_count)
    box.exec()
    return box.clickedButton() is affirm


def build_discard_draft_confirmation(parent: QWidget, variable_count: int, profile_count: int) -> tuple[QMessageBox, QPushButton, QPushButton]:
    body = f"The current draft has unsaved changes ({variable_count} variables, {profile_count} profiles). Discard them and continue?"
    return _confirmation(parent, "Discard draft?", body, "Discard Draft", "Keep Draft")


def confirm_discard_draft(parent: QWidget, variable_count: int, profile_count: int) -> bool:
    box, affirm, _ = build_discard_draft_confirmation(parent, variable_count, profile_count)
    box.exec()
    return box.clickedButton() is affirm


# --- small widget helpers ----------------------------------------------------------


def _plain_label(text: str, name: str, *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    return label


def _caption(text: str, buddy: QWidget) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setProperty("fieldCaption", True)
    label.setBuddy(buddy)
    return label


def _make_button(name: str, text: str, tooltip: str = "") -> QPushButton:
    button = QPushButton(text.replace("&", "&&"))
    button.setObjectName(name)
    button.setAutoDefault(False)
    button.setDefault(False)
    if tooltip:
        button.setToolTip(tooltip)
    return button


def _group(title: str, name: str) -> QGroupBox:
    group = QGroupBox(title)
    group.setObjectName(name)
    return group


def _make_edit(name: str, placeholder: str = "", width: int | None = None) -> QLineEdit:
    edit = QLineEdit()
    edit.setObjectName(name)
    edit.setProperty("invalid", False)
    if placeholder:
        edit.setPlaceholderText(placeholder)
    if width is not None:
        edit.setFixedWidth(width)
    return edit


def _set_invalid(edit: QLineEdit, invalid: bool) -> None:
    if bool(edit.property("invalid")) != invalid:
        edit.setProperty("invalid", invalid)
        edit.style().unpolish(edit)
        edit.style().polish(edit)


def _centered_row(label: QLabel) -> QHBoxLayout:
    # Center via side stretches rather than an alignment flag: an aligned item
    # gets its minimumSizeHint height, which clips word-wrapped text.
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(label, 100)
    row.addStretch(1)
    return row


def _message_page(name: str, heading: QLabel, body: QLabel, height: int) -> QWidget:
    page = QWidget()
    page.setObjectName(name)
    page.setFixedHeight(height)
    layout = QVBoxLayout(page)
    layout.setSpacing(8)
    layout.addStretch(1)
    heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(heading)
    body.setMaximumWidth(420)
    body.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addLayout(_centered_row(body))
    layout.addStretch(1)
    return page


class _SelectionMarkerDelegate(QStyledItemDelegate):
    """Draws the 3px neutral left marker on the selected row's Variable cell."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().paint(painter, option, index)
        if option.state & QStyle.StateFlag.State_Selected:
            rect = option.rect
            painter.save()
            painter.fillRect(QRect(rect.left(), rect.top(), 3, rect.height()), QColor("#1a1a1a"))
            painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        return QSize(size.width(), _ROW_HEIGHT)


class GeneratorIssuePanel(QFrame):
    """Complete, scrollable issue list whose heading names the failed action."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("generatorIssuePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(4)

        self._heading = _plain_label("", "generatorIssueHeading")
        self._count = _plain_label("", "generatorIssueCount")
        self._list = _plain_label("", "generatorIssueList", wrap=True)
        self._list.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._next = _plain_label("", "generatorIssueNext", wrap=True)

        scroll = QScrollArea()
        scroll.setObjectName("generatorIssueScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMinimumHeight(72)
        scroll.setMaximumHeight(160)
        scroll.setWidget(self._list)

        layout.addWidget(self._heading)
        layout.addWidget(self._count)
        layout.addWidget(scroll)
        layout.addWidget(self._next)
        self.setVisible(False)

    def set_issues(self, heading: str, lines: Sequence[str], next_text: str) -> None:
        self._heading.setText(heading)
        self._count.setText(format_issue_count(len(lines)))
        self._list.setText("\n".join(ISSUE_PREFIX + line for line in lines))
        self._next.setText(next_text)
        self.setVisible(bool(lines))

    def issue_text(self) -> str:
        return self._list.text()


class GeneratorTab(QScrollArea):
    """Generator: define variables, generate and preview profiles, build a library draft."""

    library_saved = Signal(str)
    working_library_changed = Signal(object, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("generatorTab")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(_TAB_STYLESHEET + RUN_LOCKED_NOTE_STYLESHEET)

        self._draft: DraftLibrary = draft_model.new_draft()
        self._last_save_path: str | None = None
        self._saved_name: str | None = None
        self._written_timing: tuple[float, float] | None = None
        self._pending_variable: str | None = None
        self._pending_letter: str | None = None
        self._previous_selection: tuple[str | None, str | None] = (None, None)
        self._busy = False
        self._dirty = False
        self._creating_variable = False
        self._library_locked = False
        self._unlocked_tooltips: dict[QWidget, str] = {}

        content = QWidget()
        content.setObjectName("generatorContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(self._build_settings_group())
        layout.addWidget(self._build_splitter(), 1)
        self._run_locked_note = _plain_label(GENERATOR_RUN_LOCKED_NOTE, "generatorRunLockedNote", wrap=True)
        self._run_locked_note.hide()
        layout.addWidget(self._run_locked_note)
        layout.addWidget(self._build_footer())
        self.setWidget(content)

        # Every control whose handler can change the draft and so publish it (D-24).
        self._library_lock_widgets: tuple[QWidget, ...] = (
            self._new_button,
            self._extend_button,
            self._rate_edit,
            self._duration_edit,
            self._name_edit,
            self._unit_edit,
            self._min_edit,
            self._max_edit,
            self._add_variable_button,
            self._update_variable_button,
            self._delete_variable_button,
            self._delete_profile_button,
            self._generate_button,
            self._save_load_button,
        )

        self._refresh_views()

    # --- construction --------------------------------------------------------------

    def _build_settings_group(self) -> QGroupBox:
        group = _group(SETTINGS_TITLE, "generatorSettingsGroup")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        source_row = QHBoxLayout()
        source_row.setSpacing(8)
        self._source_label = _plain_label(SOURCE_NEW, "generatorSourceLabel")
        self._new_button = _make_button("newLibraryButton", "New Library", "Start an empty library draft (1000 Hz, 2.0 s, no variables)")
        self._extend_button = _make_button("openExtendButton", "Open Library ZIP to Extend…", "Open a valid library ZIP and add new profiles to it. The original file is not changed unless you save over it.")
        self._new_button.clicked.connect(self._on_new_library_clicked)
        self._extend_button.clicked.connect(self._on_open_extend_clicked)
        source_row.addWidget(self._new_button)
        source_row.addWidget(self._extend_button)
        source_row.addWidget(self._source_label)
        source_row.addStretch(1)
        layout.addLayout(source_row)

        edit_row = QHBoxLayout()
        edit_row.setSpacing(8)
        self._rate_edit = _make_edit("sampleRateEdit", width=120)
        self._duration_edit = _make_edit("durationEdit", width=120)
        self._count_label = _plain_label("", "sampleCountLabel")
        edit_row.addWidget(_caption(SAMPLE_RATE_CAPTION, self._rate_edit))
        edit_row.addWidget(self._rate_edit)
        edit_row.addSpacing(8)
        edit_row.addWidget(_caption(DURATION_CAPTION, self._duration_edit))
        edit_row.addWidget(self._duration_edit)
        edit_row.addSpacing(8)
        edit_row.addWidget(self._count_label)
        edit_row.addStretch(1)
        layout.addLayout(edit_row)

        self._settings_note = _plain_label("", "generatorSettingsNote", wrap=True)
        self._settings_issues = _plain_label("", "generatorSettingsIssues", wrap=True)
        self._settings_hint = _plain_label("", "generatorSettingsHint", wrap=True)
        for label in (self._settings_note, self._settings_issues, self._settings_hint):
            label.hide()
            layout.addWidget(label)

        self._rate_edit.textChanged.connect(self._on_settings_text_changed)
        self._duration_edit.textChanged.connect(self._on_settings_text_changed)
        self._rate_edit.editingFinished.connect(lambda: self._on_settings_committed("sample_rate"))
        self._duration_edit.editingFinished.connect(lambda: self._on_settings_committed("duration"))
        return group

    def _build_splitter(self) -> QSplitter:
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("generatorSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(8)
        left = self._build_left_column()
        right = self._build_right_column()
        left.setMinimumWidth(360)
        right.setMinimumWidth(480)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([480, 720])
        return splitter

    def _build_left_column(self) -> QWidget:
        column = QWidget()
        column.setObjectName("generatorLeftColumn")
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addWidget(self._build_variables_group())
        layout.addWidget(self._build_profiles_group())
        layout.addStretch(1)
        return column

    def _build_variables_group(self) -> QGroupBox:
        group = _group(VARIABLES_TITLE, "generatorVariablesGroup")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        stack_host = QWidget()
        self._variable_stack = QStackedLayout(stack_host)
        self._variable_stack.setObjectName("generatorVariableStack")
        self._variable_stack.setContentsMargins(0, 0, 0, 0)

        self._no_variables_page = _message_page(
            "generatorNoVariablesPage",
            _plain_label(NO_VARIABLES_HEADING, "generatorNoVariablesHeading"),
            _plain_label(NO_VARIABLES_BODY, "generatorNoVariablesBody", wrap=True),
            96,
        )
        self._variable_table = self._build_variable_table()
        self._variable_stack.addWidget(self._no_variables_page)
        self._variable_stack.addWidget(self._variable_table)
        layout.addWidget(stack_host)

        self._name_edit = _make_edit("variableNameEdit", NAME_PLACEHOLDER)
        self._name_edit.textEdited.connect(self._on_variable_name_edited)
        self._name_edit.setMinimumWidth(160)
        self._unit_edit = _make_edit("variableUnitEdit", UNIT_PLACEHOLDER, 96)
        self._min_edit = _make_edit("variableMinEdit", LIMIT_PLACEHOLDER, 120)
        self._max_edit = _make_edit("variableMaxEdit", LIMIT_PLACEHOLDER, 120)
        form = QGridLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.addWidget(_caption(NAME_CAPTION, self._name_edit), 0, 0)
        form.addWidget(_caption(UNIT_CAPTION, self._unit_edit), 0, 1)
        form.addWidget(self._name_edit, 1, 0)
        form.addWidget(self._unit_edit, 1, 1)
        form.addWidget(_caption(MIN_CAPTION, self._min_edit), 2, 0)
        form.addWidget(_caption(MAX_CAPTION, self._max_edit), 2, 1)
        form.addWidget(self._min_edit, 3, 0, Qt.AlignmentFlag.AlignLeft)
        form.addWidget(self._max_edit, 3, 1)
        form.setColumnStretch(0, 1)
        layout.addLayout(form)

        layout.addWidget(_plain_label(NAME_HINT, "variableNameHint", wrap=True))

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self._add_variable_button = _make_button(
            "addVariableButton", ADD_VARIABLE_TEXT, ADD_VARIABLE_TOOLTIP
        )
        self._add_variable_button.clicked.connect(self._on_add_variable_clicked)
        buttons.addWidget(self._add_variable_button)
        self._update_variable_button = _make_button(
            "updateVariableButton", "Update Variable", "Apply unit and limits to the selected variable"
        )
        self._update_variable_button.clicked.connect(self._on_update_variable_clicked)
        buttons.addWidget(self._update_variable_button)
        self._delete_variable_button = _make_button("deleteVariableButton", "Delete Variable", "Remove the selected variable and all its profiles from the draft")
        self._delete_variable_button.clicked.connect(self._on_delete_variable_clicked)
        buttons.addWidget(self._delete_variable_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return group

    def _build_variable_table(self) -> QTableWidget:
        table = QTableWidget(0, len(TABLE_HEADERS))
        table.setObjectName("generatorVariableTable")
        table.setHorizontalHeaderLabels(TABLE_HEADERS)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        table.horizontalHeader().setFixedHeight(_ROW_HEIGHT)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 64), (2, 80), (3, 80), (4, 96)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(column, width)
        header.setMinimumSectionSize(64)
        table.setItemDelegateForColumn(0, _SelectionMarkerDelegate(table))
        table.itemSelectionChanged.connect(self._on_variable_selected)
        return table

    def _build_profiles_group(self) -> QGroupBox:
        group = _group(PROFILES_TITLE, "generatorProfilesGroup")
        self._profiles_group = group
        layout = QVBoxLayout(group)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        stack_host = QWidget()
        self._profile_stack = QStackedLayout(stack_host)
        self._profile_stack.setObjectName("generatorProfileStack")
        self._profile_stack.setContentsMargins(0, 0, 0, 0)
        self._no_profiles_label = _plain_label(
            NO_VARIABLE_SELECTED_BODY, "generatorNoProfilesLabel", wrap=True
        )
        self._profile_list = QListWidget()
        self._profile_list.setObjectName("generatorProfileList")
        self._profile_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._profile_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._profile_list.setMinimumHeight(4 * _ROW_HEIGHT + 2)
        self._profile_list.setMaximumHeight(8 * _ROW_HEIGHT + 2)
        self._profile_list.itemSelectionChanged.connect(self._on_profile_selected)
        self._profile_stack.addWidget(self._no_profiles_label)
        self._profile_stack.addWidget(self._profile_list)
        layout.addWidget(stack_host)
        self._delete_profile_button = _make_button("deleteProfileButton", "Delete Profile", "Remove the selected profile from the draft")
        self._delete_profile_button.clicked.connect(self._on_delete_profile_clicked)
        layout.addWidget(self._delete_profile_button, alignment=Qt.AlignmentFlag.AlignRight)
        return group

    def _build_right_column(self) -> QWidget:
        column = QWidget()
        column.setObjectName("generatorRightColumn")
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addWidget(self._build_signal_group())
        self._issue_panel = GeneratorIssuePanel()
        layout.addWidget(self._issue_panel)
        layout.addWidget(self._build_preview_group(), 1)
        return column

    def _build_signal_group(self) -> QGroupBox:
        group = _group(SIGNAL_TITLE, "generatorSignalGroup")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        self._target_label = _plain_label(TARGET_NONE, "generatorTargetLabel")
        self._timing_label = _plain_label("", "generatorTimingLabel")
        self._form = SignalForm()
        layout.addWidget(self._target_label)
        layout.addWidget(self._timing_label)
        layout.addWidget(self._form)

        row = QHBoxLayout()
        row.addStretch(1)
        self._generate_button = _make_button("generateButton", GENERATE_TEXT)
        self._generate_button.setToolTip(GENERATE_TOOLTIP_NO_VARIABLE)
        self._generate_button.clicked.connect(self._on_generate_clicked)
        row.addWidget(self._generate_button)
        layout.addLayout(row)
        return group

    def _build_preview_group(self) -> QGroupBox:
        group = _group(PREVIEW_TITLE, "generatorPreviewGroup")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(16, 16, 16, 16)
        stack_host = QWidget()
        self._preview_stack = QStackedLayout(stack_host)
        self._preview_stack.setObjectName("generatorPreviewStack")
        self._preview_stack.setContentsMargins(0, 0, 0, 0)
        self._preview_empty = _message_page(
            "generatorPreviewEmptyPage",
            _plain_label(PREVIEW_EMPTY_HEADING, "generatorPreviewEmptyHeading"),
            _plain_label(PREVIEW_EMPTY_BODY, "generatorPreviewEmptyBody", wrap=True),
            240,
        )
        self._detail = DetailPanel()
        self._preview_stack.addWidget(self._preview_empty)
        self._preview_stack.addWidget(self._detail)
        layout.addWidget(stack_host, 1)
        return group

    def _build_footer(self) -> QWidget:
        footer = QWidget()
        footer.setObjectName("generatorFooter")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        self._status_label = _plain_label("", "generatorStatusLabel", wrap=True)
        self._status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._summary_label = _plain_label("", "generatorSummaryLabel")
        self._save_load_button = _make_button("saveLoadButton", SAVE_LOAD_LABEL, SAVE_LOAD_TOOLTIP)
        self._save_load_button.clicked.connect(self._on_save_load_clicked)
        layout.addWidget(self._status_label, 1)
        layout.addWidget(self._summary_label)
        layout.addWidget(self._save_load_button)
        return footer

    # --- public / contract surface ---------------------------------------------------

    @property
    def draft(self) -> DraftLibrary:
        return self._draft

    def set_library_locked(self, locked: bool) -> None:
        """Disable every draft-mutating control while a trial is armed or running (D-24)."""
        if locked and not self._library_locked:
            self._unlocked_tooltips = {w: w.toolTip() for w in self._library_lock_widgets}
        was_locked = self._library_locked
        self._library_locked = locked
        self._run_locked_note.setVisible(locked)
        if was_locked and not locked:
            for widget, tooltip in self._unlocked_tooltips.items():
                widget.setToolTip(tooltip)
            self._restore_enablement()
        self._apply_library_lock()

    def _apply_library_lock(self) -> None:
        """Re-assert the lock after any enablement writer; a no-op while unlocked."""
        if not self._library_locked:
            return
        for widget in self._library_lock_widgets:
            widget.setEnabled(False)
            widget.setToolTip(LIBRARY_LOCKED_TOOLTIP)

    def _restore_enablement(self) -> None:
        for widget in self._library_lock_widgets:
            widget.setEnabled(True)
        self._save_load_button.setEnabled(not self._busy)
        self._delete_variable_button.setEnabled(self._selected_variable() is not None)
        self._update_variable_button.setEnabled(self._selected_variable() is not None)
        self._delete_profile_button.setEnabled(self._selected_letter() is not None)
        self._update_target(self._selected_variable())

    def _selected_variable_name(self) -> str | None:
        row = self._variable_table.currentRow()
        if row < 0 or row >= self._variable_table.rowCount():
            return None
        item = self._variable_table.item(row, 0)
        return None if item is None else str(item.data(_PROFILE_ROLE))

    def _selected_letter(self) -> str | None:
        item = self._profile_list.currentItem()
        return None if item is None else str(item.data(_PROFILE_ROLE))

    def _selected_variable(self) -> DraftVariable | None:
        name = self._selected_variable_name()
        if name is None:
            return None
        try:
            return self._draft.variable(name)
        except KeyError:
            return None

    def _show_issues(self, heading: str, lines: Sequence[str], next_text: str) -> None:
        self._issue_panel.set_issues(heading, lines, next_text)

    def _hide_issues(self) -> None:
        self._issue_panel.setVisible(False)

    def _set_status(self, text: str) -> None:
        self._status_label.setText(text)

    def _apply_draft(
        self,
        new_draft: DraftLibrary,
        *,
        select_variable: str | None = None,
        select_letter: str | None = None,
    ) -> None:
        """Single mutation point: replace the draft, then refresh every view."""
        previous_name = self._selected_variable_name()
        previous_letter = self._selected_letter()
        self._draft = new_draft
        self._pending_variable = select_variable
        self._pending_letter = select_letter
        self._previous_selection = (previous_name, previous_letter)
        self._refresh_views()

    # --- timing ----------------------------------------------------------------------

    def _settings_locked(self) -> bool:
        return self._draft.timing_locked or self._draft.has_profiles

    def _parse_settings(self) -> tuple[float | None, float | None, list[GeneratorIssue]]:
        issues: list[GeneratorIssue] = []
        rate = validation.parse_decimal(self._rate_edit.text())
        duration = validation.parse_decimal(self._duration_edit.text())
        if rate is None:
            issues.append(GeneratorIssue("Library", RATE_HINT, "sample_rate"))
        if duration is None:
            issues.append(GeneratorIssue("Library", DURATION_HINT, "duration"))
        if rate is not None and duration is not None:
            issues.extend(validation.validate_library_settings(rate, duration))
        return rate, duration, issues

    def _generation_timing(self) -> tuple[float | None, float | None, list[GeneratorIssue]]:
        """Timing for Generate: the draft's own values once they are fixed.

        With profiles in the draft, or an extended library, the draft values are
        used directly and the edit text is never read, so a lossy display can
        never cause a spurious rejection or a length mismatch.
        """
        if self._draft.has_profiles or self._draft.timing_locked:
            return self._draft.sample_rate_hz, self._draft.duration_s, []
        return self._parse_settings()

    def _effective_timing(self) -> tuple[float, float]:
        """Timing used for display: draft when fixed, valid typed edits otherwise."""
        if not self._settings_locked():
            rate = validation.parse_decimal(self._rate_edit.text())
            duration = validation.parse_decimal(self._duration_edit.text())
            if (
                rate is not None
                and duration is not None
                and not validation.validate_library_settings(rate, duration)
            ):
                return rate, duration
        return self._draft.sample_rate_hz, self._draft.duration_s

    def _on_settings_text_changed(self, _text: str) -> None:
        if self._busy:
            return
        self._update_timing_views()

    def _on_settings_committed(self, which: str) -> None:
        if self._library_locked:
            return
        if self._settings_locked():
            return
        edit = self._rate_edit if which == "sample_rate" else self._duration_edit
        if validation.parse_decimal(edit.text()) is None:
            committed = self._draft.sample_rate_hz if which == "sample_rate" else self._draft.duration_s
            edit.setText(format_rate_setting(committed) if which == "sample_rate" else format_duration_setting(committed))
            self._settings_hint.setText(RATE_HINT if which == "sample_rate" else DURATION_HINT)
            self._settings_hint.show()
            _set_invalid(edit, False)
            self._update_timing_views()
            return
        self._settings_hint.hide()
        rate = validation.parse_decimal(self._rate_edit.text())
        duration = validation.parse_decimal(self._duration_edit.text())
        if rate is None or duration is None:
            return
        issues = validation.validate_library_settings(rate, duration)
        self._settings_issues.setText("\n".join(ISSUE_PREFIX + issue.message for issue in issues))
        self._settings_issues.setVisible(bool(issues))
        self._mark_settings_invalid({issue.field for issue in issues if issue.field})
        if not issues and (rate, duration) != (self._draft.sample_rate_hz, self._draft.duration_s):
            self._apply_draft(draft_model.set_timing(self._draft, rate, duration))
            self._mark_dirty()
        self._update_timing_views()

    def _update_timing_views(self) -> None:
        rate, duration = self._effective_timing()
        count = validation.sample_count(rate, duration)
        if self._settings_locked():
            valid = True
        else:
            r = validation.parse_decimal(self._rate_edit.text())
            d = validation.parse_decimal(self._duration_edit.text())
            valid = r is not None and d is not None and not validation.validate_library_settings(r, d)
        if valid and count is not None:
            self._count_label.setText(f"= {count} samples")
            self._timing_label.setText(
                f"{format_rate(rate)} · {format_duration(duration)} · "
                f"{count} samples (from Library Settings)"
            )
        else:
            self._count_label.setText(f"= {EMPTY_CELL} samples")
            count = validation.sample_count(
                self._draft.sample_rate_hz, self._draft.duration_s
            )
            self._timing_label.setText(
                f"{format_rate(self._draft.sample_rate_hz)} · "
                f"{format_duration(self._draft.duration_s)} · "
                f"{count if count is not None else EMPTY_CELL} samples (from Library Settings)"
            )
        selected = self._selected_variable()
        self._form.set_context(
            "" if selected is None else selected.unit, rate, duration
        )

    # --- refresh ---------------------------------------------------------------------

    def _refresh_views(self) -> None:
        pending_variable = self._pending_variable
        previous = self._previous_selection
        pending_letter = self._pending_letter
        self._pending_variable = None
        self._pending_letter = None
        self._previous_selection = (None, None)

        self._sync_settings_edits()
        self._update_settings_lock()
        target = pending_variable or previous[0]
        self._rebuild_variable_table(target)
        keep_letter = pending_letter
        if keep_letter is None and previous[0] is not None:
            if self._selected_variable_name() == previous[0]:
                keep_letter = previous[1]
        self._retarget(keep_letter)
        self._summary_label.setText(self._format_summary())
        self._source_label.setText(self._source_text())
        self._delete_variable_button.setEnabled(self._selected_variable() is not None)
        self._apply_library_lock()

    def _sync_settings_edits(self) -> None:
        timing = (self._draft.sample_rate_hz, self._draft.duration_s)
        if timing != self._written_timing:
            self._written_timing = timing
            self._rate_edit.blockSignals(True)
            self._duration_edit.blockSignals(True)
            self._rate_edit.setText(format_rate_setting(timing[0]))
            self._duration_edit.setText(format_duration_setting(timing[1]))
            self._rate_edit.blockSignals(False)
            self._duration_edit.blockSignals(False)
        locked = self._settings_locked()
        for edit in (self._rate_edit, self._duration_edit):
            edit.setReadOnly(locked)
            edit.style().unpolish(edit)
            edit.style().polish(edit)

    def _update_settings_lock(self) -> None:
        if self._draft.timing_locked:
            name = Path(self._draft.source_path).name if self._draft.source_path else "the opened library"
            self._settings_note.setText(f"Inherited from {name}. Sample rate and duration cannot change when extending a library.")
        else:
            self._settings_note.setText(SETTINGS_LOCKED_NOTE)
        self._settings_note.setVisible(self._settings_locked())

    def _rebuild_variable_table(self, select_name: str | None) -> None:
        table = self._variable_table
        variables = self._draft.variables
        table.blockSignals(True)
        try:
            table.setRowCount(len(variables))
            for row, var in enumerate(variables):
                cells = (
                    var.name,
                    var.unit,
                    EMPTY_CELL if var.min_value is None else format_number(var.min_value),
                    EMPTY_CELL if var.max_value is None else format_number(var.max_value),
                    format_profile_ids(var.letters) if var.letters else EMPTY_CELL,
                )
                for column, text in enumerate(cells):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    if column == 0:
                        item.setData(_PROFILE_ROLE, var.name)
                        item.setToolTip(var.name)
                    table.setItem(row, column, item)
            names = [v.name for v in variables]
            if names and (select_name is not None or not self._creating_variable):
                row = names.index(select_name) if select_name in names else 0
                table.setCurrentCell(row, 0)
                table.selectRow(row)
            visible = max(_MIN_TABLE_ROWS, min(_MAX_TABLE_ROWS, len(variables)))
            table.setFixedHeight(_ROW_HEIGHT * (visible + 1) + 2)
        finally:
            table.blockSignals(False)
        self._variable_stack.setCurrentIndex(1 if variables else 0)

    def _retarget(self, select_letter: str | None) -> None:
        """Re-point the profile list, target line, form context and preview."""
        var = self._selected_variable()
        if var is not None:
            if self._creating_variable:
                self._set_status("")
            self._creating_variable = False
            self._name_edit.setText(var.name)
            self._unit_edit.setText(var.unit)
            self._min_edit.setText("" if var.min_value is None else repr(var.min_value))
            self._max_edit.setText("" if var.max_value is None else repr(var.max_value))
        lst = self._profile_list
        lst.blockSignals(True)
        try:
            lst.clear()
            if var is not None:
                for profile in var.profiles:
                    item = QListWidgetItem(f"{profile.letter} · {profile.description}")
                    item.setData(_PROFILE_ROLE, profile.letter)
                    item.setToolTip(self._profile_tooltip(profile))
                    lst.addItem(item)
                if lst.count():
                    row = 0
                    if select_letter is not None and select_letter in var.letters:
                        row = list(var.letters).index(select_letter)
                    lst.setCurrentRow(row)
        finally:
            lst.blockSignals(False)

        if var is None:
            self._profiles_group.setTitle(PROFILES_TITLE)
            self._no_profiles_label.setText(NO_VARIABLE_SELECTED_BODY)
        else:
            self._profiles_group.setTitle(f"{PROFILES_TITLE} · {var.name}")
            self._no_profiles_label.setText(NO_PROFILES_BODY)
        self._profile_stack.setCurrentIndex(1 if lst.count() else 0)
        self._update_target(var)
        self._update_timing_views()
        self._update_preview()
        self._delete_variable_button.setEnabled(var is not None)
        self._update_variable_button.setEnabled(var is not None)
        self._delete_profile_button.setEnabled(self._selected_letter() is not None)
        self._apply_library_lock()

    def _profile_tooltip(self, profile: DraftProfile) -> str:
        if profile.provenance:
            return signals.format_profile_tooltip(profile.provenance)
        if profile.from_file and self._draft.source_path:
            return f"Profile {profile.letter} from {Path(self._draft.source_path).name}"
        return ""

    def _update_target(self, var: DraftVariable | None) -> None:
        button = self._generate_button
        if var is None:
            self._target_label.setText(TARGET_NONE)
            button.setToolTip(GENERATE_TOOLTIP_NO_VARIABLE)
            button.setEnabled(False)
            self._apply_library_lock()
            return
        letter = draft_model.next_free_letter(var.letters)
        unit = f" ({var.unit})" if var.unit else ""
        if letter is None:
            self._target_label.setText(TARGET_FULL.format(variable=var.name))
            button.setToolTip("")
        else:
            self._target_label.setText(
                f"Target: {var.name}{unit} · next profile {letter}"
            )
            button.setToolTip(GENERATE_TOOLTIP.format(variable=var.name, letter=letter))
        button.setEnabled(not self._busy)
        self._apply_library_lock()

    def _update_preview(self) -> None:
        var = self._selected_variable()
        letter = self._selected_letter()
        if var is None or letter is None:
            self._preview_stack.setCurrentIndex(0)
            return
        values = var.profile(letter).values
        count = len(values)
        self._detail.show_selection(
            draft_model.to_variable_info(var, count),
            letter,
            values,
            draft_model.to_metadata(self._draft, count),
        )
        self._preview_stack.setCurrentIndex(1)

    def _format_summary(self) -> str:
        n = len(self._draft.variables)
        m = self._draft.profile_count
        return (
            f"{n} {'variable' if n == 1 else 'variables'} · "
            f"{m} {'profile' if m == 1 else 'profiles'} · "
            f"{format_number(self._draft.sample_rate_hz)} Hz · "
            f"{format_duration(self._draft.duration_s)}"
        )

    def _source_text(self) -> str:
        if self._saved_name is not None:
            return SOURCE_SAVED.format(name=self._saved_name) + (SOURCE_DIRTY_SUFFIX if self._dirty else "")
        if self._draft.source_path:
            return SOURCE_EXTENDING.format(name=Path(self._draft.source_path).name) + (SOURCE_DIRTY_SUFFIX if self._dirty else "")
        return SOURCE_NEW

    def _mark_dirty(self) -> None:
        self._dirty = True
        self._source_label.setText(self._source_text())
        self.working_library_changed.emit(self._draft, True)

    def adopt_library(self, draft: DraftLibrary) -> None:
        """Display the library selected in Setup without publishing it again."""
        self._creating_variable = False
        self._name_edit.clear()
        self._dirty = False
        self._saved_name = None
        self._last_save_path = None
        self._written_timing = None
        self._hide_issues()
        self._apply_draft(draft)

    def mark_saved(self, path: str) -> None:
        self._last_save_path = path
        self._saved_name = Path(path).name
        self._dirty = False
        self._source_label.setText(self._source_text())

    def _confirm_discard_if_dirty(self) -> bool:
        return not self._dirty or confirm_discard_draft(self, len(self._draft.variables), self._draft.profile_count)

    # --- selection handlers ----------------------------------------------------------

    def _on_variable_selected(self) -> None:
        self._retarget(None)

    def _on_variable_name_edited(self, text: str) -> None:
        variable = self._selected_variable()
        if variable is not None and text == variable.name:
            return
        self._creating_variable = True
        self._variable_table.blockSignals(True)
        try:
            self._variable_table.clearSelection()
            self._variable_table.setCurrentCell(-1, -1)
        finally:
            self._variable_table.blockSignals(False)
        self._retarget(None)
        self._set_status("New variable: enter a name and click Add Variable before generating a signal.")

    def _on_profile_selected(self) -> None:
        self._update_preview()
        self._delete_profile_button.setEnabled(self._selected_letter() is not None)
        self._apply_library_lock()

    def _on_new_library_clicked(self) -> None:
        if self._library_locked:
            return
        if not self._confirm_discard_if_dirty():
            return
        self._creating_variable = False
        self._name_edit.clear()
        self._dirty = False
        self._saved_name = None
        self._last_save_path = None
        self._written_timing = None
        self._settings_issues.hide()
        self._settings_hint.hide()
        self._hide_issues()
        self._mark_settings_invalid(set())
        self._apply_draft(draft_model.new_draft())
        self.working_library_changed.emit(self._draft, False)
        self._source_label.setToolTip("")
        self._set_status("")

    def _on_open_extend_clicked(self) -> None:
        if self._library_locked:
            return
        if not self._confirm_discard_if_dirty():
            return
        path, _ = QFileDialog.getOpenFileName(self, OPEN_DIALOG_TITLE, "", DIALOG_FILTER)
        if not path:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            draft, lines = open_for_extend(path)
        finally:
            QApplication.restoreOverrideCursor()
        if draft is None:
            self._show_issues(LIBRARY_NOT_OPENED, lines, OPEN_NEXT_TEXT)
            return
        self._hide_issues()
        self._dirty = False
        self._saved_name = None
        self._last_save_path = None
        self._written_timing = None
        self._settings_issues.hide()
        self._settings_hint.hide()
        self._mark_settings_invalid(set())
        first = draft.variables[0] if draft.variables else None
        self._apply_draft(draft, select_variable=first.name if first else None, select_letter=first.letters[0] if first and first.letters else None)
        self._source_label.setToolTip(path)
        self._set_status(f"Opened {Path(path).name}: {len(draft.variables)} variables, {draft.profile_count} profiles")
        self.working_library_changed.emit(self._draft, False)

    def _on_delete_variable_clicked(self) -> None:
        if self._library_locked:
            return
        var = self._selected_variable()
        if var is None:
            return
        if var.profiles and not confirm_delete_variable(self, var.name, len(var.profiles)):
            return
        row = self._variable_table.currentRow()
        updated = draft_model.delete_variable(self._draft, var.name)
        next_name = updated.variables[min(row, len(updated.variables) - 1)].name if updated.variables else None
        self._apply_draft(updated, select_variable=next_name)
        self._mark_dirty()
        self._hide_issues()
        self._set_status(f"Deleted variable {var.name}")

    def _on_delete_profile_clicked(self) -> None:
        if self._library_locked:
            return
        var = self._selected_variable()
        letter = self._selected_letter()
        if var is None or letter is None:
            return
        profile = var.profile(letter)
        if not confirm_delete_profile(self, letter, var.name, profile.description, profile.from_file):
            return
        row = self._profile_list.currentRow()
        updated = draft_model.delete_profile(self._draft, var.name, letter)
        letters = updated.variable(var.name).letters
        next_letter = letters[min(row, len(letters) - 1)] if letters else None
        self._apply_draft(updated, select_variable=var.name, select_letter=next_letter)
        self._mark_dirty()
        self._hide_issues()
        self._set_status(f"Deleted {var.name} profile {letter}")

    # --- Add Variable ----------------------------------------------------------------

    def _on_add_variable_clicked(self) -> None:
        if self._library_locked:
            return
        for name in _ADD_FORM_FIELDS.values():
            _set_invalid(self.findChild(QLineEdit, name), False)
        existing = [(v.name, v.file) for v in self._draft.variables]
        new_variable, issues = validation.validate_new_variable(
            self._name_edit.text(),
            self._unit_edit.text(),
            self._min_edit.text(),
            self._max_edit.text(),
            existing,
        )
        if new_variable is None:
            self._show_issues(
                VARIABLE_NOT_ADDED,
                [issue.format_line() for issue in issues],
                NEXT_ADD_VARIABLE,
            )
            for issue in issues:
                edit_name = _ADD_FORM_FIELDS.get(issue.field or "")
                if edit_name is not None:
                    _set_invalid(self.findChild(QLineEdit, edit_name), True)
            return
        self._hide_issues()
        updated = draft_model.add_variable(
            self._draft,
            new_variable.name,
            new_variable.unit,
            new_variable.min_value,
            new_variable.max_value,
        )
        self._apply_draft(updated, select_variable=new_variable.name)
        self._mark_dirty()
        self._name_edit.setFocus()

    def _on_update_variable_clicked(self) -> None:
        if self._library_locked or self._busy:
            return
        var = self._selected_variable()
        if var is None:
            return
        fields, issues = validation.validate_new_variable(
            var.name, self._unit_edit.text(), self._min_edit.text(), self._max_edit.text(), ()
        )
        for field, name in _ADD_FORM_FIELDS.items():
            _set_invalid(self.findChild(QLineEdit, name), any(i.field == field for i in issues))
        if issues:
            self._show_issues("Variable Not Updated", [i.format_line() for i in issues],
                              "Correct the values and click Update Variable again.")
            return
        try:
            updated = draft_model.update_variable(
                self._draft, var.name, fields.unit, fields.min_value, fields.max_value
            )
        except ValueError as exc:
            self._show_issues("Variable Not Updated", [str(exc)],
                              "Limits must include every existing profile. No samples were changed.")
            return
        self._hide_issues()
        self._apply_draft(updated, select_variable=var.name, select_letter=self._selected_letter())
        self._mark_dirty()
        self._set_status(f"Updated {var.name}")

    # --- Generate --------------------------------------------------------------------

    def _begin_work(self) -> None:
        self._busy = True
        self._generate_button.setEnabled(False)
        self._save_load_button.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()

    def _end_work(self) -> None:
        QApplication.restoreOverrideCursor()
        self._busy = False
        self._save_load_button.setEnabled(True)
        self._update_target(self._selected_variable())
        self._apply_library_lock()

    def _mark_settings_invalid(self, fields: set[str]) -> None:
        for field, name in _SETTINGS_FIELDS.items():
            _set_invalid(self.findChild(QLineEdit, name), field in fields)

    def _on_generate_clicked(self) -> None:
        if self._library_locked:
            return
        var = self._selected_variable()
        if var is None or self._busy:
            return
        self._begin_work()
        try:
            self._generate_for(var)
        finally:
            self._end_work()

    def _generate_for(self, var: DraftVariable) -> None:
        self._form.clear_invalid()
        self._mark_settings_invalid(set())

        rate, duration, timing_issues = self._generation_timing()
        issues: list[GeneratorIssue] = list(timing_issues)
        capacity = draft_model.profile_capacity_problem(var)
        if capacity is not None:
            subject, _, message = capacity.partition(": ")
            issues.append(GeneratorIssue(subject, message))
        spec, spec_issues = self._form.build_spec()
        issues.extend(spec_issues)

        generated = None
        if spec is not None and rate is not None and duration is not None and not timing_issues:
            generated, generate_issues = signals.generate(
                spec,
                rate,
                duration,
                variable=var.name,
                unit=var.unit,
                min_value=var.min_value,
                max_value=var.max_value,
            )
            issues.extend(generate_issues)

        if issues or generated is None or rate is None or duration is None:
            fields = {i.field for i in issues if i.field}
            self._show_issues(
                SIGNAL_NOT_GENERATED, [i.format_line() for i in issues], NEXT_GENERATE
            )
            self._form.mark_invalid({f for f in fields if f not in _SETTINGS_FIELDS})
            self._mark_settings_invalid({f for f in fields if f in _SETTINGS_FIELDS})
            return

        working = self._draft
        if (rate, duration) != (working.sample_rate_hz, working.duration_s):
            working = draft_model.set_timing(working, rate, duration)
        updated, letter = draft_model.add_profile(
            working, var.name, generated.values, generated.description, generated.provenance
        )
        self._hide_issues()
        self._apply_draft(updated, select_variable=var.name, select_letter=letter)
        self._mark_dirty()
        self._set_status(
            STATUS_ADDED.format(
                variable=var.name, letter=letter, description=generated.description
            )
        )

    # --- Save & Load -----------------------------------------------------------------

    def _suggested_save_path(self) -> str:
        if self._last_save_path:
            return self._last_save_path
        if self._draft.source_path:
            return self._draft.source_path
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        return str(Path(folder) / DEFAULT_SAVE_NAME)

    def _on_save_load_clicked(self) -> None:
        if self._library_locked:
            return
        if self._busy:
            return
        problems = [
            issue.format_line()
            for issue in validation.validate_library_settings(
                self._draft.sample_rate_hz, self._draft.duration_s
            )
        ]
        problems.extend(draft_model.save_problems(self._draft))
        if problems:
            self._show_issues(LIBRARY_NOT_SAVED, problems, NEXT_SAVE)
            return

        # Native overwrite confirmation stays on (D-03): no DontConfirm option.
        path, _ = QFileDialog.getSaveFileName(
            self, SAVE_DIALOG_TITLE, self._suggested_save_path(), DIALOG_FILTER
        )
        if not path:
            return
        final = ensure_zip_suffix(path)
        if final != path and Path(final).exists():
            if not confirm_overwrite(self, Path(final).name):
                return

        self._begin_work()
        try:
            write_library_zip(self._draft, final)
        except LibraryWriteError as exc:
            self._show_issues(LIBRARY_NOT_SAVED, list(exc.lines), NEXT_SAVE)
            return
        finally:
            self._end_work()

        self._hide_issues()
        self._last_save_path = final
        self._saved_name = Path(final).name
        self._dirty = False
        self._source_label.setText(self._source_text())
        self._source_label.setToolTip(final)
        self._set_status(STATUS_SAVED.format(path=final))
        self.library_saved.emit(final)

    def show_load_outcome(self, path: str, outcome: str) -> None:
        """Report what the Setup tab did with the library saved at ``path``."""
        templates = {
            LOAD_OUTCOME_LOADED: STATUS_SAVED_LOADED,
            LOAD_OUTCOME_DECLINED: STATUS_SAVED_NOT_LOADED,
            LOAD_OUTCOME_FAILED: STATUS_SAVED_LOAD_FAILED,
        }
        self._set_status(templates[outcome].format(path=path))
