"""The Live Monitor tab — real-time signal graphs.

Plan 01-02 ships only a placeholder message; real-time signal monitoring is
out of scope until the ROS 2 / rclpy backend adapter exists (v2).
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from perturbation_ui.widgets.tabs.placeholder import apply_placeholder


class LiveMonitorTab(QWidget):
    """Live Monitor — real-time signal graphs (planned)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_placeholder(
            self,
            "Live Monitor — real-time signal graphs (planned)",
        )
