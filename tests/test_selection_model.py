"""SelectionModel tests (PERT-01, D-02 default None, D-03 per-variable profiles, D-09 fresh model)."""

from __future__ import annotations

import pytest

from perturbation_ui.backend.library.models import LibraryMetadata, VariableInfo
from perturbation_ui.backend.selection import SelectionModel


def test_default_none(sample_metadata):
    m = SelectionModel(sample_metadata)
    assert m.selections() == (("force_x", None), ("force_y", None), ("elbow_torque", None))


def test_independent(sample_metadata):
    m = SelectionModel(sample_metadata)
    m.select("force_x", "C")
    assert m.get("force_y") is None and m.get("elbow_torque") is None
    m.select("force_y", "A")
    assert m.get("force_x") == "C"
    m.select("force_x", None)
    assert m.get("force_x") is None and m.get("force_y") == "A"


def test_reject(sample_metadata):
    m = SelectionModel(sample_metadata)
    m.select("elbow_torque", "D")
    with pytest.raises(ValueError):
        m.select("elbow_torque", "B")
    with pytest.raises(KeyError):
        m.select("force_z", "A")
    with pytest.raises(KeyError):
        m.get("force_z")
    assert m.get("elbow_torque") == "D"


def test_order(sample_metadata):
    m = SelectionModel(sample_metadata)
    assert m.variables == ("force_x", "force_y", "elbow_torque")
    assert m.profiles_for("elbow_torque") == ("A", "C", "D")
    with pytest.raises(KeyError):
        m.profiles_for("force_z")


def test_reset(sample_metadata):
    m = SelectionModel(sample_metadata)
    other = SelectionModel(sample_metadata)
    m.select("force_x", "A")
    m.select("force_y", "B")
    assert other.get("force_x") is None
    m.reset()
    assert all(v is None for _, v in m.selections())


def test_reject_non_af_metadata_uses_metadata_only():
    md = LibraryMetadata(
        "s.zip", "1", 10.0, 1.0, 10, ("Q", "Z"),
        (VariableInfo("v", "N", "v.csv", ("Q", "Z"), 10, None, None),),
    )
    m = SelectionModel(md)
    m.select("v", "Z")
    assert m.get("v") == "Z"
    with pytest.raises(ValueError):
        m.select("v", "A")
