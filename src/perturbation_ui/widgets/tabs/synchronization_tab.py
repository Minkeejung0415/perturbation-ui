"""Synchronization controls; never creates a perturbation variable or profile."""
from dataclasses import replace

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

from perturbation_ui.backend.generator import signals, validation
from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.library import limits
from perturbation_ui.widgets.tabs.generator_form import SignalForm


class SynchronizationTab(QWidget):
    def __init__(self, backend: BackendInterface, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._preview_rate = None
        self.setObjectName("synchronizationTab")
        self.setStyleSheet("""
            QWidget#synchronizationTab { font-size: 13px; }
            QLineEdit, QComboBox { min-height: 32px; padding: 4px 8px;
                border: 1px solid #c8c8c8; border-radius: 3px; background: white; }
            QPushButton { min-height: 32px; padding: 4px 12px; font-weight: 600; }
            QLineEdit[invalid="true"] { background: #f5d6d6; border-color: #b23a3a; }
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        note = QLabel("SyncMs is a separate synchronization channel. When enabled, it runs alongside each trial, with pulses at its start and end. It is never a perturbation profile. Settings apply to this session.")
        note.setWordWrap(True)
        root.addWidget(note)
        self.form = SignalForm(synchronization=True)
        self.form.edit("seed").setFixedWidth(240)
        root.addWidget(self.form)
        row = QHBoxLayout()
        self.duration = QLineEdit("10")
        self.duration.setObjectName("syncPreviewDuration")
        row.addWidget(QLabel("Preview duration (s)"))
        row.addWidget(self.duration)
        row.addStretch()
        root.addLayout(row)
        self.timing = QLabel("Load a valid library to use its sample rate. Trial durations are checked when arming.")
        self.timing.setWordWrap(True)
        root.addWidget(self.timing)
        row = QHBoxLayout()
        self.apply_button = QPushButton("Apply && Preview SyncMs")
        self.apply_button.setObjectName("applySynchronizationButton")
        self.disable_button = QPushButton("Disable SyncMs")
        self.disable_button.setObjectName("disableSynchronizationButton")
        row.addWidget(self.apply_button)
        row.addWidget(self.disable_button)
        row.addStretch()
        root.addLayout(row)
        self.status = QLabel("Synchronization disabled")
        self.status.setObjectName("synchronizationStatus")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.plot = pg.PlotWidget()
        self.plot.setBackground("w")
        self.plot.setLabel("bottom", "Time", units="s")
        self.plot.setLabel("left", "SyncMs")
        self.curve = self.plot.plot(pen=pg.mkPen("#2f6fed", width=1.5))
        root.addWidget(self.plot, 1)
        self.apply_button.clicked.connect(self.apply)
        self.disable_button.clicked.connect(self.disable)
        self.refresh()

    def refresh(self):
        allowed = self.backend.get_run_controls().can_change_library
        metadata = self.backend.get_library_metadata()
        rate = metadata.sample_rate_hz if metadata is not None else None
        if self._preview_rate is not None and self._preview_rate != rate:
            self.curve.setData([], [])
            self._preview_rate = None
            self.status.setText("Library timing changed. Apply & Preview SyncMs to refresh the preview; settings are checked again when arming.")
        self.form.setEnabled(allowed)
        self.duration.setEnabled(allowed)
        self.apply_button.setEnabled(allowed and metadata is not None)
        self.disable_button.setEnabled(allowed and self.backend.get_synchronization() is not None)
        if metadata is not None:
            self.form.set_context("", metadata.sample_rate_hz, validation.parse_decimal(self.duration.text()))
            self.timing.setText(f"Sample rate: {metadata.sample_rate_hz:g} Hz. Actual duration follows each trial; each must be longer than two sync pulses.")
        else:
            self.timing.setText("Load a valid library to use its sample rate. Trial durations are checked when arming.")

    def apply(self):
        if not self.backend.get_run_controls().can_change_library:
            return
        metadata = self.backend.get_library_metadata()
        if metadata is None:
            return
        spec, issues = self.form.build_spec()
        duration, duration_issues = validation.parse_number(self.duration.text(), "Preview duration", "duration")
        issues.extend(duration_issues)
        signal = None
        if spec is not None and duration is not None and not issues:
            issues.extend(validation.validate_library_settings(metadata.sample_rate_hz, duration))
            count = None if issues else validation.sample_count(metadata.sample_rate_hz, duration)
            if count is not None and count * 8 > limits.MAX_ENTRY_UNCOMPRESSED_BYTES:
                issues.append(validation.GeneratorIssue("Preview", "duration exceeds the preview memory limit"))
        if spec is not None and duration is not None and not issues:
            spec = replace(spec, seed=signals.resolve_seed(spec.seed))
            signal, issues = signals.generate(spec, metadata.sample_rate_hz, duration, variable="SyncMs")
        if issues or signal is None:
            self.status.setText("SyncMs not applied: " + "; ".join(i.format_line() for i in issues))
            self.form.mark_invalid({i.field for i in issues if i.field})
            return
        self.backend.set_synchronization(spec)
        self._preview_rate = metadata.sample_rate_hz
        self.form.clear_invalid()
        self.form.edit("seed").setText(str(spec.seed))
        self.curve.setData(np.arange(len(signal.values)) / metadata.sample_rate_hz, signal.values)
        self.status.setText("Synchronization enabled for every trial. Preview uses the duration above; each trial is validated before arming.")
        self.refresh()

    def disable(self):
        if not self.backend.get_run_controls().can_change_library:
            return
        self.backend.set_synchronization(None)
        self._preview_rate = None
        self.curve.setData([], [])
        self.status.setText("Synchronization disabled")
        self.refresh()
