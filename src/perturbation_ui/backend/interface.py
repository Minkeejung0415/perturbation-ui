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

Phase 2 puts perturbation-library loading behind this Protocol too: the UI
passes a ZIP path to `load_library` and renders the returned
`LibraryLoadResult` / `LibraryMetadata` DTOs; it never opens or parses the
file itself. Phase 3 exposes read-only waveform arrays through `get_waveform`,
always identified by `(variable, profile)`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from perturbation_ui.backend.library.models import LibraryLoadResult, LibraryMetadata

if TYPE_CHECKING:
    import numpy as np
    from perturbation_ui.backend.generator.draft import DraftLibrary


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

    def load_library(self, path: str) -> LibraryLoadResult:
        """Load and strictly validate the library ZIP at `path`."""
        ...

    def get_library_metadata(self) -> LibraryMetadata | None:
        """Return the currently loaded VALID library's metadata, or None."""
        ...

    def clear_library(self) -> None:
        """Drop any currently loaded library."""
        ...

    def set_working_library(self, draft: "DraftLibrary") -> LibraryLoadResult:
        """Validate and publish an in-memory library without writing files."""
        ...

    def get_waveform(self, variable: str, profile: str) -> np.ndarray:
        """Return the read-only float64 waveform for (variable, profile); raises KeyError if no VALID library is loaded or the pair does not exist."""
        ...
