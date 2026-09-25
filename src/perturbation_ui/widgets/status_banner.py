"""The persistent status strip shown above the tab area on every screen.

Plan 01-03 completes the strip: all five backend-driven fields (hardware,
controller, recording, experiment, trial) plus the finalised ABORT control,
built using the `_add_field` helper established by Plan 01-01.
"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from perturbation_ui.backend.interface import BackendInterface

# Trial number placeholder shown while no trial is active (D-04). This em
# dash and the field captions below are the only display literals permitted
# in this module — every state *value* must come from the backend.
_TRIAL_PLACEHOLDER = "—"

# Ordered (key, caption) pairs for the five status fields, left to right.
_FIELD_SPECS: list[tuple[str, str]] = [
    ("hardware", "Hardware:"),
    ("controller", "Controller:"),
    ("recording", "Recording:"),
    ("experiment", "Experiment:"),
    ("trial", "Trial:"),
]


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

        for key, caption in _FIELD_SPECS:
            self._add_field(key, caption)
        layout.addStretch(1)

        self.abort_button = QPushButton("ABORT")
        self.abort_button.setObjectName("abortButton")
        self.abort_button.setEnabled(False)
        self.abort_button.setToolTip("ABORT is inactive until a backend is connected")
        # Fixed size policy + minimum width so the enabled/disabled transition
        # (Phase 5, STATE-06) can never reflow the strip (D-02). No press
        # handler is wired here — the control stays inert until Phase 5.
        self.abort_button.setMinimumWidth(120)
        self.abort_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        abort_font = self.abort_button.font()
        abort_font.setBold(True)
        self.abort_button.setFont(abort_font)
        self.abort_button.setStyleSheet(
            "QPushButton#abortButton {"
            " background-color: #b23a3a; color: white; padding: 4px 12px;"
            " border-radius: 3px;"
            "}"
            "QPushButton#abortButton:disabled {"
            " background-color: #7a7a7a; color: #dddddd;"
            "}"
        )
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
        # Neutral chip styling only — no colour semantics yet (Phase 5 will
        # colour-code by state using this same objectName hook).
        value_label.setStyleSheet(
            f"QLabel#{key}Value {{"
            " background-color: palette(alternate-base);"
            " border: 1px solid palette(mid);"
            " border-radius: 3px;"
            " padding: 1px 6px;"
            "}"
        )
        layout.addWidget(value_label)

        self._value_labels[key] = value_label
        return value_label

    def refresh_from_backend(self) -> None:
        """Re-read state from the injected backend and update all value labels.

        Contains no literal state strings — every displayed value is sourced
        through `BackendInterface`. The trial number uses an explicit `is
        None` check (D-04) so a trial number of `0` still renders as `"0"`.
        """
        self._value_labels["hardware"].setText(self.backend.get_hardware_state())
        self._value_labels["controller"].setText(self.backend.get_controller_state())
        self._value_labels["recording"].setText(self.backend.get_recording_state())
        self._value_labels["experiment"].setText(self.backend.get_experiment_state())

        trial_number = self.backend.get_trial_number()
        if trial_number is None:
            self._value_labels["trial"].setText(_TRIAL_PLACEHOLDER)
        else:
            self._value_labels["trial"].setText(str(trial_number))
