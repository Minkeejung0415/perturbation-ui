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
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, ClassVar

import numpy as np
from scipy import signal as sps

from perturbation_ui.backend.generator import validation
from perturbation_ui.backend.generator.validation import GeneratorIssue, format_number
from perturbation_ui.backend.preview import SEPARATOR

AMPLITUDE_MODES = ("peak", "rms")
SIGNAL_KINDS: dict[str, str] = {"sine": "Sine", "svs": "SVS", "mvs": "MVS", "square": "Square", "syncms": "syncMS"}
SYNCMS_COMPONENTS = 1000
SYNCMS_F_RANGE = (0.01, 0.5)
SYNCMS_AMP_RANGE = (-1.0, 1.0)
SYNCMS_PHASE_RANGE = (0.0, math.pi)

# Candidate-search working set per batch: 4e6 float64 elements is about 32 MB per
# array (T-03.2-15). Seeded results never depend on this value.
_CHUNK_ELEMENTS = 4_000_000


@dataclass(frozen=True)
class SineSpec:
    frequency_hz: float
    amplitude: float
    amplitude_mode: str = "peak"
    kind: ClassVar[str] = "sine"


@dataclass(frozen=True)
class SvsSpec:
    f_low_hz: float
    f_high_hz: float
    order: int
    amplitude: float
    amplitude_mode: str = "peak"
    seed: int | None = None
    candidates: int = 100
    kind: ClassVar[str] = "svs"


@dataclass(frozen=True)
class SquareSpec:
    amplitude: float
    frequency_hz: float
    duty_percent: float
    offset: float = 0.0
    kind: ClassVar[str] = "square"


@dataclass(frozen=True)
class MvsSpec:
    frequencies_hz: tuple[float, ...]
    amplitude: float
    amplitude_mode: str = "peak"
    seed: int | None = None
    candidates: int = 1000
    kind: ClassVar[str] = "mvs"


@dataclass(frozen=True)
class SyncMsSpec:
    sync_duration_s: float
    amplitude: float
    amplitude_mode: str = "peak"
    seed: int | None = None
    kind: ClassVar[str] = "syncms"


class _SynthesisError(ValueError):
    """A synthesizer produced an unusable waveform; carries the issue to report."""

    def __init__(self, issue: GeneratorIssue) -> None:
        super().__init__(issue.format_line())
        self.issue = issue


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


# --- SVS (D-15, D-19, D-25) -----------------------------------------------------


def resolve_seed(seed: int | None) -> int:
    """The given seed, or a fresh non-negative one drawn from OS entropy (D-19)."""
    if seed is not None:
        return int(seed)
    return int(np.random.SeedSequence().entropy)


def best_of(
    n_candidates: int,
    n_samples: int,
    make_batch: Callable[[int], np.ndarray],
    score: Callable[[np.ndarray], np.ndarray],
    prefer_max: bool,
) -> np.ndarray:
    """Chunked best-of-N search; the first index wins ties (MATLAB max/min).

    ``make_batch(m)`` returns the next ``m`` candidates as an ``(m, n_samples)``
    array drawn in candidate-major order, so the winner never depends on the
    chunk size. Only the running best row is kept.
    """
    best_row: np.ndarray | None = None
    best_score = 0.0
    remaining = n_candidates
    step = max(1, _CHUNK_ELEMENTS // max(1, n_samples))
    while remaining > 0:
        count = min(remaining, step)
        batch = make_batch(count)
        scores = np.asarray(score(batch), dtype=np.float64)
        index = int(np.argmax(scores) if prefer_max else np.argmin(scores))
        value = float(scores[index])
        better = best_row is None or (value > best_score if prefer_max else value < best_score)
        if better:
            best_row = np.array(batch[index], dtype=np.float64)
            best_score = value
        remaining -= count
    if best_row is None:
        raise ValueError("at least one candidate is required")
    return best_row


def _build_svs(
    texts: Mapping[str, str], mode: str
) -> tuple[SvsSpec | None, list[GeneratorIssue]]:
    issues: list[GeneratorIssue] = []
    low_text = texts.get("f_low", "")
    if low_text.strip():
        f_low, found = validation.parse_number(low_text, "Low cutoff", "f_low")
        issues.extend(found)
    else:
        f_low = 0.0
    f_high, found = validation.parse_number(texts.get("f_high", ""), "High cutoff", "f_high")
    issues.extend(found)
    order, found = validation.parse_whole(texts.get("order", ""), "Filter order", "order", 1)
    issues.extend(found)
    amplitude, found = validation.parse_number(texts.get("amplitude", ""), "Amplitude", "amplitude")
    issues.extend(found)
    if amplitude is not None:
        issues.extend(validation.check_amplitude(amplitude))
    seed, found = validation.parse_seed(texts.get("seed", ""))
    issues.extend(found)
    candidates, found = validation.parse_whole(
        texts.get("candidates", ""), "Candidates", "candidates", 1
    )
    issues.extend(found)
    if f_high is not None:
        issues.extend(validation.check_frequency(f_high, "High cutoff", "f_high", None))
        if f_low is not None and f_low > 0 and f_high > 0 and f_low >= f_high:
            issues.extend(validation.validate_svs(f_low, f_high, 1, 1, None, None))
    if f_low is not None and not math.isfinite(f_low):
        issues.append(GeneratorIssue("Low cutoff", "must be a finite number", "f_low"))
    if issues or None in (f_low, f_high, order, amplitude, candidates):
        return None, issues
    return SvsSpec(
        float(f_low), float(f_high), int(order), float(amplitude), mode, seed, int(candidates)
    ), []


def _validate_svs(spec: SvsSpec, sample_rate_hz: float) -> list[GeneratorIssue]:
    issues = validation.validate_svs(
        spec.f_low_hz, spec.f_high_hz, spec.order, spec.candidates, sample_rate_hz, None
    )
    issues.extend(validation.check_amplitude(spec.amplitude))
    if spec.seed is not None and (isinstance(spec.seed, bool) or spec.seed < 0):
        issues.append(GeneratorIssue("Seed", "must be a whole number of 0 or more", "seed"))
    return issues


def _validate_svs_samples(
    spec: SvsSpec, sample_rate_hz: float, n_samples: int
) -> list[GeneratorIssue]:
    return [
        issue
        for issue in validation.validate_svs(
            spec.f_low_hz, spec.f_high_hz, spec.order, spec.candidates, None, n_samples
        )
        if issue.subject == "SVS"
    ]


def _synthesize_svs(spec: SvsSpec, t: np.ndarray, sample_rate_hz: float) -> np.ndarray:
    n = int(t.shape[0])
    nyquist = sample_rate_hz / 2.0
    if spec.f_low_hz > 0:
        sos = sps.butter(
            spec.order,
            [spec.f_low_hz / nyquist, spec.f_high_hz / nyquist],
            btype="bandpass",
            output="sos",
        )
        padlen = 3 * 2 * spec.order
    else:
        sos = sps.butter(spec.order, spec.f_high_hz / nyquist, btype="low", output="sos")
        padlen = 3 * spec.order
    rng = np.random.default_rng(resolve_seed(spec.seed))

    def make_batch(count: int) -> np.ndarray:
        noise = np.clip(rng.random((count, n)) - 0.5, -0.1, 0.1)
        y = sps.sosfiltfilt(sos, noise, axis=-1, padlen=padlen)
        peaks = np.max(np.abs(y), axis=1, keepdims=True)
        if not bool(np.all(np.isfinite(peaks))) or bool(np.any(peaks == 0.0)):
            message = "filter output is degenerate; change the cutoffs or order"
            raise _SynthesisError(GeneratorIssue("SVS", message))
        return y / peaks

    def rms(batch: np.ndarray) -> np.ndarray:
        return np.sqrt(np.mean(batch * batch, axis=1))

    return best_of(spec.candidates, n, make_batch, rms, True)


def _describe_svs(spec: SvsSpec, unit: str) -> str:
    low = format_number(spec.f_low_hz) if spec.f_low_hz > 0 else "0"
    return f"SVS {low}\u2013{format_number(spec.f_high_hz)} Hz" + _amplitude_text(spec, unit)


def _params_svs(spec: SvsSpec) -> dict[str, object]:
    return {
        "f_low_hz": float(spec.f_low_hz),
        "f_high_hz": float(spec.f_high_hz),
        "order": int(spec.order),
        "candidates": int(spec.candidates),
    }


# --- Square (D-17, D-29) --------------------------------------------------------


def _build_square(
    texts: Mapping[str, str], mode: str
) -> tuple[SquareSpec | None, list[GeneratorIssue]]:
    amplitude, issues = validation.parse_number(
        texts.get("amplitude", ""), "Amplitude", "amplitude"
    )
    if amplitude is not None:
        issues.extend(validation.check_amplitude(amplitude))
    frequency, found = validation.parse_number(texts.get("frequency", ""), "Frequency", "frequency")
    issues.extend(found)
    duty, found = validation.parse_number(texts.get("duty", ""), "Duty cycle", "duty")
    issues.extend(found)
    offset_text = texts.get("offset", "")
    if offset_text.strip():
        offset, found = validation.parse_number(offset_text, "Offset", "offset")
        issues.extend(found)
    else:
        offset = 0.0
    if frequency is not None and duty is not None and offset is not None:
        issues.extend(validation.validate_square(frequency, duty, offset, None))
    if issues or None in (amplitude, frequency, duty, offset):
        return None, issues
    return SquareSpec(float(amplitude), float(frequency), float(duty), float(offset)), []


def _validate_square(spec: SquareSpec, sample_rate_hz: float) -> list[GeneratorIssue]:
    issues = validation.validate_square(
        spec.frequency_hz, spec.duty_percent, spec.offset, sample_rate_hz
    )
    issues.extend(validation.check_amplitude(spec.amplitude))
    return issues


def _synthesize_square(spec: SquareSpec, t: np.ndarray) -> np.ndarray:
    phase = np.mod(np.round(spec.frequency_hz * t, 9), 1.0)
    return np.where(phase < spec.duty_percent / 100.0, 1.0, -1.0)


def _finalize_square(spec: SquareSpec, unit_wave: np.ndarray) -> np.ndarray:
    return spec.amplitude * unit_wave + spec.offset


def _describe_square(spec: SquareSpec, unit: str) -> str:
    suffix = f" {unit}" if unit else ""
    text = (
        f"Square {format_number(spec.frequency_hz)} Hz {format_number(spec.duty_percent)}%"
        f"{SEPARATOR}amp {format_number(spec.amplitude)}{suffix}"
    )
    if spec.offset != 0:
        text += f"{SEPARATOR}offset {format_number(spec.offset)}{suffix}"
    return text


def _params_square(spec: SquareSpec) -> dict[str, object]:
    return {
        "frequency_hz": float(spec.frequency_hz),
        "duty_percent": float(spec.duty_percent),
        "offset": float(spec.offset),
    }


def _build_mvs(texts: Mapping[str, str], mode: str) -> tuple[MvsSpec | None, list[GeneratorIssue]]:
    frequencies, issues = validation.parse_frequency_list(texts.get("frequencies", ""))
    amplitude, found = validation.parse_number(texts.get("amplitude", ""), "Amplitude", "amplitude")
    issues.extend(found)
    if amplitude is not None:
        issues.extend(validation.check_amplitude(amplitude))
    seed, found = validation.parse_seed(texts.get("seed", ""))
    issues.extend(found)
    candidates, found = validation.parse_whole(texts.get("candidates", ""), "Candidates", "candidates", 1)
    issues.extend(found)
    if frequencies is not None:
        issues.extend(validation.validate_mvs(frequencies, candidates or 0, None, None))
    if issues or frequencies is None or amplitude is None or candidates is None:
        return None, issues
    return MvsSpec(frequencies, amplitude, mode, seed, candidates), []


def _validate_mvs(spec: MvsSpec, sample_rate_hz: float) -> list[GeneratorIssue]:
    issues = validation.check_amplitude(spec.amplitude)
    if spec.seed is not None and (isinstance(spec.seed, bool) or spec.seed < 0):
        issues.append(GeneratorIssue("Seed", "must be a whole number of 0 or more", "seed"))
    return issues


def _validate_mvs_timing(spec: MvsSpec, sample_rate_hz: float, duration_s: float) -> list[GeneratorIssue]:
    return validation.validate_mvs(spec.frequencies_hz, spec.candidates, sample_rate_hz, duration_s)


def _synthesize_mvs(spec: MvsSpec, t: np.ndarray, sample_rate_hz: float) -> np.ndarray:
    n = len(t)
    duration = n / sample_rate_hz
    bins = [round(f * duration) for f in spec.frequencies_hz]
    rng = np.random.default_rng(resolve_seed(spec.seed))

    def make_batch(count: int) -> np.ndarray:
        half = np.zeros((count, n // 2 + 1), dtype=np.complex128)
        half[:, bins] = np.exp(2j * np.pi * rng.random((count, len(bins))))
        return np.fft.irfft(half, n=n, axis=1)

    def crest(batch: np.ndarray) -> np.ndarray:
        return np.max(np.abs(batch), axis=1) / np.std(batch, axis=1, ddof=1)

    winner = best_of(spec.candidates, n, make_batch, crest, False)
    return np.roll(winner, -1)


def _describe_mvs(spec: MvsSpec, unit: str) -> str:
    frequencies = spec.frequencies_hz
    if len(frequencies) == 1:
        text = f"MVS 1 freq {format_number(frequencies[0])} Hz"
    else:
        text = f"MVS {len(frequencies)} freqs {format_number(min(frequencies))}–{format_number(max(frequencies))} Hz"
    return text + _amplitude_text(spec, unit)


def _params_mvs(spec: MvsSpec) -> dict[str, object]:
    return {"frequencies_hz": list(spec.frequencies_hz), "candidates": spec.candidates}


def _build_syncms(texts: Mapping[str, str], mode: str) -> tuple[SyncMsSpec | None, list[GeneratorIssue]]:
    sync, issues = validation.parse_number(texts.get("sync_dur", ""), "Sync pulse", "sync_dur")
    amplitude, found = validation.parse_number(texts.get("amplitude", ""), "Amplitude", "amplitude")
    issues.extend(found)
    if amplitude is not None:
        issues.extend(validation.check_amplitude(amplitude))
    seed, found = validation.parse_seed(texts.get("seed", ""))
    issues.extend(found)
    if sync is not None and (not math.isfinite(sync) or sync <= 0):
        issues.append(GeneratorIssue("Sync pulse", "must be a finite number greater than 0", "sync_dur"))
    if issues or sync is None or amplitude is None:
        return None, issues
    return SyncMsSpec(sync, amplitude, mode, seed), []


def _validate_syncms(spec: SyncMsSpec, sample_rate_hz: float) -> list[GeneratorIssue]:
    issues = validation.check_amplitude(spec.amplitude)
    if spec.seed is not None and (isinstance(spec.seed, bool) or spec.seed < 0):
        issues.append(GeneratorIssue("Seed", "must be a whole number of 0 or more", "seed"))
    return issues


def _validate_syncms_timing(spec: SyncMsSpec, sample_rate_hz: float, duration_s: float) -> list[GeneratorIssue]:
    return validation.validate_syncms(spec.sync_duration_s, sample_rate_hz, duration_s)


def _synthesize_syncms(spec: SyncMsSpec, t: np.ndarray, sample_rate_hz: float) -> np.ndarray:
    n_pulse = round(spec.sync_duration_s * sample_rate_hz)
    n_middle = len(t) - 2 * n_pulse
    middle_time = generation_time_axis(n_middle, sample_rate_hz)
    rng = np.random.default_rng(resolve_seed(spec.seed))
    frequencies = rng.uniform(*SYNCMS_F_RANGE, SYNCMS_COMPONENTS)
    amplitudes = rng.uniform(*SYNCMS_AMP_RANGE, SYNCMS_COMPONENTS)
    phases = rng.uniform(*SYNCMS_PHASE_RANGE, SYNCMS_COMPONENTS)
    middle = np.zeros(n_middle, dtype=np.float64)
    # Bound the temporary component-by-time matrix for long trial durations.
    for time_start in range(0, n_middle, max(1, _CHUNK_ELEMENTS // 100)):
        time_stop = min(n_middle, time_start + max(1, _CHUNK_ELEMENTS // 100))
        for start in range(0, SYNCMS_COMPONENTS, 100):
            stop = min(start + 100, SYNCMS_COMPONENTS)
            angles = 2 * np.pi * frequencies[start:stop, None] * middle_time[time_start:time_stop] + phases[start:stop, None]
            middle[time_start:time_stop] += np.sum(amplitudes[start:stop, None] * np.sin(angles), axis=0)
    peak = float(np.max(np.abs(middle)))
    if not math.isfinite(peak) or peak == 0:
        raise _SynthesisError(GeneratorIssue("syncMS", "middle signal is all zeros and cannot be scaled"))
    middle /= peak
    return np.concatenate((np.ones(n_pulse), middle, np.ones(n_pulse)))


def _describe_syncms(spec: SyncMsSpec, unit: str) -> str:
    return f"syncMS sync {format_number(spec.sync_duration_s)} s" + _amplitude_text(spec, unit)


def _params_syncms(spec: SyncMsSpec) -> dict[str, object]:
    return {"sync_duration_s": float(spec.sync_duration_s)}


_BUILDERS: dict[str, Callable[[Mapping[str, str], str], tuple[Any, list[GeneratorIssue]]]] = {
    "sine": _build_sine,
    "svs": _build_svs,
    "mvs": _build_mvs,
    "square": _build_square,
    "syncms": _build_syncms,
}
_VALIDATORS: dict[str, Callable[[Any, float], list[GeneratorIssue]]] = {
    "sine": _validate_sine,
    "svs": _validate_svs,
    "mvs": _validate_mvs,
    "square": _validate_square,
    "syncms": _validate_syncms,
}
_SYNTHESIZERS: dict[str, Callable[[Any, np.ndarray], np.ndarray]] = {
    "sine": _synthesize_sine,
    "square": _synthesize_square,
}
_DESCRIBERS: dict[str, Callable[[Any, str], str]] = {
    "sine": _describe_sine,
    "svs": _describe_svs,
    "mvs": _describe_mvs,
    "square": _describe_square,
    "syncms": _describe_syncms,
}
_PARAMS: dict[str, Callable[[Any], dict[str, object]]] = {
    "sine": _params_sine,
    "svs": _params_svs,
    "mvs": _params_mvs,
    "square": _params_square,
    "syncms": _params_syncms,
}
# Kinds whose rules also need the whole-sample count, whose synthesizer needs the
# exact sample rate, or that replace peak/RMS scaling with their own final step.
_COUNT_VALIDATORS: dict[str, Callable[[Any, float, int], list[GeneratorIssue]]] = {
    "svs": _validate_svs_samples,
}
_FS_SYNTHESIZERS: dict[str, Callable[[Any, np.ndarray, float], np.ndarray]] = {
    "svs": _synthesize_svs,
    "mvs": _synthesize_mvs,
    "syncms": _synthesize_syncms,
}
_TIMING_VALIDATORS: dict[str, Callable[[Any, float, float], list[GeneratorIssue]]] = {
    "mvs": _validate_mvs_timing,
    "syncms": _validate_syncms_timing,
}
_FINALIZERS: dict[str, Callable[[Any, np.ndarray], np.ndarray]] = {
    "square": _finalize_square,
}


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
    issues = _VALIDATORS[spec.kind](spec, sample_rate_hz)
    timing_validator = _TIMING_VALIDATORS.get(spec.kind)
    if timing_validator is not None:
        issues.extend(timing_validator(spec, sample_rate_hz, duration_s))
    counter = _COUNT_VALIDATORS.get(spec.kind)
    if counter is not None:
        count = validation.sample_count(sample_rate_hz, duration_s)
        if count is not None:
            issues.extend(counter(spec, sample_rate_hz, count))
    return issues


def describe(spec: Any, unit: str) -> str:
    return _DESCRIBERS[spec.kind](spec, unit)


def format_profile_tooltip(provenance: Mapping[str, object]) -> str:
    kind = str(provenance.get("type", ""))
    text = SIGNAL_KINDS.get(kind, kind)
    params = provenance.get("params")
    seed = provenance.get("seed")
    if seed is not None:
        text += f"{SEPARATOR}seed {seed}"
    if isinstance(params, Mapping) and "candidates" in params:
        text += f"{SEPARATOR}candidates {params['candidates']}"
    if isinstance(params, Mapping) and "order" in params:
        text += f"{SEPARATOR}order {params['order']}"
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
    if hasattr(spec, "seed") and spec.seed is None:  # blank seed: draw once, record it (D-19)
        spec = replace(spec, seed=resolve_seed(None))
    t = generation_time_axis(count, sample_rate_hz)
    try:
        if spec.kind in _FS_SYNTHESIZERS:
            raw = _FS_SYNTHESIZERS[spec.kind](spec, t, sample_rate_hz)
        else:
            raw = _SYNTHESIZERS[spec.kind](spec, t)
    except _SynthesisError as error:
        return None, [error.issue]
    mode = str(getattr(spec, "amplitude_mode", "peak"))
    try:
        if spec.kind in _FINALIZERS:
            values = _FINALIZERS[spec.kind](spec, raw)
        else:
            values = scale_amplitude(raw, mode, spec.amplitude)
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
            "amplitude_mode": mode,
            "amplitude": float(spec.amplitude),
            "seed": getattr(spec, "seed", None),
            "params": _PARAMS[spec.kind](spec),
        }
    )
    return GeneratedSignal(final, describe(spec, unit), provenance), []
