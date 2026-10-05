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


# ---------------------------------------------------------------- extend

from perturbation_ui.backend.generator.draft import (  # noqa: E402
    delete_profile,
    profile_capacity_problem,
)
from perturbation_ui.backend.generator.writer import open_for_extend  # noqa: E402
from tests.conftest import VALID_FILES  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def _zip_sample(tmp_path: Path, name: str = "sample.zip") -> Path:
    src = REPO / "examples" / "sample_library"
    out = tmp_path / name
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(src.iterdir()):
            zf.write(f, f.name)
    return out


def _rewrite(src: Path, dst: Path, replace: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(src) as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    files.update(replace)
    with zipfile.ZipFile(dst, "w") as zf:
        for n, d in files.items():
            zf.writestr(n, d)
    return dst


def test_open_for_extend_sample_library(tmp_path: Path) -> None:
    path = _zip_sample(tmp_path)
    draft, lines = open_for_extend(path)
    assert lines == [] and draft is not None
    result, loaded = load_library_zip(path)
    assert loaded is not None
    md = loaded.metadata
    assert draft.timing_locked is True
    assert draft.sample_rate_hz == md.sample_rate_hz
    assert draft.duration_s == md.duration_s
    assert draft.library_version == md.library_version
    assert draft.source_path == str(path)
    assert [v.name for v in draft.variables] == [v.name for v in md.variables]
    for dv, mv in zip(draft.variables, md.variables, strict=True):
        assert (dv.file, dv.unit, dv.min_value, dv.max_value) == (
            mv.file,
            mv.unit,
            mv.min_value,
            mv.max_value,
        )
        assert dv.letters == mv.profiles
        for p in dv.profiles:
            assert p.from_file is True
            assert p.description == FROM_FILE_DESCRIPTION
            assert p.provenance is None
            assert np.array_equal(p.values, loaded.waveforms[(dv.name, p.letter)])


def test_open_for_extend_top_level_folder(make_library_zip) -> None:
    path = make_library_zip(prefix="lib/")
    draft, lines = open_for_extend(path)
    assert draft is not None and lines == []
    assert [v.name for v in draft.variables] == ["force_x", "force_y"]


def test_open_for_extend_invalid_returns_loader_lines(make_library_zip) -> None:
    files = dict(VALID_FILES)
    files["force_x.csv"] = "A,B\n0.0,nan\n0.1,1.1\n0.2,1.2\n0.3,1.3\n"
    path = make_library_zip(files)
    draft, lines = open_for_extend(path)
    assert draft is None
    expected = [i.format_line() for i in load_library_zip(path)[0].issues]
    assert expected and lines == expected


def test_open_for_extend_missing_csv(make_library_zip) -> None:
    files = {k: v for k, v in VALID_FILES.items() if k != "force_y.csv"}
    path = make_library_zip(files)
    draft, lines = open_for_extend(path)
    assert draft is None
    assert lines == [i.format_line() for i in load_library_zip(path)[0].issues]


def test_open_for_extend_missing_path(tmp_path: Path) -> None:
    path = tmp_path / "nope.zip"
    draft, lines = open_for_extend(path)
    assert draft is None
    assert lines == [i.format_line() for i in load_library_zip(path)[0].issues]
    assert lines and "file not found" in lines[0]


def test_extend_add_save_reload_bit_exact(tmp_path: Path) -> None:
    path = _zip_sample(tmp_path)
    original = path.read_bytes()
    draft, _ = open_for_extend(path)
    assert draft is not None
    draft = delete_profile(draft, "force_x", "B")
    new_values = np.linspace(-1, 1, len(draft.variables[0].profiles[0].values))
    draft, letter = add_profile(draft, "force_x", new_values, "new", _prov())
    assert letter == "B"
    out = write_library_zip(draft, tmp_path / "extended.zip")
    assert path.read_bytes() == original
    _, old = load_library_zip(path)
    result, new = load_library_zip(out)
    assert result.ok and new is not None and old is not None
    for (name, letter_), arr in old.waveforms.items():
        if (name, letter_) == ("force_x", "B"):
            continue
        assert np.array_equal(new.waveforms[(name, letter_)], arr)
    assert np.array_equal(new.waveforms[("force_x", "B")], new_values)
    assert new.metadata.library_version == old.metadata.library_version
    for ov, nv in zip(old.metadata.variables, new.metadata.variables, strict=True):
        assert (ov.file, ov.unit, ov.min_value, ov.max_value) == (
            nv.file,
            nv.unit,
            nv.min_value,
            nv.max_value,
        )


def test_reopen_generated_library_restores_provenance(tmp_path: Path) -> None:
    out = write_library_zip(_draft(), tmp_path / "gen.zip")
    draft, lines = open_for_extend(out)
    assert draft is not None and lines == []
    p = draft.variable("force_x").profile("A")
    assert p.description == "first"
    assert p.provenance is not None and p.provenance["type"] == "sine"
    assert p.provenance["amplitude"] == 2.5


def test_sidecar_entries_for_unknown_pairs_dropped(tmp_path: Path) -> None:
    out = write_library_zip(_draft(), tmp_path / "gen.zip")
    with zipfile.ZipFile(out) as zf:
        doc = yaml.safe_load(zf.read(SIDECAR_NAME))
    doc["profiles"].append({"variable": "ghost", "profile": "A", "description": "x", "params": {}})
    doc["profiles"].append({"variable": "force_x", "profile": "F", "description": "x", "params": {}})
    hacked = _rewrite(out, tmp_path / "hacked.zip", {SIDECAR_NAME: yaml.safe_dump(doc).encode()})
    draft, _ = open_for_extend(hacked)
    assert draft is not None
    assert draft.variable("force_x").letters == ("A", "B")
    assert [v.name for v in draft.variables] == ["force_x", "force_y"]


def test_hostile_sidecar_ignored(tmp_path: Path) -> None:
    out = write_library_zip(_draft(), tmp_path / "gen.zip")
    hacked = _rewrite(
        out, tmp_path / "hostile.zip", {SIDECAR_NAME: b"!!python/object/apply:os.system ['echo hi']"}
    )
    draft, lines = open_for_extend(hacked)
    assert draft is not None and lines == []
    p = draft.variable("force_x").profile("A")
    assert p.description == FROM_FILE_DESCRIPTION and p.provenance is None


def test_delete_from_file_profile_then_save(tmp_path: Path) -> None:
    path = _zip_sample(tmp_path)
    draft, _ = open_for_extend(path)
    assert draft is not None
    draft = delete_profile(draft, "force_y", "C")
    out = write_library_zip(draft, tmp_path / "out.zip")
    result, loaded = load_library_zip(out)
    assert result.ok and loaded is not None
    assert ("force_y", "C") not in loaded.waveforms


def test_extend_full_variable_reports_capacity(tmp_path: Path) -> None:
    n = 4
    d = set_timing(new_draft(), 1000.0, n / 1000.0)
    d = add_variable(d, "v", "N")
    for i in range(26):
        d, _ = add_profile(d, "v", np.full(n, float(i)), "x")
    out = write_library_zip(d, tmp_path / "full.zip")
    draft, lines = open_for_extend(out)
    assert draft is not None, lines
    assert profile_capacity_problem(draft.variable("v")) is not None
