"""Pure draft library model tests.

Covers GEN-01, GEN-05, D-06, D-08, D-09, D-11, D-26.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from perturbation_ui.backend.generator import draft as draft_module
from perturbation_ui.backend.generator.draft import (
    DraftLibrary,
    DraftProfile,
    PROFILE_LETTERS,
    add_profile,
    add_variable,
    delete_profile,
    delete_variable,
    new_draft,
    next_free_letter,
    profile_capacity_problem,
    save_problems,
    set_timing,
    to_metadata,
)


def _vals(n: int = 4, k: float = 1.0) -> np.ndarray:
    return np.arange(n, dtype=np.float64) * k


def _with_var(name: str = "force_x") -> DraftLibrary:
    return add_variable(new_draft(), name, "N")


def test_new_draft_defaults():
    d = new_draft()
    assert d == DraftLibrary(1000.0, 2.0, (), "1.0", None, False)
    assert d.profile_count == 0
    assert d.has_profiles is False


def test_letters_smallest_free_and_per_variable():
    d = add_variable(_with_var("force_x"), "force_y", "N")
    for _ in range(3):
        d, _letter = add_profile(d, "force_x", _vals(), "s")
    assert d.variable("force_x").letters == ("A", "B", "C")
    d, letter = add_profile(d, "force_y", _vals(), "s")
    assert letter == "A"


def test_delete_then_add_reuses_letter_and_sorted():
    d = _with_var()
    for _ in range(3):
        d, _ = add_profile(d, "force_x", _vals(), "s")
    d = delete_profile(d, "force_x", "B")
    assert d.variable("force_x").letters == ("A", "C")
    d, letter = add_profile(d, "force_x", _vals(), "s")
    assert letter == "B"
    letters = [p.letter for p in d.variable("force_x").profiles]
    assert letters == sorted(letters)


def test_capacity_26_and_27th_raises():
    d = _with_var()
    assert profile_capacity_problem(d.variable("force_x")) is None
    for _ in range(26):
        d, _ = add_profile(d, "force_x", _vals(), "s")
    assert d.variable("force_x").letters == PROFILE_LETTERS
    assert profile_capacity_problem(d.variable("force_x")) == (
        "force_x: all 26 profile letters (A–Z) are used; delete a profile to generate another"
    )
    with pytest.raises(ValueError):
        add_profile(d, "force_x", _vals(), "s")
    assert next_free_letter(PROFILE_LETTERS) is None
    assert next_free_letter([]) == "A"
    assert next_free_letter(["A", "C"]) == "B"


def test_helpers_are_pure():
    d = _with_var()
    before = d
    d2, _ = add_profile(d, "force_x", _vals(), "s")
    assert d is before and d.profile_count == 0 and d2.profile_count == 1
    d3 = delete_profile(d2, "force_x", "A")
    assert d2.profile_count == 1 and d3.profile_count == 0
    d4 = delete_variable(d3, "force_x")
    assert len(d3.variables) == 1 and len(d4.variables) == 0
    d5 = set_timing(d4, 500.0, 1.0)
    assert d4.sample_rate_hz == 1000.0 and d5.sample_rate_hz == 500.0


def test_stored_values_readonly_and_copied():
    original = _vals()
    d, _ = add_profile(_with_var(), "force_x", original, "s")
    stored = d.variable("force_x").profile("A").values
    assert stored.flags.writeable is False
    assert stored.dtype == np.float64
    original[0] = 99.0
    assert stored[0] == 0.0
    with pytest.raises(ValueError):
        stored[0] = 5.0


def test_provenance_is_readonly_mapping():
    d, _ = add_profile(_with_var(), "force_x", _vals(), "s", {"kind": "sine"})
    prov = d.variable("force_x").profile("A").provenance
    assert prov is not None and prov["kind"] == "sine"
    with pytest.raises(TypeError):
        prov["kind"] = "x"  # type: ignore[index]
    p = DraftProfile("A", _vals(), "s")
    assert p.provenance is None and p.from_file is False


def test_frozen_dataclasses():
    d = new_draft()
    with pytest.raises(dataclasses.FrozenInstanceError):
        d.sample_rate_hz = 1.0  # type: ignore[misc]


def test_profile_samples_still_have_no_edit_helpers():
    banned = ("edit", "replace", "update", "set_profile")
    names = [n for n in dir(draft_module) if not n.startswith("__") and n != "update_variable"]
    offenders = [n for n in names if any(b in n.lower() for b in banned)]
    # dataclasses.replace is not re-exported under another name; allow no match at all
    assert offenders == [] or offenders == ["replace"]
    assert not hasattr(draft_module, "set_profile")


def test_set_timing_rules():
    d = set_timing(new_draft(), 2000.0, 3.0)
    assert (d.sample_rate_hz, d.duration_s) == (2000.0, 3.0)
    with_profile, _ = add_profile(_with_var(), "force_x", _vals(), "s")
    with pytest.raises(ValueError):
        set_timing(with_profile, 500.0, 1.0)
    locked = DraftLibrary(timing_locked=True)
    with pytest.raises(ValueError):
        set_timing(locked, 500.0, 1.0)


def test_add_variable_duplicates_and_file_default():
    d = _with_var("force_x")
    assert d.variable("force_x").file == "force_x.csv"
    with pytest.raises(ValueError):
        add_variable(d, "Force_X", "N")
    with pytest.raises(ValueError):
        add_variable(d, "other", "N", file="FORCE_X.csv")
    d2 = add_variable(d, "other", "N", file="custom.csv")
    assert d2.variable("other").file == "custom.csv"
    with pytest.raises(KeyError):
        d.variable("nope")
    with pytest.raises(KeyError):
        d.variable("force_x").profile("A")


def test_length_mismatch_rejected():
    d = add_variable(_with_var("force_x"), "force_y", "N")
    d, _ = add_profile(d, "force_x", _vals(4), "s")
    with pytest.raises(ValueError):
        add_profile(d, "force_y", _vals(5), "s")


def test_file_origin_deletable():
    d = _with_var()
    d, _ = add_profile(d, "force_x", _vals(), "from file")
    p = d.variable("force_x").profile("A")
    d = dataclasses.replace(
        d,
        variables=(
            dataclasses.replace(
                d.variable("force_x"),
                profiles=(DraftProfile("A", p.values, p.description, None, True),),
            ),
        ),
    )
    assert d.variable("force_x").profile("A").from_file is True
    d = delete_profile(d, "force_x", "A")
    assert d.profile_count == 0
    d = delete_variable(d, "force_x")
    assert d.variables == ()


def test_save_problems():
    assert save_problems(new_draft()) == ["Library: add at least one variable"]
    d = add_variable(_with_var("force_x"), "force_y", "N")
    d, _ = add_profile(d, "force_x", _vals(), "s")
    assert save_problems(d) == ["force_y: generate at least one profile"]
    d, _ = add_profile(d, "force_y", _vals(), "s")
    assert save_problems(d) == []


def test_to_metadata():
    d = add_variable(new_draft(), "force_x", "N", -5.0, 5.0)
    d = add_variable(d, "force_y", "Nm")
    d, _ = add_profile(d, "force_x", _vals(), "s")
    d, _ = add_profile(d, "force_x", _vals(), "s")
    d, _ = add_profile(d, "force_y", _vals(), "s")
    md = to_metadata(d, 2000)
    assert md.source_name == "(draft)"
    assert md.library_version == "1.0"
    assert md.sample_count == 2000
    assert md.profiles == ("A", "B")
    assert [v.name for v in md.variables] == ["force_x", "force_y"]
    assert md.variables[0].profiles == ("A", "B")
    assert md.variables[1].profiles == ("A",)
    assert md.variables[0].min_value == -5.0 and md.variables[0].max_value == 5.0
    assert type(md.sample_rate_hz) is float and type(md.variables[0].min_value) is float
    assert md.variables[1].min_value is None
