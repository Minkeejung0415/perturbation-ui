"""Detail preview panel for the Perturbations tab.

Renders one (variable, profile, waveform) selection: metadata header (D-12,
PERT-05), a zoom/pan pyqtgraph plot of the exact array (D-06, PERT-04),
declared-limit lines (D-07), a stats line (D-14) and a Reset View button whose
explicit range always includes declared limits (U-02). The None state hides the
plot and never draws a zero line (D-13).

The panel is a pure renderer: it never calls the backend; the caller passes
the already-fetched array through `show_selection`.
"""

from __future__ import annotations

import html

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend import preview
from perturbation_ui.backend.library.models import LibraryMetadata, VariableInfo

RESET_VIEW_TEXT = "Reset View"
RESET_VIEW_TOOLTIP = "Fit the whole waveform in view (zoom and pan with the mouse)"
NO_PERTURBATION_TEXT = "No perturbation"
NO_PERTURBATION_HINT = "Select a profile for {variable} to preview it."
LIMIT_COLOR = "#b26a00"
_MUTED = "#5c5c5c"


def _plain_label(object_name: str) -> QLabel:
    label = QLabel()
    label.setObjectName(object_name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class DetailPanel(QFrame):
    """Single writer of the detail preview."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("detailPanel")
        self._variable: VariableInfo | None = None
        self._metadata: LibraryMetadata | None = None
        self._profile: str | None = None
        self._values: np.ndarray | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        header_row = QHBoxLayout()
        self._header = _plain_label("detailHeader")
        font = self._header.font()
        font.setBold(True)
        self._header.setFont(font)
        self._meta = _plain_label("detailHeaderMeta")
        self._meta.setStyleSheet(f"color: {_MUTED};")
        header_row.addWidget(self._header)
        header_row.addWidget(self._meta)
        header_row.addStretch(1)
        root.addLayout(header_row)

        area = QWidget()
        self._stack = QStackedLayout(area)
        none_page = QWidget()
        none_layout = QVBoxLayout(none_page)
        none_layout.addStretch(1)
        self._none_label = _plain_label("detailNoPerturbation")
        self._none_label.setText(NO_PERTURBATION_TEXT)
        self._none_hint = _plain_label("detailNoPerturbationHint")
        for lbl in (self._none_label, self._none_hint):
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"color: {_MUTED};")
            none_layout.addWidget(lbl)
        none_layout.addStretch(1)

        self._plot = pg.PlotWidget(background="#ffffff")
        self._plot.setObjectName("detailPlot")
        self._plot.setMinimumHeight(240)
        item = self._plot.getPlotItem()
        self._plot.setMouseEnabled(x=True, y=True)
        self._plot.setMenuEnabled(False)
        self._plot.showGrid(x=True, y=True, alpha=0.5)
        self._plot.setAntialiasing(True)
        self._vb = item.getViewBox()
        self._vb.disableAutoRange()
        item.setLabel("bottom", "Time (s)")
        self._curve = item.plot(pen=pg.mkPen("#2f6fed", width=2, cosmetic=True))
        self._curve.setClipToView(True)
        self._curve.setDownsampling(auto=True, method="peak")

        self._min_line = self._make_limit_line()
        self._max_line = self._make_limit_line()

        self._stack.addWidget(none_page)
        self._stack.addWidget(self._plot)
        root.addWidget(area, 1)

        bottom = QHBoxLayout()
        self._stats = _plain_label("detailStats")
        self._reset_button = QPushButton(RESET_VIEW_TEXT)
        self._reset_button.setObjectName("resetViewButton")
        self._reset_button.setToolTip(RESET_VIEW_TOOLTIP)
        self._reset_button.clicked.connect(self.reset_view)
        bottom.addWidget(self._stats, 1)
        bottom.addWidget(self._reset_button)
        root.addLayout(bottom)

        self._stack.setCurrentIndex(0)
        self._stats.hide()
        self._meta.hide()
        self._reset_button.setEnabled(False)

    def _make_limit_line(self) -> pg.InfiniteLine:
        line = pg.InfiniteLine(
            angle=0,
            movable=False,
            pen=pg.mkPen(LIMIT_COLOR, width=1, style=Qt.PenStyle.DashLine),
            label="",
            labelOpts={"position": 0.95, "color": LIMIT_COLOR},
        )
        self._plot.addItem(line, ignoreBounds=True)
        line.setVisible(False)
        return line

    # -- public API ---------------------------------------------------------

    def show_selection(
        self,
        variable: VariableInfo,
        profile: str | None,
        values: np.ndarray | None,
        metadata: LibraryMetadata,
    ) -> None:
        if (profile is None) != (values is None):
            raise ValueError("profile and values must both be None or both be set")
        self._variable = variable
        self._metadata = metadata
        self._profile = profile
        self._values = values

        heading, rest = preview.format_header_parts(
            variable.name,
            profile,
            variable.unit,
            metadata.sample_rate_hz,
            metadata.duration_s,
            metadata.sample_count,
        )
        self._header.setText(heading)
        self._meta.setText(rest)
        self._meta.setVisible(bool(rest))

        safe_name = html.escape(variable.name)
        safe_unit = html.escape(variable.unit)
        left = f"{safe_name} ({safe_unit})"
        self._plot.getPlotItem().setLabel("left", left)

        for line, kind, value in (
            (self._min_line, "min", variable.min_value),
            (self._max_line, "max", variable.max_value),
        ):
            declared = value is not None
            if declared:
                line.setValue(float(value))
                text = preview.format_limit_label(kind, value, variable.unit)
                line.label.setFormat(text.replace("{", "{{").replace("}", "}}"))
            line.setVisible(declared and profile is not None)

        if profile is None:
            self._curve.setData([], [])
            self._none_hint.setText(NO_PERTURBATION_HINT.format(variable=variable.name))
            self._stack.setCurrentIndex(0)
            self._stats.hide()
            self._reset_button.setEnabled(False)
            return

        self._curve.setData(
            preview.time_axis(len(values), metadata.sample_rate_hz), values
        )
        self._stats.setText(preview.format_stats(values, variable.unit))
        self._stats.show()
        self._reset_button.setEnabled(True)
        self._stack.setCurrentIndex(1)
        self.reset_view()

    def reset_view(self) -> None:
        if self._values is None or self._variable is None or self._metadata is None:
            return
        n = len(self._values)
        fs = self._metadata.sample_rate_hz
        self._vb.setXRange(0, max(n - 1, 1) / fs, padding=0)
        lo, hi = preview.compute_y_range(
            self._values, self._variable.min_value, self._variable.max_value
        )
        self._vb.setYRange(lo, hi, padding=0)

    def displayed_waveform(self) -> np.ndarray | None:
        if self._stack.currentIndex() != 1:
            return None
        return self._curve.yData

    def header_text(self) -> str:
        if self._variable is None or self._metadata is None:
            return ""
        return preview.format_header(
            self._variable.name,
            self._profile,
            self._variable.unit,
            self._metadata.sample_rate_hz,
            self._metadata.duration_s,
            self._metadata.sample_count,
        )

    def limit_lines(self) -> tuple[pg.InfiniteLine, ...]:
        return tuple(l for l in (self._min_line, self._max_line) if l.isVisible())

    def current_variable(self) -> str | None:
        return self._variable.name if self._variable is not None else None
