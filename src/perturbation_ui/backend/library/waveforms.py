"""Stage C: parse one variable's profile-only CSV into read-only arrays.

Each CSV has a header row of profile IDs and only profile columns — there is
no time column (D-19/D-20). Columns are matched by header name, so column
order may differ from the manifest. Values are never filled, clipped, or
re-ordered (LIB-08); any problem means no arrays for that variable.
"""

from __future__ import annotations

import csv
import io

import numpy as np

from perturbation_ui.backend.library.manifest import VariableSpec
from perturbation_ui.backend.library.models import ValidationIssue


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
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as exc:
        return None, [issue(f"is not valid CSV ({exc})")]

    while rows and all(cell == "" for cell in rows[-1]):
        rows.pop()
    if not rows:
        return None, [issue("is empty (no header row)")]

    header, data = rows[0], rows[1:]
    issues: list[ValidationIssue] = []

    # --- Header / row-shape / finite-value / declared-limit rules (plan 02-05)
    # --- end plan 02-05 rules ----------------------------------------------------

    present: list[str] = []
    for profile in variable.profiles:
        if profile in header:
            present.append(profile)
        else:
            issues.append(issue(f"missing profile column '{profile}'", profile=profile))

    if len(data) != sample_count:
        issues.append(issue(f"expected {sample_count} samples, found {len(data)}"))

    columns: dict[str, list[float]] = {}
    for profile in present:
        column = header.index(profile)
        values: list[float] = []
        for sample, row in enumerate(data):
            if column >= len(row):
                issues.append(issue(f"missing value at sample {sample}", profile, sample))
                break
            cell = row[column]
            try:
                values.append(float(cell))
            except ValueError:
                issues.append(
                    issue(f"non-numeric value {cell!r} at sample {sample}", profile, sample)
                )
                break
        columns[profile] = values

    if issues:
        return None, issues

    arrays: dict[str, np.ndarray] = {}
    for profile, values in columns.items():
        arr = np.asarray(values, dtype=np.float64)
        arr.flags.writeable = False
        arrays[profile] = arr
    return arrays, []
