"""The Perturbations tab: Perturbation Library browser and previewer (PERT-07, D-19).

A researcher inspects each variable's profiles here; selections are for
inspection only and never feed execution. The Experiment Schedule in the
Schedule tab is the single execution mechanism (D-01).

Implements PERT-01..PERT-05 with D-02 (start at None), D-05 (first variable
focused), D-09 (new selection model on every library change), D-10 (empty
state), D-11 (no stale rows once the library is not VALID) and U-03
(responsive splitter). The tab reads data only through the backend interface
(`get_library_metadata`, `get_waveform`); it never parses files or reaches into
backend internals.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSplitter,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.selection import SelectionModel
from perturbation_ui.widgets.tabs.detail_panel import DetailPanel
from perturbation_ui.widgets.tabs.setup_tab import STATUS_INVALID, STATUS_VALID
from perturbation_ui.widgets.tabs.variable_row import VariableRow

EMPTY_HEADING_NOT_LOADED = "No library loaded"
EMPTY_HEADING_INVALID = "Library Invalid"
EMPTY_BODY = "Load a valid perturbation library in the Setup tab to browse and preview its perturbations."
STACK_BREAKPOINT_PX = 900

_ROWS_MIN_WIDTH = 520
_DETAIL_MIN_WIDTH = 360

_TAB_STYLESHEET = (
    'QFrame#variableRow { background: #f5f5f5; border: 1px solid #e0e0e0; '
    "border-left: 3px solid transparent; border-radius: 3px; }\n"
    'QFrame#variableRow[focused="true"] { background: #ffffff; border: 1px solid #c8c8c8; '
    "border-left: 3px solid #2f6fed; }\n"
    "QFrame#detailPanel { background: #ffffff; border: 1px solid #c8c8c8; border-radius: 3px; }\n"
    "QLabel#variableRowUnit, QLabel#perturbationsEmptyBody { color: #5c5c5c; }\n"
    "QLabel#perturbationsEmptyHeading, QLabel#detailHeader { font-size: 14px; font-weight: 600; }\n"
    "QComboBox#profileCombo { min-height: 32px; min-width: 120px; padding: 4px 8px; "
    "border: 1px solid #c8c8c8; border-radius: 3px; background: #ffffff; }\n"
    "QPushButton#resetViewButton { min-height: 32px; padding: 4px 12px; }\n"
)


class PerturbationsTab(QWidget):
    """Perturbations: one row per library variable plus a focused detail plot."""

    def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.backend = backend
        self.setObjectName("perturbationsTab")
        self.setStyleSheet(_TAB_STYLESHEET)

        self._model: SelectionModel | None = None
        self._rows: dict[str, VariableRow] = {}
        self._focused: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)

        container = QWidget()
        container.setObjectName("perturbationsStackContainer")
        self._stack = QStackedLayout(container)
        self._stack.setObjectName("perturbationsStack")
        self._stack.setContentsMargins(0, 0, 0, 0)
        root.addWidget(container)

        # Empty page (D-10): heading and body only, no button.
        self._empty_page = QWidget()
        self._empty_page.setObjectName("perturbationsEmptyPage")
        empty_layout = QVBoxLayout(self._empty_page)
        empty_layout.setSpacing(8)
        empty_layout.addStretch(1)
        self._empty_heading = QLabel(EMPTY_HEADING_NOT_LOADED)
        self._empty_heading.setObjectName("perturbationsEmptyHeading")
        self._empty_heading.setTextFormat(Qt.TextFormat.PlainText)
        self._empty_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_body = QLabel(EMPTY_BODY)
        self._empty_body.setObjectName("perturbationsEmptyBody")
        self._empty_body.setTextFormat(Qt.TextFormat.PlainText)
        self._empty_body.setWordWrap(True)
        self._empty_body.setMaximumWidth(420)
        self._empty_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self._empty_heading)
        # Center the body via side stretches rather than an alignment flag: an
        # aligned item gets its minimumSizeHint height, which clips word-wrapped text.
        body_row = QHBoxLayout()
        body_row.addStretch(1)
        body_row.addWidget(self._empty_body, 100)
        body_row.addStretch(1)
        empty_layout.addLayout(body_row)
        empty_layout.addStretch(1)

        # Content page: rows | detail in a responsive splitter (U-03).
        self._content = QSplitter(Qt.Orientation.Horizontal)
        self._content.setObjectName("perturbationsContent")
        self._content.setChildrenCollapsible(False)
        self._content.setHandleWidth(8)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("variableRowScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._rows_host = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_host)
        self._rows_layout.setSpacing(8)
        self._rows_layout.addStretch(1)
        self._scroll.setWidget(self._rows_host)

        self._detail = DetailPanel()
        self._content.addWidget(self._scroll)
        self._content.addWidget(self._detail)
        self._content.setStretchFactor(0, 45)
        self._content.setStretchFactor(1, 55)
        self._content.setSizes([450, 550])

        self._stack.addWidget(self._empty_page)
        self._stack.addWidget(self._content)

        self.refresh_from_backend()

    # -- public API ---------------------------------------------------------

    @property
    def selection_model(self) -> SelectionModel | None:
        return self._model

    @property
    def detail_panel(self) -> DetailPanel:
        return self._detail

    def rows(self) -> tuple[VariableRow, ...]:
        return tuple(self._rows.values())

    def row(self, variable: str) -> VariableRow:
        return self._rows[variable]

    def focused_variable(self) -> str | None:
        return self._focused

    def on_library_changed(self, status: str) -> None:
        self.refresh_from_backend(status)

    def on_working_library_changed(self) -> None:
        """Keep still-valid choices when editing the current session library."""
        selected = self._model.selections() if self._model is not None else ()
        focused = self._focused
        self.refresh_from_backend(STATUS_VALID)
        for name, profile in selected:
            if name in self._rows and profile in self._model.profiles_for(name):
                self._on_profile_activated(name, profile)
        if focused in self._rows:
            self._set_focus(focused)

    def refresh_from_backend(self, status: str | None = None) -> None:
        metadata = self.backend.get_library_metadata()
        self._clear_rows()

        if metadata is None or status not in (None, STATUS_VALID):
            self._model = None
            self._focused = None
            self._empty_heading.setText(
                EMPTY_HEADING_INVALID if status == STATUS_INVALID else EMPTY_HEADING_NOT_LOADED
            )
            self._stack.setCurrentWidget(self._empty_page)
            return

        self._model = SelectionModel(metadata)  # always new (D-09)
        self._focused = None  # new rows: force the initial focus to apply
        for info in metadata.variables:
            row = VariableRow(info, metadata.sample_rate_hz)
            row.profile_activated.connect(self._on_profile_activated)
            row.focus_requested.connect(self._set_focus)
            self._rows[info.name] = row
            self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)
        self._stack.setCurrentWidget(self._content)
        self._set_focus(metadata.variables[0].name)  # D-05

    # -- internals ----------------------------------------------------------

    def _clear_rows(self) -> None:
        for row in self._rows.values():
            self._rows_layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        self._rows = {}

    def _on_profile_activated(self, variable: str, profile: object) -> None:
        if self._model is None or variable not in self._rows:
            return
        row = self._rows[variable]
        # Fetch first, then select: a backend failure must not leave the model
        # ahead of what the row and detail panel display.
        try:
            values = None if profile is None else self.backend.get_waveform(variable, profile)
        except KeyError:
            self._restore_row(variable)
            return
        self._model.select(variable, profile)
        row.set_selection(profile, values)
        was_focused = self._focused == variable
        self._set_focus(variable)
        if was_focused:
            # A profile change must reset the view even though focus is unchanged.
            self._refresh_detail()

    def _restore_row(self, variable: str) -> None:
        """Put a row's combo/mini-plot back on the model's current selection."""
        previous = self._model.get(variable)
        values = None if previous is None else self.backend.get_waveform(variable, previous)
        self._rows[variable].set_selection(previous, values)

    def _set_focus(self, variable: str) -> None:
        if variable == self._focused:
            return  # keep the researcher's zoom/pan
        for name, row in self._rows.items():
            row.set_focused(name == variable)
        self._focused = variable
        self._refresh_detail()

    def _refresh_detail(self) -> None:
        """The only place the detail panel is written."""
        metadata = self.backend.get_library_metadata()
        if self._model is None or self._focused is None or metadata is None:
            return
        info = next(v for v in metadata.variables if v.name == self._focused)
        profile = self._model.get(self._focused)
        values = None if profile is None else self.backend.get_waveform(self._focused, profile)
        self._detail.show_selection(info, profile, values, metadata)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        wanted = (
            Qt.Orientation.Vertical
            if self.width() < STACK_BREAKPOINT_PX
            else Qt.Orientation.Horizontal
        )
        if self._content.orientation() != wanted:
            self._content.setOrientation(wanted)
        horizontal = wanted == Qt.Orientation.Horizontal
        self._scroll.setMinimumWidth(_ROWS_MIN_WIDTH if horizontal else 0)
        self._detail.setMinimumWidth(_DETAIL_MIN_WIDTH if horizontal else 0)
