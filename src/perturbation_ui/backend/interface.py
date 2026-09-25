"""The abstract backend contract for the ExpMaster UI.

`BackendInterface` is the ONLY backend contract UI code may import. Widgets and
windows must never import a concrete backend directly (e.g. `MockBackend` or a
future `rclpy` adapter) — a backend is always constructor-injected.

In v1, a `MockBackend` (see `mock_backend.py`) satisfies this Protocol with
honest stub values so the UI can be built and tested before ROS 2 / hardware
integration exists. In v2, a future `rclpy`-backed adapter will implement the
same Protocol, allowing the mock backend to be swapped out without any change
to UI code (see CLAUDE.md's architecture boundary).

`get_experiment_state()` returns `str` in v1. Phase 5 may narrow this to a
`str`-based `Enum` (e.g. `ExperimentState`), which stays display-compatible
with the status strip since `str`-based enums render identically to plain
strings — no UI change required when that happens.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class BackendInterface(Protocol):
    """Contract for anything that can supply live experiment/hardware state."""

    def get_hardware_state(self) -> str:
        """Return the current hardware connection/state as display text."""
        ...

    def get_controller_state(self) -> str:
        """Return the current ros2_control controller state as display text."""
        ...

    def get_recording_state(self) -> str:
        """Return the current data-recording state as display text."""
        ...

    def get_experiment_state(self) -> str:
        """Return the current experiment state-machine state as display text."""
        ...

    def get_trial_number(self) -> int | None:
        """Return the current trial number, or None if no trial is active."""
        ...

    def is_connected(self) -> bool:
        """Return whether a live backend connection is established."""
        ...
