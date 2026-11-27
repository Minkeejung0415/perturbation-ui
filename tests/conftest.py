"""Shared pytest fixtures for the ExpMaster test suite.

Sets Qt to run headless (offscreen) before any PySide6 import happens anywhere
in the suite, and provides a StubBackend implementing BackendInterface with
distinctive, non-mock values for round-trip assertions.

Library tests build perturbation-library ZIPs programmatically in `tmp_path`
via `make_library_zip`; no binary .zip fixtures are committed (LIB-01, D-17).
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture(autouse=True)
def accept_schedule_confirmation(monkeypatch):
    """Run-flow tests model explicit confirmation; cancellation is tested separately."""
    monkeypatch.setattr(
        "perturbation_ui.widgets.tabs.schedule_run_strip.confirm_arm_schedule", lambda *_: True
    )

from perturbation_ui.backend.parameters import ParameterStore
from perturbation_ui.backend.experiment.dto import (
    ARM_REFUSED_STATE,
    ArmResult,
    RunControls,
    RunProgress,
)
from perturbation_ui.backend.library.models import (
    LibraryLoadResult,
    LibraryMetadata,
    ValidationIssue,
    VariableInfo,
)

# Minimal valid library (D-18/D-19/D-20): uppercase profile letters, profile-only
# CSV columns (no time column), fs=1000 Hz x 0.004 s -> N=4 samples per column.
VALID_MANIFEST = (
    "library_version: '1.0'\n"
    "sample_rate_hz: 1000\n"
    "duration_s: 0.004\n"
    "profiles: [A, B]\n"
    "variables:\n"
    "  - {name: force_x, file: force_x.csv, unit: N}\n"
    "  - {name: force_y, file: force_y.csv, unit: N, min_value: -5.0, max_value: 5.0}\n"
)
VALID_FILES: dict[str, str | bytes] = {
    "manifest.yaml": VALID_MANIFEST,
    "force_x.csv": "A,B\n0.0,1.0\n0.1,1.1\n0.2,1.2\n0.3,1.3\n",
    "force_y.csv": "A,B\n0.0,-1.0\n0.5,-1.5\n1.0,-2.0\n1.5,-2.5\n",
}


@pytest.fixture
def valid_library_files() -> dict[str, str | bytes]:
    """A fresh, mutable copy of VALID_FILES for per-test edits."""
    return dict(VALID_FILES)


@pytest.fixture
def make_library_zip(tmp_path):
    """Factory writing a library ZIP into tmp_path and returning its Path.

    `files` maps archive names to str/bytes content (defaults to VALID_FILES),
    each written under `prefix`. `raw_entries` is a sequence of pre-built
    `(ZipInfo, content)` pairs for names the plain API cannot express.
    """

    def _make(files=None, *, name="library.zip", prefix="", raw_entries=()):
        path = tmp_path / name
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for arcname, content in (VALID_FILES if files is None else files).items():
                zf.writestr(prefix + arcname, content)
            for info, content in raw_entries:
                zf.writestr(info, content)
        return path

    return _make


@dataclass
class StubBackend:
    """A BackendInterface implementation with mutable fields for testing.

    Tests can change a field and call refresh_from_backend() on a widget to
    verify the widget re-reads live backend state rather than caching a
    literal at construction time.

    Library loading is configurable: `load_result` is returned (a default
    INVALID result when None), `load_exception` is raised if set, and every
    call is recorded in `load_calls` / `clear_calls`.
    """

    hardware_state: str
    controller_state: str
    recording_state: str
    experiment_state: str
    trial_number: int | None
    connected: bool
    load_result: LibraryLoadResult | None = None
    load_exception: Exception | None = None
    load_calls: list[str] = field(default_factory=list)
    clear_calls: int = 0
    metadata: LibraryMetadata | None = None
    waveforms: dict = field(default_factory=dict)
    run_controls: RunControls | None = None
    run_progress: RunProgress | None = None
    session_records: tuple = ()
    arm_result: ArmResult | None = None
    arm_calls: list = field(default_factory=list)
    advance_calls: int = 0
    listeners: list = field(default_factory=list)
    disarm_calls: int = 0
    abort_calls: int = 0
    acknowledge_calls: int = 0
    reset_calls: int = 0
    intent_result: bool = True
    synchronization: object = None
    parameter_store: ParameterStore = field(default_factory=lambda: ParameterStore(None))
    parameter_update_calls: list = field(default_factory=list)

    def get_parameters(self):
        return self.parameter_store.snapshot(self.experiment_state)

    def update_parameters(self, update):
        self.parameter_update_calls.append(update)
        return self.parameter_store.update(update, self.experiment_state)

    def get_synchronization(self):
        return self.synchronization

    def set_synchronization(self, spec):
        self.synchronization = spec

    def arm_schedule(self, schedule):
        return self.arm_trial(schedule, 1)

    def get_hardware_state(self) -> str:
        return self.hardware_state

    def get_controller_state(self) -> str:
        return self.controller_state

    def get_recording_state(self) -> str:
        return self.recording_state

    def get_experiment_state(self) -> str:
        return self.experiment_state

    def get_trial_number(self) -> int | None:
        return self.trial_number

    def is_connected(self) -> bool:
        return self.connected

    def load_library(self, path: str) -> LibraryLoadResult:
        self.load_calls.append(path)
        if self.load_exception is not None:
            raise self.load_exception
        result = self.load_result
        if result is None:
            result = LibraryLoadResult(
                ok=False,
                issues=(ValidationIssue("stub backend has no load result configured"),),
                metadata=None,
            )
        self.metadata = result.metadata if result.ok else None
        return result

    def get_library_metadata(self) -> LibraryMetadata | None:
        return self.metadata

    def set_working_library(self, draft):
        from perturbation_ui.backend.generator.working import prepare_working_library
        library = prepare_working_library(draft)
        self.metadata = library.metadata
        self.waveforms = dict(library.waveforms)
        return LibraryLoadResult(True, (), self.metadata)

    def clear_library(self) -> None:
        self.clear_calls += 1
        self.metadata = None
        self.waveforms = {}

    def get_waveform(self, variable: str, profile: str) -> np.ndarray:
        return self.waveforms[(variable, profile)]

    def arm_trial(self, schedule, trial_index=None) -> ArmResult:
        self.arm_calls.append((schedule, trial_index))
        if self.arm_result is not None:
            return self.arm_result
        return ArmResult(False, (), ARM_REFUSED_STATE)

    def advance(self) -> None:
        self.advance_calls += 1

    def disarm(self) -> bool:
        self.disarm_calls += 1
        return self.intent_result

    def abort(self) -> bool:
        self.abort_calls += 1
        return self.intent_result

    def acknowledge(self) -> bool:
        self.acknowledge_calls += 1
        return self.intent_result

    def reset_session(self) -> bool:
        self.reset_calls += 1
        return self.intent_result

    def get_run_controls(self) -> RunControls:
        # Default keeps every pre-Phase-5 widget test unchanged: only library changes allowed.
        if self.run_controls is not None:
            return self.run_controls
        return RunControls(
            can_arm=False,
            can_disarm=False,
            can_abort=False,
            can_acknowledge=False,
            can_reset_session=False,
            schedule_locked=False,
            can_change_library=True,
            timer_needed=False,
        )

    def get_run_progress(self) -> RunProgress:
        if self.run_progress is not None:
            return self.run_progress
        return RunProgress(
            state=self.experiment_state,
            trial_index=None,
            trial_count=None,
            step_index=None,
            step_count=None,
            elapsed_s=0.0,
            trial_duration_s=0.0,
            rest_s=None,
            rest_remaining_s=None,
            samples_played=0,
            sample_count=0,
            library_reset_notice=False,
        )

    def get_session_records(self) -> tuple:
        return self.session_records

    def add_state_listener(self, callback):
        self.listeners.append(callback)

        def unsubscribe() -> None:
            if callback in self.listeners:
                self.listeners.remove(callback)

        return unsubscribe

    def notify(self) -> None:
        """Test helper: fire every registered state listener."""
        for callback in list(self.listeners):
            callback()


@pytest.fixture(autouse=True)
def _isolated_parameters_file(monkeypatch, tmp_path):
    """No test may read or write the real per-user parameters file."""
    monkeypatch.setattr(
        "perturbation_ui.backend.parameters.SCHEMA_PATH",
        Path(__file__).parent / "fixtures" / "parameter_schema_full.yaml",
    )
    monkeypatch.setenv("EXPMASTER_PARAMETERS_PATH", str(tmp_path / "parameters.yaml"))


@pytest.fixture
def stub_backend() -> StubBackend:
    return StubBackend(
        hardware_state="CONNECTED",
        controller_state="ACTIVE",
        recording_state="RECORDING",
        experiment_state="RUNNING",
        trial_number=7,
        connected=True,
    )


@pytest.fixture
def sample_metadata() -> LibraryMetadata:
    """Three-variable library metadata with per-variable profile sets."""
    return LibraryMetadata(
        source_name="sample.zip",
        library_version="1.0",
        sample_rate_hz=100.0,
        duration_s=2.0,
        sample_count=200,
        profiles=("A", "B", "C", "D"),
        variables=(
            VariableInfo("force_x", "N", "force_x.csv", ("A", "B", "C"), 200, -20.0, 20.0),
            VariableInfo("force_y", "N", "force_y.csv", ("A", "B", "C"), 200, None, None),
            VariableInfo(
                "elbow_torque", "Nm", "elbow_torque.csv", ("A", "C", "D"), 200, -15.0, 15.0
            ),
        ),
    )


@pytest.fixture
def sample_waveforms(sample_metadata) -> dict[tuple[str, str], np.ndarray]:
    """Read-only float64 waveforms keyed by (variable, profile)."""
    t = np.arange(200) / 100.0
    shapes = {
        "A": np.zeros(200),
        "B": 5.0 * np.sin(2 * np.pi * t),
        "C": 10.0 * np.sin(np.pi * t),
        "D": np.where(t < 1, 0.0, 5.0),
    }
    out: dict[tuple[str, str], np.ndarray] = {}
    for var in sample_metadata.variables:
        scale = 0.5 if var.name == "force_y" else 1.0
        for prof in var.profiles:
            arr = np.ascontiguousarray(scale * shapes[prof], dtype=np.float64)
            arr.flags.writeable = False
            out[(var.name, prof)] = arr
    return out


@pytest.fixture
def loaded_stub_backend(stub_backend, sample_metadata, sample_waveforms) -> StubBackend:
    stub_backend.metadata = sample_metadata
    stub_backend.waveforms = sample_waveforms
    return stub_backend


SAMPLE_LIBRARY_DIR = Path(__file__).resolve().parent.parent / "examples" / "sample_library"


class FakeClock:
    """Injected monotonic clock for Phase 5 executor tests (no sleeps).

    Starts at 1000.0 so zero is never a special case.
    """

    def __init__(self, t: float = 1000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def sample_library_zip(tmp_path) -> Path:
    """The shipped examples/sample_library zipped into tmp_path (files at the root)."""
    files = sorted(p for p in SAMPLE_LIBRARY_DIR.iterdir() if p.is_file())
    assert files, f"no library files found in {SAMPLE_LIBRARY_DIR}"
    dest = tmp_path / "sample_library.zip"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, arcname=path.name)
    return dest


@pytest.fixture
def sample_library(sample_library_zip):
    """LoadedLibrary for the shipped sample library (100 Hz, 2.0 s, 3 variables)."""
    from perturbation_ui.backend.library.loader import load_library_zip

    result, library = load_library_zip(sample_library_zip)
    assert result.ok, [issue.message for issue in result.issues]
    assert library is not None
    return library


@pytest.fixture
def schedule_factory():
    """Build an ExperimentSchedule where every step maps names[0] -> profile, others -> None."""
    from perturbation_ui.backend.schedule import ExperimentSchedule, ScheduleStep, Trial

    def make(names, *, trials=1, steps=1, step_s=0.5, rest_s=0.0, profile=None):
        names = list(names)
        perturbations = dict.fromkeys(names)
        if names:
            perturbations[names[0]] = profile
        step = ScheduleStep(step_s, perturbations)
        trial = Trial(tuple(step for _ in range(steps)), rest_s)
        return ExperimentSchedule(tuple(trial for _ in range(trials)))

    return make


@pytest.fixture
def run_until():
    """Advance the clock and call advance() while the state is ARMED or RUNNING."""

    def run(advance, get_state, clock, *, step_s=0.05, max_s=10_000.0):
        deadline = clock.t + max_s
        while str(get_state()) in ("ARMED", "RUNNING"):
            assert clock.t < deadline, "run_until exceeded max_s"
            clock.advance(step_s)
            advance()
        return get_state()

    return run
