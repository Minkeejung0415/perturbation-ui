"""The Perturbations tab — per-variable profile selection and waveform preview.

Plan 01-02 ships only a placeholder message; real per-variable A-F/None
selection and waveform preview are built in Phase 3.
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from perturbation_ui.widgets.tabs.placeholder import apply_placeholder


class PerturbationsTab(QWidget):
    """Perturbations — per-variable profile selection and waveform preview (planned)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_placeholder(
            self,
            "Perturbations — per-variable profile selection and waveform preview (planned)",
        )
