"""Pure generator validation tests: GEN-01, GEN-04, D-05, D-07, D-21, D-22.

Qt-free. Includes agreement with ``parse_manifest`` on the sample-count rule.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from perturbation_ui.backend.generator import validation as v
from perturbation_ui.backend.library.archive import ArchiveListing
from perturbation_ui.backend.library.manifest import parse_manifest

MINUS = "−"


def lines(issues):
    return [i.format_line() for i in issues]


def manifest_accepts(rate: float, duration: float) -> bool:
    text = (
        "library_version: '1.0'\n"
        f"sample_rate_hz: {rate!r}\n"
        f"duration_s: {duration!r}\n"
        "profiles: [A]\n"
        "variables:\n"
        "  - {name: x, file: x.csv, unit: N}\n"
    )
    listing = ArchiveListing(
        source_name="t.zip",
        names=("manifest.yaml", "x.csv"),
        manifest_name="manifest.yaml",
        manifest_dir="",
    )
    _spec, issues = parse_manifest(text.encode(), listing)
    return not any(
        "samples" in i.message and ("whole" in i.message or "at least" in i.message)
        for i in issues
    )


# --- sample count -------------------------------------------------------------


@pytest.mark.parametrize(
    ("rate", "duration", "expected"),
    [(1000, 2.0, 2000), (44100, 0.1, 4410), (1000, 2.0005, None), (1000, 0.0001, None)],
)
def test_sample_count(rate, duration, expected):
    assert v.sample_count(rate, duration) == expected


@pytest.mark.parametrize(
    ("rate", "duration"), [(1000, 2.0), (44100, 0.1), (1000, 2.0005), (1000, 0.0001)]
)
def test_sample_count_agrees_with_manifest(rate, duration):
    assert (v.sample_count(rate, duration) is not None) == manifest_accepts(rate, duration)


def test_sample_count_never_rounds_non_integral():
    assert v.sample_count(1000, 2.0005) is None
    assert v.sample_count(float("inf"), 1.0) is None


def test_is_whole_multiple():
    assert v.is_whole_multiple(0.5, 1000, 1)
    assert not v.is_whole_multiple(0.0005, 1000, 1)
    assert v.is_whole_multiple(0.0, 1000, 0)
    assert not v.is_whole_multiple(float("nan"), 1000, 0)


# --- library settings ---------------------------------------------------------


def test_library_settings_valid():
    assert v.validate_library_settings(1000, 2.0) == []


def test_library_settings_non_integral():
    issues = v.validate_library_settings(1000, 2.0005)
    assert lines(issues) == [
        "Library: 1000 Hz × 2.0005 s = 2000.5 samples; the sample count must be a whole number"
    ]
    assert issues[0].field == "duration"


def test_library_settings_bad_rate():
    issues = v.validate_library_settings(0, 2.0)
    assert lines(issues) == ["Library: Sample rate must be greater than 0 Hz"]
    assert issues[0].field == "sample_rate"
    assert lines(v.validate_library_settings(float("nan"), 2.0)) == [
        "Library: Sample rate must be a finite number"
    ]


def test_library_settings_bad_duration():
    assert lines(v.validate_library_settings(1000, -1)) == [
        "Library: Duration must be greater than 0 s"
    ]
    assert lines(v.validate_library_settings(1000, float("inf"))) == [
        "Library: Duration must be a finite number"
    ]


def test_library_settings_both_bad_listed():
    assert len(v.validate_library_settings(0, -1)) == 2


# --- frequency / amplitude ----------------------------------------------------


def test_frequency_nyquist():
    expected = ["Frequency: 600 Hz is not below the Nyquist frequency 500 Hz"]
    assert lines(v.check_frequency(600, "Frequency", "frequency", 1000)) == expected
    assert v.check_frequency(500, "Frequency", "frequency", 1000)
    assert v.check_frequency(499, "Frequency", "frequency", 1000) == []


@pytest.mark.parametrize("bad", [0, -1, float("nan")])
def test_frequency_not_positive_finite(bad):
    assert lines(v.check_frequency(bad, "Frequency", "frequency", 1000)) == [
        "Frequency: must be a finite number greater than 0"
    ]


def test_frequency_rate_none_skips_nyquist():
    assert v.check_frequency(600, "Frequency", "frequency", None) == []


@pytest.mark.parametrize("bad", [0, -1, float("inf")])
def test_amplitude_rejected(bad):
    issues = v.check_amplitude(bad)
    assert lines(issues) == ["Amplitude: must be a finite number greater than 0"]
    assert issues[0].field == "amplitude"


def test_amplitude_ok():
    assert v.check_amplitude(2.5) == []


# --- parsing ------------------------------------------------------------------


def test_parse_decimal():
    assert v.parse_decimal(" 2.5 ") == 2.5
    for bad in ("1_000", "2,5", "２", "", "abc", "   "):
        assert v.parse_decimal(bad) is None
    assert math.isnan(v.parse_decimal("nan"))


def test_parse_number():
    value, issues = v.parse_number("abc", "Frequency", "frequency")
    assert value is None
    assert lines(issues) == ['Frequency: "abc" is not a number']
    assert v.parse_number("3", "Frequency", "frequency") == (3.0, [])


def test_parse_whole():
    value, issues = v.parse_whole("4.5", "Filter order", "order", 1)
    assert value is None
    assert lines(issues) == ["Filter order: must be a whole number of 1 or more"]
    assert v.parse_whole("4", "Filter order", "order", 1) == (4, [])
    assert v.parse_whole("4.0", "Filter order", "order", 1) == (4, [])
    assert v.parse_whole("0", "Filter order", "order", 1)[0] is None


def test_parse_seed():
    assert v.parse_seed("") == (None, [])
    assert v.parse_seed("  ") == (None, [])
    assert v.parse_seed("7") == (7, [])
    value, issues = v.parse_seed("-1")
    assert value is None
    assert lines(issues) == ["Seed: must be a whole number of 0 or more"]


def test_format_number():
    assert v.format_number(5.0) == "5"
    assert v.format_number(-5.0) == MINUS + "5"
    assert v.format_number(2.0005) == "2.0005"


def test_issue_format_line_no_prefix():
    assert v.GeneratorIssue("S", "m").format_line() == "S: m"


# --- new variable -------------------------------------------------------------


def test_new_variable_valid():
    var, issues = v.validate_new_variable("force_x", "N", "-5", "5", [])
    assert issues == []
    assert var == v.NewVariable("force_x", "N", -5.0, 5.0)


def test_new_variable_no_limits_and_empty_unit():
    var, issues = v.validate_new_variable("a", "", "", " ", [])
    assert issues == []
    assert var == v.NewVariable("a", "", None, None)


def test_new_variable_name_required():
    var, issues = v.validate_new_variable("", "N", "", "", [])
    assert var is None
    assert lines(issues) == ["Name: is required"]
    assert issues[0].field == "name"


@pytest.mark.parametrize("bad", ["force x", "1abc", "a" * 65, "f/x", "..", "éx"])
def test_new_variable_bad_names(bad):
    var, issues = v.validate_new_variable(bad, "N", "", "", [])
    assert var is None
    assert issues and issues[0].field == "name"


def test_new_variable_bad_name_message():
    _var, issues = v.validate_new_variable("force x", "N", "", "", [])
    assert lines(issues) == [
        'Name: "force x" may use only letters, digits and _, and must not start with a digit'
    ]


def test_new_variable_duplicate_name_ignoring_case():
    var, issues = v.validate_new_variable("Force_X", "N", "", "", [("force_x", "force_x.csv")])
    assert var is None
    assert lines(issues) == [
        'Name: a variable named "Force_X" already exists (names are compared ignoring case)'
    ]


def test_new_variable_duplicate_file_ignoring_case():
    var, issues = v.validate_new_variable("abc", "N", "", "", [("other", "ABC.csv")])
    assert var is None
    assert len(issues) == 1 and issues[0].field == "name"
    assert "ABC.csv" in issues[0].message


def test_new_variable_bad_min_max():
    _var, issues = v.validate_new_variable("a", "N", "abc", "", [])
    assert lines(issues) == ["Min: must be a finite number"]
    _var, issues = v.validate_new_variable("a", "N", "", "inf", [])
    assert lines(issues) == ["Max: must be a finite number"]


def test_new_variable_min_greater_than_max():
    var, issues = v.validate_new_variable("a", "N", "-5", "-10", [])
    assert var is None
    assert lines(issues) == [f"Min: {MINUS}5 is greater than max {MINUS}10"]


def test_new_variable_all_problems_listed():
    _var, issues = v.validate_new_variable("1x", "N", "abc", "xyz", [])
    assert [i.field for i in issues] == ["name", "min", "max"]


def test_variable_file_name():
    assert v.variable_file_name("force_x") == "force_x.csv"


# --- limits -------------------------------------------------------------------


def test_limits_max_exceeded():
    values = np.array([0.0, 5.0, -1.0])
    assert lines(v.check_limits("force_x", values, "N", None, 2.0)) == [
        "force_x: generated maximum 5.00 N exceeds max_value 2.00 N by 3.00 N"
    ]


def test_limits_min_exceeded():
    values = np.array([0.0, -5.0])
    assert lines(v.check_limits("force_x", values, "N", -2.0, None)) == [
        f"force_x: generated minimum {MINUS}5.00 N is below min_value {MINUS}2.00 N by 3.00 N"
    ]


def test_limits_exact_equal_accepted():
    assert v.check_limits("force_x", np.array([2.0, -2.0]), "N", -2.0, 2.0) == []


def test_limits_no_unit_omits_space():
    issues = v.check_limits("x", np.array([5.0]), "", None, 2.0)
    assert lines(issues) == ["x: generated maximum 5.00 exceeds max_value 2.00 by 3.00"]


def test_limits_tiny_excess_not_reported_as_zero():
    over = float(np.nextafter(2.0, 3.0))
    issues = v.check_limits("x", np.array([over]), "N", None, 2.0)
    assert len(issues) == 1
    assert "by 0.00" not in issues[0].message


def test_limits_none_declared():
    assert v.check_limits("x", np.array([1e9]), "N", None, None) == []
