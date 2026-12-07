"""Mock backend implementation used until a real rclpy adapter exists.

Values are deliberately plain, honest, enum-style stub text (D-03) — never
invented friendly copy — so a researcher can never mistake mock output for
live hardware or experiment state.

Library loading is real: it delegates to the Qt-free library service, so the
mock validates perturbation libraries exactly as a production backend would.
The experiment state machine and schedule executor are real too (Phase 5):
RUNNING is simulated from an injected clock, with no hardware involved.
"""

from __future__ import annotations

import time
import math
from dataclasses import replace
from pathlib import Path
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING
from perturbation_ui.backend.generator.signals import SyncMsSpec, resolve_seed
from perturbation_ui.backend.synchronization import prepare_synchronization
from perturbation_ui.backend.parameters import ParameterStore, default_parameters_path

from perturbation_ui.backend.experiment.controller import (
    ExperimentController,
    LibraryLockedError,
)
from perturbation_ui.backend.experiment.dto import ArmResult, RunControls, RunProgress
from perturbation_ui.backend.experiment.executor import Clock
from perturbation_ui.backend.experiment.session import TrialRecord
from perturbation_ui.backend.experiment.state import ACTIVE_STATES, ExperimentState
from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.library.models import (
    LibraryLoadResult,
    LibraryMetadata,
    LoadedLibrary,
)

if TYPE_CHECKING:
    import numpy as np
    from perturbation_ui.backend.schedule import ExperimentSchedule


class MockBackend:
    """A `BackendInterface`-satisfying backend with a simulated experiment run.

    Only `perturbation_ui.main` (the composition root) may import this class.
    """

    def __init__(
        self, clock: Clock | None = None, executor_factory=None, hardware_status=None,
        parameters_path=None, *, controller_label: str = "N/A (mock)"
    ) -> None:
        """Tests inject a FakeClock; the app uses time.monotonic.

        Only this module and main.py may read wall time (D-16).
        executor_factory(clock, get_metadata) replaces the PC-clock mock executor and
        hardware_status() -> (text, connected) reports real hardware; main.py passes
        both to play trials on the myRIO (backend/myrio_executor.py).
        """
        self._hardware_status = hardware_status
        self._controller_label = controller_label
        self._parameters = ParameterStore(Path(parameters_path) if parameters_path else default_parameters_path())
        self._library: LoadedLibrary | None = None
        self._clock: Clock = clock if clock is not None else time.monotonic
        self._synchronization: SyncMsSpec | None = None
        executor = (executor_factory(self._clock, lambda: self._library.metadata if self._library else None)
                    if executor_factory is not None else None)
        self._controller = ExperimentController(
            self._clock, lambda: self._library,
            lambda plan: prepare_synchronization(plan, self._synchronization),
            executor,
        )

    def get_synchronization(self) -> SyncMsSpec | None:
        return self._synchronization

    def set_synchronization(self, spec: SyncMsSpec | None) -> None:
        self._assert_library_change_allowed()
        if spec is not None:
            if not isinstance(spec, SyncMsSpec):
                raise ValueError("Synchronization requires SyncMs settings")
            # Trial duration/rate are validated for every prepared trial at ARM.
            if (isinstance(spec.sync_duration_s, bool) or not math.isfinite(spec.sync_duration_s)
                    or spec.sync_duration_s <= 0 or isinstance(spec.amplitude, bool)
                    or not math.isfinite(spec.amplitude) or spec.amplitude <= 0
                    or spec.amplitude_mode not in ("peak", "rms")
                    or (spec.seed is not None and (isinstance(spec.seed, bool)
                        or not isinstance(spec.seed, int) or spec.seed < 0))):
                raise ValueError("SyncMs requires positive finite pulse/amplitude, peak or rms mode, and a nonnegative integer seed")
            spec = replace(spec, seed=resolve_seed(spec.seed))
        self._synchronization = spec

    def synchronization_output(self) -> float:
        """Mock-only test hook; never routed to perturbation commands."""
        return self._controller.synchronization_output()

    def get_hardware_state(self) -> str:
        return self._hardware_status()[0] if self._hardware_status else "N/A (mock)"

    def get_controller_state(self) -> str:
        return self._controller_label

    def get_recording_state(self) -> str:
        return "RECORDING" if self._controller.state is ExperimentState.RUNNING else "NOT RECORDING"

    def get_experiment_state(self) -> ExperimentState:
        return self._controller.state

    def get_trial_number(self) -> int | None:
        return self._controller.trial_number

    def is_connected(self) -> bool:
        return bool(self._hardware_status and self._hardware_status()[1])

    def _assert_library_change_allowed(self) -> None:
        # Read through the public getter so a substituted state is honoured too.
        if self.get_experiment_state() in ACTIVE_STATES:
            raise LibraryLockedError()

    def load_library(self, path: str) -> LibraryLoadResult:
        self._assert_library_change_allowed()
        try:
            # LIB-08: an INVALID load must never leave a previous library current,
            # including when the loader raises an unexpected exception (WR-02).
            self._library = None
            result, library = load_library_zip(path)
            self._library = library if result.ok else None
            return result
        finally:
            self._controller.on_library_changed(reset_session=True)
            self._parameters.unlock_fixed()

    def get_library_metadata(self) -> LibraryMetadata | None:
        return self._library.metadata if self._library is not None else None

    def clear_library(self) -> None:
        self._assert_library_change_allowed()
        self._library = None
        self._controller.on_library_changed(reset_session=True)
        self._parameters.unlock_fixed()

    def set_working_library(self, draft) -> LibraryLoadResult:
        from perturbation_ui.backend.generator.working import prepare_working_library

        self._assert_library_change_allowed()
        library = prepare_working_library(draft)
        self._library = library
        # D-24: a draft publish edits the session's library; it does not start a new session.
        self._controller.on_library_changed(reset_session=False)
        return LibraryLoadResult(True, (), library.metadata)

    def get_waveform(self, variable: str, profile: str) -> np.ndarray:
        if self._library is None:
            raise KeyError((variable, profile))
        return self._library.waveforms[(variable, profile)]

    def arm_trial(self, schedule: ExperimentSchedule, trial_index: int | None = None) -> ArmResult:
        result = self._controller.arm_trial(schedule, trial_index)
        if result.ok:
            self._parameters.lock_fixed()
        return result

    def arm_schedule(self, schedule: ExperimentSchedule) -> ArmResult:
        result = self._controller.arm_schedule(schedule)
        if result.ok:
            self._parameters.lock_fixed()
        return result

    def get_parameters(self):
        return self._parameters.snapshot(self.get_experiment_state())

    def update_parameters(self, update):
        return self._parameters.update(update, self.get_experiment_state())

    def advance(self) -> None:
        self._controller.advance()

    def disarm(self) -> bool:
        return self._controller.disarm()

    def abort(self) -> bool:
        return self._controller.abort()

    def acknowledge(self) -> bool:
        return self._controller.acknowledge()

    def reset_session(self) -> bool:
        reset = self._controller.reset_session()
        if reset:
            self._parameters.unlock_fixed()
        return reset

    def inject_fault(self, reason: str = "simulated fault") -> bool:
        """Developer/test hook (D-18): forces ERROR while ARMED/RUNNING. Not part of BackendInterface; never called from UI code."""
        return self._controller.fault(reason)

    def commanded_output(self) -> Mapping[str, float]:
        """Test hook: the mock executor's current commanded value per variable (all 0.0 when not running). Not part of BackendInterface; never called from UI code (live output display is out of scope this phase)."""
        return self._controller.commanded_output()

    def get_run_progress(self) -> RunProgress:
        return self._controller.get_run_progress()

    def get_run_controls(self) -> RunControls:
        return self._controller.get_run_controls()

    def get_session_records(self) -> tuple[TrialRecord, ...]:
        return self._controller.records

    def add_state_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        return self._controller.add_listener(callback)
