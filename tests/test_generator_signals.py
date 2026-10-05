"""Pure Sine generation tests: GEN-02, GEN-03, GEN-04, D-12, D-13, D-14, D-22, D-29.

Qt-free; small N (1000 Hz, 2.0 s).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from perturbation_ui.backend.generator import signals as s

FS = 1000.0
T = 2.0


def lines(issues):
    return [i.format_line() for i in issues]


def test_time_axis_starts_at_dt():
    assert np.allclose(s.generation_time_axis(4, 1000), [0.001, 0.002, 0.003, 0.004])


def test_sine_matches_formula_and_is_not_t0():
    signal, issues = s.generate(s.SineSpec(2.0, 1.0, "peak"), FS, T, variable="v")
    assert issues == []
    assert len(signal.values) == 2000
    expected = np.sin(2 * np.pi * 2.0 * (np.arange(2000) + 1) / FS)
    expected = expected / np.max(np.abs(expected))
    assert np.allclose(signal.values, expected, rtol=0, atol=1e-12)
    assert signal.values[0] != 0.0
    assert np.max(np.abs(signal.values)) == 1.0


@pytest.mark.parametrize("target", [5.0, 0.1, 3.3])
def test_peak_mode_exact(target):
    signal, issues = s.generate(s.SineSpec(3.0, target, "peak"), FS, T, variable="v")
    assert issues == []
    assert np.max(np.abs(signal.values)) == target


@pytest.mark.parametrize("target", [5.0, 0.1, 3.3])
def test_rms_mode(target):
    signal, issues = s.generate(s.SineSpec(3.0, target, "rms"), FS, T, variable="v")
    assert issues == []
    rms = math.sqrt(float(np.mean(signal.values**2)))
    assert abs(rms - target) <= 1e-12 * target


def test_scale_amplitude_errors():
    with pytest.raises(ValueError):
        s.scale_amplitude(np.zeros(4), "peak", 1.0)
    with pytest.raises(ValueError):
        s.scale_amplitude(np.ones(4), "bogus", 1.0)


def test_scale_amplitude_returns_new_array():
    x = np.array([1.0, -2.0, 0.5])
    y = s.scale_amplitude(x, "peak", 4.0)
    assert y is not x
    assert x[1] == -2.0
    assert y[1] == -4.0


def test_values_read_only_contiguous_float64():
    signal, _ = s.generate(s.SineSpec(2.0, 1.0), FS, T, variable="v")
    assert signal.values.dtype == np.float64
    assert signal.values.flags.c_contiguous
    assert signal.values.flags.writeable is False


def test_nyquist_rejected():
    signal, issues = s.generate(s.SineSpec(600.0, 1.0), FS, T, variable="v")
    assert signal is None
    assert lines(issues) == ["Frequency: 600 Hz is not below the Nyquist frequency 500 Hz"]


def test_both_parameter_issues_listed():
    signal, issues = s.generate(s.SineSpec(600.0, 0.0), FS, T, variable="v")
    assert signal is None
    assert len(issues) == 2


def test_library_timing_issue_no_waveform():
    signal, issues = s.generate(s.SineSpec(2.0, 1.0), 1000, 2.0005, variable="v")
    assert signal is None
    assert issues and issues[0].subject == "Library"


def test_limit_exceeded_rejected_not_clipped():
    signal, issues = s.generate(
        s.SineSpec(2.0, 5.0), FS, T, variable="force_x", unit="N", max_value=2.0
    )
    assert signal is None
    assert lines(issues) == ["force_x: generated maximum 5.00 N exceeds max_value 2.00 N by 3.00 N"]


def test_peak_equal_to_limit_accepted():
    signal, issues = s.generate(
        s.SineSpec(2.0, 2.0), FS, T, variable="v", unit="N", min_value=-2.0, max_value=2.0
    )
    assert issues == []
    assert signal is not None


def test_build_spec_ok():
    spec, issues = s.build_spec("sine", {"frequency": "2", "amplitude": "5"}, "peak")
    assert issues == []
    assert spec == s.SineSpec(2.0, 5.0, "peak")


def test_build_spec_two_issues():
    spec, issues = s.build_spec("sine", {"frequency": "abc", "amplitude": "0"}, "peak")
    assert spec is None
    assert lines(issues) == [
        'Frequency: "abc" is not a number',
        "Amplitude: must be a finite number greater than 0",
    ]


def test_build_spec_unknown_kind():
    with pytest.raises(ValueError):
        s.build_spec("bogus", {}, "peak")


def test_describe():
    assert s.describe(s.SineSpec(2, 5, "peak"), "N") == "Sine 2 Hz · peak 5 N"
    assert s.describe(s.SineSpec(2, 1.5, "rms"), "") == "Sine 2 Hz · RMS 1.5"


def test_provenance_plain_types_and_tooltip():
    signal, _ = s.generate(s.SineSpec(2.0, 5.0, "peak"), FS, T, variable="v", unit="N")
    assert dict(signal.provenance) == {
        "type": "sine",
        "amplitude_mode": "peak",
        "amplitude": 5.0,
        "seed": None,
        "params": {"frequency_hz": 2.0},
    }
    assert type(signal.provenance["amplitude"]) is float
    assert type(signal.provenance["params"]["frequency_hz"]) is float
    assert signal.description == "Sine 2 Hz · peak 5 N"
    assert s.format_profile_tooltip(signal.provenance) == "Sine"


def test_signal_kinds_registered():
    assert s.SIGNAL_KINDS["sine"] == "Sine"
    assert s.AMPLITUDE_MODES == ("peak", "rms")
