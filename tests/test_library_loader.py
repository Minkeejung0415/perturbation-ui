"""End-to-end loader tests for the walking slice: ZIP in -> metadata + arrays out.

Covers LIB-01 (valid ZIP, root or single-top-folder manifest, loads in memory
into metadata and read-only float64 arrays), LIB-02 walking slice (not-a-ZIP,
missing file, malformed YAML become inline issues, never exceptions), and
LIB-07 (variables/profiles discovered from the manifest, including non-A-F
sets and per-variable overrides), per D-17..D-21 and D-23. Qt-free.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import zipfile

import numpy as np
import pytest

from perturbation_ui.backend.library.loader import load_library_zip
from perturbation_ui.backend.library.models import LibraryLoadResult
from perturbation_ui.backend.mock_backend import MockBackend


def test_load_valid_root_library(make_library_zip) -> None:
    result, loaded = load_library_zip(make_library_zip())
    assert result.ok is True
    assert result.issues == ()
    assert loaded is not None
    meta = result.metadata
    assert meta is not None
    assert meta.source_name == "library.zip"
    assert meta.library_version == "1.0"
    assert meta.sample_rate_hz == 1000.0
    assert meta.duration_s == 0.004
    assert meta.sample_count == 4
    assert meta.profiles == ("A", "B")
    assert tuple(v.name for v in meta.variables) == ("force_x", "force_y")
    force_x, force_y = meta.variables
    assert force_x.file == "force_x.csv"
    assert force_x.unit == "N"
    assert force_x.profiles == ("A", "B")
    assert force_x.sample_count == 4
    assert force_x.min_value is None
    assert force_x.max_value is None
    assert force_y.min_value == -5.0
    assert force_y.max_value == 5.0
    assert loaded.metadata == meta


def test_load_valid_nested_library_keeps_manifest_file_names(make_library_zip) -> None:
    result, loaded = load_library_zip(make_library_zip(prefix="my_library/"))
    assert result.ok is True, [i.format_line() for i in result.issues]
    assert loaded is not None
    assert result.metadata is not None
    assert result.metadata.variables[0].file == "force_x.csv"


def test_load_waveforms_are_read_only_float64_arrays(make_library_zip) -> None:
    result, loaded = load_library_zip(make_library_zip())
    assert loaded is not None
    arr = loaded.waveforms[("force_x", "A")]
    assert arr.dtype == np.float64
    assert arr.flags.writeable is False
    np.testing.assert_array_equal(arr, [0.0, 0.1, 0.2, 0.3])
    np.testing.assert_array_equal(loaded.waveforms[("force_y", "B")], [-1.0, -1.5, -2.0, -2.5])
    assert set(loaded.waveforms) == {
        (v, p) for v in ("force_x", "force_y") for p in ("A", "B")
    }


def test_load_result_carries_no_waveform_arrays(make_library_zip) -> None:
    result, _loaded = load_library_zip(make_library_zip())
    field_names = set(LibraryLoadResult.__dataclass_fields__)
    assert field_names == {"ok", "issues", "metadata"}
    assert not hasattr(result, "waveforms")


def test_discover_non_contiguous_profile_set(make_library_zip) -> None:
    manifest = (
        "library_version: '2.3'\n"
        "sample_rate_hz: 1000\n"
        "duration_s: 0.002\n"
        "profiles: [A, C, D]\n"
        "variables:\n"
        "  - {name: elbow_torque, file: elbow.csv, unit: Nm}\n"
        "  - {name: force_x, file: fx.csv, unit: N}\n"
        "  - {name: wrist_angle, file: wrist.csv, unit: deg}\n"
    )
    csv_text = "A,C,D\n1,2,3\n4,5,6\n"
    path = make_library_zip(
        files={
            "manifest.yaml": manifest,
            "elbow.csv": csv_text,
            "fx.csv": csv_text,
            "wrist.csv": csv_text,
        }
    )
    result, loaded = load_library_zip(path)
    assert result.ok is True, [i.format_line() for i in result.issues]
    assert loaded is not None
    meta = result.metadata
    assert meta is not None
    assert meta.profiles == ("A", "C", "D")
    assert tuple(v.name for v in meta.variables) == ("elbow_torque", "force_x", "wrist_angle")
    assert all(v.profiles == ("A", "C", "D") for v in meta.variables)


def test_discover_per_variable_profile_override(make_library_zip) -> None:
    manifest = (
        "library_version: '1.0'\n"
        "sample_rate_hz: 1000\n"
        "duration_s: 0.004\n"
        "profiles: [A, B]\n"
        "variables:\n"
        "  - {name: force_x, file: force_x.csv, unit: N}\n"
        "  - {name: force_y, file: force_y.csv, unit: N, profiles: [A]}\n"
    )
    path = make_library_zip(
        files={
            "manifest.yaml": manifest,
            "force_x.csv": "A,B\n0,1\n0,1\n0,1\n0,1\n",
            "force_y.csv": "A\n0.5\n0.6\n0.7\n0.8\n",
        }
    )
    result, loaded = load_library_zip(path)
    assert result.ok is True, [i.format_line() for i in result.issues]
    assert loaded is not None
    force_x, force_y = result.metadata.variables
    assert force_x.profiles == ("A", "B")
    assert force_y.profiles == ("A",)
    assert ("force_y", "B") not in loaded.waveforms


def test_load_not_a_zip_fails_inline(tmp_path) -> None:
    path = tmp_path / "library.zip"
    path.write_bytes(b"not a zip")
    result, loaded = load_library_zip(path)
    assert result.ok is False
    assert result.metadata is None
    assert loaded is None
    assert len(result.issues) >= 1


def test_load_missing_file_fails_inline(tmp_path) -> None:
    result, loaded = load_library_zip(tmp_path / "library.zip")
    assert result.ok is False
    assert result.metadata is None
    assert loaded is None
    assert len(result.issues) >= 1


def test_load_malformed_yaml_fails_inline(make_library_zip, valid_library_files) -> None:
    valid_library_files["manifest.yaml"] = "variables: [\n"
    result, loaded = load_library_zip(make_library_zip(valid_library_files))
    assert result.ok is False
    assert result.metadata is None
    assert loaded is None
    assert len(result.issues) >= 1
    yaml_issue = result.issues[0]
    assert yaml_issue.file == "manifest.yaml"
    assert "line" in yaml_issue.message


# --- no_repair (LIB-08, D-22): loading never alters, extracts, or holds the archive ---


def _valid_archive(make_library_zip, valid_library_files, tmp_path):
    return make_library_zip()


def _corrupt_archive(make_library_zip, valid_library_files, tmp_path):
    path = tmp_path / "library.zip"
    path.write_bytes(b"not a zip")
    return path


def _zip_slip_archive(make_library_zip, valid_library_files, tmp_path):
    return make_library_zip(raw_entries=[(zipfile.ZipInfo("../evil.csv"), "A,B\n0,1\n")])


def _duplicate_key_archive(make_library_zip, valid_library_files, tmp_path):
    valid_library_files["manifest.yaml"] += "sample_rate_hz: 2000\n"
    return make_library_zip(valid_library_files)


def _nan_archive(make_library_zip, valid_library_files, tmp_path):
    valid_library_files["force_y.csv"] = "A,B\n0.0,-1.0\n0.5,-1.5\n1.0,nan\n1.5,-2.5\n"
    return make_library_zip(valid_library_files)


NO_REPAIR_CASES = [
    pytest.param(_valid_archive, True, id="valid"),
    pytest.param(_corrupt_archive, False, id="corrupt"),
    pytest.param(_zip_slip_archive, False, id="zip_slip"),
    pytest.param(_duplicate_key_archive, False, id="duplicate_yaml_key"),
    pytest.param(_nan_archive, False, id="csv_nan"),
]

_FORBIDDEN_WRITERS = [
    (tempfile, "mkdtemp"),
    (tempfile, "TemporaryDirectory"),
    (tempfile, "NamedTemporaryFile"),
    (zipfile.ZipFile, "extract"),
    (zipfile.ZipFile, "extractall"),
]


def _sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree(root) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


def _forbid_writers(monkeypatch) -> list[str]:
    called: list[str] = []
    for owner, name in _FORBIDDEN_WRITERS:

        def forbidden(*args, _name=name, **kwargs):
            called.append(_name)
            raise AssertionError(f"library loading must never call {_name}")

        monkeypatch.setattr(owner, name, forbidden)
    return called


@pytest.mark.parametrize(("build", "expect_ok"), NO_REPAIR_CASES)
def test_no_repair_archive_bytes_and_directory_unchanged(
    build, expect_ok, make_library_zip, valid_library_files, tmp_path
) -> None:
    zip_path = build(make_library_zip, valid_library_files, tmp_path)
    digest_before = _sha256(zip_path)
    tree_before = _tree(tmp_path)

    result, _loaded = load_library_zip(zip_path)

    assert result.ok is expect_ok, [i.format_line() for i in result.issues]
    assert _sha256(zip_path) == digest_before
    assert _tree(tmp_path) == tree_before


@pytest.mark.parametrize(("build", "expect_ok"), NO_REPAIR_CASES)
def test_no_repair_never_extracts_or_creates_temp_files(
    build, expect_ok, make_library_zip, valid_library_files, tmp_path, monkeypatch
) -> None:
    zip_path = build(make_library_zip, valid_library_files, tmp_path)
    called = _forbid_writers(monkeypatch)

    result, _loaded = load_library_zip(zip_path)

    assert called == []
    assert result.ok is expect_ok


@pytest.mark.parametrize(("build", "expect_ok"), NO_REPAIR_CASES)
def test_no_repair_archive_deletable_immediately_after_load(
    build, expect_ok, make_library_zip, valid_library_files, tmp_path
) -> None:
    zip_path = build(make_library_zip, valid_library_files, tmp_path)

    load_library_zip(zip_path)
    os.remove(zip_path)

    assert not zip_path.exists()


@pytest.mark.parametrize(
    "build", [case.values[0] for case in NO_REPAIR_CASES if not case.values[1]],
    ids=[case.id for case in NO_REPAIR_CASES if not case.values[1]],
)
def test_no_repair_invalid_yields_no_metadata_or_library(
    build, make_library_zip, valid_library_files, tmp_path
) -> None:
    zip_path = build(make_library_zip, valid_library_files, tmp_path)

    result, loaded = load_library_zip(zip_path)

    assert result.ok is False
    assert result.issues
    assert result.metadata is None
    assert loaded is None


def test_no_repair_invalid_load_replaces_previous_valid_library(
    make_library_zip, valid_library_files, tmp_path
) -> None:
    backend = MockBackend()
    assert backend.load_library(str(make_library_zip())).ok is True
    assert backend.get_library_metadata() is not None

    invalid = _nan_archive(make_library_zip, valid_library_files, tmp_path)
    assert backend.load_library(str(invalid)).ok is False

    assert backend.get_library_metadata() is None
