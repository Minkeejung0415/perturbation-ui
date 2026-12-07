"""Parameters tab: staged edits, Update/Revert, custom parameters, Setup-style error panel.

All reads and writes go through `BackendInterface.get_parameters` /
`update_parameters`; the UI never parses numbers or checks ranges - raw text is
sent to the backend, which validates and enforces the Fixed/Before locks.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.parameters import (
    PLACEHOLDER_TEXT,
    CATEGORY_BEFORE,
    CATEGORY_FIXED,
    CATEGORY_LABELS,
    UNSUPPORTED_TEXT,
    ParameterAddition,
    ParameterUpdate,
)
from perturbation_ui.widgets.tabs.setup_tab import VIOLATION_PREFIX

UNAPPLIED_TEXT = "Unapplied parameter changes — press Update to apply them or Revert to discard them."
ARMED_UNAPPLIED_TEXT = (
    "A trial is armed with unapplied parameter changes — it uses the last applied values. "
    "Disarm or finish the trial, then press Update or Revert."
)
REJECTED_HEADING = "Parameter Update Rejected"
LOAD_INVALID_HEADING = "Parameters File Invalid"
NEVER_REPAIRS_TEXT = "Fix the values above and press Update again. Parameters are never repaired automatically."
LOAD_INVALID_HELPER = "Fix or delete the parameters file and restart ExpMaster. It is never repaired automatically."
TAB_LABEL = "Parameters"
DIRTY_TAB_LABEL = "Parameters *"

_STYLESHEET = (
    "QGroupBox { font-size: 14px; font-weight: 600; }"
    "QGroupBox QWidget { font-size: 13px; font-weight: 400; }"
    "QLabel#parametersErrorHeading { font-size: 14px; font-weight: 600; }"
    "QFrame#parametersErrorPanel { border: 1px solid #c8c8c8; border-radius: 3px; }"
    "QLabel#violationList { font-family: Consolas, 'Courier New', monospace; font-size: 13px; }"
    "QLabel#parametersUnappliedBanner { background-color: #fff4ce; color: #5c4b00; padding: 6px 10px; }"
    "QLabel[unsupported=\"true\"], QLabel[mapping=\"true\"] { color: #6b6b6b; }"
    "QLabel[badge=\"true\"] { color: #444444; font-size: 12px; }"
)


def _label(text: str, name: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        label.setObjectName(name)
    return label


class ParametersTab(QWidget):
    dirty_changed = Signal(bool)

    def __init__(self, backend: BackendInterface) -> None:
        super().__init__()
        self._backend = backend
        self._staged_values: dict[str, object] = {}
        self._staged_added: list[ParameterAddition] = []
        self._staged_removed: set[str] = set()
        self._dirty = False
        self._snapshot = backend.get_parameters()
        self._editors: dict[str, QWidget] = {}
        self._categories: dict[str, str] = {}
        self._applied_text: dict[str, object] = {}
        self._remove_buttons: dict[str, QPushButton] = {}
        self._armed = False

        self.setStyleSheet(_STYLESHEET)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll, 3)
        self._columns = outer
        content = QWidget()
        scroll.setWidget(content)
        self._layout = QVBoxLayout(content)

        self._banner = _label(UNAPPLIED_TEXT, "parametersUnappliedBanner")
        self._banner.setWordWrap(True)
        self._banner.hide()
        self._layout.addWidget(self._banner)
        self._layout.addWidget(self._build_error_panel())
        self._rows_host = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_host)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addWidget(self._rows_host)
        self._layout.addWidget(self._build_add_form())
        self._layout.addLayout(self._build_buttons())
        self._layout.addStretch(1)

        self._rebuild_rows()
        self._show_load_issues()
        self._sync_state()

    def set_sidebar(self, sidebar: QWidget) -> None:
        sidebar.setMaximumWidth(300)
        self._columns.addWidget(sidebar, 1)

    # ------------------------------------------------------------ construction

    def _build_error_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("parametersErrorPanel")
        box = QVBoxLayout(panel)
        self._error_heading = _label("", "parametersErrorHeading")
        self._issue_count = _label("", "parametersIssueCount")
        self._violation_list = _label("", "violationList")
        self._violation_list.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._violation_list.setWordWrap(True)
        self._error_helper = _label("", "parametersErrorHelper")
        self._error_helper.setWordWrap(True)
        for w in (self._error_heading, self._issue_count, self._violation_list, self._error_helper):
            box.addWidget(w)
        panel.hide()
        self._error_panel = panel
        return panel

    def _build_add_form(self) -> QGroupBox:
        box = QGroupBox("Add Parameter")
        grid = QGridLayout(box)
        self._add_key = QLineEdit()
        self._add_label = QLineEdit()
        self._add_unit = QLineEdit()
        self._add_value = QLineEdit()
        self._add_min = QLineEdit()
        self._add_max = QLineEdit()
        for edit, name in (
            (self._add_key, "addKey"), (self._add_label, "addLabel"), (self._add_unit, "addUnit"),
            (self._add_value, "addValue"), (self._add_min, "addMin"), (self._add_max, "addMax"),
        ):
            edit.setObjectName(name)
        self._add_category = QComboBox()
        self._add_category.setObjectName("addCategory")
        self._add_category.addItem(CATEGORY_LABELS[CATEGORY_FIXED], CATEGORY_FIXED)
        self._add_category.addItem(CATEGORY_LABELS[CATEGORY_BEFORE], CATEGORY_BEFORE)
        self._add_group = QComboBox()
        self._add_group.setObjectName("addGroup")
        self._add_group.setEditable(True)
        fields = (
            ("Key", self._add_key), ("Label", self._add_label), ("Unit", self._add_unit),
            ("Value", self._add_value), ("Min", self._add_min), ("Max", self._add_max),
            ("Category", self._add_category), ("Group", self._add_group),
        )
        for i, (caption, widget) in enumerate(fields):
            grid.addWidget(_label(caption), i // 4 * 2, i % 4)
            grid.addWidget(widget, i // 4 * 2 + 1, i % 4)
        self._add_button = QPushButton("Add")
        self._add_button.setObjectName("addParameterButton")
        self._add_button.clicked.connect(self._on_add_clicked)
        grid.addWidget(self._add_button, 4, 0)
        self._pending_list = _label("", "parametersPendingList")
        self._pending_list.setWordWrap(True)
        grid.addWidget(self._pending_list, 4, 1, 1, 3)
        return box

    def _build_buttons(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self._update_button = QPushButton("Update")
        self._update_button.setObjectName("parametersUpdateButton")
        self._revert_button = QPushButton("Revert")
        self._revert_button.setObjectName("parametersRevertButton")
        self._update_button.clicked.connect(self._on_update_clicked)
        self._revert_button.clicked.connect(self.revert)
        row.addStretch(1)
        row.addWidget(self._revert_button)
        row.addWidget(self._update_button)
        return row

    def _rebuild_rows(self) -> None:
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._editors.clear()
        self._categories.clear()
        self._applied_text.clear()
        self._remove_buttons.clear()
        groups: dict[str, list] = {}
        for p in self._snapshot.parameters:
            groups.setdefault(p.group, []).append(p)
        for name, params in groups.items():
            box = QGroupBox(name)
            grid = QGridLayout(box)
            for r, p in enumerate(params):
                self._add_row(grid, r, p)
            self._rows_layout.addWidget(box)
        current = self._add_group.currentText()
        self._add_group.clear()
        self._add_group.addItems(list(groups))
        if current:
            self._add_group.setCurrentText(current)

    def _add_row(self, grid: QGridLayout, r: int, p) -> None:
        caption = _label(p.label)
        caption.setToolTip(p.note)
        grid.addWidget(caption, r, 0)
        if p.read_only:
            editor: QWidget = _label(str(p.value), f"param_{p.key}")
        elif p.type == "bool":
            editor = QCheckBox()
            editor.setObjectName(f"param_{p.key}")
            editor.setChecked(bool(p.value))
            editor.toggled.connect(lambda checked, k=p.key: self._on_edited(k, checked))
        else:
            editor = QLineEdit(str(p.value))
            editor.setObjectName(f"param_{p.key}")
            editor.textEdited.connect(lambda text, k=p.key: self._on_edited(k, text))
        if p.placeholder:
            editor.setEnabled(False)
        if p.note:
            editor.setToolTip(p.note)
        grid.addWidget(editor, r, 1)
        grid.addWidget(_label(p.unit), r, 2)
        badge = "Not supported" if p.placeholder else (
            "Read-only" if p.read_only else CATEGORY_LABELS.get(p.category, p.category)
        )
        badge_label = _label(badge)
        badge_label.setProperty("badge", True)
        grid.addWidget(badge_label, r, 3)
        if p.placeholder:
            mapping = _label(PLACEHOLDER_TEXT, f"placeholder_{p.key}")
            mapping.setProperty("unsupported", True)
        elif p.supported:
            mapping = _label(f"{p.ros_node} / {p.ros_param}", f"mapping_{p.key}")
            mapping.setProperty("mapping", True)
        else:
            mapping = _label(UNSUPPORTED_TEXT, f"unsupported_{p.key}")
            mapping.setProperty("unsupported", True)
        grid.addWidget(mapping, r, 4)
        if p.custom:
            button = QPushButton("Remove")
            button.setObjectName(f"remove_{p.key}")
            button.clicked.connect(lambda _=False, k=p.key: self._toggle_remove(k))
            grid.addWidget(button, r, 5)
            self._remove_buttons[p.key] = button
        if not p.read_only and not p.placeholder:
            self._editors[p.key] = editor
            self._categories[p.key] = p.category
            self._applied_text[p.key] = bool(p.value) if p.type == "bool" else str(p.value)

    # ------------------------------------------------------------------ staging

    def has_unapplied_changes(self) -> bool:
        return bool(self._staged_values or self._staged_added or self._staged_removed)

    def _on_edited(self, key: str, raw: object) -> None:
        value = raw.strip() if isinstance(raw, str) else raw
        if value == self._applied_text.get(key):
            self._staged_values.pop(key, None)
        else:
            self._staged_values[key] = value
        self._sync_state()

    def _toggle_remove(self, key: str) -> None:
        if key in self._staged_removed:
            self._staged_removed.discard(key)
            self._remove_buttons[key].setText("Remove")
        else:
            self._staged_removed.add(key)
            self._remove_buttons[key].setText("Undo remove")
        self._sync_state()

    def _on_add_clicked(self) -> None:
        self._staged_added.append(
            ParameterAddition(
                key=self._add_key.text().strip(),
                label=self._add_label.text().strip(),
                unit=self._add_unit.text().strip(),
                value=self._add_value.text().strip(),
                minimum=self._add_min.text().strip(),
                maximum=self._add_max.text().strip(),
                category=self._add_category.currentData(),
                group=self._add_group.currentText().strip(),
            )
        )
        for edit in (self._add_key, self._add_label, self._add_unit, self._add_value, self._add_min, self._add_max):
            edit.clear()
        self._sync_state()

    def _on_update_clicked(self) -> None:
        update = ParameterUpdate(
            values=dict(self._staged_values),
            added=tuple(self._staged_added),
            removed=tuple(sorted(self._staged_removed)),
        )
        result = self._backend.update_parameters(update)
        self._snapshot = result.snapshot
        if result.ok:
            self._staged_values.clear()
            self._staged_added.clear()
            self._staged_removed.clear()
            self._rebuild_rows()
            self._hide_error_panel()
            self._show_load_issues()
        else:
            self._show_issues(REJECTED_HEADING, result.issues, NEVER_REPAIRS_TEXT)
        self._sync_state()

    def revert(self) -> None:
        self._staged_values.clear()
        self._staged_added.clear()
        self._staged_removed.clear()
        self._snapshot = self._backend.get_parameters()
        self._rebuild_rows()
        self._hide_error_panel()
        self._show_load_issues()
        self._sync_state()

    # ---------------------------------------------------------------- locks

    def refresh_locks(self) -> None:
        self._snapshot = self._backend.get_parameters()
        editable = self._snapshot.editable_categories
        notes = {parameter.key: parameter.note for parameter in self._snapshot.parameters}
        for key, editor in self._editors.items():
            category = self._categories[key]
            ok = category in editable
            editor.setEnabled(ok)
            lock_note = ""
            if not ok:
                if category == CATEGORY_FIXED:
                    lock_note = "Fixed parameter — locked after the first ARM of this session."
                else:
                    lock_note = "Before parameter — locked while a trial is ARMED or RUNNING, or in ERROR."
            editor.setToolTip("\n\n".join(filter(None, (notes.get(key, ""), lock_note))))
        for key, button in self._remove_buttons.items():
            button.setEnabled(self._category_of_custom(key) in editable)
        self._add_button.setEnabled(bool(editable))

    def _category_of_custom(self, key: str) -> str:
        return self._categories.get(key, "")

    def on_run_state_changed(self, state_text: str) -> None:
        self._armed = state_text in ("ARMED", "RUNNING")
        self.refresh_locks()
        self._sync_state()

    # ----------------------------------------------------------------- display

    def _sync_state(self) -> None:
        dirty = self.has_unapplied_changes()
        self._banner.setText(ARMED_UNAPPLIED_TEXT if self._armed else UNAPPLIED_TEXT)
        self._banner.setVisible(dirty)
        self._update_button.setEnabled(dirty)
        self._revert_button.setEnabled(dirty)
        self._pending_list.setText(
            "Pending additions: " + ", ".join(a.key or "(no key)" for a in self._staged_added)
            if self._staged_added
            else ""
        )
        self.refresh_locks()
        if dirty != self._dirty:
            self._dirty = dirty
            self.dirty_changed.emit(dirty)

    def _show_load_issues(self) -> None:
        if self._snapshot.load_issues:
            self._show_issues(LOAD_INVALID_HEADING, self._snapshot.load_issues, LOAD_INVALID_HELPER)

    def _show_issues(self, heading: str, issues, helper: str) -> None:
        self._error_heading.setText(heading)
        n = len(issues)
        self._issue_count.setText("1 issue found:" if n == 1 else f"{n} issues found:")
        self._violation_list.setText("\n".join(VIOLATION_PREFIX + i.format_line() for i in issues))
        self._error_helper.setText(helper)
        self._error_panel.show()

    def _hide_error_panel(self) -> None:
        self._error_panel.hide()
