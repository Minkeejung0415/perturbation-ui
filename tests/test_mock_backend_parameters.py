"""MockBackend parameter wiring: persistence and Fixed/Before lock latching."""

from __future__ import annotations

import pytest
import yaml

from perturbation_ui.backend.experiment.state import ExperimentState as S
from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.parameters import ParameterUpdate, default_parameters_path

FIXED = {"leg_length": "0.9"}
BEFORE = {"footplate_scaling": "1.5"}


@pytest.fixture
def backend(fake_clock):
    return MockBackend(clock=fake_clock)


@pytest.fixture
def loaded(backend, sample_library_zip):
    assert backend.load_library(str(sample_library_zip)).ok
    return backend


@pytest.fixture
def schedule(schedule_factory, loaded):
    names = [v.name for v in loaded.get_library_metadata().variables]
    return schedule_factory(names, rest_s=1.0, step_s=0.5)


def _upd(backend, values):
    return backend.update_parameters(ParameterUpdate(values=values))


def test_default_path_is_env_path(tmp_path):
    assert default_parameters_path() == tmp_path / "parameters.yaml"


def test_defaults_then_persist_and_reload(backend, tmp_path):
    snap = backend.get_parameters()
    assert snap.load_issues == () and snap.source_path == str(tmp_path / "parameters.yaml")
    assert _upd(backend, {"inverted_pendulum.viscosity": "300"}).ok
    doc = yaml.safe_load((tmp_path / "parameters.yaml").read_text(encoding="utf-8"))
    assert doc["inverted_pendulum"]["ros__parameters"]["viscosity"] == 300.0
    again = MockBackend()
    assert {p.key: p.value for p in again.get_parameters().parameters}["inverted_pendulum.viscosity"] == 300.0


def test_protocol_conformance(backend, stub_backend):
    assert isinstance(backend, BackendInterface)
    assert isinstance(stub_backend, BackendInterface)


def test_fixed_editable_when_ready_locks_after_arm_and_survives_completion(
    loaded, schedule, fake_clock, run_until
):
    assert loaded.get_experiment_state() is S.READY
    assert _upd(loaded, FIXED).ok
    assert loaded.arm_trial(schedule).ok
    assert not _upd(loaded, FIXED).ok
    run_until(loaded.advance, loaded.get_experiment_state, fake_clock)
    assert loaded.get_experiment_state() is S.COMPLETE
    assert loaded.get_parameters().fixed_locked
    assert not _upd(loaded, FIXED).ok
    assert _upd(loaded, BEFORE).ok


def test_before_locked_while_armed_and_running_unlocked_after_complete(
    loaded, schedule, fake_clock, run_until
):
    assert loaded.arm_trial(schedule).ok
    assert loaded.get_experiment_state() is S.ARMED
    for key in ("footplate_scaling", "torque_addition", "delay_ap"):
        assert not _upd(loaded, {key: "1"}).ok
    fake_clock.advance(1.2)
    loaded.advance()
    assert loaded.get_experiment_state() is S.RUNNING
    assert not _upd(loaded, BEFORE).ok
    run_until(loaded.advance, loaded.get_experiment_state, fake_clock)
    assert _upd(loaded, BEFORE).ok


def test_reset_session_unlocks_fixed(loaded, schedule, fake_clock, run_until):
    assert loaded.arm_trial(schedule).ok
    run_until(loaded.advance, loaded.get_experiment_state, fake_clock)
    assert loaded.reset_session() is True
    assert not loaded.get_parameters().fixed_locked
    assert _upd(loaded, FIXED).ok


def test_load_and_clear_library_unlock_fixed(loaded, schedule, sample_library_zip):
    assert loaded.arm_trial(schedule).ok
    assert loaded.disarm()
    assert loaded.get_parameters().fixed_locked
    loaded.clear_library()
    assert not loaded.get_parameters().fixed_locked
    assert loaded.load_library(str(sample_library_zip)).ok
    assert loaded.arm_trial(schedule).ok
    assert loaded.disarm()
    assert loaded.get_parameters().fixed_locked
    assert loaded.load_library(str(sample_library_zip)).ok
    assert not loaded.get_parameters().fixed_locked


def test_set_working_library_does_not_unlock(loaded, schedule):
    from perturbation_ui.backend.generator import draft as model

    assert loaded.arm_trial(schedule).ok
    assert loaded.disarm()
    assert loaded.get_parameters().fixed_locked
    loaded.set_working_library(model.add_variable(model.new_draft(), "force", "N", -1, 1))
    assert loaded.get_parameters().fixed_locked


def test_failed_arm_does_not_lock(loaded, schedule_factory):
    bad = schedule_factory(["no_such_variable"])
    result = loaded.arm_trial(bad)
    assert not result.ok
    assert not loaded.get_parameters().fixed_locked
