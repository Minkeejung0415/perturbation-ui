"""In-memory draft library for the Signal Generator (Qt-free, no I/O).

A draft holds variables, each with auto-lettered immutable profiles (D-08,
D-09). Every helper returns a new object and leaves its input untouched. There
is deliberately no edit-in-place helper: a profile can only be added or
deleted (D-09). Nothing is repaired or clamped; user-facing validation of
names lives elsewhere.
"""

from __future__ import annotations

import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType

import numpy as np

from perturbation_ui.backend.library.models import LibraryMetadata, VariableInfo

DEFAULT_SAMPLE_RATE_HZ = 1000.0
DEFAULT_DURATION_S = 2.0
NEW_LIBRARY_VERSION = "1.0"
PROFILE_LETTERS = tuple(string.ascii_uppercase)
DRAFT_SOURCE_NAME = "(draft)"


@dataclass(frozen=True)
class DraftProfile:
    """One immutable generated or file-origin profile."""

    letter: str
    values: np.ndarray = field(compare=False)
    description: str = ""
    provenance: Mapping[str, object] | None = field(default=None, compare=False)
    from_file: bool = False

    def __post_init__(self) -> None:
        arr = np.ascontiguousarray(np.array(self.values, dtype=np.float64, copy=True))
        arr.flags.writeable = False
        object.__setattr__(self, "values", arr)
        if self.provenance is not None:
            object.__setattr__(self, "provenance", MappingProxyType(dict(self.provenance)))


@dataclass(frozen=True)
class DraftVariable:
    """A variable and its profiles (always sorted by letter)."""

    name: str
    unit: str
    file: str
    min_value: float | None = None
    max_value: float | None = None
    profiles: tuple[DraftProfile, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "profiles", tuple(sorted(self.profiles, key=lambda p: p.letter))
        )

    @property
    def letters(self) -> tuple[str, ...]:
        return tuple(p.letter for p in self.profiles)

    def profile(self, letter: str) -> DraftProfile:
        for p in self.profiles:
            if p.letter == letter:
                return p
        raise KeyError(letter)


@dataclass(frozen=True)
class DraftLibrary:
    """The whole draft: shared timing plus variables."""

    sample_rate_hz: float = DEFAULT_SAMPLE_RATE_HZ
    duration_s: float = DEFAULT_DURATION_S
    variables: tuple[DraftVariable, ...] = ()
    library_version: str = NEW_LIBRARY_VERSION
    source_path: str | None = None
    timing_locked: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "variables", tuple(self.variables))

    @property
    def profile_count(self) -> int:
        return sum(len(v.profiles) for v in self.variables)

    @property
    def has_profiles(self) -> bool:
        return self.profile_count > 0

    def variable(self, name: str) -> DraftVariable:
        for v in self.variables:
            if v.name == name:
                return v
        raise KeyError(name)


def new_draft() -> DraftLibrary:
    return DraftLibrary()


def set_timing(draft: DraftLibrary, sample_rate_hz: float, duration_s: float) -> DraftLibrary:
    if draft.timing_locked:
        raise ValueError("timing is locked for an extended library")
    if draft.has_profiles:
        raise ValueError("timing cannot change once a profile exists")
    return replace(draft, sample_rate_hz=sample_rate_hz, duration_s=duration_s)


def add_variable(
    draft: DraftLibrary,
    name: str,
    unit: str,
    min_value: float | None = None,
    max_value: float | None = None,
    *,
    file: str | None = None,
) -> DraftLibrary:
    file_name = file if file is not None else f"{name}.csv"
    for v in draft.variables:
        if v.name.lower() == name.lower():
            raise ValueError(f"duplicate variable name: {name}")
        if v.file.lower() == file_name.lower():
            raise ValueError(f"duplicate variable file: {file_name}")
    var = DraftVariable(name, unit, file_name, min_value, max_value)
    return replace(draft, variables=(*draft.variables, var))


def delete_variable(draft: DraftLibrary, name: str) -> DraftLibrary:
    draft.variable(name)
    return replace(draft, variables=tuple(v for v in draft.variables if v.name != name))


def update_variable(
    draft: DraftLibrary, name: str, unit: str,
    min_value: float | None, max_value: float | None,
) -> DraftLibrary:
    """Update metadata atomically, checking every existing profile against limits."""
    from perturbation_ui.backend.generator.validation import validate_new_variable, check_limits

    var = draft.variable(name)
    _, issues = validate_new_variable(
        name, unit, "" if min_value is None else str(min_value),
        "" if max_value is None else str(max_value), (),
    )
    if issues:
        raise ValueError("; ".join(i.format_line() for i in issues))
    for profile in var.profiles:
        issues.extend(check_limits(f"{name} / profile {profile.letter}", profile.values,
                                   unit, min_value, max_value))
    if issues:
        raise ValueError("; ".join(i.format_line() for i in issues))
    return _with_variable(draft, replace(var, unit=unit, min_value=min_value, max_value=max_value))


def next_free_letter(letters: Iterable[str]) -> str | None:
    used = set(letters)
    for letter in PROFILE_LETTERS:
        if letter not in used:
            return letter
    return None


def profile_capacity_problem(variable: DraftVariable) -> str | None:
    if next_free_letter(variable.letters) is None:
        return (
            f"{variable.name}: all {len(PROFILE_LETTERS)} profile letters (A–Z) are used; "
            "delete a profile to generate another"
        )
    return None


def _with_variable(draft: DraftLibrary, var: DraftVariable) -> DraftLibrary:
    return replace(
        draft, variables=tuple(var if v.name == var.name else v for v in draft.variables)
    )


def add_profile(
    draft: DraftLibrary,
    variable_name: str,
    values: np.ndarray,
    description: str,
    provenance: Mapping[str, object] | None = None,
) -> tuple[DraftLibrary, str]:
    if provenance is not None and provenance.get("type") == "syncms":
        raise ValueError("SyncMs is synchronization only; configure it in Synchronization")
    var = draft.variable(variable_name)
    problem = profile_capacity_problem(var)
    if problem is not None:
        raise ValueError(problem)
    letter = next_free_letter(var.letters)
    assert letter is not None
    profile = DraftProfile(letter, values, description, provenance)
    for v in draft.variables:
        for p in v.profiles:
            if len(p.values) != len(profile.values):
                raise ValueError(
                    f"profile has {len(profile.values)} samples but the draft has {len(p.values)}"
                )
    new_var = replace(var, profiles=(*var.profiles, profile))
    return _with_variable(draft, new_var), letter


def delete_profile(draft: DraftLibrary, variable_name: str, letter: str) -> DraftLibrary:
    var = draft.variable(variable_name)
    var.profile(letter)
    new_var = replace(var, profiles=tuple(p for p in var.profiles if p.letter != letter))
    return _with_variable(draft, new_var)


def save_problems(draft: DraftLibrary) -> list[str]:
    if not draft.variables:
        return ["Library: add at least one variable"]
    return [f"{v.name}: generate at least one profile" for v in draft.variables if not v.profiles] + synchronization_profile_problems(draft)


def synchronization_profile_problems(draft: DraftLibrary) -> list[str]:
    return [f"{v.name} / {p.letter}: SyncMs is synchronization only; use the Synchronization tab"
            for v in draft.variables for p in v.profiles
            if p.provenance is not None and p.provenance.get("type") == "syncms"]


def to_variable_info(variable: DraftVariable, sample_count: int) -> VariableInfo:
    return VariableInfo(
        name=variable.name,
        unit=variable.unit,
        file=variable.file,
        profiles=variable.letters,
        sample_count=int(sample_count),
        min_value=None if variable.min_value is None else float(variable.min_value),
        max_value=None if variable.max_value is None else float(variable.max_value),
    )


def to_metadata(draft: DraftLibrary, sample_count: int) -> LibraryMetadata:
    union = sorted({letter for v in draft.variables for letter in v.letters})
    return LibraryMetadata(
        source_name=DRAFT_SOURCE_NAME,
        library_version=draft.library_version,
        sample_rate_hz=float(draft.sample_rate_hz),
        duration_s=float(draft.duration_s),
        sample_count=int(sample_count),
        profiles=tuple(union),
        variables=tuple(to_variable_info(v, sample_count) for v in draft.variables),
    )
