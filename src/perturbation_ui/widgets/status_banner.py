"""The persistent status strip shown above the tab area on every screen.

Plan 01-03 completes the strip: all five backend-driven fields (hardware,
controller, recording, experiment, trial) plus the ABORT control, built using
the `_add_field` helper established by Plan 01-01. Phase 5 makes ABORT live
(D-12, STATE-06): it is enabled from `RunControls.can_abort`, stops the trial
through the backend with no confirmation, and the experiment value is tinted
through a dynamic `state` property (D-19). The module holds no state literals.
"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from perturbation_ui.backend.interface import BackendInterface

# Trial number placeholder shown while no trial is active (D-04). This em
# dash and the field captions below are the only display literals permitted
# in this module — every state *value* must come from the backend.
_TRIAL_PLACEHOLDER = "—"

_ABORT_TOOLTIP_ENABLED = (
    "Stop the current trial now. The output is set to zero and the other trials are kept."
)
_ABORT_TOOLTIP_DISABLED = "ABORT is inactive: no trial is armed or running"

_EXPERIMENT_KEY = "experiment"

# 05-UI-SPEC state tints; selector values are the lower-cased backend state.
_EXPERIMENT_TINTS = (
    'QLabel#experimentValue[state="idle"], QLabel#experimentValue[state="ready"]'
    " { background-color: #e8e8e8; color: #333333; }"
    'QLabel#experimentValue[state="armed"] { background-color: #fbeccb; color: #5c3d00; }'
    'QLabel#experimentValue[state="running"] { background-color: #1a1a1a; color: #ffffff; }'
    'QLabel#experimentValue[state="complete"] { background-color: #d8f0d8; color: #0d5c0d; }'
    'QLabel#experimentValue[state="aborted"], QLabel#experimentValue[state="error"]'
    " { background-color: #f5d6d6; color: #8b1a1a; }"
)

# Ordered (key, caption) pairs for the five status fields, left to right.
_FIELD_SPECS: list[tuple[str, str]] = [
    ("hardware", "Hardware:"),
    ("controller", "Controller:"),
    ("recording", "Recording:"),
    (_EXPERIMENT_KEY, "Experiment:"),
    ("trial", "Trial:"),
]


class StatusBanner(QWidget):
    """Persistent, backend-driven status strip with the ABORT control.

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
        experiment = self._value_labels[_EXPERIMENT_KEY]
        experiment.setStyleSheet(experiment.styleSheet() + _EXPERIMENT_TINTS)
        layout.addStretch(1)

        self.abort_button = QPushButton("ABORT")
        self.abort_button.setObjectName("abortButton")
        self.abort_button.setEnabled(False)
        self.abort_button.setToolTip(_ABORT_TOOLTIP_DISABLED)
        # Fixed size policy + minimum width so the enabled/disabled transition
        # can never reflow the strip (D-02).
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
        self.abort_button.clicked.connect(self._on_abort_clicked)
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
        # Neutral chip styling; only the experiment value adds state tints.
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

    def _on_abort_clicked(self) -> None:
        # D-12: no confirmation and no focus change; the banner never shows a stale state.
        self.backend.abort()
        self.refresh_from_backend()

    def refresh_from_backend(self) -> None:
        """Re-read state from the injected backend and update all value labels.

        Contains no literal state strings — every displayed value is sourced
        through `BackendInterface`. The trial number uses an explicit `is
        None` check (D-04) so a trial number of `0` still renders as `"0"`.
        """
        self._value_labels["hardware"].setText(self.backend.get_hardware_state())
        self._value_labels["controller"].setText(self.backend.get_controller_state())
        self._value_labels["recording"].setText(self.backend.get_recording_state())

        state = str(self.backend.get_experiment_state())
        experiment = self._value_labels[_EXPERIMENT_KEY]
        experiment.setText(state)
        tint = state.lower()
        if experiment.property("state") != tint:
            experiment.setProperty("state", tint)
            experiment.style().unpolish(experiment)
            experiment.style().polish(experiment)

        trial_number = self.backend.get_trial_number()
        if trial_number is None:
            self._value_labels["trial"].setText(_TRIAL_PLACEHOLDER)
        else:
            self._value_labels["trial"].setText(str(trial_number))

        can_abort = bool(self.backend.get_run_controls().can_abort)
        self.abort_button.setEnabled(can_abort)
        self.abort_button.setToolTip(_ABORT_TOOLTIP_ENABLED if can_abort else _ABORT_TOOLTIP_DISABLED)
