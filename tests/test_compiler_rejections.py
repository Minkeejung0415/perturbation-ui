"""Compile-time rejection tests for the Phase 4 compiler (PERT-06, D-02, D-04, D-05, D-08, D-09).

Qt-free: hand-built synthetic LoadedLibrary objects.
"""

from __future__ import annotations

from types import MappingProxyType

import numpy as np
import pytest

from perturbation_ui.backend.compiler import (
    ISSUE_LIBRARY_INCONSISTENT,
    ISSUE_PLAN_TOO_LARGE,
    ISSUE_ZERO_OUTSIDE_LIMITS,
    compile_schedule,
)
from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.models import LibraryMetadata, LoadedLibrary, VariableInfo
from perturbation_ui.backend.schedule import ExperimentSchedule, ScheduleStep, Trial

UP = np.arange(1, 11, dtype=np.float64)
DOWN = -UP

DEFAULT_VARS = (
    ("pos", 1.0, None, {"A": UP}),
    ("neg", None, -1.0, {"A": DOWN}),
    ("free", None, None, {"A": UP}),
    ("zmin", 0.0, None, {"A": UP}),
    ("zmax", None, 0.0, {"A": DOWN}),
)
NAMES = tuple(v[0] for v in DEFAULT_VARS)


def _make_library(rate=10.0, duration=1.0, variables=DEFAULT_VARS) -> LoadedLibrary:
    n = round(rate * duration)
    infos = []
    waveforms = {}
    for name, lo, hi, profs in variables:
        infos.append(
            VariableInfo(
                name=name,
                unit="N",
                file=f"{name}.csv",
                profiles=tuple(sorted(profs)),
                sample_count=n,
                min_value=lo,
                max_value=hi,
            )
        )
        for pid, arr in profs.items():
            a = np.array(arr, dtype=np.float64)
            a.setflags(write=False)
            waveforms[(name, pid)] = a
    metadata = LibraryMetadata(
        source_name="synthetic",
        library_version="1",
        sample_rate_hz=rate,
        duration_s=duration,
        sample_count=n,
        profiles=("A",),
        variables=tuple(infos),
    )
    return LoadedLibrary(metadata=metadata, waveforms=MappingProxyType(waveforms))


def _step(duration, names=NAMES, **profiles):
    full = {n: "A" for n in names}
    full.update(profiles)
    return ScheduleStep(duration, full)


def _one(*steps, rest=0.0):
    return ExperimentSchedule((Trial(tuple(steps), rest),))


def _kinds(result):
    return [i.kind for i in result.issues]


def test_limits_none_below_min_rejected():
    result = compile_schedule(_one(_step(1.0, pos=None)), _make_library())
    assert result.ok is False
    assert result.plan is None
    assert len(result.issues) == 1
    issue = result.issues[0]
    assert issue.kind == ISSUE_ZERO_OUTSIDE_LIMITS == "zero_outside_limits"
    assert (issue.trial, issue.step, issue.variable, issue.profile) == (1, 1, "pos", None)
    assert "pos" in issue.format_line()


def test_limits_padding_above_max_rejected():
    result = compile_schedule(_one(_step(1.5)), _make_library())
    assert result.ok is False
    assert result.plan is None
    got = {(i.variable, i.profile) for i in result.issues}
    assert got == {("neg", "A"), ("pos", "A")}
    for issue in result.issues:
        assert issue.kind == ISSUE_ZERO_OUTSIDE_LIMITS
        assert (issue.trial, issue.step) == (1, 1)
        assert issue.variable in issue.format_line()


def test_limits_exact_fit_and_truncate_compile():
    assert compile_schedule(_one(_step(1.0)), _make_library()).ok is True
    assert compile_schedule(_one(_step(0.5)), _make_library()).ok is True


def test_limits_zero_boundary_ok():
    result = compile_schedule(_one(_step(1.0, zmin=None, zmax=None)), _make_library())
    assert result.ok is True
    assert result.plan is not None


def test_limits_all_issues_collected():
    sched = ExperimentSchedule(
        (Trial((_step(1.0, pos=None),)), Trial((_step(1.0, pos=None),)))
    )
    result = compile_schedule(sched, _make_library())
    assert result.ok is False
    assert [(i.trial, i.variable) for i in result.issues] == [(1, "pos"), (2, "pos")]
    assert set(_kinds(result)) == {ISSUE_ZERO_OUTSIDE_LIMITS}


def test_library_inconsistent_missing_key():
    lib = _make_library()
    waveforms = dict(lib.waveforms)
    del waveforms[("free", "A")]
    broken = LoadedLibrary(metadata=lib.metadata, waveforms=MappingProxyType(waveforms))
    result = compile_schedule(_one(_step(1.0)), broken)
    assert result.ok is False
    assert result.plan is None
    assert [(i.kind, i.variable, i.profile) for i in result.issues] == [
        (ISSUE_LIBRARY_INCONSISTENT, "free", "A")
    ]


@pytest.mark.parametrize(
    "bad",
    [np.arange(9, dtype=np.float64), np.zeros(0, dtype=np.float64), np.arange(11, dtype=np.float64)],
)
def test_library_inconsistent_wrong_length(bad):
    lib = _make_library()
    waveforms = dict(lib.waveforms)
    waveforms[("pos", "A")] = bad  # pos has min_value > 0: must still be library_inconsistent
    broken = LoadedLibrary(metadata=lib.metadata, waveforms=MappingProxyType(waveforms))
    result = compile_schedule(_one(_step(1.0)), broken)
    assert result.ok is False
    assert _kinds(result) == [ISSUE_LIBRARY_INCONSISTENT]
    assert result.issues[0].variable == "pos"


def test_library_inconsistent_not_1d():
    lib = _make_library()
    waveforms = dict(lib.waveforms)
    waveforms[("free", "A")] = np.ones((2, 5), dtype=np.float64)
    broken = LoadedLibrary(metadata=lib.metadata, waveforms=MappingProxyType(waveforms))
    result = compile_schedule(_one(_step(1.0)), broken)
    assert result.ok is False
    assert _kinds(result) == [ISSUE_LIBRARY_INCONSISTENT]
    assert result.issues[0].variable == "free"


def test_too_large_rejected_at_cap_boundary(monkeypatch):
    lib = _make_library()
    sched = ExperimentSchedule((Trial((_step(1.0),)), Trial((_step(1.0), _step(0.5)))))
    total_samples = 10 + 15
    exact = 8 * (len(NAMES) + 1) * total_samples
    monkeypatch.setattr(limits, "MAX_PLAN_BYTES", exact)
    assert compile_schedule(sched, lib).ok is True
    monkeypatch.setattr(limits, "MAX_PLAN_BYTES", exact - 1)
    result = compile_schedule(sched, lib)
    assert result.ok is False
    assert result.plan is None
    assert _kinds(result) == [ISSUE_PLAN_TOO_LARGE]


def test_too_large_huge_duration_default_cap():
    result = compile_schedule(_one(_step(1e9)), _make_library())
    assert result.ok is False
    assert result.plan is None
    assert ISSUE_PLAN_TOO_LARGE in _kinds(result)


@pytest.mark.parametrize(
    ("duration", "rate", "expected"),
    [(0.1, 1000.0, 100), (1.1, 100.0, 110), (0.29, 100.0, 29), (2.675, 1000.0, 2675)],
)
def test_float_sample_counts(duration, rate, expected):
    n = round(rate * 1.0)
    arr = np.arange(1, n + 1, dtype=np.float64)
    lib = _make_library(rate=rate, variables=(("v", None, None, {"A": arr}),))
    step = ScheduleStep(duration, {"v": "A"})
    result = compile_schedule(_one(step), lib)
    assert result.ok is True, [i.message for i in result.issues]
    trial = result.plan.trials[0]
    assert trial.sample_count == expected
    assert trial.steps[0].end == expected
    assert len(trial.samples["v"]) == expected


def test_float_ten_steps_contiguous_boundaries():
    arr = np.arange(1, 1001, dtype=np.float64)
    lib = _make_library(rate=1000.0, variables=(("v", None, None, {"A": arr}),))
    steps = tuple(ScheduleStep(0.1, {"v": "A"}) for _ in range(10))
    result = compile_schedule(_one(*steps), lib)
    assert result.ok is True
    trial = result.plan.trials[0]
    assert [s.start for s in trial.steps] == [100 * i for i in range(10)]
    assert [s.end for s in trial.steps] == [100 * (i + 1) for i in range(10)]
    assert trial.steps[-1].end == 1000 == trial.sample_count


def test_zero_variable_library_compiles():
    lib = _make_library(variables=())
    assert lib.metadata.variables == ()
    result = compile_schedule(_one(ScheduleStep(1.0, {})), lib)
    assert result.ok is True, [i.message for i in result.issues]
    trial = result.plan.trials[0]
    assert dict(trial.samples) == {}
    assert len(trial.time_s) == 10
