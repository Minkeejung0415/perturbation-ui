"""Mock backend implementation used until a real rclpy adapter exists.

Values are deliberately plain, honest, enum-style stub text (D-03) — never
invented friendly copy — so a researcher can never mistake mock output for
live hardware or experiment state.
"""

from __future__ import annotations


class MockBackend:
    """A `BackendInterface`-satisfying backend that returns static stub values.

    Only `perturbation_ui.main` (the composition root) may import this class.
    """

    def get_hardware_state(self) -> str:
        return "N/A (mock)"

    def get_controller_state(self) -> str:
        return "N/A (mock)"

    def get_recording_state(self) -> str:
        return "NOT RECORDING"

    def get_experiment_state(self) -> str:
        return "IDLE"

    def get_trial_number(self) -> int | None:
        return None

    def is_connected(self) -> bool:
        return False
