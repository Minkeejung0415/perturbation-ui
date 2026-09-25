"""The Results tab — completed trials and export.

Plan 01-02 ships only a placeholder message; browsing and exporting completed
trials are built once the experiment state machine exists (Phase 5).
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from perturbation_ui.widgets.tabs.placeholder import apply_placeholder


class ResultsTab(QWidget):
    """Results — completed trials and export (planned)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_placeholder(
            self,
            "Results — completed trials and export (planned)",
        )
