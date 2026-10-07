"""Unit tests for the Phase 4 schedule compiler (PERT-06, D-01..D-08, D-10, D-11).

Qt-free: runs over a hand-built synthetic LoadedLibrary (no zeros in the
waveforms so padding is visible).
"""

from __future__ import annotations

import builtins
import dataclasses
import io
from types import MappingProxyType

import numpy as np
import pytest

from perturbation_ui.backend.compiler import compile_schedule
from perturbation_ui.backend.library.models import LibraryMetadata, LoadedLibrary, VariableInfo
from perturbation_ui.backend.schedule import (
    ExperimentSchedule,
    ScheduleStep,
    Trial,
    set_duration,
    validate_schedule,
)

NAMES = ("alpha", "beta", "gamma")


def _make_library(
    rate: float = 10.0,
    duration: float = 1.0,
    variables: tuple[str, ...] = NAMES,
    dtype: type = np.float64,
    writeable: bool = False,
) -> LoadedLibrary:
    n = round(rate * duration)
    data = {
        ("alpha", "A"): np.arange(1, 11),
        ("alpha", "B"): np.arange(11, 21),
        ("beta", "A"): np.arange(21, 31),
        ("gamma", "A"): np.arange(31, 41),
    }
    profiles_of = {"alpha": ("A", "B"), "beta": ("A",), "gamma": ("A",)}
    infos = tuple(
        VariableInfo(
            name=v, unit="N", file=f"{v}.csv", profiles=profiles_of[v], sample_count=n
        )
        for v in variables
    )
    metadata = LibraryMetadata(
        source_name="synthetic",
        library_version="1",
        sample_rate_hz=rate,
        duration_s=duration,
        sample_count=n,
        profiles=("A", "B"),
        variables=infos,
    )
    waveforms = {}
    for key, arr in data.items():
        if key[0] not in variables:
            continue
        a = np.array(arr, dtype=dtype)
        a.setflags(write=writeable)
        waveforms[key] = a
    return LoadedLibrary(metadata=metadata, waveforms=MappingProxyType(waveforms))


def _step(duration: float, **profiles: str | None) -> ScheduleStep:
    full = {name: None for name in NAMES}
    full.update(profiles)
    return ScheduleStep(duration, full)


def _sched(*trials: Trial) -> ExperimentSchedule:
    return ExperimentSchedule(tuple(trials))


def _one(*steps: ScheduleStep, rest: float = 0.0) -> ExperimentSchedule:
    return _sched(Trial(tuple(steps), rest))


def test_compiles_one_step_counts_and_time_axis():
    lib = _make_library()
    result = compile_schedule(_one(_step(1.0, alpha="A")), lib)
    assert result.ok is True
    assert result.issues == ()
    assert result.plan is not None
    assert len(result.plan.trials) == 1
    trial = result.plan.trials[0]
    assert trial.sample_count == 10
    for arr in trial.samples.values():
        assert len(arr) == 10
    np.testing.assert_array_equal(trial.samples["alpha"], np.arange(1, 11, dtype=float))
    np.testing.assert_array_equal(trial.samples["beta"], np.zeros(10))
    np.testing.assert_array_equal(trial.time_s, np.arange(10) / 10.0)


def test_pad_when_step_longer():
    plan = compile_schedule(_one(_step(1.5, alpha="A")), _make_library()).plan
    expected = np.concatenate([np.arange(1, 11, dtype=float), np.zeros(5)])
    np.testing.assert_array_equal(plan.trials[0].samples["alpha"], expected)
    assert plan.trials[0].sample_count == 15


def test_truncate_when_step_shorter():
    plan = compile_schedule(_one(_step(0.5, alpha="A")), _make_library()).plan
    np.testing.assert_array_equal(
        plan.trials[0].samples["alpha"], np.arange(1, 6, dtype=float)
    )


def test_none_is_zeros_and_present():
    plan = compile_schedule(_one(_step(1.0, alpha="A")), _make_library()).plan
    samples = plan.trials[0].samples
    assert "beta" in samples and "gamma" in samples
    np.testing.assert_array_equal(samples["gamma"], np.zeros(10))


def test_step_boundaries_and_metadata():
    sched = _one(_step(1.0, alpha="A"), _step(0.3, alpha="B", beta="A"))
    trial = compile_schedule(sched, _make_library()).plan.trials[0]
    got = [(s.index, s.duration_s, s.start, s.end) for s in trial.steps]
    assert got == [(1, 1.0, 0, 10), (2, 0.3, 10, 13)]
    assert dict(trial.steps[0].profiles) == {"alpha": "A", "beta": None, "gamma": None}
    assert dict(trial.steps[1].profiles) == {"alpha": "B", "beta": "A", "gamma": None}
    assert trial.steps[-1].end == trial.sample_count


def test_each_step_restarts_profile_no_blend():
    sched = _one(_step(1.0, alpha="A"), _step(0.3, alpha="B"))
    trial = compile_schedule(sched, _make_library()).plan.trials[0]
    assert trial.sample_count == 13
    np.testing.assert_array_equal(trial.samples["alpha"][10:13], [11.0, 12.0, 13.0])


def test_trial_order_and_rest_metadata():
    sched = _sched(
        Trial((_step(1.0, alpha="A"),), 2.0),
        Trial((_step(0.5, alpha="B"),), 0.0),
    )
    plan = compile_schedule(sched, _make_library()).plan
    assert [t.index for t in plan.trials] == [1, 2]
    assert [t.sample_count for t in plan.trials] == [10, 5]
    assert [t.rest_s for t in plan.trials] == [2.0, 0.0]


def test_manifest_order_independent_of_step_dict_order():
    step = ScheduleStep(1.0, {"gamma": None, "alpha": "A", "beta": None})
    plan = compile_schedule(_one(step), _make_library()).plan
    assert plan.variables == ("alpha", "beta", "gamma")
    assert tuple(plan.trials[0].samples) == ("alpha", "beta", "gamma")
    assert tuple(plan.trials[0].steps[0].profiles) == ("alpha", "beta", "gamma")


def _invalid_cases():
    lib = _make_library()
    meta = lib.metadata
    good = _step(1.0, alpha="A")
    cases = {
        "no_trials": (_sched(), meta),
        "no_steps": (_one(), meta),
        "bad_duration": (_one(_step(-1.0)), meta),
        "non_integral_duration": (_one(_step(0.123)), meta),
        "bad_rest": (_one(good, rest=-1.0), meta),
        "missing_variable": (_one(ScheduleStep(1.0, {"alpha": "A"})), meta),
        "unknown_profile": (_one(_step(1.0, alpha="Z")), meta),
        "unknown_variable": (
            _one(ScheduleStep(1.0, {**{n: None for n in NAMES}, "delta": None})),
            meta,
        ),
        "no_library": (_one(good), None),
    }
    return cases


@pytest.mark.parametrize("name", list(_invalid_cases()))
def test_validate_passthrough(name):
    schedule, meta = _invalid_cases()[name]
    library = _make_library() if meta is not None else None
    result = compile_schedule(schedule, library)
    expected = validate_schedule(schedule, meta)
    assert expected
    assert result.ok is False
    assert result.plan is None
    assert result.issues == expected


def test_all_or_nothing():
    sched = _sched(
        Trial((_step(1.0, alpha="A"),), 0.0),
        Trial((_step(0.123, alpha="A"),), 0.0),
    )
    result = compile_schedule(sched, _make_library())
    assert result.plan is None
    assert result.ok is False
    assert any(i.trial == 2 and i.kind == "non_integral_duration" for i in result.issues)


def test_readonly_contiguous_float64():
    plan = compile_schedule(_one(_step(1.0, alpha="A")), _make_library()).plan
    trial = plan.trials[0]
    for arr in [*trial.samples.values(), trial.time_s]:
        assert arr.dtype == np.float64
        assert arr.flags.c_contiguous
        assert arr.flags.writeable is False
        with pytest.raises(ValueError):
            arr[0] = 1.0


def test_no_aliasing_with_library():
    lib = _make_library(dtype=np.float32, writeable=True)
    plan = compile_schedule(_one(_step(1.0, alpha="A", beta="A", gamma="A")), lib).plan
    trial = plan.trials[0]
    before = {k: v.copy() for k, v in trial.samples.items()}
    for src in lib.waveforms.values():
        for arr in [*trial.samples.values(), trial.time_s]:
            assert not np.shares_memory(arr, src)
    for src in lib.waveforms.values():
        src[:] = -99.0
    for k, v in trial.samples.items():
        np.testing.assert_array_equal(v, before[k])
        assert v.dtype == np.float64


def test_immutable_dataclasses():
    plan = compile_schedule(_one(_step(1.0, alpha="A"), rest=1.0), _make_library()).plan
    trial = plan.trials[0]
    step = trial.steps[0]
    assert isinstance(plan.trials, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.trials = ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        trial.rest_s = 5.0
    with pytest.raises(dataclasses.FrozenInstanceError):
        step.start = 3
    with pytest.raises(TypeError):
        trial.samples["alpha"] = np.zeros(10)
    with pytest.raises(TypeError):
        step.profiles["alpha"] = "B"


def test_provenance():
    lib = _make_library()
    sched = _one(_step(1.0, alpha="A"))
    plan = compile_schedule(sched, lib).plan
    assert plan.schedule is sched
    assert plan.metadata is lib.metadata
    assert plan.sample_rate_hz == 10.0


def test_recompile_returns_new_object():
    lib = _make_library()
    sched = _one(_step(1.0, alpha="A"))
    first = compile_schedule(sched, lib).plan
    second = compile_schedule(sched, lib).plan
    assert first is not second
    np.testing.assert_array_equal(
        first.trials[0].samples["alpha"], second.trials[0].samples["alpha"]
    )
    edited = ExperimentSchedule((set_duration(sched.trials[0], 0, 0.5),))
    third = compile_schedule(edited, lib).plan
    assert third.trials[0].sample_count == 5
    assert first.trials[0].sample_count == 10
    assert len(first.trials[0].samples["alpha"]) == 10


def test_no_file_io(monkeypatch):
    lib = _make_library()
    sched = _one(_step(1.0, alpha="A"))

    def boom(*args, **kwargs):
        raise AssertionError("file I/O during compile")

    monkeypatch.setattr(builtins, "open", boom)
    monkeypatch.setattr(io, "open", boom)
    assert compile_schedule(sched, lib).ok is True


@pytest.mark.parametrize("count", [1, 50])
def test_quick_check_and_50_step_protocol_share_compiler(count):
    steps = tuple(_step(0.1, alpha="A" if i % 2 == 0 else None) for i in range(count))
    result = compile_schedule(_one(*steps), _make_library())
    assert result.ok is True
    trial = result.plan.trials[0]
    assert len(trial.steps) == count
    assert trial.sample_count == count
