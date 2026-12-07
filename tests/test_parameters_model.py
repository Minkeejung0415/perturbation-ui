"""Tests for the Qt-free parameter model (quick task 261127-f3r)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from perturbation_ui.backend import parameters as P
from perturbation_ui.backend.experiment.state import ExperimentState as S
from perturbation_ui.backend.parameters import (
    ParameterAddition,
    ParameterStore,
    ParameterUpdate,
    category_editable,
    custom_schema_path,
    load_schema,
)


@pytest.fixture
def vpath(tmp_path) -> Path:
    return tmp_path / "parameters.yaml"


def _add(**kw):
    base = dict(key="my_param", label="My param", unit="x", value="1", minimum="0",
                maximum="10", category="before", group="Custom")
    base.update(kw)
    return ParameterAddition(**base)


def _by_key(snap):
    return {p.key: p for p in snap.parameters}


def test_categories_have_no_during():
    assert P.CATEGORIES == ("fixed", "before")


def test_schema_loads_clean_and_has_builtins():
    defs = load_schema()
    keys = [d.key for d in defs]
    assert len(keys) == len(set(keys))
    for k in ("inverted_pendulum.height", "inverted_pendulum.mass", "inverted_pendulum.is_male",
              "inverted_pendulum.viscosity", "inverted_pendulum.max_backboard_rate_rad_s",
              "ankle_wrench.perturbation.multisine_peak_nm", "ankle_wrench.scaling",
              "leg_length", "torque_addition", "ap_upper_limit"):
        assert k in keys
    assert not any(k in ("height", "mass", "sex", "is_male") for k in keys)
    arm = next(d for d in defs if d.key == "arm_length_m")
    assert (arm.category, arm.group, arm.unit, arm.supported, arm.read_only) == ("fixed", "Subject", "m", False, False)
    assert arm.default == 0.75 and arm.minimum > 0
    assert [d.key for d in defs if "mass" in d.key] == ["inverted_pendulum.mass"]
    assert all(d.category in P.CATEGORIES for d in defs)
    for d in defs:
        if d.supported:
            assert d.ros_node in P.RISER_NODES and d.ros_param
        else:
            assert d.ros_node is None
        assert not d.custom


def test_missing_file_gives_defaults_and_writes_nothing(vpath):
    store = ParameterStore(vpath)
    snap = store.snapshot(S.IDLE)
    assert snap.load_issues == ()
    assert _by_key(snap)["inverted_pendulum.viscosity"].value == 250.0
    assert not vpath.exists()


def test_serialize_shape():
    doc = P.serialize_values(ParameterStore(None).snapshot(S.IDLE).parameters)
    assert list(doc)[:2] == ["inverted_pendulum", "ankle_wrench"]
    for node, body in doc.items():
        assert list(body) == ["ros__parameters"]
    assert doc["ankle_wrench"]["ros__parameters"]["perturbation"]["multisine_peak_nm"] == 0.0
    assert "leg_length" in doc["expmaster_ui"]["ros__parameters"]
    assert "ap_upper_limit" not in doc["expmaster_ui"]["ros__parameters"]


def _no_dict_leaf_metadata(node):
    if isinstance(node, dict):
        for k, v in node.items():
            assert k not in ("label", "unit", "min", "max")
            _no_dict_leaf_metadata(v)
    else:
        assert isinstance(node, (float, int, bool, str))


def test_written_file_is_ros_parameters(vpath):
    store = ParameterStore(vpath)
    res = store.update(ParameterUpdate(values={"inverted_pendulum.height": "1.8"}), S.IDLE)
    assert res.ok, res.issues
    doc = yaml.safe_load(vpath.read_text(encoding="utf-8"))
    assert doc["ankle_wrench"]["ros__parameters"]["perturbation"]["multisine_peak_nm"] == 0.0
    assert doc["inverted_pendulum"]["ros__parameters"]["viscosity"] == 250.0
    assert doc["inverted_pendulum"]["ros__parameters"]["height"] == 1.8
    assert set(doc["inverted_pendulum"]["ros__parameters"]) <= {
        "height", "mass", "viscosity", "is_male", "max_backboard_rate_rad_s"}
    for node, body in doc.items():
        assert list(body) == ["ros__parameters"]
        _no_dict_leaf_metadata(body)
    text = vpath.read_text(encoding="utf-8")
    assert "ap_upper_limit" not in text
    assert text.lstrip().startswith("#")


def test_round_trip_with_custom(vpath):
    s1 = ParameterStore(vpath)
    res = s1.update(ParameterUpdate(values={"leg_length": "0.9", "inverted_pendulum.is_male": False},
                                    added=(_add(),)), S.IDLE)
    assert res.ok, res.issues
    assert custom_schema_path(vpath).exists()
    s2 = ParameterStore(vpath)
    snap2 = s2.snapshot(S.IDLE)
    assert snap2.load_issues == ()
    assert snap2.parameters == s1.snapshot(S.IDLE).parameters
    c = _by_key(snap2)["my_param"]
    assert c.custom and not c.supported and c.ros_node is None and c.value == 1.0
    doc = yaml.safe_load(vpath.read_text(encoding="utf-8"))
    assert doc["expmaster_ui"]["ros__parameters"]["my_param"] == 1.0


@pytest.mark.parametrize("text,needle", [
    ("a: [", "parameters.yaml"),
    ("- 1\n", "mapping"),
    ("inverted_pendulum:\n  height: 1\n", "ros__parameters"),
    ("inverted_pendulum:\n  ros__parameters: {}\n  other: 1\n", "ros__parameters"),
    ("bogus_node:\n  ros__parameters: {a: 1}\n", "bogus_node"),
    ("inverted_pendulum:\n  ros__parameters: {nope: 1}\n", "nope"),
    ("inverted_pendulum:\n  ros__parameters: {height: abc}\n", "height"),
    ("inverted_pendulum:\n  ros__parameters: {height: 99}\n", "height"),
    ("expmaster_ui:\n  ros__parameters: {ap_upper_limit: 5.0}\n", "ap_upper_limit"),
    ("inverted_pendulum:\n  ros__parameters: {is_male: 1.5}\n", "is_male"),
])
def test_broken_values_file_reports_and_blocks_update(vpath, text, needle):
    vpath.write_text(text, encoding="utf-8")
    store = ParameterStore(vpath)
    snap = store.snapshot(S.IDLE)
    assert snap.load_issues
    joined = "\n".join(i.format_line() for i in snap.load_issues)
    assert needle in joined and "parameters.yaml" in joined
    assert _by_key(snap)["inverted_pendulum.viscosity"].value == 250.0
    res = store.update(ParameterUpdate(values={"leg_length": "0.8"}), S.IDLE)
    assert not res.ok
    assert "fix or delete" in res.issues[-1].message
    assert set(snap.load_issues) <= set(res.issues)  # the real load errors are listed too
    assert vpath.read_text(encoding="utf-8") == text


def test_partial_values_file_uses_defaults(vpath):
    vpath.write_text("inverted_pendulum:\n  ros__parameters: {height: 1.6}\n", encoding="utf-8")
    snap = ParameterStore(vpath).snapshot(S.IDLE)
    assert snap.load_issues == ()
    p = _by_key(snap)
    assert p["inverted_pendulum.height"].value == 1.6
    assert p["inverted_pendulum.viscosity"].value == 250.0


def test_custom_sidecar_problems(vpath):
    store = ParameterStore(vpath)
    assert store.update(ParameterUpdate(added=(_add(),)), S.IDLE).ok
    side = custom_schema_path(vpath)
    side.write_text("x: [", encoding="utf-8")
    assert ParameterStore(vpath).snapshot(S.IDLE).load_issues
    ghost = {"version": 1, "parameters": [
        {"key": "ghost", "label": "G", "unit": "", "type": "number", "default": 1.0,
         "min": 0.0, "max": 2.0, "category": "before", "group": "C"}]}
    side.write_text(yaml.safe_dump(ghost), encoding="utf-8")
    issues = ParameterStore(vpath).snapshot(S.IDLE).load_issues
    assert any("ghost" in i.format_line() for i in issues)
    side.unlink()
    issues = ParameterStore(vpath).snapshot(S.IDLE).load_issues
    assert any("my_param" in i.format_line() for i in issues)


@pytest.mark.parametrize("cat,state,locked,exp", [
    ("fixed", S.IDLE, False, True), ("fixed", S.READY, False, True),
    ("fixed", S.COMPLETE, False, True), ("fixed", S.ABORTED, False, True),
    ("fixed", S.READY, True, False), ("fixed", S.ARMED, False, False),
    ("fixed", S.RUNNING, False, False), ("fixed", S.ERROR, False, False),
    ("before", S.IDLE, True, True), ("before", S.ABORTED, False, True),
    ("before", S.ARMED, False, False), ("before", S.RUNNING, False, False),
    ("before", S.ERROR, False, False), ("before", "READY", False, True),
    ("read_only", S.IDLE, False, False),
])
def test_category_editable(cat, state, locked, exp):
    assert category_editable(cat, state, locked) is exp


def test_snapshot_editable_categories(vpath):
    store = ParameterStore(vpath)
    assert store.snapshot(S.READY).editable_categories == frozenset({"fixed", "before"})
    store.lock_fixed()
    assert store.fixed_locked and store.snapshot(S.READY).fixed_locked
    assert store.snapshot(S.READY).editable_categories == frozenset({"before"})
    assert store.snapshot(S.RUNNING).editable_categories == frozenset()
    store.unlock_fixed()
    assert not store.fixed_locked


def test_update_rejects_everything_atomically(vpath):
    store = ParameterStore(vpath)
    before = store.snapshot(S.IDLE)
    res = store.update(ParameterUpdate(values={
        "leg_length": "abc", "trunk_length": "nan", "pelvis_length": "inf",
        "ankle_height": "-1", "ankle_width": "99", "inverted_pendulum.is_male": "yes",
        "nonexistent": "1", "ap_upper_limit": "5", "inverted_pendulum.viscosity": "10",
    }), S.IDLE)
    assert not res.ok
    keys = {i.key for i in res.issues}
    assert {"leg_length", "trunk_length", "pelvis_length", "ankle_height", "ankle_width",
            "inverted_pendulum.is_male", "nonexistent", "ap_upper_limit"} <= keys
    assert "inverted_pendulum.viscosity" not in keys
    assert any("safety limit" in i.message for i in res.issues)
    assert store.snapshot(S.IDLE) == before
    assert not vpath.exists()


def test_update_rejects_locked_category(vpath):
    store = ParameterStore(vpath)
    store.lock_fixed()
    res = store.update(ParameterUpdate(values={"leg_length": "0.8"}), S.READY)
    assert not res.ok and "Reset Session" in res.issues[0].message
    res = store.update(ParameterUpdate(values={"torque_addition": "1"}), S.RUNNING)
    assert not res.ok and "ARMED or RUNNING" in res.issues[0].message
    assert store.update(ParameterUpdate(values={"torque_addition": "1"}), S.READY).ok


@pytest.mark.parametrize("kw", [
    dict(key="Bad Key"), dict(key="1abc"), dict(key="leg_length"),
    dict(key="inverted_pendulum.height"), dict(label=""), dict(category="during"),
    dict(value="x"), dict(minimum="x"), dict(maximum="x"), dict(minimum="5", maximum="5"),
    dict(value="11"), dict(value="-1"),
])
def test_bad_additions(vpath, kw):
    store = ParameterStore(vpath)
    res = store.update(ParameterUpdate(added=(_add(**kw),)), S.IDLE)
    assert not res.ok and res.issues
    assert not any(p.custom for p in store.snapshot(S.IDLE).parameters)


def test_addition_collisions_and_locked_category(vpath):
    store = ParameterStore(vpath)
    assert not store.update(ParameterUpdate(added=(_add(), _add())), S.IDLE).ok
    assert store.update(ParameterUpdate(added=(_add(),)), S.IDLE).ok
    assert not store.update(ParameterUpdate(added=(_add(),)), S.IDLE).ok
    store.lock_fixed()
    res = store.update(ParameterUpdate(added=(_add(key="other", category="fixed"),)), S.READY)
    assert not res.ok


def test_removal(vpath):
    store = ParameterStore(vpath)
    assert store.update(ParameterUpdate(added=(_add(), _add(key="fx", category="fixed"))), S.IDLE).ok
    r = store.update(ParameterUpdate(removed=("leg_length",)), S.IDLE)
    assert not r.ok and "built-in parameters cannot be removed" in r.issues[0].message
    assert not store.update(ParameterUpdate(removed=("zzz",)), S.IDLE).ok
    store.lock_fixed()
    assert not store.update(ParameterUpdate(removed=("fx",)), S.READY).ok
    assert store.update(ParameterUpdate(removed=("my_param",)), S.READY).ok
    assert "my_param" not in _by_key(store.snapshot(S.READY))
    assert "my_param" not in vpath.read_text(encoding="utf-8")
    assert "my_param" not in custom_schema_path(vpath).read_text(encoding="utf-8")


def test_write_failure_leaves_memory_unchanged(vpath, monkeypatch):
    store = ParameterStore(vpath)
    before = store.snapshot(S.IDLE)

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    res = store.update(ParameterUpdate(values={"leg_length": "0.9"}), S.IDLE)
    assert not res.ok
    assert "disk full" in res.issues[0].message and vpath.name in res.issues[0].message
    assert store.snapshot(S.IDLE) == before
    assert not list(vpath.parent.glob("*.tmp"))


def test_in_memory_store_updates_without_files():
    store = ParameterStore(None)
    assert store.update(ParameterUpdate(values={"leg_length": "0.9"}), S.IDLE).ok
    assert _by_key(store.snapshot(S.IDLE))["leg_length"].value == 0.9
    assert store.snapshot(S.IDLE).source_path is None


def test_default_path_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv(P.ENV_VAR, str(tmp_path / "x.yaml"))
    assert P.default_parameters_path() == tmp_path / "x.yaml"


def test_pendulum_mass_defaults_to_measured() -> None:
    """Mass comes from the force plates: 0 tells inverted_pendulum to use subject_mass_kg."""
    mass = {d.key: d for d in load_schema()}["inverted_pendulum.mass"]
    assert mass.default == 0.0
    assert mass.value == 0.0
    assert mass.minimum == 0.0


def test_bundled_schema_only_enables_riser_supported_parameters(monkeypatch) -> None:
    """For testing convenience the shipped schema enables only what RISER consumes;
    unsupported LabVIEW entries stay in the file as comments for later use."""
    bundled = Path(P.__file__).with_name("parameter_schema.yaml")
    monkeypatch.setattr(P, "SCHEMA_PATH", bundled)
    defs = load_schema()
    assert defs and all((d.supported and d.ros_node) or d.placeholder or d.key in {"leg_length", "trunk_length", "use_measured_mass"} for d in defs)
    for key in ("leg_length", "trunk_length"):
        entry = next(d for d in defs if d.key == key)
        assert entry.category == "fixed" and not entry.supported
        assert "participant SDF visual only" in entry.note
    text = bundled.read_text(encoding="utf-8")
    for key in ("arm_length_m", "delay_ap", "ap_upper_limit", "footplate_scaling"):
        assert f"# - {{key: {key}," in text


def _bundled_schema(monkeypatch) -> None:
    monkeypatch.setattr(P, "SCHEMA_PATH", Path(P.__file__).with_name("parameter_schema.yaml"))


def test_disabled_parameter_values_are_preserved_not_errors(monkeypatch, tmp_path) -> None:
    """A file saved before entries were commented out must still load, and Update must
    write the disabled values back unchanged so they return when re-enabled."""
    path = tmp_path / "parameters.yaml"
    path.write_text(
        "inverted_pendulum:\n  ros__parameters:\n    height: 1.9\n    mass: 73.0\n"
        "expmaster_ui:\n  ros__parameters:\n    leg_length: 0.9\n    delay_ap: 12.0\n"
        "    passive_stiffness_compensation: true\n",
        encoding="utf-8",
    )
    _bundled_schema(monkeypatch)
    store = ParameterStore(path)
    snap = store.snapshot(S.IDLE)
    assert snap.load_issues == ()
    values = {d.key: d.value for d in snap.parameters}
    assert values["inverted_pendulum.height"] == 1.9
    assert values["inverted_pendulum.mass"] == 73.0
    assert values["leg_length"] == 0.9

    result = store.update(ParameterUpdate(values={"inverted_pendulum.mass": "70"}), S.IDLE)
    assert result.ok, result.issues
    ui = yaml.safe_load(path.read_text(encoding="utf-8"))["expmaster_ui"]["ros__parameters"]
    assert ui == {"leg_length": 0.9, "trunk_length": 0.525, "delay_ap": 12.0, "passive_stiffness_compensation": True, "use_measured_mass": True}


def test_unknown_parameter_under_riser_node_is_still_an_error(monkeypatch, tmp_path) -> None:
    path = tmp_path / "parameters.yaml"
    path.write_text("inverted_pendulum:\n  ros__parameters:\n    bogus: 1.0\n", encoding="utf-8")
    _bundled_schema(monkeypatch)
    snap = ParameterStore(path).snapshot(S.IDLE)
    assert any("bogus" in i.format_line() for i in snap.load_issues)


def test_rejected_update_lists_the_load_errors(monkeypatch, tmp_path) -> None:
    path = tmp_path / "parameters.yaml"
    path.write_text("inverted_pendulum:\n  ros__parameters:\n    bogus: 1.0\n", encoding="utf-8")
    _bundled_schema(monkeypatch)
    result = ParameterStore(path).update(ParameterUpdate(values={"inverted_pendulum.mass": "70"}), S.IDLE)
    lines = [i.format_line() for i in result.issues]
    assert not result.ok
    assert any("bogus" in line for line in lines)
    assert any("could not be loaded (errors listed above)" in line for line in lines)
