"""Composition root for the ExpMaster application.

This is the ONLY module permitted to import a concrete backend (`MockBackend`).
A future v2 rclpy-backed adapter is swapped in here, and here alone.
Use --riser / EXPMASTER_BACKEND=riser for the WSL Gazebo experiment backend.

Backend selection: the simulated experiment (default), or myRIO playback with
`--myrio` / environment `EXPMASTER_BACKEND=myrio`: same backend, but each trial is
uploaded to the myRIO and played on its analog output on the myRIO's real-time
clock (backend/myrio_executor.py). The myRIO connection is the sensor monitor's
SSH capture with "Perturbation playback" enabled.
"""

from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QApplication

from perturbation_ui.backend import myrio_link
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.myrio_executor import DeviceExecutor
from perturbation_ui.main_window import MainWindow
from perturbation_ui.riser_composition import make_riser_composition, use_riser


def use_myrio(argv: list[str], environ=os.environ) -> bool:
    return "--myrio" in argv or environ.get("EXPMASTER_BACKEND", "").lower() == "myrio"


def make_backend(myrio: bool) -> MockBackend:
    if not myrio:
        return MockBackend()
    return MockBackend(executor_factory=lambda clock, get_metadata: DeviceExecutor(clock, get_metadata),
                       hardware_status=myrio_link.hardware_status)


def main() -> int:
    """Launch the ExpMaster application. Returns the process exit code."""
    app = QApplication(sys.argv)

    if use_riser(sys.argv):
        composition = make_riser_composition(MockBackend)
        window = MainWindow(composition.backend, robot_session=composition.session,
                            robot_connection=composition.connection)
    else:
        window = MainWindow(make_backend(use_myrio(sys.argv)))
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
