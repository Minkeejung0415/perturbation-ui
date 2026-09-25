"""The persistent status strip shown above the tab area on every screen.

Plan 01-01 builds only the `experiment` field plus the ABORT control; Plan
01-03 adds the remaining hardware/controller/recording/trial fields using the
same `_add_field` helper.
"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from perturbation_ui.backend.interface import BackendInterface


class StatusBanner(QWidget):
    """Persistent, backend-driven status strip with a disabled ABORT control.

    D-01: this widget is a sibling of the tab widget, never a child of it, so
    it remains visible and unchanged regardless of which tab is active.
    """

    def __init__(self, backend: BackendInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statusBanner")

        self.backend = backend
        self._value_labels: dict[str, QLabel] = {}

        layout = QHBoxLayout(self)

        self._add_field("experiment", "Experiment:")
        layout.addStretch(1)

        self.abort_button = QPushButton("ABORT")
        self.abort_button.setObjectName("abortButton")
        self.abort_button.setEnabled(False)
        self.abort_button.setToolTip("ABORT is inactive until a backend is connected")
        layout.addWidget(self.abort_button)

        self.refresh_from_backend()

    def _add_field(self, key: str, caption: str) -> QLabel:
        """Create a caption/value QLabel pair for `key` and add them to the layout.

        Returns the value label so callers may keep a reference if needed; the
        value label is also stored in `self._value_labels[key]` for lookup
        during `refresh_from_backend()`.
        """
        layout = self.layout()
        assert isinstance(layout, QHBoxLayout)

        caption_label = QLabel(caption)
        caption_label.setObjectName(f"{key}Caption")
        layout.addWidget(caption_label)

        value_label = QLabel()
        value_label.setObjectName(f"{key}Value")
        layout.addWidget(value_label)

        self._value_labels[key] = value_label
        return value_label

    def refresh_from_backend(self) -> None:
        """Re-read state from the injected backend and update all value labels.

        Contains no literal state strings — every displayed value is sourced
        through `BackendInterface`.
        """
        if "experiment" in self._value_labels:
            self._value_labels["experiment"].setText(self.backend.get_experiment_state())
