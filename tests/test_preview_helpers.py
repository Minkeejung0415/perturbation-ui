"""Unit tests for the pure Phase 3 preview helpers.

Covers PERT-04, PERT-05 and decisions D-07, D-08, D-12, D-13, D-14.
No Qt is imported here.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from perturbation_ui.backend.preview import (
    compute_y_range,
    format_duration,
    format_header,
    format_header_parts,
    format_limit_label,
    format_rate,
    format_stats,
    format_value,
    time_axis,
    waveform_stats,
)

MINUS = "−"


def test_range_flat_zero():
    assert compute_y_range(np.zeros(200)) == pytest.approx((-1.0, 1.0))


def test_range_flat_constant():
    assert compute_y_range(np.full(5, 3.0)) == pytest.approx((2.0, 4.0))


def test_range_padded():
    assert compute_y_range(np.array([-10.0, 10.0])) == pytest.approx((-11.6, 11.6))


def test_range_empty_raises():
    with pytest.raises(ValueError):
        compute_y_range(np.array([]))


def test_limit_widens_flat():
    assert compute_y_range(np.zeros(200), lo=-20.0, hi=20.0) == pytest.approx(
        (-23.2, 23.2)
    )


def test_limit_hi_only():
    assert compute_y_range(np.array([-10.0, 10.0]), hi=20.0) == pytest.approx(
        (-12.4, 22.4)
    )


def test_limit_lo_only():
    assert compute_y_range(np.array([0.0, 5.0]), lo=-20.0) == pytest.approx(
        (-22.0, 7.0)
    )


def test_limit_inside_data_does_not_shrink():
    assert compute_y_range(
        np.array([-30.0, 30.0]), lo=-20.0, hi=20.0
    ) == pytest.approx((-34.8, 34.8))


def test_time_axis_values_and_dtype():
    t = time_axis(4, 1000.0)
    assert t.dtype == np.float64
    assert t == pytest.approx([0.0, 0.001, 0.002, 0.003])
    assert time_axis(200, 100.0)[-1] == pytest.approx(1.99)


def test_stats_values():
    assert waveform_stats(np.array([-10.0, 3.0, 10.0])) == (-10.0, 10.0, 10.0)
    assert waveform_stats(np.array([-12.0, 3.0])) == (-12.0, 3.0, 12.0)
    assert waveform_stats(np.zeros(3)) == (0.0, 0.0, 0.0)
    assert all(type(v) is float for v in waveform_stats(np.zeros(3)))


@pytest.mark.parametrize(
    "value,expected",
    [
        (-10, MINUS + "10.00"),
        (10, "10.00"),
        (0.0, "0.00"),
        (-0.0, "0.00"),
        (-0.004, "0.00"),
        (1234.5678, "1234.57"),
    ],
)
def test_format_value(value, expected):
    out = format_value(value)
    assert out == expected
    assert "-" not in out


def test_header_rate_and_duration():
    assert format_rate(100.0) == "100 Hz"
    assert format_rate(2.5) == "2.5 Hz"
    assert format_duration(2.0) == "2.0 s"
    assert format_duration(2.25) == "2.25 s"
    assert format_duration(0.004) == "0.004 s"
    assert format_duration(10) == "10.0 s"


def test_header_selected():
    assert (
        format_header("force_x", "C", "N", 100.0, 2.0, 200)
        == "force_x · profile C · N · 100 Hz · 2.0 s · 200 samples"
    )
    assert format_header_parts("elbow_torque", "D", "Nm", 100.0, 2.0, 200) == (
        "elbow_torque · profile D",
        "Nm · 100 Hz · 2.0 s · 200 samples",
    )


def test_header_none():
    assert format_header("force_x", None, "N", 100.0, 2.0, 200) == "force_x · None"
    assert format_header_parts("force_x", None, "N", 100.0, 2.0, 200) == (
        "force_x · None",
        "",
    )


def test_stats_format():
    assert (
        format_stats(np.array([-10.0, 0.0, 10.0]), "N")
        == "min " + MINUS + "10.00 N · max 10.00 N · |peak| 10.00 N"
    )
    assert (
        format_stats(np.zeros(3), "N")
        == "min 0.00 N · max 0.00 N · |peak| 0.00 N"
    )


def test_limit_label():
    assert format_limit_label("max", 20.0, "N") == "max 20.00 N"
    assert format_limit_label("min", -20.0, "N") == "min " + MINUS + "20.00 N"
    with pytest.raises(ValueError):
        format_limit_label("mid", 1.0, "N")


def test_guard_preview_is_qt_free():
    src = (
        Path(__file__).resolve().parent.parent
        / "src"
        / "perturbation_ui"
        / "backend"
        / "preview.py"
    ).read_text(encoding="utf-8")
    code = [ln for ln in src.splitlines() if not ln.lstrip().startswith("#")]
    joined = "\n".join(code)
    assert "PySide6" not in joined
    assert "pyqtgraph" not in joined
