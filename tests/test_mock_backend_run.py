"""MockBackend run contract through BackendInterface (05-02).

Library gating (STATE-03), the library lock under an armed or running trial
(STATE-05, D-02), session reset rules (D-08, D-11, D-24), trial number and
recording state (SCHED-09, D-17) and banner display of the str-enum (D-19).
Fake clock, no sleeps; Qt only for the banner test.
"""

from __future__ import annotations

import numpy as np
import pytest

from perturbation_ui.backend.experiment.controller import LibraryLockedError
from perturbation_ui.backend.experiment.session import Outcome
from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.generator import draft as model
from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.mock_backend import MockBackend

S = ExperimentState
REST_S = 1.0
STEP_S = 0.5


@pytest.fixture
def backend(fake_clock):
    return MockBackend(clock=fake_clock)


@pytest.fixture
def loaded(backend, sample_library_zip):
    result = backend.load_library(str(sample_library_zip))
    assert result.ok, [issue.message for issue in result.issues]
    return backend


@pytest.fixture
def names(loaded):
    return [v.name for v in loaded.get_library_metadata().variables]


@pytest.fixture
def schedule(schedule_factory, names):
    return schedule_factory(names, rest_s=REST_S, step_s=STEP_S)


@pytest.fixture
def arm(loaded, schedule):
    def _arm():
        result = loaded.arm_trial(schedule)
        assert result.ok, result
        assert loaded.get_experiment_state() is S.ARMED
        return loaded

    return _arm


@pytest.fixture
def to_running(arm, fake_clock):
    def _run():
        backend = arm()
        fake_clock.advance(REST_S + 0.01)
        backend.advance()
        assert backend.get_experiment_state() is S.RUNNING
        return backend

    return _run


@pytest.fixture
def complete(loaded, schedule, fake_clock, run_until):
    def _complete():
        assert loaded.arm_trial(schedule).ok
        final = run_until(loaded.advance, loaded.get_experiment_state, fake_clock)
        assert final is S.COMPLETE
        return loaded

    return _complete


@pytest.fixture
def working_draft():
    return model.add_variable(model.new_draft(), "force", "N", -1, 1)


def test_default_constructor_still_works():
    backend = MockBackend()
    state = backend.get_experiment_state()
    assert state == "IDLE"
    assert isinstance(state, ExperimentState)


def test_valid_library_moves_to_ready(backend, sample_library_zip):
    assert backend.get_experiment_state() is S.IDLE
    result = backend.load_library(str(sample_library_zip))
    assert result.ok
    assert backend.get_experiment_state() is S.READY


def test_invalid_library_stays_idle(backend, make_library_zip):
    path = make_library_zip({"manifest.yaml": "library_version: '1.0'\n"})
    result = backend.load_library(str(path))
    assert not result.ok
    assert backend.get_library_metadata() is None
    assert backend.get_experiment_state() is S.IDLE


def test_invalid_library_after_valid_returns_to_idle(loaded, make_library_zip):
    path = make_library_zip({"manifest.yaml": "library_version: '1.0'\n"})
    assert not loaded.load_library(str(path)).ok
    assert loaded.get_library_metadata() is None
    assert loaded.get_experiment_state() is S.IDLE


def test_loader_exception_leaves_idle(loaded, sample_library_zip, monkeypatch):
    def boom(path):
        raise RuntimeError("loader exploded")

    monkeypatch.setattr("perturbation_ui.backend.mock_backend.load_library_zip", boom)
    with pytest.raises(RuntimeError, match="loader exploded"):
        loaded.load_library(str(sample_library_zip))
    assert loaded.get_library_metadata() is None
    assert loaded.get_experiment_state() is S.IDLE


def test_clear_returns_to_idle(loaded):
    loaded.clear_library()
    assert loaded.get_library_metadata() is None
    assert loaded.get_experiment_state() is S.IDLE


def test_full_run_through_protocol(loaded, schedule, fake_clock):
    assert loaded.get_trial_number() is None
    assert loaded.get_recording_state() == "NOT RECORDING"

    result = loaded.arm_trial(schedule)
    assert result.ok
    assert result.trial_index == 1
    assert loaded.get_experiment_state() is S.ARMED
    assert loaded.get_trial_number() == 1
    assert loaded.get_recording_state() == "NOT RECORDING"

    fake_clock.advance(REST_S + 0.01)
    loaded.advance()
    assert loaded.get_experiment_state() is S.RUNNING
    assert loaded.get_trial_number() == 1
    assert loaded.get_recording_state() == "RECORDING"

    fake_clock.advance(STEP_S + 0.01)
    loaded.advance()
    assert loaded.get_experiment_state() is S.COMPLETE
    assert loaded.get_trial_number() is None
    assert loaded.get_recording_state() == "NOT RECORDING"

    records = loaded.get_session_records()
    assert len(records) == 1
    assert records[0].outcome is Outcome.COMPLETE
    assert records[0].trial_index == 1


def _mutate(backend, mutator, sample_library_zip, working_draft):
    if mutator == "load_library":
        backend.load_library(str(sample_library_zip))
    elif mutator == "clear_library":
        backend.clear_library()
    else:
        backend.set_working_library(working_draft)


@pytest.mark.parametrize("mutator", ["load_library", "clear_library", "set_working_library"])
@pytest.mark.parametrize("active", ["ARMED", "RUNNING"])
def test_library_mutations_refused_while_active(
    active, mutator, arm, to_running, sample_library_zip, working_draft, monkeypatch
):
    backend = arm() if active == "ARMED" else to_running()
    state_before = backend.get_experiment_state()
    metadata_before = backend.get_library_metadata()
    waveform_before = backend.get_waveform(metadata_before.variables[0].name, "A")
    loader_calls: list = []

    def spy(path):
        loader_calls.append(path)
        raise AssertionError("loader must not be called while the library is locked")

    monkeypatch.setattr("perturbation_ui.backend.mock_backend.load_library_zip", spy)

    with pytest.raises(LibraryLockedError) as excinfo:
        _mutate(backend, mutator, sample_library_zip, working_draft)

    assert isinstance(excinfo.value, ValueError)
    assert "running" in str(excinfo.value)
    assert backend.get_library_metadata() is metadata_before
    assert backend.get_waveform(metadata_before.variables[0].name, "A") is waveform_before
    assert backend.get_experiment_state() is state_before
    assert loader_calls == []


@pytest.mark.parametrize("mutator", ["load_library", "clear_library"])
def test_load_and_clear_reset_session(mutator, complete, sample_library_zip, working_draft):
    backend = complete()
    assert len(backend.get_session_records()) == 1
    _mutate(backend, mutator, sample_library_zip, working_draft)
    assert backend.get_session_records() == ()
    expected = S.READY if mutator == "load_library" else S.IDLE
    assert backend.get_experiment_state() is expected
    assert backend.get_run_progress().library_reset_notice is True


def test_working_library_publish_keeps_session(complete, working_draft):
    backend = complete()
    backend.set_working_library(working_draft)
    assert len(backend.get_session_records()) == 1
    assert backend.get_experiment_state() is S.COMPLETE
    assert backend.get_run_progress().library_reset_notice is False


def test_clear_library_from_complete_goes_idle(complete):
    backend = complete()
    backend.clear_library()
    assert backend.get_experiment_state() is S.IDLE
    assert backend.get_session_records() == ()


def test_working_library_publish_from_idle_moves_to_ready(backend, working_draft):
    assert backend.get_experiment_state() is S.IDLE
    result = backend.set_working_library(working_draft)
    assert result.ok
    assert backend.get_experiment_state() is S.READY


def test_invalid_working_library_changes_nothing(loaded):
    metadata_before = loaded.get_library_metadata()
    draft = model.add_variable(model.new_draft(), "force", "N", -1, 1)
    invalid, _ = model.add_profile(draft, "force", np.full(2000, 2.0), "unsafe")
    with pytest.raises(ValueError):
        loaded.set_working_library(invalid)
    assert loaded.get_library_metadata() is metadata_before
    assert loaded.get_experiment_state() is S.READY


def test_schedule_locked_only_while_active(backend, sample_library_zip, schedule_factory, fake_clock):
    assert backend.get_run_controls().schedule_locked is False  # IDLE
    backend.load_library(str(sample_library_zip))
    assert backend.get_run_controls().schedule_locked is False  # READY
    names = [v.name for v in backend.get_library_metadata().variables]
    assert backend.arm_trial(schedule_factory(names, rest_s=REST_S, step_s=STEP_S)).ok
    assert backend.get_run_controls().schedule_locked is True  # ARMED
    fake_clock.advance(REST_S + 0.01)
    backend.advance()
    assert backend.get_experiment_state() is S.RUNNING
    assert backend.get_run_controls().schedule_locked is True
    fake_clock.advance(STEP_S + 0.01)
    backend.advance()
    assert backend.get_experiment_state() is S.COMPLETE
    assert backend.get_run_controls().schedule_locked is False


def test_listener_sees_library_and_run_transitions(
    backend, sample_library_zip, schedule_factory, fake_clock
):
    seen: list[ExperimentState] = []
    unsubscribe = backend.add_state_listener(lambda: seen.append(backend.get_experiment_state()))
    backend.load_library(str(sample_library_zip))
    names = [v.name for v in backend.get_library_metadata().variables]
    assert backend.arm_trial(schedule_factory(names, rest_s=REST_S, step_s=STEP_S)).ok
    fake_clock.advance(REST_S + 0.01)
    backend.advance()
    fake_clock.advance(STEP_S + 0.01)
    backend.advance()
    assert seen == [S.READY, S.ARMED, S.RUNNING, S.COMPLETE]

    unsubscribe()
    backend.clear_library()
    assert backend.get_experiment_state() is S.IDLE
    assert seen == [S.READY, S.ARMED, S.RUNNING, S.COMPLETE]


def test_isinstance_protocol(stub_backend):
    assert isinstance(MockBackend(), BackendInterface)
    assert isinstance(stub_backend, BackendInterface)


def test_banner_displays_live_states(qtbot, backend, sample_library_zip, schedule_factory, fake_clock):
    from perturbation_ui.widgets.status_banner import StatusBanner

    banner = StatusBanner(backend)
    qtbot.addWidget(banner)

    def shown():
        banner.refresh_from_backend()
        labels = banner._value_labels
        return labels["experiment"].text(), labels["trial"].text(), labels["recording"].text()

    assert shown() == ("IDLE", "—", "NOT RECORDING")
    backend.load_library(str(sample_library_zip))
    assert shown() == ("READY", "—", "NOT RECORDING")
    names = [v.name for v in backend.get_library_metadata().variables]
    assert backend.arm_trial(schedule_factory(names, rest_s=REST_S, step_s=STEP_S)).ok
    assert shown() == ("ARMED", "1", "NOT RECORDING")
    fake_clock.advance(REST_S + 0.01)
    backend.advance()
    assert shown() == ("RUNNING", "1", "RECORDING")
    fake_clock.advance(STEP_S + 0.01)
    backend.advance()
    assert shown() == ("COMPLETE", "—", "NOT RECORDING")
