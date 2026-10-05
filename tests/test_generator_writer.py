"""Library writer: round trip through the real loader and MockBackend.

Covers GEN-06, GEN-07, D-02, D-03 (overwrite safety), D-11.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pytest
import yaml

from perturbation_ui.backend.generator import writer
from perturbation_ui.backend.generator.draft import (
    DraftLibrary,
    add_profile,
    add_variable,
    new_draft,
    set_timing,
)
from perturbation_ui.backend.generator.writer import (
    INTERNAL_ERROR_LINE,
    LibraryWriteError,
    build_library_members,
    ensure_zip_suffix,
    write_library_zip,
)
from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.library.models import LibraryLoadResult, ValidationIssue
from perturbation_ui.backend.mock_backend import MockBackend

N = 2000


def _wave(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.normal(size=N) * 0.1 + np.sin(np.linspace(0, 6.28 * seed, N))


def _draft() -> DraftLibrary:
    d = set_timing(new_draft(), 1000.0, 2.0)
    d = add_variable(d, "force_x", "N", -5.0, 5.0)
    d = add_variable(d, "force_y", "N")
    for seed in (1, 2, 3):
        d, _ = add_profile(d, "force_x", _wave(seed), "s")
    for seed in (4, 5):
        d, _ = add_profile(d, "force_y", _wave(seed), "s")
    return d


def test_round_trip_bit_exact(tmp_path: Path) -> None:
    d = _draft()
    out = write_library_zip(d, tmp_path / "lib.zip")
    result, loaded = load_library_zip(out)
    assert result.ok, [i.format_line() for i in result.issues]
    assert loaded is not None
    for var in d.variables:
        for p in var.profiles:
            assert np.array_equal(loaded.waveforms[(var.name, p.letter)], p.values)


def test_round_trip_through_mock_backend(tmp_path: Path) -> None:
    d = _draft()
    out = write_library_zip(d, tmp_path / "lib.zip")
    result = MockBackend().load_library(str(out))
    assert result.ok is True, [i.format_line() for i in result.issues]
    assert result.metadata is not None
    got = {v.name: v.profiles for v in result.metadata.variables}
    assert got == {"force_x": ("A", "B", "C"), "force_y": ("A", "B")}


def test_archive_layout_and_manifest(tmp_path: Path) -> None:
    out = write_library_zip(_draft(), tmp_path / "lib.zip")
    with zipfile.ZipFile(out) as zf:
        assert zf.namelist() == ["manifest.yaml", "force_x.csv", "force_y.csv"]
        manifest = yaml.safe_load(zf.read("manifest.yaml"))
        csv_x = zf.read("force_x.csv")
    assert list(manifest) == ["library_version", "sample_rate_hz", "duration_s", "profiles", "variables"]
    assert manifest["library_version"] == "1.0"
    assert manifest["profiles"] == ["A", "B", "C"]
    vx, vy = manifest["variables"]
    assert vx == {
        "name": "force_x",
        "file": "force_x.csv",
        "unit": "N",
        "profiles": ["A", "B", "C"],
        "min_value": -5.0,
        "max_value": 5.0,
    }
    assert "min_value" not in vy and "max_value" not in vy
    assert vy["profiles"] == ["A", "B"]
    assert not csv_x.startswith(b"\xef\xbb\xbf")
    text = csv_x.decode("utf-8")
    assert "np.float64" not in text and "\r" not in text
    lines = text.split("\n")
    assert lines[0] == "A,B,C"
    assert lines[-1] == "" and len(lines) == N + 2


def test_byte_identical_rewrite(tmp_path: Path) -> None:
    d = _draft()
    a = write_library_zip(d, tmp_path / "a.zip")
    b = write_library_zip(d, tmp_path / "b.zip")
    assert a.read_bytes() == b.read_bytes()


def test_no_tmp_left_after_success(tmp_path: Path) -> None:
    write_library_zip(_draft(), tmp_path / "lib.zip")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["lib.zip"]


def test_self_validation_failure_keeps_existing_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "lib.zip"
    target.write_bytes(b"previous content")
    issue = ValidationIssue("boom", file="force_x.csv")
    monkeypatch.setattr(
        writer, "load_library_zip", lambda p: (LibraryLoadResult(False, (issue,), None), None)
    )
    with pytest.raises(LibraryWriteError) as exc:
        write_library_zip(_draft(), target)
    assert exc.value.lines == (INTERNAL_ERROR_LINE, "force_x.csv: boom")
    assert target.read_bytes() == b"previous content"
    assert [p.name for p in tmp_path.iterdir()] == ["lib.zip"]


def test_replace_permission_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "lib.zip"

    def boom(src: object, dst: object) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(writer.os, "replace", boom)
    with pytest.raises(LibraryWriteError) as exc:
        write_library_zip(_draft(), target)
    assert exc.value.lines == (
        f"{target}: could not be written (file is in use). "
        "Close any program using the file and try again.",
    )
    assert list(tmp_path.iterdir()) == []


def test_entry_cap_names_file_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "MAX_ENTRY_UNCOMPRESSED_BYTES", 10)
    target = tmp_path / "lib.zip"
    with pytest.raises(LibraryWriteError) as exc:
        write_library_zip(_draft(), target)
    joined = "\n".join(exc.value.lines)
    assert ".csv" in joined and "limit" in joined
    assert list(tmp_path.iterdir()) == []


def test_manifest_total_and_entry_count_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    d = _draft()
    monkeypatch.setattr(limits, "MAX_MANIFEST_BYTES", 5)
    with pytest.raises(LibraryWriteError) as exc:
        build_library_members(d)
    assert "manifest.yaml" in exc.value.lines[0]
    monkeypatch.undo()
    monkeypatch.setattr(limits, "MAX_TOTAL_UNCOMPRESSED_BYTES", 100)
    with pytest.raises(LibraryWriteError):
        build_library_members(d)
    monkeypatch.undo()
    monkeypatch.setattr(limits, "MAX_ARCHIVE_ENTRIES", 2)
    with pytest.raises(LibraryWriteError):
        build_library_members(d)


def test_draft_with_problems_writes_nothing(tmp_path: Path) -> None:
    d = add_variable(new_draft(), "force_x", "N")
    with pytest.raises(LibraryWriteError) as exc:
        write_library_zip(d, tmp_path / "lib.zip")
    assert exc.value.lines == ("force_x: generate at least one profile",)
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(LibraryWriteError) as exc2:
        write_library_zip(new_draft(), tmp_path / "lib.zip")
    assert exc2.value.lines == ("Library: add at least one variable",)


def test_ensure_zip_suffix() -> None:
    assert ensure_zip_suffix("a/lib") == "a/lib.zip"
    assert ensure_zip_suffix("a/lib.ZIP") == "a/lib.ZIP"
    assert ensure_zip_suffix("a/lib.zip.txt") == "a/lib.zip.txt.zip"
