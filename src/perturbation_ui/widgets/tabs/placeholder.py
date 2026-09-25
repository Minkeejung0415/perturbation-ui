"""Shared helper for tabs that are not yet implemented.

Installs a single centered, word-wrapped message label so a placeholder tab
reads as intentional, not broken (D-05). Placeholder copy must be purely
descriptive — no phase numbers, no "v1"/"v2" references (D-06).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


def apply_placeholder(widget: QWidget, message: str) -> QVBoxLayout:
    """Install a centered, word-wrapped placeholder QLabel into `widget`.

    Returns the QVBoxLayout that was set on `widget`.
    """
    layout = QVBoxLayout(widget)

    label = QLabel(message)
    label.setObjectName("placeholderMessage")
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)

    layout.addWidget(label)
    return layout
