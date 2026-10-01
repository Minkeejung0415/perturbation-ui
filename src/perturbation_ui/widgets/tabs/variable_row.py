"""Per-variable row: name, unit, profile dropdown and a static mini-plot.

Implements D-01 (profile dropdown), D-02 (starts at None), D-03 (only the
variable's own profiles), D-04 (fixed content order, click-to-focus),
D-06 (static minis), D-08 (explicit mini y-range, no limits) and D-13 (None is
visibly distinct from an all-zero waveform); PERT-03 (mini preview).

The row takes already-fetched data (VariableInfo and arrays) and never calls
the backend; the Perturbations tab owns the backend and the selection model.
"""

from __future__ import annotations

import html

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedLayout,
    QWidget,
)

from perturbation_ui.backend.library.models import VariableInfo
from perturbation_ui.backend.preview import compute_y_range, time_axis

NONE_LABEL = "None"
NO_PERTURBATION_TEXT = "No perturbation"
FOCUSED_DESCRIPTION = "Showing in detail view"
COMBO_TOOLTIP = "Perturbation profile for {variable}"

_MINI_W = 160
_MINI_H = 56


class MiniPlot(pg.PlotWidget):
    """Static, axis-less preview plot; clicking it emits `clicked`."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent, background="#ffffff")
        self.setObjectName("miniPlot")
        self.setFixedSize(_MINI_W, _MINI_H)
        self.setMouseEnabled(False, False)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.hideAxis("left")
        self.hideAxis("bottom")
        self.setAntialiasing(True)
        self.getPlotItem().getViewBox().disableAutoRange()
        self.curve = self.plot([], [], pen=pg.mkPen("#2f6fed", width=1))
        self.curve.setClipToView(True)
        self.curve.setDownsampling(auto=True, method="peak")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.clicked.emit()
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()


class VariableRow(QFrame):
    """One row of the Perturbations tab for a single variable."""

    profile_activated = Signal(str, object)
    focus_requested = Signal(str)

    def __init__(
        self,
        variable: VariableInfo,
        sample_rate_hz: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._variable = variable
        self._unit = variable.unit
        self._fs = float(sample_rate_hz)
        self.setObjectName("variableRow")
        self.setProperty("variable", variable.name)
        self.setProperty("focused", False)
        self.setMinimumHeight(64)
        escaped = html.escape(variable.name)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 4, 16, 4)
        layout.setSpacing(16)

        self._name_label = QLabel(variable.name)
        self._name_label.setObjectName("variableRowName")
        self._name_label.setTextFormat(Qt.TextFormat.PlainText)
        self._name_label.setMinimumWidth(160)
        self._name_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._name_label.setToolTip(f"<qt>{escaped}</qt>")
        layout.addWidget(self._name_label)

        self._unit_label = QLabel(variable.unit)
        self._unit_label.setObjectName("variableRowUnit")
        self._unit_label.setTextFormat(Qt.TextFormat.PlainText)
        self._unit_label.setFixedWidth(48)
        self._unit_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self._unit_label)

        self.combo = QComboBox()
        self.combo.setObjectName("profileCombo")
        self.combo.setFixedWidth(120)
        self.combo.addItem(NONE_LABEL, None)
        for pid in variable.profiles:
            self.combo.addItem(pid, pid)
        self.combo.setToolTip(f"<qt>{COMBO_TOOLTIP.format(variable=escaped)}</qt>")
        self.combo.setAccessibleName(f"{variable.name} profile")
        self.combo.installEventFilter(self)
        self.combo.activated.connect(self._on_activated)
        layout.addWidget(self.combo)

        self._mini_container = QWidget()
        self._stack = QStackedLayout(self._mini_container)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._none_label = QLabel(NO_PERTURBATION_TEXT)
        self._none_label.setObjectName("miniNoPerturbation")
        self._none_label.setTextFormat(Qt.TextFormat.PlainText)
        self._none_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._none_label.setFixedSize(_MINI_W, _MINI_H)
        self._none_label.setStyleSheet("color: #5c5c5c;")
        self._mini = MiniPlot()
        self._mini.clicked.connect(self._emit_focus)
        self._stack.addWidget(self._none_label)
        self._stack.addWidget(self._mini)
        self._stack.setCurrentIndex(0)
        layout.addWidget(self._mini_container)
        layout.addStretch(1)

        self._update_accessible_name(None)

    # -- properties ---------------------------------------------------------

    @property
    def variable_name(self) -> str:
        return self._variable.name

    def selected_profile(self) -> str | None:
        return self.combo.currentData()

    def is_focused(self) -> bool:
        return bool(self.property("focused"))

    # -- behavior -----------------------------------------------------------

    def set_selection(self, profile: str | None, values: np.ndarray | None) -> None:
        if (profile is None) != (values is None):
            raise ValueError("profile and values must both be None or both be given")
        if profile is not None and profile not in self._variable.profiles:
            raise ValueError(
                f"profile {profile!r} is not offered for variable {self._variable.name!r}"
            )
        idx = self.combo.findData(profile)
        self.combo.blockSignals(True)
        try:
            self.combo.setCurrentIndex(idx)
        finally:
            self.combo.blockSignals(False)
        if profile is None:
            self._mini.curve.setData([], [])
            self._stack.setCurrentIndex(0)
        else:
            n = len(values)
            self._mini.curve.setData(time_axis(n, self._fs), values)
            self._stack.setCurrentIndex(1)
            self._mini.setXRange(0, max(n - 1, 1) / self._fs, padding=0)
            lo, hi = compute_y_range(values)
            self._mini.setYRange(lo, hi, padding=0)
        self._update_accessible_name(profile)

    def set_focused(self, focused: bool) -> None:
        self.setProperty("focused", bool(focused))
        self.style().unpolish(self)
        self.style().polish(self)
        text = FOCUSED_DESCRIPTION if focused else ""
        self.setToolTip(text)
        self.setAccessibleDescription(text)

    def mini_waveform(self) -> np.ndarray | None:
        if self._stack.currentIndex() != 1:
            return None
        return self._mini.curve.yData

    # -- internals ----------------------------------------------------------

    def _update_accessible_name(self, profile: str | None) -> None:
        self.setAccessibleName(f"{self._variable.name}, {self._unit}, {profile or 'None'}")

    def _emit_focus(self) -> None:
        self.focus_requested.emit(self._variable.name)

    def _on_activated(self, index: int) -> None:
        self.profile_activated.emit(self._variable.name, self.combo.itemData(index))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._emit_focus()
        super().mousePressEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched is self.combo and event.type() in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.FocusIn,
        ):
            self._emit_focus()
        return False
