"""Strict, Qt-free validation for the signal generator (GEN-01, GEN-04, D-05, D-07, D-21, D-22).

Nothing here clamps, rounds a stored value or repairs input (D-21): every problem
is reported as a specific ``GeneratorIssue`` and every issue is listed at once.
The sample-count rule is the same one ``parse_manifest`` applies, so a library
accepted by the generator is accepted by the loader (D-07).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.archive import entry_name_problem
from perturbation_ui.backend.preview import MINUS, format_value

VARIABLE_NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]{0,63}$"


@dataclass(frozen=True)
class GeneratorIssue:
    """One specific, actionable problem; ``field`` names the offending UI control."""

    subject: str
    message: str
    field: str | None = None

    def format_line(self) -> str:
        return f"{self.subject}: {self.message}"


@dataclass(frozen=True)
class NewVariable:
    name: str
    unit: str
    min_value: float | None
    max_value: float | None


# --- number parsing / formatting ----------------------------------------------


def format_number(value: float) -> str:
    """``{value:g}`` with a true minus sign (U+2212)."""
    text = f"{value:g}"
    if text.startswith("-"):
        return MINUS + text[1:]
    return text


def _is_finite_real(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def parse_decimal(text: str) -> float | None:
    """Parse plain ASCII decimal text; None when empty or not a plain number."""
    stripped = text.strip()
    if not stripped or "_" in stripped or "," in stripped or not stripped.isascii():
        return None
    try:
        return float(stripped)
    except ValueError:
        return None


def parse_number(
    text: str, subject: str, field: str | None
) -> tuple[float | None, list[GeneratorIssue]]:
    value = parse_decimal(text)
    if value is None:
        return None, [GeneratorIssue(subject, f'"{text.strip()}" is not a number', field)]
    return value, []


def parse_whole(
    text: str, subject: str, field: str | None, minimum: int
) -> tuple[int | None, list[GeneratorIssue]]:
    value = parse_decimal(text)
    if value is None or not math.isfinite(value) or value != int(value) or value < minimum:
        message = f"must be a whole number of {minimum} or more"
        return None, [GeneratorIssue(subject, message, field)]
    return int(value), []


def parse_seed(text: str) -> tuple[int | None, list[GeneratorIssue]]:
    if not text.strip():
        return None, []
    return parse_whole(text, "Seed", "seed", 0)


# --- library timing -----------------------------------------------------------


def sample_count(sample_rate_hz: float, duration_s: float) -> int | None:
    """Whole sample count, or None when ``parse_manifest`` would reject the pair (D-07)."""
    product = sample_rate_hz * duration_s
    if not math.isfinite(product):
        return None
    count = round(product)
    if count < 1:
        return None
    if abs(product - count) > limits.SAMPLE_COUNT_REL_TOL * max(1.0, product):
        return None
    return count


def is_whole_multiple(value: float, rate: float, minimum: int) -> bool:
    """True if ``value * rate`` is a whole sample count of at least ``minimum``."""
    product = value * rate
    if not math.isfinite(product):
        return False
    count = round(product)
    return count >= minimum and abs(product - count) <= limits.SAMPLE_COUNT_REL_TOL * max(
        1.0, product
    )


def _positive_finite_issue(
    value: float, label: str, unit: str, field: str
) -> GeneratorIssue | None:
    if not _is_finite_real(value):
        return GeneratorIssue("Library", f"{label} must be a finite number", field)
    if value <= 0:
        return GeneratorIssue("Library", f"{label} must be greater than 0 {unit}", field)
    return None


def validate_library_settings(sample_rate_hz: float, duration_s: float) -> list[GeneratorIssue]:
    issues: list[GeneratorIssue] = []
    for issue in (
        _positive_finite_issue(sample_rate_hz, "Sample rate", "Hz", "sample_rate"),
        _positive_finite_issue(duration_s, "Duration", "s", "duration"),
    ):
        if issue is not None:
            issues.append(issue)
    if issues:
        return issues
    product = sample_rate_hz * duration_s
    if not math.isfinite(product):
        return [
            GeneratorIssue("Library", "Sample rate × duration is too large to give a sample count", "duration")
        ]
    rate_text = f"{format_number(sample_rate_hz)} Hz × {format_number(duration_s)} s"
    count = round(product)
    if count < 1:
        message = f"{rate_text} = {product:.15g} samples; at least 1 sample is required"
        return [GeneratorIssue("Library", message, "duration")]
    if sample_count(sample_rate_hz, duration_s) is None:
        message = (
            f"{rate_text} = {product:.15g} samples; the sample count must be a whole number"
        )
        return [GeneratorIssue("Library", message, "duration")]
    return []


# --- signal parameters --------------------------------------------------------


def check_frequency(
    value: float, subject: str, field: str, sample_rate_hz: float | None
) -> list[GeneratorIssue]:
    if not _is_finite_real(value) or value <= 0:
        return [GeneratorIssue(subject, "must be a finite number greater than 0", field)]
    if sample_rate_hz is not None and _is_finite_real(sample_rate_hz) and sample_rate_hz > 0:
        nyquist = sample_rate_hz / 2.0
        if value >= nyquist:
            message = (
                f"{format_number(value)} Hz is not below the Nyquist frequency "
                f"{format_number(nyquist)} Hz"
            )
            return [GeneratorIssue(subject, message, field)]
    return []


def check_amplitude(
    value: float, subject: str = "Amplitude", field: str = "amplitude"
) -> list[GeneratorIssue]:
    if not _is_finite_real(value) or value <= 0:
        return [GeneratorIssue(subject, "must be a finite number greater than 0", field)]
    return []


def validate_svs(
    f_low: float,
    f_high: float,
    order: int,
    candidates: int,
    sample_rate_hz: float | None,
    n_samples: int | None,
) -> list[GeneratorIssue]:
    """SVS rules (D-15, D-21); ``None`` for the rate or sample count skips those checks."""
    issues = check_frequency(f_high, "High cutoff", "f_high", sample_rate_hz)
    low_ok = _is_finite_real(f_low)
    if not low_ok:
        issues.append(GeneratorIssue("Low cutoff", "must be a finite number", "f_low"))
    band_pass = low_ok and f_low > 0
    if band_pass and _is_finite_real(f_high) and f_low >= f_high:
        message = (
            f"{format_number(f_low)} Hz must be below the high cutoff {format_number(f_high)} Hz"
        )
        issues.append(GeneratorIssue("Low cutoff", message, "f_low"))
    order_ok = isinstance(order, int) and not isinstance(order, bool) and order >= 1
    if not order_ok:
        message = "must be a whole number of 1 or more"
        issues.append(GeneratorIssue("Filter order", message, "order"))
    if not (isinstance(candidates, int) and not isinstance(candidates, bool) and candidates >= 1):
        message = "must be a whole number of 1 or more"
        issues.append(GeneratorIssue("Candidates", message, "candidates"))
    if order_ok and n_samples is not None:
        total_order = 2 * order if band_pass else order
        if n_samples <= 3 * total_order:
            kind = "band-pass" if band_pass else "low-pass"
            message = (
                f"{n_samples} samples are too few for a {kind} filter of order "
                f"{total_order} (needs more than {3 * total_order})"
            )
            issues.append(GeneratorIssue("SVS", message))
    return issues


def validate_square(
    frequency: float, duty: float, offset: float, sample_rate_hz: float | None
) -> list[GeneratorIssue]:
    """Square rules (D-17): frequency below Nyquist, duty strictly inside (0, 100)."""
    issues = check_frequency(frequency, "Frequency", "frequency", sample_rate_hz)
    if not _is_finite_real(duty) or not 0 < duty < 100:
        shown = format_number(duty) if isinstance(duty, (int, float)) else str(duty)
        message = f"must be greater than 0 and less than 100 %, got {shown}"
        issues.append(GeneratorIssue("Duty cycle", message, "duty"))
    if not _is_finite_real(offset):
        issues.append(GeneratorIssue("Offset", "must be a finite number", "offset"))
    return issues


def parse_frequency_list(text: str) -> tuple[tuple[float, ...] | None, list[GeneratorIssue]]:
    """Parse comma separated MVS frequencies without changing their values."""
    if not text.strip():
        return None, [GeneratorIssue("Frequencies", "enter at least one frequency", "frequencies")]
    values: list[float] = []
    issues: list[GeneratorIssue] = []
    for index, part in enumerate(text.split(","), 1):
        token = part.strip()
        if not token:
            issues.append(GeneratorIssue("Frequencies", f"entry {index} is empty", "frequencies"))
            continue
        value = parse_decimal(token)
        if value is None:
            issues.append(GeneratorIssue("Frequencies", f'"{token}" is not a number', "frequencies"))
        else:
            values.append(value)
    return (tuple(values) if not issues else None), issues


def validate_mvs(
    frequencies: Iterable[float], candidates: int, sample_rate_hz: float | None,
    duration_s: float | None,
) -> list[GeneratorIssue]:
    issues: list[GeneratorIssue] = []
    if not isinstance(candidates, int) or isinstance(candidates, bool) or candidates < 1:
        issues.append(GeneratorIssue("Candidates", "must be a whole number of 1 or more", "candidates"))
    seen: set[int] = set()
    valid_timing = (
        sample_rate_hz is not None and duration_s is not None
        and _is_finite_real(sample_rate_hz) and sample_rate_hz > 0
        and _is_finite_real(duration_s) and duration_s > 0
    )
    for frequency in frequencies:
        shown = format_number(frequency) if _is_finite_real(frequency) else str(frequency)
        if not _is_finite_real(frequency) or frequency <= 0:
            issues.append(GeneratorIssue("Frequencies", f"{shown} Hz must be greater than 0", "frequencies"))
            continue
        if not valid_timing:
            continue
        assert sample_rate_hz is not None and duration_s is not None
        nyquist = sample_rate_hz / 2
        if frequency >= nyquist:
            issues.append(GeneratorIssue("Frequencies", f"{shown} Hz is not below the Nyquist frequency {format_number(nyquist)} Hz", "frequencies"))
            continue
        if not is_whole_multiple(frequency, duration_s, 1):
            issues.append(GeneratorIssue("Frequencies", f"{shown} Hz is not a multiple of {format_number(1 / duration_s)} Hz (1 / duration)", "frequencies"))
            continue
        bin_index = round(frequency * duration_s)
        if bin_index in seen:
            issues.append(GeneratorIssue("Frequencies", f"{shown} Hz is listed twice", "frequencies"))
        seen.add(bin_index)
    return issues


def validate_syncms(sync_duration_s: float, sample_rate_hz: float, duration_s: float) -> list[GeneratorIssue]:
    if not _is_finite_real(sync_duration_s) or sync_duration_s <= 0:
        return [GeneratorIssue("Sync pulse", "must be a finite number greater than 0", "sync_dur")]
    issues: list[GeneratorIssue] = []
    if _is_finite_real(sample_rate_hz) and sample_rate_hz > 0 and not is_whole_multiple(sync_duration_s, sample_rate_hz, 1):
        product = sample_rate_hz * sync_duration_s
        issues.append(GeneratorIssue("Sync pulse", f"{format_number(sample_rate_hz)} Hz × {format_number(sync_duration_s)} s = {product:.15g} samples; must be a whole number", "sync_dur"))
    if _is_finite_real(duration_s) and duration_s <= 2 * sync_duration_s:
        from perturbation_ui.backend.preview import format_duration
        issues.append(GeneratorIssue("Sync pulse", f"the library duration {format_duration(duration_s)} must be longer than 2 × {format_number(sync_duration_s)} s", "sync_dur"))
    return issues


# --- new variable -------------------------------------------------------------


def variable_file_name(name: str) -> str:
    return f"{name}.csv"


def _limit_value(text: str, label: str, field: str) -> tuple[float | None, list[GeneratorIssue]]:
    if not text.strip():
        return None, []
    value = parse_decimal(text)
    if value is None or not math.isfinite(value):
        return None, [GeneratorIssue(label, "must be a finite number", field)]
    return value, []


def validate_new_variable(
    name_text: str,
    unit_text: str,
    min_text: str,
    max_text: str,
    existing: Iterable[tuple[str, str]],
) -> tuple[NewVariable | None, list[GeneratorIssue]]:
    issues: list[GeneratorIssue] = []
    name = name_text.strip()
    if not name:
        issues.append(GeneratorIssue("Name", "is required", "name"))
    elif re.fullmatch(VARIABLE_NAME_PATTERN, name) is None:
        message = (
            f'"{name}" may use only letters, digits and _, and must not start with a digit'
        )
        if len(name) > 64:
            message += "; at most 64 characters"
        issues.append(GeneratorIssue("Name", message, "name"))
    else:
        problem = entry_name_problem(variable_file_name(name))
        if problem is not None:
            issues.append(GeneratorIssue("Name", f'"{name}" {problem}', "name"))
        else:
            file_name = variable_file_name(name)
            for other_name, other_file in existing:
                if other_name.casefold() == name.casefold():
                    message = (
                        f'a variable named "{name}" already exists '
                        "(names are compared ignoring case)"
                    )
                    issues.append(GeneratorIssue("Name", message, "name"))
                    break
                if other_file.casefold() == file_name.casefold():
                    message = (
                        f'the file "{other_file}" already exists '
                        "(file names are compared ignoring case)"
                    )
                    issues.append(GeneratorIssue("Name", message, "name"))
                    break

    min_value, min_issues = _limit_value(min_text, "Min", "min")
    max_value, max_issues = _limit_value(max_text, "Max", "max")
    issues.extend(min_issues)
    issues.extend(max_issues)
    if min_value is not None and max_value is not None and min_value > max_value:
        message = f"{format_number(min_value)} is greater than max {format_number(max_value)}"
        issues.append(GeneratorIssue("Min", message, "min"))
    if issues:
        return None, issues
    return NewVariable(name, unit_text, min_value, max_value), []


# --- declared limits ----------------------------------------------------------


def _excess_text(excess: float) -> str:
    text = format_value(excess)
    if text == "0.00":
        return f"{excess:.3g}"
    return text


def check_limits(
    variable: str,
    values: np.ndarray,
    unit: str,
    min_value: float | None,
    max_value: float | None,
) -> list[GeneratorIssue]:
    """Strict check of the exact final array against declared limits (D-22)."""
    suffix = f" {unit}" if unit else ""
    issues: list[GeneratorIssue] = []
    if max_value is not None and bool(np.any(np.greater(values, max_value))):
        peak = float(np.max(values))
        message = (
            f"generated maximum {format_value(peak)}{suffix} exceeds max_value "
            f"{format_value(max_value)}{suffix} by {_excess_text(peak - max_value)}{suffix}"
        )
        issues.append(GeneratorIssue(variable, message))
    if min_value is not None and bool(np.any(np.less(values, min_value))):
        trough = float(np.min(values))
        message = (
            f"generated minimum {format_value(trough)}{suffix} is below min_value "
            f"{format_value(min_value)}{suffix} by {_excess_text(min_value - trough)}{suffix}"
        )
        issues.append(GeneratorIssue(variable, message))
    return issues
