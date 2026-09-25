"""The Safety tab — hardware, controller, and limit status.

Plan 01-02 ships only a placeholder message; live safety limit monitoring and
watchdog status are out of scope until the ROS 2 / rclpy backend adapter
exists (v2).
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from perturbation_ui.widgets.tabs.placeholder import apply_placeholder


class SafetyTab(QWidget):
    """Safety — hardware, controller, and limit status (planned)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_placeholder(
            self,
            "Safety — hardware, controller, and limit status (planned)",
        )
