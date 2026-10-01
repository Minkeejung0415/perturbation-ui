"""Backend library-loading contract tests for Plan 02-02.

`BackendInterface` gains `load_library` / `get_library_metadata` /
`clear_library`; `MockBackend` delegates to the library service and retains a
library only after a VALID load (LIB-08). `StubBackend` (conftest) gives UI
tests a configurable load result.
"""

from __future__ import annotations

import pytest

from perturbation_ui.backend.interface import BackendInterface
from perturbation_ui.backend.library.models import (
    LibraryLoadResult,
    LibraryMetadata,
    ValidationIssue,
    VariableInfo,
)
from perturbation_ui.backend.mock_backend import MockBackend


def _metadata() -> LibraryMetadata:
    return LibraryMetadata(
        source_name="library.zip",
        library_version="1.0",
        sample_rate_hz=1000.0,
        duration_s=0.004,
        sample_count=4,
        profiles=("A", "B"),
        variables=(VariableInfo("force_x", "N", "force_x.csv", ("A", "B"), 4),),
    )


def test_protocol_mock_backend_conforms():
    assert isinstance(MockBackend(), BackendInterface)


def test_protocol_stub_backend_conforms(stub_backend):
    assert isinstance(stub_backend, BackendInterface)


def test_protocol_mock_status_getters_unchanged():
    backend = MockBackend()
    assert backend.get_hardware_state() == "N/A (mock)"
    assert backend.get_controller_state() == "N/A (mock)"
    assert backend.get_recording_state() == "NOT RECORDING"
    assert backend.get_experiment_state() == "IDLE"
    assert backend.get_trial_number() is None
    assert backend.is_connected() is False


def test_load_valid_library_retained(make_library_zip):
    backend = MockBackend()
    assert backend.get_library_metadata() is None

    result = backend.load_library(str(make_library_zip()))

    assert result.ok is True
    assert result.issues == ()
    metadata = backend.get_library_metadata()
    assert metadata == result.metadata
    assert len(metadata.variables) == 2
    assert metadata.profiles == ("A", "B")


def test_no_repair_invalid_load_drops_previous_library(make_library_zip):
    backend = MockBackend()
    path = make_library_zip()
    assert backend.load_library(str(path)).ok is True

    path.write_bytes(b"not a zip")
    result = backend.load_library(str(path))

    assert result.ok is False
    assert result.metadata is None
    lines = [issue.format_line() for issue in result.issues]
    assert "library.zip: not a readable ZIP archive" in lines
    assert backend.get_library_metadata() is None


def test_clear_library_after_valid_load(make_library_zip):
    backend = MockBackend()
    assert backend.load_library(str(make_library_zip())).ok is True

    backend.clear_library()

    assert backend.get_library_metadata() is None


def test_load_stub_default_result_is_invalid(stub_backend):
    result = stub_backend.load_library("some/library.zip")

    assert stub_backend.load_calls == ["some/library.zip"]
    assert result.ok is False
    assert [i.message for i in result.issues] == ["stub backend has no load result configured"]
    assert stub_backend.get_library_metadata() is None


def test_load_stub_returns_configured_result(stub_backend):
    metadata = _metadata()
    stub_backend.load_result = LibraryLoadResult(ok=True, issues=(), metadata=metadata)

    result = stub_backend.load_library("lib.zip")

    assert result.metadata is metadata
    assert stub_backend.get_library_metadata() is metadata

    stub_backend.load_result = LibraryLoadResult(
        ok=False, issues=(ValidationIssue("bad", file="x.csv"),), metadata=None
    )
    stub_backend.load_library("lib.zip")
    assert stub_backend.get_library_metadata() is None
    assert stub_backend.load_calls == ["lib.zip", "lib.zip"]


def test_load_stub_raises_configured_exception(stub_backend):
    stub_backend.load_exception = RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        stub_backend.load_library("lib.zip")
    assert stub_backend.load_calls == ["lib.zip"]


def test_clear_stub_records_call(stub_backend):
    stub_backend.metadata = _metadata()

    stub_backend.clear_library()

    assert stub_backend.clear_calls == 1
    assert stub_backend.get_library_metadata() is None


def test_mock_load_raising_loader_clears_previous_library(make_library_zip, monkeypatch):
    # WR-02: an unexpected loader exception must not leave the old library current.
    from perturbation_ui.backend import mock_backend

    backend = MockBackend()
    assert backend.load_library(str(make_library_zip())).ok
    assert backend.get_library_metadata() is not None

    def boom(path):
        raise RuntimeError("boom")

    monkeypatch.setattr(mock_backend, "load_library_zip", boom)
    with pytest.raises(RuntimeError, match="boom"):
        backend.load_library("whatever.zip")
    assert backend.get_library_metadata() is None
