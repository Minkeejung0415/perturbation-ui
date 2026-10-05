"""generator.yaml provenance sidecar (Qt-free).

The sidecar records how each generated profile was made (type, amplitude,
seed, parameters). It is optional reproducibility metadata: the manifest never
references it and the loader ignores it. Reading is strictly defensive - the
file lives inside an untrusted archive, so any problem yields an empty result
rather than an error (T-03.2-23).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType

import yaml

from perturbation_ui.backend.generator.draft import DraftLibrary
from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.manifest import StrictSafeLoader

SIDECAR_NAME = "generator.yaml"
FROM_FILE_DESCRIPTION = "(from file)"
SIDECAR_VERSION = 1

_PROFILE_RE = re.compile(limits.PROFILE_ID_PATTERN)


def _plain(value: object) -> object:
    """Cast NumPy / tuple values to plain YAML-representable Python types."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if getattr(value, "ndim", 0):
        value = value.tolist()  # type: ignore[attr-defined]
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    return str(value)


def build_sidecar(draft: DraftLibrary) -> bytes | None:
    """Serialize provenance of every profile that has any; None when none do."""
    entries: list[dict[str, object]] = []
    for var in draft.variables:
        for profile in var.profiles:
            prov = profile.provenance
            if prov is None:
                continue
            seed = prov.get("seed")
            entries.append(
                {
                    "variable": var.name,
                    "profile": profile.letter,
                    "description": profile.description,
                    "type": _plain(prov.get("type")),
                    "amplitude_mode": _plain(prov.get("amplitude_mode")),
                    "amplitude": _plain(prov.get("amplitude")),
                    "seed": None if seed is None else int(seed),  # type: ignore[call-overload]
                    "params": _plain(prov.get("params") or {}),
                }
            )
    if not entries:
        return None
    doc = {"generator_version": SIDECAR_VERSION, "profiles": entries}
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True).encode("utf-8")


def parse_sidecar(data: bytes) -> dict[tuple[str, str], tuple[str, Mapping[str, object]]]:
    """Parse a sidecar; return {} on any problem. Never raises."""
    try:
        if len(data) > limits.MAX_MANIFEST_BYTES:
            return {}
        text = data.decode("utf-8")
        doc = yaml.load(text, Loader=StrictSafeLoader)  # noqa: S506 - strict safe loader
    except (UnicodeDecodeError, yaml.YAMLError, ValueError, RecursionError):
        return {}
    if not isinstance(doc, dict):
        return {}
    version = doc.get("generator_version")
    if isinstance(version, bool) or version != SIDECAR_VERSION:
        return {}
    entries = doc.get("profiles")
    if not isinstance(entries, list):
        return {}
    result: dict[tuple[str, str], tuple[str, Mapping[str, object]]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        variable = entry.get("variable")
        letter = entry.get("profile")
        description = entry.get("description")
        params = entry.get("params")
        if (
            not isinstance(variable, str)
            or not isinstance(letter, str)
            or not _PROFILE_RE.fullmatch(letter)
            or not isinstance(description, str)
            or not isinstance(params, dict)
        ):
            continue
        prov = {
            "type": entry.get("type"),
            "amplitude_mode": entry.get("amplitude_mode"),
            "amplitude": entry.get("amplitude"),
            "seed": entry.get("seed"),
            "params": params,
        }
        result[(variable, letter)] = (description, MappingProxyType(prov))
    return result
