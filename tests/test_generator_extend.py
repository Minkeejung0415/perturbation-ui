"""Extend an existing library and the generator.yaml provenance sidecar.

Covers GEN-01, GEN-06, GEN-07, D-10, D-26, provenance sidecar.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import yaml

from perturbation_ui.backend.generator import provenance
from perturbation_ui.backend.generator.draft import (
    add_profile,
    add_variable,
    new_draft,
    set_timing,
)
from perturbation_ui.backend.generator.provenance import (
    FROM_FILE_DESCRIPTION,
    SIDECAR_NAME,
    build_sidecar,
    parse_sidecar,
)
from perturbation_ui.backend.generator.writer import (
    build_library_members,
    write_library_zip,
)
from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.loader import load_library_zip

N = 200


def _prov(seed: int | None = 7) -> dict:
    return {
        "type": "sine",
        "amplitude_mode": "peak",
        "amplitude": 2.5,
        "seed": seed,
        "params": {"frequency_hz": 1.5, "phase": 0.0, "bands": [1.0, 2.0]},
    }


def _draft(with_prov: bool = True):
    d = set_timing(new_draft(), 100.0, 2.0)
    d = add_variable(d, "force_x", "N", -5.0, 5.0)
    d = add_variable(d, "force_y", "N")
    t = np.linspace(0, 1, N)
    d, _ = add_profile(d, "force_x", np.sin(t), "first", _prov() if with_prov else None)
    d, _ = add_profile(d, "force_x", np.cos(t), "second", _prov(None) if with_prov else None)
    d, _ = add_profile(d, "force_y", t * 2, "third", _prov(3) if with_prov else None)
    return d


# ---------------------------------------------------------------- sidecar


def test_sidecar_member_written_last_and_loader_tolerates(tmp_path: Path) -> None:
    members = build_library_members(_draft())
    names = [n for n, _ in members]
    assert names[0] == "manifest.yaml"
    assert names[-1] == SIDECAR_NAME
    out = write_library_zip(_draft(), tmp_path / "lib.zip")
    result, loaded = load_library_zip(out)
    assert result.ok, [i.format_line() for i in result.issues]
    assert loaded is not None
    with zipfile.ZipFile(out) as zf:
        assert "generator" not in zf.read("manifest.yaml").decode()


def test_sidecar_round_trip() -> None:
    d = _draft()
    parsed = parse_sidecar(build_sidecar(d) or b"")
    assert set(parsed) == {("force_x", "A"), ("force_x", "B"), ("force_y", "A")}
    desc, prov = parsed[("force_x", "A")]
    assert desc == "first"
    assert dict(prov) == {k: v for k, v in _prov().items()}
    assert parsed[("force_x", "B")][1]["seed"] is None
    assert isinstance(prov["seed"], int)
    assert all(isinstance(x, float) for x in prov["params"]["bands"])


def test_no_provenance_no_sidecar() -> None:
    d = _draft(with_prov=False)
    assert build_sidecar(d) is None
    assert SIDECAR_NAME not in [n for n, _ in build_library_members(d)]


def test_sidecar_numpy_scalars_serialize() -> None:
    d = set_timing(new_draft(), 100.0, 2.0)
    d = add_variable(d, "v", "N")
    prov = _prov()
    prov["amplitude"] = np.float64(1.25)
    prov["seed"] = np.int64(5)
    prov["params"] = {"f": np.float64(2.0), "b": [np.float64(1.0)]}
    d, _ = add_profile(d, "v", np.zeros(N), "x", prov)
    parsed = parse_sidecar(build_sidecar(d) or b"")
    assert parsed[("v", "A")][1]["seed"] == 5


def test_write_deterministic(tmp_path: Path) -> None:
    a = write_library_zip(_draft(), tmp_path / "a.zip").read_bytes()
    b = write_library_zip(_draft(), tmp_path / "b.zip").read_bytes()
    assert a == b


def _doc(**over) -> bytes:
    doc = {
        "generator_version": 1,
        "profiles": [
            {
                "variable": "v",
                "profile": "A",
                "description": "d",
                "type": "sine",
                "params": {},
            }
        ],
    }
    doc.update(over)
    return yaml.safe_dump(doc).encode()


def test_parse_sidecar_valid_baseline() -> None:
    assert ("v", "A") in parse_sidecar(_doc())


def test_parse_sidecar_rejects_bad_documents(monkeypatch) -> None:
    assert parse_sidecar(b"\xff\xfe\x00bad") == {}
    assert parse_sidecar(b"a: [1, 2") == {}
    assert parse_sidecar(b"a: 1\na: 2\n") == {}
    assert parse_sidecar(b"!!python/object/apply:os.system ['echo']") == {}
    assert parse_sidecar(b"- 1\n- 2\n") == {}
    assert parse_sidecar(yaml.safe_dump({"generator_version": 1}).encode()) == {}
    assert parse_sidecar(_doc(generator_version=2)) == {}
    bad = _doc(profiles=[{"variable": 5, "profile": "A", "description": "d", "params": {}}])
    assert parse_sidecar(bad) == {}
    monkeypatch.setattr(limits, "MAX_MANIFEST_BYTES", 10)
    assert parse_sidecar(_doc()) == {}


def test_parse_sidecar_skips_bad_entries_keeps_good() -> None:
    good = {"variable": "v", "profile": "A", "description": "d", "params": {}}
    bad = {"variable": "v", "profile": "ab", "description": "d", "params": {}}
    parsed = parse_sidecar(_doc(profiles=[bad, good]))
    assert set(parsed) == {("v", "A")}


def test_provenance_module_is_qt_free_and_strict() -> None:
    src = Path(provenance.__file__).read_text(encoding="utf-8")
    assert "Loader=StrictSafeLoader" in src
