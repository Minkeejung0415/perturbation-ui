"""Shared pytest fixtures for the ExpMaster test suite.

Sets Qt to run headless (offscreen) before any PySide6 import happens anywhere
in the suite, and provides a StubBackend implementing BackendInterface with
distinctive, non-mock values for round-trip assertions.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import dataclass

import pytest


@dataclass
class StubBackend:
    """A BackendInterface implementation with mutable fields for testing.

    Tests can change a field and call refresh_from_backend() on a widget to
    verify the widget re-reads live backend state rather than caching a
    literal at construction time.
    """

    hardware_state: str
    controller_state: str
    recording_state: str
    experiment_state: str
    trial_number: int | None
    connected: bool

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
