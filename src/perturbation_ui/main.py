"""Composition root for the ExpMaster application.

This is the ONLY module permitted to import a concrete backend (`MockBackend`).
A future v2 rclpy-backed adapter is swapped in here, and here alone.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow


def main() -> int:
    """Launch the ExpMaster application. Returns the process exit code."""
    app = QApplication(sys.argv)

    backend = MockBackend()
    window = MainWindow(backend)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
