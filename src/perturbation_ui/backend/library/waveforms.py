"""Stages C + D: parse one variable's profile-only CSV into read-only arrays.

Each CSV has a header row of profile IDs and only profile columns — there is
no time column (D-19/D-20). The header must contain exactly the variable's
declared profiles, matched by name (so column order may differ from the
manifest) and never re-cased or stripped. Every data row must have one field
per header column, there must be exactly N rows, and every cell must be a
finite number (LIB-03/LIB-04). Declared `min_value`/`max_value` are enforced
in a separate pass, only when declared (LIB-05).

Issues are aggregated per (file, profile, reason) with the first 0-based
sample index, its CSV line, and a count of further occurrences, so a bad
column cannot flood the list (D-09). Values are never filled, clipped, or
re-ordered (LIB-08); any problem means no arrays for that variable.
"""

from __future__ import annotations

import csv
import io
import math
from collections import Counter
from collections.abc import Mapping

import numpy as np

from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.manifest import VariableSpec
from perturbation_ui.backend.library.models import ValidationIssue

_MAX_SHOWN_CHARS = 60
_NON_NUMERIC = "non-numeric"
_NAN = "nan"
_INFINITE = "infinite"


def _shown(text: str) -> str:
    """Quote researcher-supplied text, bounded so a hostile cell stays readable."""
    if len(text) > _MAX_SHOWN_CHARS:
        text = text[: _MAX_SHOWN_CHARS - 3] + "..."
    return repr(text)


def _more(count: int, noun: str) -> str:
    return f" (and {count} more {noun})" if count else ""


def _parse_cell(cell: str) -> tuple[float, str | None]:
    """Return (value, problem); `problem` is None only for a finite number."""
    # float() silently accepts underscores ("1_000"), non-ASCII digits, and
    # surrounding whitespace (" 1.5 "); none may be normalized (WR-05).
    if "_" in cell or not cell.isascii() or cell != cell.strip():
        return math.nan, _NON_NUMERIC
    try:
        value = float(cell)
    except ValueError:
        return math.nan, _NON_NUMERIC
    if math.isnan(value):
        return value, _NAN
    if math.isinf(value):
        return value, _INFINITE
    return value, None


def check_declared_limits(
    variable: VariableSpec,
    arrays: Mapping[str, np.ndarray],
    lines: Mapping[int, int],
) -> list[ValidationIssue]:
    """Check fully finite columns against the manifest's declared bounds only.

    `lines` maps sample index to CSV line number. A bound that is not declared
    is not checked; limits are never inferred from the unit.
    """
    bounds = []
    if variable.min_value is not None:
        bounds.append(("below", "min_value", variable.min_value, np.less))
    if variable.max_value is not None:
        bounds.append(("above", "max_value", variable.max_value, np.greater))

    issues: list[ValidationIssue] = []
    for profile in variable.profiles:
        arr = arrays.get(profile)
        if arr is None:
            continue
        for side, key, bound, beyond in bounds:
            hits = np.flatnonzero(beyond(arr, bound))
            if hits.size == 0:
                continue
            sample = int(hits[0])
            issues.append(
                ValidationIssue(
                    f"value {float(arr[sample])!r} at sample {sample} "
                    f"(CSV line {lines[sample]}) is {side} {key} {bound}"
                    + _more(int(hits.size) - 1, "samples"),
                    file=variable.file,
                    variable=variable.name,
                    profile=profile,
                    sample_index=sample,
                )
            )
    return issues


def parse_variable_csv(
    raw: bytes, variable: VariableSpec, sample_count: int
) -> tuple[dict[str, np.ndarray] | None, list[ValidationIssue]]:
    """Return {profile: read-only float64 array of length sample_count}, or None."""

    def issue(message: str, profile: str | None = None, sample_index: int | None = None):
        return ValidationIssue(
            message,
            file=variable.file,
            variable=variable.name,
            profile=profile,
            sample_index=sample_index,
        )

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, [issue("not valid UTF-8 text")]

    reader = csv.reader(io.StringIO(text, newline=""))
    rows: list[tuple[int, list[str]]] = []
    # Stop collecting once the file clearly has too many rows: header + N samples
    # + 1 is enough to report "more than N samples" without materializing the
    # whole file (WR-04).
    nonblank = blanks = 0
    blank_limit = max(sample_count, limits.MIN_BLANK_LINE_ALLOWANCE) + 1
    too_many: str | None = None
    try:
        for row in reader:
            rows.append((reader.line_num, row))
            if row:
                nonblank += 1
            else:
                blanks += 1
            if nonblank > sample_count + 1:
                too_many = f"has more than {sample_count} samples"
                break
            if blanks > blank_limit:
                too_many = f"has more than {blank_limit - 1} blank lines"
                break
    except csv.Error as exc:
        return None, [issue(f"is not valid CSV (CSV line {reader.line_num}: {exc})")]

    # Only genuinely blank lines (no fields) are trailing padding. A row like
    # ",," is a sample with empty cells and must reach the numeric check (WR-03).
    while rows and not rows[-1][1]:
        rows.pop()
    if not rows:
        return None, [issue("is empty (no header row)")]

    header = rows[0][1]
    if not header:
        return None, [issue("CSV line 1 is blank (the header row must come first)")]
    issues: list[ValidationIssue] = []

    # --- Header: exactly the declared profile IDs, once each -------------------
    declared = set(variable.profiles)
    name_counts = Counter(header)
    for position, name in enumerate(header, start=1):
        if name == "":
            issues.append(issue(f"header has an empty column name at position {position}"))
    for name, count in name_counts.items():
        if name and count > 1:
            issues.append(issue(f"column {_shown(name)} appears more than once"))
    for profile in variable.profiles:
        if profile not in name_counts:
            issues.append(issue(f"missing profile column '{profile}'", profile=profile))
    for name in name_counts:
        if name and name not in declared:
            issues.append(issue(f"unexpected column {_shown(name)} (not declared for this variable)"))
    if len(header) == 1 and ";" in header[0]:
        issues.append(issue("columns must be comma-separated (found ';' in the header)"))

    # --- Rows: no interior blanks, one field per column, exactly N samples -----
    width = len(header)
    sample_lines: list[int] = []
    sample_rows: list[list[str] | None] = []
    blank_lines: list[int] = []
    ragged: list[tuple[int, int]] = []
    for line, row in rows[1:]:
        if not row:
            blank_lines.append(line)
            continue
        sample_lines.append(line)
        if len(row) == width:
            sample_rows.append(row)
        else:
            ragged.append((line, len(row)))
            sample_rows.append(None)

    if blank_lines:
        issues.append(
            issue(
                f"blank line at CSV line {blank_lines[0]} (inside the sample rows)"
                + _more(len(blank_lines) - 1, "blank lines")
            )
        )
    if ragged:
        line, fields = ragged[0]
        issues.append(
            issue(
                f"row at CSV line {line} has {fields} field(s), expected {width}"
                + _more(len(ragged) - 1, "rows")
            )
        )
    if too_many is not None:
        issues.append(issue(too_many))
    elif len(sample_rows) != sample_count:
        issues.append(issue(f"expected {sample_count} samples, found {len(sample_rows)}"))

    # --- Values: every cell of every declared column numeric and finite ---------
    finite: dict[str, np.ndarray] = {}
    for profile in variable.profiles:
        if name_counts[profile] != 1:
            continue
        column = header.index(profile)
        values: list[float] = []
        problems: dict[str, list] = {}  # reason -> [first sample, first cell, count]
        for sample, row in enumerate(sample_rows):
            if row is None:
                # Ragged rows already reject the variable; NaN never trips a bound.
                values.append(math.nan)
                continue
            value, problem = _parse_cell(row[column])
            values.append(value)
            if problem is not None:
                seen = problems.setdefault(problem, [sample, row[column], 0])
                seen[2] += 1

        for reason, (sample, cell, count) in problems.items():
            line = sample_lines[sample]
            if reason == _NAN:
                message = f"NaN found at sample {sample} (CSV line {line})"
            elif reason == _INFINITE:
                message = f"infinite value found at sample {sample} (CSV line {line})"
            else:
                message = f"non-numeric value {_shown(cell)} at sample {sample} (CSV line {line})"
            issues.append(issue(message + _more(count - 1, "samples"), profile, sample))
        if not problems:
            finite[profile] = np.asarray(values, dtype=np.float64)

    # --- Declared safety limits: separate pass over fully finite columns --------
    issues.extend(check_declared_limits(variable, finite, dict(enumerate(sample_lines))))

    if issues:
        return None, issues

    for arr in finite.values():
        arr.flags.writeable = False
    return finite, []
