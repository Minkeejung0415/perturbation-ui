"""Keeps examples/sample_library VALID in both ZIP layouts researchers produce.

The sample folder is committed as plain text (no .zip); this test zips it into
tmp_path with entries at the archive root and under a single top-level folder
(the Windows Explorer "Send to > Compressed (zipped) folder" layout), then
checks the loader can load it and discover its variables and profiles.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from perturbation_ui.backend.library.loader import load_library_zip

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "examples" / "sample_library"


def _zip_sample(dest: Path, prefix: str) -> Path:
    files = sorted(p for p in SAMPLE_DIR.iterdir() if p.is_file())
    assert files, f"no sample library files found in {SAMPLE_DIR}"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, arcname=prefix + path.name)
    return dest


@pytest.mark.parametrize("prefix", ["", "sample_library/"], ids=["root", "nested"])
def test_sample_library_loads_and_discovers_variables(tmp_path: Path, prefix: str) -> None:
    archive = _zip_sample(tmp_path / "sample_library.zip", prefix)
    result, loaded = load_library_zip(archive)

    assert result.ok is True, [i.format_line() for i in result.issues]
    assert loaded is not None
    meta = result.metadata
    assert meta is not None
    assert meta.sample_count == 200
    assert meta.sample_rate_hz == 100.0
    assert meta.duration_s == 2.0
    assert meta.profiles == ("A", "B", "C", "D", "E", "F")
    assert tuple(v.name for v in meta.variables) == ("force_x", "force_y", "elbow_torque")

    by_name = {v.name: v for v in meta.variables}
    assert by_name["force_x"].profiles == ("A", "B", "C", "D", "E", "F")
    assert by_name["force_y"].profiles == ("A", "B", "C", "D", "E", "F")
    assert by_name["elbow_torque"].profiles == ("A", "C", "D")
    assert (by_name["force_x"].min_value, by_name["force_x"].max_value) == (-20.0, 20.0)
    assert (by_name["force_y"].min_value, by_name["force_y"].max_value) == (None, None)
    assert (by_name["elbow_torque"].min_value, by_name["elbow_torque"].max_value) == (-15.0, 15.0)

    expected_keys = {(v.name, p) for v in meta.variables for p in v.profiles}
    assert set(loaded.waveforms) == expected_keys
    for arr in loaded.waveforms.values():
        assert arr.shape == (200,)
        assert arr.flags.writeable is False
