"""Frozen Experiment Schedule model and pure edit helpers (Qt-free).

Covers SCHED-01, SCHED-02, SCHED-06 and decisions D-01, D-03, D-05, D-10, D-12,
D-14, D-17, D-18, D-20, S-01; SCHED-08 trial model (D-21, D-22).
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import math
import re

import pytest

from perturbation_ui.backend import schedule as schedule_module
from perturbation_ui.backend.library.models import LibraryMetadata, VariableInfo
from perturbation_ui.backend.schedule import (
    ExperimentSchedule,
    ScheduleStep,
    Trial,
    add_step,
    add_trial,
    delete_step,
    delete_trial,
    duplicate_step,
    duplicate_trial,
    move_step,
    move_trial,
    new_step,
    schedule_step_count,
    schedule_total_duration_s,
    schedule_total_rest_s,
    set_duration,
    set_profile,
    set_rest,
    total_duration_s,
)


def _three() -> Trial:
    return Trial(
        (
            ScheduleStep(1.0, {"force_x": "A", "force_y": None}),
            ScheduleStep(2.0, {"force_x": "B", "force_y": "C"}),
            ScheduleStep(3.0, {"force_x": None, "force_y": "A"}),
        )
    )


def test_frozen_step_and_schedule():
    d = {"force_x": None}
    step = ScheduleStep(1.0, d)
    with pytest.raises(dataclasses.FrozenInstanceError):
        step.duration_s = 2.0  # type: ignore[misc]
    with pytest.raises(TypeError):
        step.perturbations["force_x"] = "A"  # type: ignore[index]
    d["force_x"] = "B"
    assert step.perturbations["force_x"] is None
    trial = Trial([step])
    assert isinstance(trial.steps, tuple)
    sched = ExperimentSchedule(trials=[trial])
    assert isinstance(sched.trials, tuple)
    assert ExperimentSchedule().trials == ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        sched.trials = ()  # type: ignore[misc]


def test_fields_have_no_scope_creep():
    assert [f.name for f in dataclasses.fields(ScheduleStep)] == ["duration_s", "perturbations"]
    assert [f.name for f in dataclasses.fields(ExperimentSchedule)] == ["trials"]


def test_new_step_uses_library_defaults(sample_metadata):
    step = new_step(sample_metadata)
    assert step.duration_s == 2.0
    assert list(step.perturbations.items()) == [
        ("force_x", None),
        ("force_y", None),
        ("elbow_torque", None),
    ]
    meta = dataclasses.replace(
        sample_metadata,
        duration_s=0.5,
        variables=(VariableInfo("v", "N", "v.csv", ("Q", "Z"), 50),),
    )
    other = new_step(meta)
    assert dict(other.perturbations) == {"v": None}
    assert other.duration_s == 0.5
    assert isinstance(meta, LibraryMetadata)


def test_add_trial_returns_new_schedule():
    sched = ExperimentSchedule((Trial(),))
    result = add_trial(sched, Trial((), 2.0))
    assert isinstance(result, ExperimentSchedule)
    assert result is not sched
    assert len(sched.trials) == 1
    assert len(result.trials) == 2
    assert result.trials[0] is sched.trials[0]
    assert result.trials[1].rest_s == 2.0


def test_trial_edits_return_new_trial_and_keep_input():
    s = _three()
    snapshot = Trial(tuple(s.steps), s.rest_s)
    assert len(duplicate_step(s, 1).steps) == 4
    assert s == snapshot


def test_index_errors():
    s = _three()
    last = len(s.steps) - 1
    for call in (
        lambda: delete_step(s, 5),
        lambda: delete_step(s, -1),
        lambda: set_duration(s, -1, 1.0),
        lambda: move_step(s, 0, -1),
        lambda: move_step(s, last, 1),
        lambda: duplicate_step(s, 9),
        lambda: set_profile(s, 9, "force_x", None),
    ):
        with pytest.raises(IndexError):
            call()
    with pytest.raises(ValueError):
        move_step(s, 0, 2)


def test_no_rounding_in_set_duration():
    s = _three()
    assert set_duration(s, 0, 0.105).steps[0].duration_s == 0.105
    assert set_duration(s, 0, 0.0).steps[0].duration_s == 0.0
    assert set_duration(s, 0, -1.0).steps[0].duration_s == -1.0
    assert math.isnan(set_duration(s, 0, float("nan")).steps[0].duration_s)


def test_no_round_in_edit_helpers():
    tree = ast.parse(inspect.getsource(schedule_module))
    checked = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in {
            "set_duration",
            "with_duration",
            "set_profile",
            "with_profile",
        }:
            if node.name.startswith("with_") or node.name in {"set_duration", "set_profile"}:
                # editor methods share names; only module-level helpers matter but
                # neither may call round.
                pass
            checked += 1
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                    assert sub.func.id != "round"
    assert checked >= 2


def test_stale_preserved():
    stale = {"force_x": "C", "old_var": "B", "elbow_torque": "F"}
    s = Trial((ScheduleStep(2.0, stale), ScheduleStep(1.0, stale)))
    for result in (
        duplicate_step(s, 0),
        move_step(s, 0, 1),
        set_duration(s, 0, 4.0),
    ):
        for step in result.steps:
            assert dict(step.perturbations) == stale
    cleared = set_profile(s, 0, "force_x", None)
    assert dict(cleared.steps[0].perturbations) == {
        "force_x": None,
        "old_var": "B",
        "elbow_torque": "F",
    }
    z = set_profile(s, 0, "force_x", "Z")
    assert z.steps[0].perturbations["force_x"] == "Z"


def test_same_pipeline_and_total():
    one = ExperimentSchedule((Trial((ScheduleStep(1.0, {}),)),))
    fifty = ExperimentSchedule((Trial(tuple(ScheduleStep(1.0, {}) for _ in range(50))),))
    assert isinstance(one, ExperimentSchedule) and isinstance(fifty, ExperimentSchedule)
    t = Trial(tuple(ScheduleStep(d, {}) for d in (5.0, 2.0, 3.0, 2.0)))
    assert total_duration_s(t) == 12.0
    messy = Trial(
        tuple(ScheduleStep(d, {}) for d in (1.0, float("nan"), float("inf"), True, 2.0))
    )
    assert total_duration_s(messy) == 3.0


def test_schedule_totals():
    t1 = Trial((ScheduleStep(1.0, {}), ScheduleStep(2.0, {})), 1.5)
    t2 = Trial((ScheduleStep(4.0, {}),), 2.0)
    sched = ExperimentSchedule((t1, t2))
    assert schedule_total_duration_s(sched) == 7.0
    assert schedule_total_rest_s(sched) == 3.5
    assert schedule_step_count(sched) == 3
    empty = ExperimentSchedule()
    assert schedule_total_duration_s(empty) == 0.0
    assert schedule_total_rest_s(empty) == 0.0
    assert schedule_step_count(empty) == 0


def test_schedule_totals_ignore_unusable_values():
    messy_steps = tuple(
        ScheduleStep(d, {}) for d in (1.0, float("nan"), float("inf"), True, 2.0)
    )
    sched = ExperimentSchedule(
        (
            Trial(messy_steps, float("nan")),
            Trial((), float("inf")),
            Trial((), True),  # type: ignore[arg-type]
            Trial((), -1.0),
            Trial((), 2.0),
        )
    )
    assert schedule_total_duration_s(sched) == 3.0
    assert schedule_total_rest_s(sched) == 1.0  # -1.0 + 2.0; nan / inf / True excluded
    assert schedule_step_count(sched) == 5


def test_no_io_no_scope_creep():
    path = schedule_module.__file__
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    banned = {
        "os", "pathlib", "io", "json", "csv", "yaml", "pickle", "shelve",
        "tempfile", "zipfile", "random", "PySide6",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in banned
        elif isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] not in banned
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "open"
    pattern = re.compile(r"(?i)(save|load|export|random|shuffle|repeat|block|quick|ramp|blend)")
    public = [n for n in dir(schedule_module) if not n.startswith("_")]
    assert [n for n in public if pattern.search(n)] == []


def _trial() -> Trial:
    return Trial(_three().steps, 5.0)


def test_trial_defaults_and_frozen():
    t = Trial()
    assert t.steps == () and t.rest_s == 0.0
    s1 = ScheduleStep(1.0, {"force_x": None})
    s2 = ScheduleStep(2.0, {"force_x": "A"})
    assert isinstance(Trial([s1, s2], 5.0).steps, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        t.rest_s = 1.0  # type: ignore[misc]
    assert Trial((s1,), 1.505).rest_s == 1.505
    assert Trial((), -1.0).rest_s == -1.0


@pytest.mark.parametrize(
    "op",
    [
        lambda s: add_step(s, ScheduleStep(4.0, {"force_x": None})),
        lambda s: delete_step(s, 1),
        lambda s: duplicate_step(s, 1),
        lambda s: move_step(s, 1, -1),
        lambda s: set_duration(s, 0, 9.0),
        lambda s: set_profile(s, 0, "force_x", "C"),
    ],
)
def test_helpers_on_trial_keep_rest(op):
    t = _trial()
    snapshot = Trial(tuple(t.steps), t.rest_s)
    result = op(t)
    assert type(result) is Trial
    assert result.rest_s == 5.0
    assert result is not t
    assert t == snapshot


def test_helpers_on_trial_steps():
    t = _trial()
    assert len(add_step(t, ScheduleStep(4.0, {})).steps) == 4
    assert len(delete_step(t, 0).steps) == 2
    assert duplicate_step(t, 1).steps[2] == t.steps[1]
    up = move_step(t, 1, -1)
    assert up.steps[0] == t.steps[1] and up.steps[1] == t.steps[0]
    assert set_duration(t, 0, 0.105).steps[0].duration_s == 0.105
    for call in (
        lambda: delete_step(t, 5),
        lambda: set_duration(t, -1, 1.0),
        lambda: move_step(t, 0, -1),
        lambda: set_profile(t, 9, "force_x", None),
    ):
        with pytest.raises(IndexError):
            call()
    with pytest.raises(ValueError):
        move_step(t, 0, 2)


def test_stale_preserved_on_trial():
    stale = {"force_x": "C", "old_var": "B", "elbow_torque": "F"}
    t = Trial((ScheduleStep(2.0, stale), ScheduleStep(1.0, stale)), 3.0)
    for result in (duplicate_step(t, 0), move_step(t, 0, 1), set_duration(t, 0, 4.0)):
        assert result.rest_s == 3.0
        for step in result.steps:
            assert dict(step.perturbations) == stale
    z = set_profile(t, 0, "force_x", "Z")
    assert z.steps[0].perturbations["force_x"] == "Z"
    assert dict(z.steps[0].perturbations)["old_var"] == "B"
    assert total_duration_s(t) == 3.0


# -- D-23, D-24 trial operations: delete_trial, duplicate_trial, move_trial, set_rest


def _three_trials() -> ExperimentSchedule:
    odd = Trial(
        (
            ScheduleStep(1.0, {"force_x": "Z"}),
            ScheduleStep(2.0, {"force_y": "A"}),
        ),
        5.0,
    )
    return ExperimentSchedule((Trial(_three().steps, 1.0), odd, Trial((), 2.0)))


def test_delete_trial_helper():
    s = _three_trials()
    out = delete_trial(s, 1)
    assert len(out.trials) == 2 and out.trials == (s.trials[0], s.trials[2])
    assert s == _three_trials() and len(s.trials) == 3
    with pytest.raises(IndexError):
        delete_trial(s, 3)


def test_duplicate_trial_helper_keeps_stale_entries():
    s = _three_trials()
    out = duplicate_trial(s, 1)
    assert len(out.trials) == 4
    assert out.trials[2] == out.trials[1] == s.trials[1]
    assert out.trials[2].rest_s == 5.0
    assert out.trials[2].steps[0].perturbations["force_x"] == "Z"
    assert len(s.trials) == 3
    with pytest.raises(IndexError):
        duplicate_trial(s, 3)


def test_move_trial_helper():
    s = _three_trials()
    out = move_trial(s, 0, 1)
    assert out.trials == (s.trials[1], s.trials[0], s.trials[2])
    assert s == _three_trials()
    with pytest.raises(IndexError):
        move_trial(s, 0, -1)
    with pytest.raises(IndexError):
        move_trial(s, 2, 1)
    with pytest.raises(ValueError):
        move_trial(s, 0, 2)


@pytest.mark.parametrize("value", [1.505, -1.0, 0.0])
def test_set_rest_helper_stores_exactly(value):
    s = _three_trials()
    out = set_rest(s, 2, value)
    assert out.trials[2].rest_s == value
    assert out.trials[2].steps == s.trials[2].steps
    assert out.trials[:2] == s.trials[:2]
    assert s == _three_trials()


def test_set_rest_helper_stores_nan():
    s = _three_trials()
    out = set_rest(s, 1, math.nan)
    assert math.isnan(out.trials[1].rest_s)
    assert out.trials[1].steps == s.trials[1].steps
    with pytest.raises(IndexError):
        set_rest(s, 3, 1.0)
