"""The Setup tab — active on launch (D-07).

Plan 01-01 ships only a placeholder message; real session configuration and
library loading are built in Phase 2.
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from perturbation_ui.widgets.tabs.placeholder import apply_placeholder


class SetupTab(QWidget):
    """Setup — session configuration and perturbation library loading (planned)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_placeholder(
            self,
            "Setup — session configuration and perturbation library loading (planned)",
        )
