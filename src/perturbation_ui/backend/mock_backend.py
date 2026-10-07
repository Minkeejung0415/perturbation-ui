"""Mock backend implementation used until a real rclpy adapter exists.

Values are deliberately plain, honest, enum-style stub text (D-03) — never
invented friendly copy — so a researcher can never mistake mock output for
live hardware or experiment state.

Library loading is real: it delegates to the Qt-free library service, so the
mock validates perturbation libraries exactly as a production backend would.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.library.models import (
    LibraryLoadResult,
    LibraryMetadata,
    LoadedLibrary,
)

if TYPE_CHECKING:
    import numpy as np


class MockBackend:
    """A `BackendInterface`-satisfying backend that returns static stub values.

    Only `perturbation_ui.main` (the composition root) may import this class.
    """

    def __init__(self) -> None:
        self._library: LoadedLibrary | None = None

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

    def load_library(self, path: str) -> LibraryLoadResult:
        # LIB-08: an INVALID load must never leave a previous library current,
        # including when the loader raises an unexpected exception (WR-02).
        self._library = None
        result, library = load_library_zip(path)
        self._library = library if result.ok else None
        return result

    def get_library_metadata(self) -> LibraryMetadata | None:
        return self._library.metadata if self._library is not None else None

    def clear_library(self) -> None:
        self._library = None

    def set_working_library(self, draft) -> LibraryLoadResult:
        from perturbation_ui.backend.generator.working import prepare_working_library

        if self.get_experiment_state() in ("ARMED", "RUNNING"):
            raise ValueError("Cannot change the library while armed or running")
        library = prepare_working_library(draft)
        self._library = library
        return LibraryLoadResult(True, (), library.metadata)

    def get_waveform(self, variable: str, profile: str) -> np.ndarray:
        if self._library is None:
            raise KeyError((variable, profile))
        return self._library.waveforms[(variable, profile)]
