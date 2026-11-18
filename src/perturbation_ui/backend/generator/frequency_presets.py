"""Build explicit MVS frequency lists before waveform generation."""

import math

import numpy as np

from .validation import parse_decimal, validate_mvs


def frequency_preset(
    spacing: str, start_text: str, stop_text: str, count_text: str,
    sample_rate_hz: float | None, duration_s: float | None,
) -> tuple[float, ...]:
    """Return nearest duration bins, rejecting collisions instead of dropping points."""
    if spacing not in ("linear", "log"):
        raise ValueError("Choose linear or logarithmic spacing.")
    if any(v is None or not math.isfinite(v) or v <= 0
           for v in (sample_rate_hz, duration_s)):
        raise ValueError("Set a valid sample rate and duration first.")
    start, stop, count = map(parse_decimal, (start_text, stop_text, count_text))
    if start is None or stop is None or not (0 < start < stop):
        raise ValueError("Start and end must be finite, with 0 < start < end.")
    if count is None or not count.is_integer() or not 2 <= count <= 10000:
        raise ValueError("Frequency count must be a whole number from 2 to 10000.")
    assert sample_rate_hz is not None and duration_s is not None
    if stop >= sample_rate_hz / 2:
        raise ValueError("End frequency must be below half the sample rate (Nyquist).")
    if not math.isfinite(stop * duration_s):
        raise ValueError("Frequency range and duration are too large.")
    values = (np.linspace if spacing == "linear" else np.geomspace)(start, stop, int(count))
    bins = np.rint(values * duration_s)
    if len(np.unique(bins)) != int(count):
        raise ValueError("Some frequencies land on the same duration bin. Use fewer frequencies, a wider range, or a longer duration.")
    result = tuple(float(value / duration_s) for value in bins)
    issues = validate_mvs(result, 1, sample_rate_hz, duration_s)
    if issues:
        raise ValueError("The nearest valid bins include zero or Nyquist. Increase the start, lower the end, or use a longer duration.")
    return result
