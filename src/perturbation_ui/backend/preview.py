"""Pure, Qt-free preview helpers for Phase 3.

Range, stats and copy formatting (D-07, D-08, D-12, D-13, D-14, PERT-04,
PERT-05). The time axis is derived from the sample rate, never read.
"""

from __future__ import annotations

import numpy as np

SEPARATOR = " · "
MINUS = "−"


def time_axis(sample_count: int, sample_rate_hz: float) -> np.ndarray:
    """Return t[i] = i / sample_rate_hz as float64."""
    return np.arange(sample_count, dtype=np.float64) / float(sample_rate_hz)


def compute_y_range(
    values: np.ndarray,
    lo: float | None = None,
    hi: float | None = None,
    pad_frac: float = 0.08,
    min_half_span: float = 1.0,
) -> tuple[float, float]:
    """Explicit padded y-range, widened by declared limits only when passed."""
    if values.size == 0:
        raise ValueError("cannot compute a range for an empty waveform")
    vmin = float(np.min(values))
    vmax = float(np.max(values))
    if lo is not None:
        vmin = min(vmin, float(lo))
    if hi is not None:
        vmax = max(vmax, float(hi))
    span = vmax - vmin
    if span == 0:
        return (vmin - min_half_span, vmin + min_half_span)
    pad = span * pad_frac
    return (vmin - pad, vmax + pad)


def waveform_stats(values: np.ndarray) -> tuple[float, float, float]:
    """Return (min, max, |peak|) as Python floats."""
    vmin = float(np.min(values))
    vmax = float(np.max(values))
    return (vmin, vmax, max(abs(vmin), abs(vmax)))


def format_value(value: float) -> str:
    """Two decimals, U+2212 minus, never '-0.00'."""
    text = f"{float(value):.2f}"
    if text == "-0.00":
        return "0.00"
    if text.startswith("-"):
        return MINUS + text[1:]
    return text


def format_rate(sample_rate_hz: float) -> str:
    """Sample rate such as '100 Hz'."""
    return f"{sample_rate_hz:g} Hz"


def format_duration(duration_s: float) -> str:
    """Duration such as '2.0 s'."""
    text = f"{float(duration_s):.10g}"
    if "." not in text and "e" not in text:
        text += ".0"
    return f"{text} s"


def format_header_parts(
    variable: str,
    profile: str | None,
    unit: str,
    sample_rate_hz: float,
    duration_s: float,
    sample_count: int,
) -> tuple[str, str]:
    """Return (heading, rest) for the detail header."""
    if profile is None:
        return (f"{variable}{SEPARATOR}None", "")
    heading = f"{variable}{SEPARATOR}profile {profile}"
    rest = SEPARATOR.join(
        [
            unit,
            format_rate(sample_rate_hz),
            format_duration(duration_s),
            f"{sample_count} samples",
        ]
    )
    return (heading, rest)


def format_header(
    variable: str,
    profile: str | None,
    unit: str,
    sample_rate_hz: float,
    duration_s: float,
    sample_count: int,
) -> str:
    """Full header string: heading joined with the rest when present."""
    heading, rest = format_header_parts(
        variable, profile, unit, sample_rate_hz, duration_s, sample_count
    )
    return f"{heading}{SEPARATOR}{rest}" if rest else heading


def _with_unit(text: str, unit: str) -> str:
    return f"{text} {unit}" if unit else text


def format_stats(values: np.ndarray, unit: str) -> str:
    """Stats line: 'min X U · max Y U · |peak| Z U'."""
    vmin, vmax, peak = waveform_stats(values)
    return SEPARATOR.join(
        [
            "min " + _with_unit(format_value(vmin), unit),
            "max " + _with_unit(format_value(vmax), unit),
            "|peak| " + _with_unit(format_value(peak), unit),
        ]
    )


def format_limit_label(kind: str, value: float, unit: str) -> str:
    """Limit line label such as 'max 20.00 N'."""
    if kind not in ("min", "max"):
        raise ValueError(f"limit kind must be 'min' or 'max', got {kind!r}")
    return f"{kind} " + _with_unit(format_value(value), unit)
