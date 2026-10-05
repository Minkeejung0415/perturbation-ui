"""Signal synthesis for the generator: Sine, peak/RMS scaling, strict limit checks.

GEN-02, GEN-03, GEN-04, D-12, D-13, D-14, D-21, D-22, D-29. Qt-free, no I/O.

The time axis follows the MATLAB reference ``t = (1/fs):(1/fs):duration`` (D-12),
so row 0 is the ``t = dt`` sample, not ``t = 0``. Nothing is ever clipped or
repaired (D-21): a waveform that breaks a declared limit is rejected (D-22).

Later plans register more kinds by adding entries to the dispatch tables below
(``_BUILDERS``, ``_VALIDATORS``, ``_SYNTHESIZERS``, ``_DESCRIBERS``) and to
``SIGNAL_KINDS``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, ClassVar

import numpy as np

from perturbation_ui.backend.generator import validation
from perturbation_ui.backend.generator.validation import GeneratorIssue, format_number
from perturbation_ui.backend.preview import SEPARATOR

AMPLITUDE_MODES = ("peak", "rms")
SIGNAL_KINDS: dict[str, str] = {"sine": "Sine"}


@dataclass(frozen=True)
class SineSpec:
    frequency_hz: float
    amplitude: float
    amplitude_mode: str = "peak"
    kind: ClassVar[str] = "sine"


@dataclass(frozen=True)
class GeneratedSignal:
    values: np.ndarray = field(compare=False)
    description: str
    provenance: Mapping[str, object]


# --- time axis and amplitude --------------------------------------------------


def generation_time_axis(sample_count: int, sample_rate_hz: float) -> np.ndarray:
    """``t[i] = (i + 1) / fs`` (D-12); deliberately starts at dt, not 0."""
    return (np.arange(sample_count, dtype=np.float64) + 1.0) / float(sample_rate_hz)


def scale_amplitude(values: np.ndarray, mode: str, target: float) -> np.ndarray:
    """Return a new array scaled to the peak or RMS ``target`` (D-13, D-29)."""
    if mode not in AMPLITUDE_MODES:
        raise ValueError(f"unknown amplitude mode: {mode!r}")
    x = np.asarray(values, dtype=np.float64)
    if mode == "peak":
        magnitude = np.abs(x)
        index = int(np.argmax(magnitude))
        peak = float(magnitude[index])
        if peak == 0.0 or not math.isfinite(peak):
            raise ValueError("signal is all zeros and cannot be scaled")
        y = x * (target / peak)
        # Pin the peak sample so max|y| == target exactly, and remove any
        # one-ulp rounding overshoot from samples that tie with the peak.
        over = np.abs(y) > target
        y[over] = np.copysign(target, y[over])
        y[index] = math.copysign(target, x[index])
        return y
    rms = math.sqrt(float(np.mean(x * x)))
    if rms == 0.0 or not math.isfinite(rms):
        raise ValueError("signal is all zeros and cannot be scaled")
    return x * (target / rms)


# --- per-kind tables ----------------------------------------------------------


def _build_sine(
    texts: Mapping[str, str], mode: str
) -> tuple[SineSpec | None, list[GeneratorIssue]]:
    frequency, issues = validation.parse_number(texts.get("frequency", ""), "Frequency", "frequency")
    amplitude, amp_issues = validation.parse_number(
        texts.get("amplitude", ""), "Amplitude", "amplitude"
    )
    issues.extend(amp_issues)
    if amplitude is not None:
        issues.extend(validation.check_amplitude(amplitude))
    if frequency is not None:
        issues.extend(validation.check_frequency(frequency, "Frequency", "frequency", None))
    if issues:
        return None, issues
    return SineSpec(float(frequency), float(amplitude), mode), []


def _validate_sine(spec: SineSpec, sample_rate_hz: float) -> list[GeneratorIssue]:
    issues = validation.check_frequency(spec.frequency_hz, "Frequency", "frequency", sample_rate_hz)
    issues.extend(validation.check_amplitude(spec.amplitude))
    return issues


def _synthesize_sine(spec: SineSpec, t: np.ndarray) -> np.ndarray:
    return np.sin(2.0 * np.pi * spec.frequency_hz * t)


def _describe_sine(spec: SineSpec, unit: str) -> str:
    return f"Sine {format_number(spec.frequency_hz)} Hz" + _amplitude_text(spec, unit)


def _amplitude_text(spec: Any, unit: str) -> str:
    label = "peak" if spec.amplitude_mode == "peak" else "RMS"
    text = f"{SEPARATOR}{label} {format_number(spec.amplitude)}"
    return text + (f" {unit}" if unit else "")


def _params_sine(spec: SineSpec) -> dict[str, object]:
    return {"frequency_hz": float(spec.frequency_hz)}


_BUILDERS: dict[str, Callable[[Mapping[str, str], str], tuple[Any, list[GeneratorIssue]]]] = {
    "sine": _build_sine,
}
_VALIDATORS: dict[str, Callable[[Any, float], list[GeneratorIssue]]] = {"sine": _validate_sine}
_SYNTHESIZERS: dict[str, Callable[[Any, np.ndarray], np.ndarray]] = {"sine": _synthesize_sine}
_DESCRIBERS: dict[str, Callable[[Any, str], str]] = {"sine": _describe_sine}
_PARAMS: dict[str, Callable[[Any], dict[str, object]]] = {"sine": _params_sine}


# --- public API ---------------------------------------------------------------


def build_spec(
    kind: str, texts: Mapping[str, str], amplitude_mode: str | None
) -> tuple[object | None, list[GeneratorIssue]]:
    if kind not in _BUILDERS:
        raise ValueError(f"unregistered signal kind: {kind!r}")
    mode = "peak" if amplitude_mode is None else amplitude_mode
    if mode not in AMPLITUDE_MODES:
        raise ValueError(f"unknown amplitude mode: {mode!r}")
    return _BUILDERS[kind](texts, mode)


def validate_spec(spec: Any, sample_rate_hz: float, duration_s: float) -> list[GeneratorIssue]:
    return _VALIDATORS[spec.kind](spec, sample_rate_hz)


def describe(spec: Any, unit: str) -> str:
    return _DESCRIBERS[spec.kind](spec, unit)


def format_profile_tooltip(provenance: Mapping[str, object]) -> str:
    kind = str(provenance.get("type", ""))
    text = SIGNAL_KINDS.get(kind, kind)
    params = provenance.get("params")
    if isinstance(params, Mapping) and "order" in params:
        text += f"{SEPARATOR}order {params['order']}"
    seed = provenance.get("seed")
    if seed is not None:
        text += f"{SEPARATOR}seed {seed}"
        if isinstance(params, Mapping) and "candidates" in params:
            text += f"{SEPARATOR}candidates {params['candidates']}"
    return text


def generate(
    spec: Any,
    sample_rate_hz: float,
    duration_s: float,
    *,
    variable: str,
    unit: str = "",
    min_value: float | None = None,
    max_value: float | None = None,
) -> tuple[GeneratedSignal | None, list[GeneratorIssue]]:
    issues = validation.validate_library_settings(sample_rate_hz, duration_s)
    issues.extend(validate_spec(spec, sample_rate_hz, duration_s))
    if issues:
        return None, issues
    count = validation.sample_count(sample_rate_hz, duration_s)
    if count is None:  # unreachable after validate_library_settings; never guess
        return None, [GeneratorIssue("Library", "sample count is not a whole number", "duration")]
    t = generation_time_axis(count, sample_rate_hz)
    raw = _SYNTHESIZERS[spec.kind](spec, t)
    try:
        values = scale_amplitude(raw, spec.amplitude_mode, spec.amplitude)
    except ValueError:
        label = SIGNAL_KINDS.get(spec.kind, spec.kind)
        message = "generated signal is all zeros and cannot be scaled"
        return None, [GeneratorIssue(label, message)]
    limit_issues = validation.check_limits(variable, values, unit, min_value, max_value)
    if limit_issues:
        return None, limit_issues
    final = np.ascontiguousarray(values, dtype=np.float64).copy()
    final.flags.writeable = False
    provenance = MappingProxyType(
        {
            "type": spec.kind,
            "amplitude_mode": str(spec.amplitude_mode),
            "amplitude": float(spec.amplitude),
            "seed": None,
            "params": _PARAMS[spec.kind](spec),
        }
    )
    return GeneratedSignal(final, describe(spec, unit), provenance), []
