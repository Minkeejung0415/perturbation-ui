"""get_waveform contract tests (PERT-02, LIB-08): exact, read-only, KeyError when absent."""

from __future__ import annotations

import numpy as np
import pytest

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.backend.selection import SelectionModel


@pytest.fixture
def backend(make_library_zip):
    b = MockBackend()
    assert b.load_library(str(make_library_zip())).ok
    return b


def test_exact_columns(backend):
    fx = backend.get_waveform("force_x", "A")
    fy = backend.get_waveform("force_y", "B")
    assert np.array_equal(fx, np.array([0.0, 0.1, 0.2, 0.3]))
    assert np.array_equal(fy, np.array([-1.0, -1.5, -2.0, -2.5]))
    assert fx.dtype == np.float64
    assert len(fx) == backend.get_library_metadata().sample_count


def test_exact_walking_slice(backend):
    model = SelectionModel(backend.get_library_metadata())
    model.select("force_y", "B")
    assert np.array_equal(
        backend.get_waveform("force_y", model.get("force_y")),
        np.array([-1.0, -1.5, -2.0, -2.5]),
    )
    assert model.get("force_x") is None


def test_readonly(backend):
    a = backend.get_waveform("force_x", "A")
    assert a.flags.writeable is False
    with pytest.raises(ValueError):
        a[0] = 1.0
    assert np.array_equal(a, backend.get_waveform("force_x", "A"))


def test_missing_before_load():
    with pytest.raises(KeyError):
        MockBackend().get_waveform("force_x", "A")


def test_missing_after_clear(backend):
    backend.clear_library()
    with pytest.raises(KeyError):
        backend.get_waveform("force_x", "A")


def test_missing_after_invalid_reload(backend, make_library_zip, valid_library_files):
    bad = make_library_zip(
        {**valid_library_files, "force_x.csv": "A,B\n0.0,1.0\nnan,1.1\n0.2,1.2\n0.3,1.3\n"},
        name="bad.zip",
    )
    assert not backend.load_library(str(bad)).ok
    with pytest.raises(KeyError):
        backend.get_waveform("force_x", "A")


def test_missing_unknown_pair(backend):
    with pytest.raises(KeyError):
        backend.get_waveform("force_z", "A")
    with pytest.raises(KeyError):
        backend.get_waveform("force_x", "C")


def test_exact_protocol_conformance(loaded_stub_backend, sample_waveforms):
    assert isinstance(MockBackend(), BackendInterface)
    assert isinstance(loaded_stub_backend, BackendInterface)
    assert (
        loaded_stub_backend.get_waveform("elbow_torque", "D")
        is sample_waveforms[("elbow_torque", "D")]
    )
    with pytest.raises(KeyError):
        loaded_stub_backend.get_waveform("elbow_torque", "B")
