"""The abstract backend contract for the ExpMaster UI.

`BackendInterface` is the ONLY backend contract UI code may import. Widgets and
windows must never import a concrete backend directly (e.g. `MockBackend` or a
future `rclpy` adapter) — a backend is always constructor-injected.

In v1, a `MockBackend` (see `mock_backend.py`) satisfies this Protocol with
honest stub values so the UI can be built and tested before ROS 2 / hardware
integration exists. In v2, a future `rclpy`-backed adapter will implement the
same Protocol, allowing the mock backend to be swapped out without any change
to UI code (see CLAUDE.md's architecture boundary).

`get_experiment_state()` returns `ExperimentState`, a `str`-based `Enum` that
renders identically to plain text, so the status strip displays it unchanged.

Phase 5 adds the run contract: arm a trial from the Experiment Schedule,
advance the executor, and read run progress, run controls and session
records. There is deliberately no start method — a trial starts by itself
when its rest countdown ends. Disarm, Abort, Acknowledge and Reset Session
are the safe-stopping intents; fault injection is a MockBackend-only hook and
deliberately not part of this contract.

Phase 2 puts perturbation-library loading behind this Protocol too: the UI
passes a ZIP path to `load_library` and renders the returned
`LibraryLoadResult` / `LibraryMetadata` DTOs; it never opens or parses the
file itself. Phase 3 exposes read-only waveform arrays through `get_waveform`,
always identified by `(variable, profile)`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from perturbation_ui.backend.experiment.dto import ArmResult, RunControls, RunProgress
from perturbation_ui.backend.experiment.session import TrialRecord
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.library.models import LibraryLoadResult, LibraryMetadata

if TYPE_CHECKING:
    from perturbation_ui.backend.parameters import (
        ParameterSnapshot,
        ParameterUpdate,
        ParameterUpdateResult,
    )
    from perturbation_ui.backend.generator.signals import SyncMsSpec
    import numpy as np
    from perturbation_ui.backend.generator.draft import DraftLibrary
    from perturbation_ui.backend.schedule import ExperimentSchedule


@runtime_checkable
class BackendInterface(Protocol):
    """Contract for anything that can supply live experiment/hardware state."""

    def get_parameters(self) -> ParameterSnapshot:
        """Return applied parameters, load issues, fixed-lock state and the categories editable now."""
        ...

    def update_parameters(self, update: ParameterUpdate) -> ParameterUpdateResult:
        """Validate and apply a staged edit set atomically and persist it; rejected sets change nothing."""
        ...

    def get_synchronization(self) -> SyncMsSpec | None:
        """Return optional synchronization settings, separate from the library."""
        ...

    def set_synchronization(self, spec: SyncMsSpec | None) -> None:
        """Set synchronization while unlocked; validate trial timing at ARM."""
        ...

    def get_hardware_state(self) -> str:
        """Return the current hardware connection/state as display text."""
        ...

    def get_controller_state(self) -> str:
        """Return the current ros2_control controller state as display text."""
        ...

    def get_recording_state(self) -> str:
        """Return the current data-recording state as display text."""
        ...

    def get_experiment_state(self) -> ExperimentState:
        """Return the current experiment state-machine state (a str-based Enum)."""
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

    def arm_trial(self, schedule: "ExperimentSchedule", trial_index: int | None = None) -> ArmResult:
        """Compile the schedule and arm one trial; refusals change no state."""
        ...

    def arm_schedule(self, schedule: "ExperimentSchedule") -> ArmResult:
        """Compile all trials, count down three seconds, then run the full schedule."""
        ...

    def advance(self) -> None:
        """Advance the mock executor from the current clock; called by the UI tick.

        Real backends treat this as a status poll only — it is never a real-time control loop, which lives in the ros2_control controller (CLAUDE.md real-time boundary).
        """
        ...

    def disarm(self) -> bool:
        """ARMED → READY without a record; an illegal request returns False and changes nothing."""
        ...

    def abort(self) -> bool:
        """ARMED/RUNNING → ABORTED with zero output at once; an illegal request returns False and changes nothing."""
        ...

    def acknowledge(self) -> bool:
        """ABORTED/ERROR → READY (IDLE without a library); an illegal request returns False and changes nothing."""
        ...

    def reset_session(self) -> bool:
        """Clear the session records from READY/COMPLETE with attempts; an illegal request returns False and changes nothing."""
        ...

    def get_run_progress(self) -> RunProgress:
        """Return the armed/running trial's progress, or an idle snapshot."""
        ...

    def get_run_controls(self) -> RunControls:
        """The single source for every run button's enabled state."""
        ...

    def get_session_records(self) -> tuple[TrialRecord, ...]:
        """Return every finished trial attempt of the current session, oldest first."""
        ...

    def add_state_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        """Register a no-argument callback fired after every committed state, session or library change; returns an unsubscribe callable."""
        ...
