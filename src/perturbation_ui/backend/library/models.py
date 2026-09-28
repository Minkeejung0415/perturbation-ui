"""Frozen data-transfer objects for library loading and validation results.

Every validation failure is a structured `ValidationIssue` carrying file /
variable / profile / sample context so the Setup tab can list them all
(D-09). `LibraryLoadResult` is the only type that crosses the backend
Protocol; waveform arrays stay inside the backend-private `LoadedLibrary`
(D-20: no time array — consumers derive t[i] = i / sample_rate_hz).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    import numpy as np


@dataclass(frozen=True)
class ValidationIssue:
    """One actionable validation problem, with optional location context."""

    message: str
    file: str | None = None
    variable: str | None = None
    profile: str | None = None
    sample_index: int | None = None

    def format_line(self) -> str:
        """Render as e.g. `force_y.csv / profile D: NaN found at sample 428`."""
        where = self.file or ""
        if self.profile is not None:
            where = f"{where} / profile {self.profile}"
        return f"{where}: {self.message}" if where else self.message


@dataclass(frozen=True)
class VariableInfo:
    """Discovered metadata for one variable (D-14 table row)."""

    name: str
    unit: str
    file: str
    profiles: tuple[str, ...]
    sample_count: int
    min_value: float | None = None
    max_value: float | None = None


@dataclass(frozen=True)
class LibraryMetadata:
    """Discovered metadata for a validated library (D-13 summary)."""

    source_name: str
    library_version: str
    sample_rate_hz: float
    duration_s: float
    sample_count: int
    profiles: tuple[str, ...]
    variables: tuple[VariableInfo, ...]


@dataclass(frozen=True)
class LibraryLoadResult:
    """Outcome of a load: `metadata` is set only when `ok` and `issues` is empty."""

    ok: bool
    issues: tuple[ValidationIssue, ...]
    metadata: LibraryMetadata | None


@dataclass(frozen=True)
class LoadedLibrary:
    """Backend-private validated library: metadata plus read-only waveforms.

    `waveforms` maps (variable, profile) to a read-only float64 array of
    length `metadata.sample_count`. Never returned through BackendInterface.
    """

    metadata: LibraryMetadata
    waveforms: Mapping[tuple[str, str], np.ndarray]
