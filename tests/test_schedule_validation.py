"""validate_schedule / validate_trial tests (SCHED-04, SCHED-08; D-11..D-14, D-21, D-22, D-24, S-03). Qt-free."""

from __future__ import annotations

import dataclasses

import pytest

from perturbation_ui.backend.library.models import VariableInfo
from perturbation_ui.backend.schedule import (
    ISSUE_BAD_DURATION,
    ISSUE_BAD_REST,
    ISSUE_MISSING_VARIABLE,
    ISSUE_NO_LIBRARY,
    ISSUE_NO_STEPS,
    ISSUE_NO_TRIALS,
    ISSUE_NON_INTEGRAL_DURATION,
    ISSUE_NON_INTEGRAL_REST,
    ISSUE_UNKNOWN_PROFILE,
    ISSUE_UNKNOWN_VARIABLE,
    ExperimentSchedule,
    ScheduleIssue,
    ScheduleStep,
    Trial,
    validate_schedule,
    validate_trial,
)

NONE3 = {"force_x": None, "force_y": None, "elbow_torque": None}


def _step(duration=2.0, **over):
    d = dict(NONE3)
    d.update(over)
    return ScheduleStep(duration, d)


def _one(step):
    return ExperimentSchedule((Trial((step,)),))


def test_valid(sample_metadata):
    assert validate_schedule(_one(_step(elbow_torque="C")), sample_metadata) == ()
    four = ExperimentSchedule(
        (
            Trial(
                (
                    _step(5.0),
                    _step(2.0, force_x="C", elbow_torque="A"),
                    _step(3.0),
                    _step(2.0, force_x="B", force_y="A", elbow_torque="D"),
                )
            ),
        )
    )
    assert validate_schedule(four, sample_metadata) == ()
    assert validate_schedule(_one(_step()), sample_metadata) == ()


def test_no_library(sample_metadata):
    for sched in (_one(_step()), ExperimentSchedule()):
        issues = validate_schedule(sched, None)
        assert len(issues) == 1
        assert issues[0].kind == ISSUE_NO_LIBRARY
        assert issues[0].format_line() == "Schedule: no valid library is loaded"


def test_no_trials(sample_metadata):
    issues = validate_schedule(ExperimentSchedule(), sample_metadata)
    assert len(issues) == 1
    assert issues[0].kind == ISSUE_NO_TRIALS
    assert issues[0].format_line() == "Schedule: add at least one trial"


def test_trial_without_steps_is_invalid(sample_metadata):
    issues = validate_schedule(ExperimentSchedule((Trial(),)), sample_metadata)
    assert [i.kind for i in issues] == [ISSUE_NO_STEPS]
    assert issues[0].format_line() == "Trial 1: add at least one step"


def test_schedule_issues_in_trial_order(sample_metadata):
    sched = ExperimentSchedule((Trial((_step(),)), Trial(), Trial((_step(0.105),), 1.505)))
    lines = [i.format_line() for i in validate_schedule(sched, sample_metadata)]
    assert lines == [
        "Trial 2: add at least one step",
        "Trial 3: rest time 1.505 s is not a whole number of samples at 100 Hz",
        "Trial 3 / Step 1: 0.105 s is not a whole number of samples at 100 Hz",
    ]
    two = ExperimentSchedule((Trial((_step(),)), Trial()))
    assert [i.format_line() for i in validate_schedule(two, sample_metadata)] == [
        "Trial 2: add at least one step"
    ]


def test_schedule_valid_only_when_every_trial_valid(sample_metadata):
    ok = Trial((_step(),), 2.0)
    assert validate_schedule(ExperimentSchedule((ok, ok)), sample_metadata) == ()
    bad = ExperimentSchedule((ok, Trial((_step(force_x="Z"),))))
    assert [i.trial for i in validate_schedule(bad, sample_metadata)] == [2]


@pytest.mark.parametrize("d", [0.1, 0.07, 0.01, 2.0])
def test_duration_valid(d, sample_metadata):
    assert validate_schedule(_one(_step(d)), sample_metadata) == ()


@pytest.mark.parametrize("d", [0.105, 0.005, 1e307])
def test_duration_non_integral(d, sample_metadata):
    issues = validate_schedule(_one(_step(d)), sample_metadata)
    assert [i.kind for i in issues] == [ISSUE_NON_INTEGRAL_DURATION]


def test_duration_non_integral_text(sample_metadata):
    issues = validate_schedule(_one(_step(0.105)), sample_metadata)
    assert issues[0].format_line() == (
        "Trial 1 / Step 1: 0.105 s is not a whole number of samples at 100 Hz"
    )


@pytest.mark.parametrize("d", [0, -1])
def test_duration_not_positive(d, sample_metadata):
    issues = validate_schedule(_one(_step(d)), sample_metadata)
    assert [i.kind for i in issues] == [ISSUE_BAD_DURATION]
    assert issues[0].format_line() == "Trial 1 / Step 1: duration must be greater than 0 s"


@pytest.mark.parametrize("d", [float("nan"), float("inf"), float("-inf"), True, "2.0", None])
def test_duration_not_finite_number(d, sample_metadata):
    issues = validate_schedule(_one(_step(d)), sample_metadata)
    assert [i.kind for i in issues] == [ISSUE_BAD_DURATION]
    assert issues[0].format_line() == "Trial 1 / Step 1: duration must be a finite number"


def test_rate_change(sample_metadata):
    meta = dataclasses.replace(sample_metadata, sample_rate_hz=200.0)
    assert validate_schedule(_one(_step(0.005)), meta) == ()


def test_missing_variable(sample_metadata):
    step = ScheduleStep(2.0, {"force_x": None, "force_y": None})
    issues = validate_schedule(_one(step), sample_metadata)
    assert len(issues) == 1
    assert issues[0].kind == ISSUE_MISSING_VARIABLE
    assert issues[0].variable == "elbow_torque"
    assert issues[0].format_line() == "Trial 1 / Step 1 / elbow_torque: choose None or a profile"


def test_unknown_profile(sample_metadata):
    issues = validate_schedule(_one(_step(elbow_torque="B")), sample_metadata)
    assert len(issues) == 1
    assert issues[0].kind == ISSUE_UNKNOWN_PROFILE
    assert issues[0].profile == "B"
    assert issues[0].format_line() == (
        "Trial 1 / Step 1 / elbow_torque: profile B is not in the loaded library"
    )
    issues = validate_schedule(_one(_step(force_x=3)), sample_metadata)
    assert [i.kind for i in issues] == [ISSUE_UNKNOWN_PROFILE]


def test_unknown_variable(sample_metadata):
    step = _step(old_var="B")
    issues = validate_schedule(_one(step), sample_metadata)
    assert len(issues) == 1
    assert issues[0].kind == ISSUE_UNKNOWN_VARIABLE
    assert issues[0].format_line() == (
        "Trial 1 / Step 1 / old_var: variable is not in the loaded library"
    )


def test_order_and_all(sample_metadata):
    s1 = ScheduleStep(0.105, {"zzz": "A", "force_y": "Q", "force_x": "A"})
    s2 = ScheduleStep(-1, {"force_x": "A", "force_y": None, "elbow_torque": "B", "aaa": None})
    issues = validate_schedule(ExperimentSchedule((Trial((s1, s2)),)), sample_metadata)
    assert [(i.step, i.kind, i.variable) for i in issues] == [
        (1, ISSUE_NON_INTEGRAL_DURATION, None),
        (1, ISSUE_UNKNOWN_PROFILE, "force_y"),
        (1, ISSUE_MISSING_VARIABLE, "elbow_torque"),
        (1, ISSUE_UNKNOWN_VARIABLE, "zzz"),
        (2, ISSUE_BAD_DURATION, None),
        (2, ISSUE_UNKNOWN_PROFILE, "elbow_torque"),
        (2, ISSUE_UNKNOWN_VARIABLE, "aaa"),
    ]


def test_no_mutation_and_non_letter_library(sample_metadata):
    sched = _one(_step(0.105, force_x="Z"))
    snapshot = ExperimentSchedule(tuple(sched.trials))
    validate_schedule(sched, sample_metadata)
    assert sched == snapshot
    meta = dataclasses.replace(
        sample_metadata,
        variables=(VariableInfo("v", "N", "v.csv", ("Q", "Z"), 200),),
    )
    assert validate_schedule(_one(ScheduleStep(2.0, {"v": "Z"})), meta) == ()
    issues = validate_schedule(_one(ScheduleStep(2.0, {"v": "A"})), meta)
    assert [i.kind for i in issues] == [ISSUE_UNKNOWN_PROFILE]


def test_issue_lines_with_trial():
    assert ScheduleIssue("k", "m").format_line() == "Schedule: m"
    assert ScheduleIssue("k", "m", trial=2).format_line() == "Trial 2: m"
    assert ScheduleIssue("k", "m", step=3, trial=2).format_line() == "Trial 2 / Step 3: m"
    assert (
        ScheduleIssue("k", "m", step=3, variable="elbow_torque", trial=2).format_line()
        == "Trial 2 / Step 3 / elbow_torque: m"
    )
    assert ScheduleIssue("k", "m", step=3).format_line() == "Step 3: m"


def test_validate_trial_matches_schedule_trial(sample_metadata):
    s1 = ScheduleStep(0.105, {"zzz": "A", "force_y": "Q", "force_x": "A"})
    s2 = ScheduleStep(-1, {"force_x": "A", "force_y": None, "elbow_torque": "B", "aaa": None})
    whole = validate_schedule(ExperimentSchedule((Trial((s1, s2)),)), sample_metadata)
    trial = validate_trial(Trial((s1, s2)), sample_metadata, 1)
    assert whole == trial
    assert all(i.trial == 1 for i in trial)


def test_validate_trial_line_texts(sample_metadata):
    issues = validate_trial(Trial((_step(), _step(0.105))), sample_metadata, 2)
    assert issues[0].format_line() == (
        "Trial 2 / Step 2: 0.105 s is not a whole number of samples at 100 Hz"
    )
    issues = validate_trial(Trial((_step(elbow_torque="B"),)), sample_metadata, 2)
    assert issues[0].format_line() == (
        "Trial 2 / Step 1 / elbow_torque: profile B is not in the loaded library"
    )


def test_validate_trial_empty(sample_metadata):
    issues = validate_trial(Trial(), sample_metadata, 1)
    assert [i.kind for i in issues] == [ISSUE_NO_STEPS]
    assert issues[0].format_line() == "Trial 1: add at least one step"
    issues = validate_trial(Trial((), -1.0), sample_metadata, 1)
    assert [i.kind for i in issues] == [ISSUE_NO_STEPS, ISSUE_BAD_REST]


@pytest.mark.parametrize("rest", [0.0, 5.0, 0.07, 1.0])
def test_rest_valid(rest, sample_metadata):
    assert validate_trial(Trial((_step(),), rest), sample_metadata, 1) == ()


@pytest.mark.parametrize("rest", [float("nan"), float("inf"), True, "5"])
def test_rest_not_finite_number(rest, sample_metadata):
    issues = validate_trial(Trial((_step(),), rest), sample_metadata, 1)
    assert [i.kind for i in issues] == [ISSUE_BAD_REST]
    assert issues[0].format_line() == "Trial 1: rest time must be a finite number"


@pytest.mark.parametrize("rest", [-1.0, -0.01])
def test_rest_negative(rest, sample_metadata):
    issues = validate_trial(Trial((_step(),), rest), sample_metadata, 1)
    assert [i.kind for i in issues] == [ISSUE_BAD_REST]
    assert issues[0].format_line() == "Trial 1: rest time must be 0 s or more"


@pytest.mark.parametrize("rest", [1.505, 0.005])
def test_rest_non_integral(rest, sample_metadata):
    trial = Trial((_step(),), rest)
    issues = validate_trial(trial, sample_metadata, 3)
    assert [i.kind for i in issues] == [ISSUE_NON_INTEGRAL_REST]
    assert issues[0].format_line() == (
        f"Trial 3: rest time {rest} s is not a whole number of samples at 100 Hz"
    )
    assert trial.rest_s == rest


def test_rest_issue_precedes_step_issues(sample_metadata):
    issues = validate_trial(Trial((_step(0.105),), 1.505), sample_metadata, 1)
    assert [i.kind for i in issues] == [ISSUE_NON_INTEGRAL_REST, ISSUE_NON_INTEGRAL_DURATION]
