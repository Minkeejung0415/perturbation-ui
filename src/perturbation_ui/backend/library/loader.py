"""Stage-gated library loader: ZIP path in, validated metadata + arrays out.

Stage A (archive) issues are fatal. Stage B (manifest) is fatal only when no
spec can be built; otherwise its issues are collected and Stage C still runs
for every well-formed variable, so one bad variable never hides another
(D-09). Any issue means ok=False, metadata=None and nothing retained
(LIB-08). Only genuinely unexpected bugs propagate as exceptions (D-11).
"""

from __future__ import annotations

import os
from types import MappingProxyType

import numpy as np

from perturbation_ui.backend.library.archive import inspect_archive, read_members
from perturbation_ui.backend.library.manifest import parse_manifest
from perturbation_ui.backend.library.models import (
    LibraryLoadResult,
    LibraryMetadata,
    LoadedLibrary,
    ValidationIssue,
    VariableInfo,
)
from perturbation_ui.backend.library.waveforms import parse_variable_csv


def _failed(issues: list[ValidationIssue]) -> tuple[LibraryLoadResult, None]:
    return LibraryLoadResult(ok=False, issues=tuple(issues), metadata=None), None


def load_library_zip(
    path: str | os.PathLike[str],
) -> tuple[LibraryLoadResult, LoadedLibrary | None]:
    """Load and validate a library ZIP entirely in memory."""
    listing, issues = inspect_archive(path)
    if listing is None or issues:
        return _failed(issues)

    manifest_bytes, issues = read_members(path, [listing.manifest_name])
    if issues:
        return _failed(issues)

    spec, issues = parse_manifest(manifest_bytes[listing.manifest_name], listing)
    if spec is None:
        return _failed(issues)

    csv_bytes, read_issues = read_members(path, [v.member_name for v in spec.variables])
    issues.extend(read_issues)

    waveforms: dict[tuple[str, str], np.ndarray] = {}
    for variable in spec.variables:
        raw = csv_bytes.get(variable.member_name)
        if raw is None:
            continue
        arrays, csv_issues = parse_variable_csv(raw, variable, spec.sample_count)
        issues.extend(csv_issues)
        if arrays is not None:
            for profile, arr in arrays.items():
                waveforms[(variable.name, profile)] = arr

    if issues:
        return _failed(issues)

    metadata = LibraryMetadata(
        source_name=listing.source_name,
        library_version=spec.library_version,
        sample_rate_hz=spec.sample_rate_hz,
        duration_s=spec.duration_s,
        sample_count=spec.sample_count,
        profiles=spec.profiles,
        variables=tuple(
            VariableInfo(
                name=v.name,
                unit=v.unit,
                file=v.file,
                profiles=v.profiles,
                sample_count=spec.sample_count,
                min_value=v.min_value,
                max_value=v.max_value,
            )
            for v in spec.variables
        ),
    )
    loaded = LoadedLibrary(metadata=metadata, waveforms=MappingProxyType(waveforms))
    return LibraryLoadResult(ok=True, issues=(), metadata=metadata), loaded
