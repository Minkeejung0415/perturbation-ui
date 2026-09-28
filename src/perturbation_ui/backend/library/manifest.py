"""Stage B: strictly parse `manifest.yaml` into a `ManifestSpec`.

YAML is parsed only with `StrictSafeLoader`, a `yaml.SafeLoader` subclass
that rejects duplicate mapping keys instead of silently keeping the last one
and cannot construct `!!python/*` objects (D-18, LIB-02, LIB-08). Variables
and profiles are discovered from the manifest, never assumed (LIB-07, D-21).
The sample count is derived, never read: N = round(fs x duration_s) (D-20).
"""

from __future__ import annotations

import math
import posixpath
from dataclasses import dataclass
from typing import Any

import yaml
from yaml.constructor import ConstructorError

from perturbation_ui.backend.library.archive import ArchiveListing
from perturbation_ui.backend.library.models import ValidationIssue

_REQUIRED_TOP_LEVEL = ("library_version", "sample_rate_hz", "duration_s", "profiles", "variables")
_REQUIRED_VARIABLE_STR = ("name", "file", "unit")


class StrictSafeLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of keeping the last one."""


def _construct_mapping(loader: StrictSafeLoader, node: yaml.MappingNode, deep: bool = False):
    loader.flatten_mapping(node)
    seen: set[Any] = set()
    for key_node, _value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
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


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _optional_float(value: object) -> float | None:
    return float(value) if _is_number(value) else None


def parse_manifest(
    raw: bytes, listing: ArchiveListing
) -> tuple[ManifestSpec | None, list[ValidationIssue]]:
    """Parse manifest bytes; spec is None only when CSV checks cannot run."""
    where = listing.manifest_name
    issues: list[ValidationIssue] = []

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, [ValidationIssue("not valid UTF-8 text", file=where)]

    try:
        root = yaml.load(text, Loader=StrictSafeLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        problem = getattr(exc, "problem", None)
        if mark is not None:
            message = f"YAML syntax error at line {mark.line + 1}: {problem or exc}"
        else:
            message = f"YAML syntax error: {exc}"
        return None, [ValidationIssue(message, file=where)]

    if not isinstance(root, dict):
        return None, [
            ValidationIssue(
                f"must be a mapping of fields (found {type(root).__name__})", file=where
            )
        ]

    for key in _REQUIRED_TOP_LEVEL:
        if key not in root:
            issues.append(ValidationIssue(f"missing required field '{key}'", file=where))
    if issues:
        return None, issues

    library_version = root["library_version"]
    sample_rate_hz = root["sample_rate_hz"]
    duration_s = root["duration_s"]
    top_profiles = root["profiles"]
    variables = root["variables"]

    if not isinstance(library_version, str):
        issues.append(ValidationIssue("library_version has an invalid value", file=where))
    for key, value in (("sample_rate_hz", sample_rate_hz), ("duration_s", duration_s)):
        if not (_is_number(value) and math.isfinite(value)):
            issues.append(ValidationIssue(f"{key} has an invalid value", file=where))
    if not isinstance(top_profiles, list):
        issues.append(ValidationIssue("profiles has an invalid value", file=where))
    if not isinstance(variables, list):
        issues.append(ValidationIssue("variables has an invalid value", file=where))
    if issues:
        return None, issues

    # --- Full schema validation (plan 02-04): types/values, uniqueness, ------
    # --- profile-ID pattern, N >= 1 / integral N, file references. ------------
    # --- end full schema validation --------------------------------------------

    specs: list[VariableSpec] = []
    for index, entry in enumerate(variables):
        label = f"variables[{index}]"
        if not isinstance(entry, dict):
            issues.append(ValidationIssue(f"{label} has an invalid value", file=where))
            continue
        bad_fields = [
            key for key in _REQUIRED_VARIABLE_STR if not isinstance(entry.get(key), str)
        ]
        var_profiles = entry.get("profiles", top_profiles)
        if not isinstance(var_profiles, list):
            bad_fields.append("profiles")
        if bad_fields:
            for key in bad_fields:
                issues.append(ValidationIssue(f"{label}.{key} has an invalid value", file=where))
            continue
        specs.append(
            VariableSpec(
                name=entry["name"],
                file=entry["file"],
                member_name=posixpath.join(listing.manifest_dir, entry["file"]),
                unit=entry["unit"],
                profiles=tuple(var_profiles),
                min_value=_optional_float(entry.get("min_value")),
                max_value=_optional_float(entry.get("max_value")),
            )
        )

    spec = ManifestSpec(
        library_version=library_version,
        sample_rate_hz=float(sample_rate_hz),
        duration_s=float(duration_s),
        sample_count=round(sample_rate_hz * duration_s),
        profiles=tuple(top_profiles),
        variables=tuple(specs),
    )
    return spec, issues
