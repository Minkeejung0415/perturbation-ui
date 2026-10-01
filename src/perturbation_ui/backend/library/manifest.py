"""Stage B: strictly parse `manifest.yaml` into a `ManifestSpec`.

YAML is parsed only with `StrictSafeLoader`, a `yaml.SafeLoader` subclass
that rejects duplicate mapping keys instead of silently keeping the last one
and cannot construct `!!python/*` objects (D-18, LIB-02, LIB-08). Variables
and profiles are discovered from the manifest, never assumed (LIB-07, D-21).
The sample count is derived, never read: N = round(fs x duration_s) (D-20).

Every schema problem is collected (LIB-02..LIB-06). Invalid values are
reported, never re-cased, stripped, coerced, or defaulted (LIB-08). A
variable reaches `ManifestSpec.variables` only when it has no problems of its
own, so well-formed variables still get their CSV checks.
"""

from __future__ import annotations

import difflib
import math
import posixpath
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import yaml
from yaml.constructor import ConstructorError

from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.archive import (
    ArchiveListing,
    entry_name_problem,
    is_ignored_metadata,
)
from perturbation_ui.backend.library.models import ValidationIssue

_REQUIRED_TOP_LEVEL = ("library_version", "sample_rate_hz", "duration_s", "profiles", "variables")
_REQUIRED_VARIABLE = ("name", "file", "unit")
_ALLOWED_TOP_LEVEL = _REQUIRED_TOP_LEVEL
_ALLOWED_VARIABLE = ("name", "file", "unit", "profiles", "min_value", "max_value")
_EXPONENT_HINT = " — write 1000 or 1.0e+3"
_MAX_SHOWN_CHARS = 60


class StrictSafeLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of keeping the last one."""


def _construct_mapping(loader: StrictSafeLoader, node: yaml.MappingNode, deep: bool = False):
    loader.flatten_mapping(node)
    seen: set[Any] = set()
    for key_node, _value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in seen
        except TypeError:
            raise ConstructorError(None, None, "found an unhashable key", key_node.start_mark)
        if duplicate:
            raise ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
        seen.add(key)
    return loader.construct_mapping(node, deep=deep)


StrictSafeLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


@dataclass(frozen=True)
class VariableSpec:
    """One well-formed manifest variable; `member_name` is its archive entry name."""

    name: str
    file: str
    member_name: str
    unit: str
    profiles: tuple[str, ...]
    min_value: float | None
    max_value: float | None


@dataclass(frozen=True)
class ManifestSpec:
    """Parsed manifest: library-wide timing, profiles, and well-formed variables."""

    library_version: str
    sample_rate_hz: float
    duration_s: float
    sample_count: int
    profiles: tuple[str, ...]
    variables: tuple[VariableSpec, ...]


def _is_finite_number(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _shown(value: object) -> str:
    """repr() of a scalar manifest value, bounded so a hostile value cannot flood the UI.

    Containers are never repr'd: YAML aliases share objects, so a tiny manifest
    can describe an exponentially large nested list (CR-01). They are described
    by type instead.
    """
    if not (isinstance(value, (str, int, float, bool)) or value is None):
        return f"a {type(value).__name__}"
    text = repr(value)
    if len(text) > _MAX_SHOWN_CHARS:
        text = text[: _MAX_SHOWN_CHARS - 3] + "..."
    return text


def _shown_name(name: str) -> str:
    return name.replace("\x00", "\\x00")


def _looks_numeric(text: str) -> bool:
    try:
        return float(text) > 0 and math.isfinite(float(text))
    except ValueError:
        return False


def _unknown_key_message(key: object, allowed: tuple[str, ...], where: str) -> str:
    """One actionable message per unknown key; a typo must not drop a safety bound (WR-01)."""
    shown = _shown(key)
    message = f"unknown {where} field {shown}"
    if isinstance(key, str):
        close = difflib.get_close_matches(key, allowed, n=1)
        if close:
            message += f" (did you mean '{close[0]}'?)"
    return message + f"; allowed fields are {', '.join(allowed)}"


def _timing_problem(key: str, value: object) -> str:
    message = f"{key} must be a number greater than 0 (got {_shown(value)})"
    if isinstance(value, str) and _looks_numeric(value):
        message += _EXPONENT_HINT
    return message


def _sample_count(sample_rate_hz: float, duration_s: float, add: Callable[[str], None]) -> int | None:
    product = sample_rate_hz * duration_s
    if not math.isfinite(product):
        add("sample_rate_hz × duration_s is too large to give a sample count")
        return None
    count = round(product)
    if count < 1:
        add(f"sample_rate_hz × duration_s gives {count} samples; at least 1 is required")
        return None
    if abs(product - count) > limits.SAMPLE_COUNT_REL_TOL * max(1.0, product):
        add(f"sample_rate_hz × duration_s = {product:.15g} is not a whole number of samples")
        return None
    return count


def _profile_ids(
    value: object,
    label: str,
    add: Callable[[str], None],
    allowed: tuple[str, ...] | None,
) -> tuple[str, ...] | None:
    """Validate a profile-ID list; per-variable lists must be a subset of `allowed`."""
    if not isinstance(value, list) or not value:
        add(f"{label} must be a non-empty list")
        return None
    ok = True
    seen: set[str] = set()
    repeated: dict[str, None] = {}
    for item in value:
        if allowed is not None and item not in allowed:
            add(f"{label} include {_shown(item)}, which is not in the top-level profiles")
            ok = False
        elif not (isinstance(item, str) and re.fullmatch(limits.PROFILE_ID_PATTERN, item)):
            add(f"{label}: {_shown(item)} is not a single uppercase letter (A–Z)")
            ok = False
        elif item in seen:
            repeated[item] = None
        else:
            seen.add(item)
    for item in repeated:
        add(f"{label}: {item!r} is listed more than once")
    return tuple(value) if ok and not repeated else None


def _yaml_error_message(exc: yaml.YAMLError) -> str:
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None)
    if isinstance(exc, ConstructorError) and mark is not None and problem:
        return f"{problem} (line {mark.line + 1})"
    if mark is not None:
        return f"YAML syntax error at line {mark.line + 1}: {problem or exc}"
    return f"YAML syntax error: {exc}"


def parse_manifest(
    raw: bytes, listing: ArchiveListing
) -> tuple[ManifestSpec | None, list[ValidationIssue]]:
    """Parse manifest bytes; spec is None only when CSV checks cannot run."""
    where = listing.manifest_name
    issues: list[ValidationIssue] = []

    def add(message: str, variable: str | None = None) -> None:
        issues.append(ValidationIssue(message, file=where, variable=variable))

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, [ValidationIssue("not valid UTF-8 text", file=where)]

    try:
        root = yaml.load(text, Loader=StrictSafeLoader)
    except yaml.YAMLError as exc:
        return None, [ValidationIssue(_yaml_error_message(exc), file=where)]
    except ValueError as exc:
        # SafeLoader raises plain ValueError for e.g. an out-of-range timestamp.
        return None, [ValidationIssue(f"contains an invalid YAML value ({exc})", file=where)]
    except RecursionError:
        return None, [ValidationIssue("is nested too deeply to parse", file=where)]

    if not isinstance(root, dict):
        return None, [
            ValidationIssue(
                f"must be a mapping of fields (found {type(root).__name__})", file=where
            )
        ]

    for key in _REQUIRED_TOP_LEVEL:
        if key not in root:
            add(f"missing required field '{key}'")

    for key in root:
        if key not in _ALLOWED_TOP_LEVEL:
            add(_unknown_key_message(key, _ALLOWED_TOP_LEVEL, "top-level"))

    library_version = root.get("library_version")
    if "library_version" in root and not isinstance(library_version, str):
        add("library_version must be text — quote it, e.g. '1.10'")

    timing: dict[str, float] = {}
    for key in ("sample_rate_hz", "duration_s"):
        if key not in root:
            continue
        value = root[key]
        if _is_finite_number(value) and value > 0:
            timing[key] = float(value)
        else:
            add(_timing_problem(key, value))

    sample_count: int | None = None
    if len(timing) == 2:
        sample_count = _sample_count(timing["sample_rate_hz"], timing["duration_s"], add)

    top_profiles: tuple[str, ...] | None = None
    if "profiles" in root:
        top_profiles = _profile_ids(root["profiles"], "profiles", add, allowed=None)

    variables = root.get("variables")
    if "variables" in root and not (isinstance(variables, list) and variables):
        add("variables must be a non-empty list")
        variables = None

    if not isinstance(variables, list):
        return None, issues
    specs = _parse_variables(variables, listing, top_profiles, issues)
    if sample_count is None or top_profiles is None:
        return None, issues

    spec = ManifestSpec(
        # An invalid library_version is already an issue, so this load fails.
        library_version=library_version if isinstance(library_version, str) else "",
        sample_rate_hz=timing["sample_rate_hz"],
        duration_s=timing["duration_s"],
        sample_count=sample_count,
        profiles=top_profiles,
        variables=tuple(specs),
    )
    return spec, issues


def _parse_variables(
    variables: list[Any],
    listing: ArchiveListing,
    top_profiles: tuple[str, ...] | None,
    issues: list[ValidationIssue],
) -> list[VariableSpec]:
    """Validate each variable independently, then cross-variable uniqueness and CSV coverage."""

    def add(message: str, variable: str | None = None) -> None:
        issues.append(ValidationIssue(message, file=listing.manifest_name, variable=variable))

    present = [n for n in listing.names if not n.endswith("/")]
    present_set = set(present)
    by_lower: dict[str, str] = {}
    for name in present:
        by_lower.setdefault(name.lower(), name)

    candidates: list[VariableSpec] = []
    declared_members: set[str] = set()
    name_counts: Counter[str] = Counter()
    member_counts: Counter[str] = Counter()
    member_files: dict[str, str] = {}

    for number, entry in enumerate(variables, start=1):
        if not isinstance(entry, dict):
            add(f"variable #{number} must be a mapping")
            continue
        own: list[str] = []
        for key in _REQUIRED_VARIABLE:
            if key not in entry:
                own.append(f"variable #{number}: missing required field '{key}'")

        for key in entry:
            if key not in _ALLOWED_VARIABLE:
                own.append(
                    f"variable #{number}: "
                    + _unknown_key_message(key, _ALLOWED_VARIABLE, "variable")
                )

        name = entry.get("name")
        valid_name = isinstance(name, str) and name != ""
        if "name" in entry and not valid_name:
            own.append(f"variable #{number}: name must be non-empty text")
        if valid_name:
            name_counts[name] += 1
        label = f"variable '{name}'" if valid_name else f"variable #{number}"

        file = entry.get("file")
        member: str | None = None
        if "file" in entry:
            if not isinstance(file, str):
                own.append(f"{label} file must be text")
            elif (problem := entry_name_problem(file)) is not None:
                own.append(f"{label} file {_shown_name(file)} {problem}")
            else:
                member = posixpath.join(listing.manifest_dir, file)
                declared_members.add(member)
                member_counts[member] += 1
                member_files.setdefault(member, file)
                if member not in present_set:
                    message = f"references {file}, which is not in the archive"
                    near = by_lower.get(member.lower())
                    if near is not None:
                        declared_members.add(near)
                        suggestion = near[len(listing.manifest_dir):]
                        message += f" (did you mean {suggestion}? names are case-sensitive)"
                    own.append(message)

        unit = entry.get("unit")
        if "unit" in entry and not isinstance(unit, str):
            own.append(f"{label} unit must be text")

        if "profiles" in entry:
            profiles = _profile_ids(entry["profiles"], f"{label} profiles", own.append, top_profiles)
        else:
            profiles = top_profiles

        bounds: dict[str, float] = {}
        for key in ("min_value", "max_value"):
            if key in entry:
                if _is_finite_number(entry[key]):
                    bounds[key] = float(entry[key])
                else:
                    own.append(f"{label} {key} must be a finite number")
        if len(bounds) == 2 and bounds["min_value"] > bounds["max_value"]:
            own.append(
                f"{label} min_value {bounds['min_value']} "
                f"is greater than max_value {bounds['max_value']}"
            )

        for message in own:
            add(message, variable=name if valid_name else None)
        if own or profiles is None or member is None:
            continue
        candidates.append(
            VariableSpec(
                name=name,
                file=file,
                member_name=member,
                unit=unit,
                profiles=profiles,
                min_value=bounds.get("min_value"),
                max_value=bounds.get("max_value"),
            )
        )

    for name, count in name_counts.items():
        if count > 1:
            add(f"variable name '{name}' is used more than once", variable=name)
    for member, count in member_counts.items():
        if count > 1:
            add(f"file {member_files[member]} is referenced by more than one variable")

    for name in listing.names:
        if name.endswith("/") or is_ignored_metadata(name):
            continue
        if name.lower().endswith(".csv") and name not in declared_members:
            issues.append(
                ValidationIssue(
                    f"{_shown_name(name)} is not referenced by {limits.MANIFEST_FILENAME}",
                    file=listing.source_name,
                )
            )

    return [
        v
        for v in candidates
        if name_counts[v.name] == 1 and member_counts[v.member_name] == 1
    ]
