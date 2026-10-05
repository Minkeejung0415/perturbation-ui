"""Atomic library ZIP writer, self-validated by the real loader (Qt-free).

Writes the exact Phase 2 format (manifest.yaml plus one profile-only CSV per
variable at the ZIP root). The temp file is a sibling of the target and is
validated with `load_library_zip` before `os.replace`; a rejected generated
archive is a bug and is never worked around (D-02).
"""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

import yaml

from perturbation_ui.backend.generator.draft import (
    DraftLibrary,
    DraftProfile,
    DraftVariable,
    save_problems,
)
from perturbation_ui.backend.generator.provenance import (
    FROM_FILE_DESCRIPTION,
    SIDECAR_NAME,
    build_sidecar,
    parse_sidecar,
)
from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.archive import inspect_archive, read_members
from perturbation_ui.backend.library.loader import load_library_zip

INTERNAL_ERROR_LINE = (
    "Internal error: the generated library failed validation, so nothing was written. "
    "Please report this."
)
WRITE_FAILED_TEMPLATE = (
    "{path}: could not be written ({reason}). Close any program using the file and try again."
)

_FIXED_DATE = (1980, 1, 1, 0, 0, 0)


class LibraryWriteError(Exception):
    """Raised when a library cannot be written; `lines` are user-facing."""

    def __init__(self, lines: tuple[str, ...] | list[str]) -> None:
        self.lines = tuple(lines)
        super().__init__("\n".join(self.lines))


def ensure_zip_suffix(path: str) -> str:
    return path if path.lower().endswith(".zip") else path + ".zip"


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024):.1f} MB"


def _mib(n: int) -> str:
    return f"{n / (1024 * 1024):g} MiB"


def build_library_members(draft: DraftLibrary) -> list[tuple[str, bytes]]:
    problems = save_problems(draft)
    if problems:
        raise LibraryWriteError(problems)

    union = sorted({letter for v in draft.variables for letter in v.letters})
    variables = []
    for v in draft.variables:
        entry: dict[str, object] = {
            "name": v.name,
            "file": v.file,
            "unit": v.unit,
            "profiles": list(v.letters),
        }
        if v.min_value is not None:
            entry["min_value"] = float(v.min_value)
        if v.max_value is not None:
            entry["max_value"] = float(v.max_value)
        variables.append(entry)
    doc = {
        "library_version": str(draft.library_version),
        "sample_rate_hz": float(draft.sample_rate_hz),
        "duration_s": float(draft.duration_s),
        "profiles": union,
        "variables": variables,
    }
    manifest = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True).encode("utf-8")

    members: list[tuple[str, bytes]] = [(limits.MANIFEST_FILENAME, manifest)]
    for v in draft.variables:
        columns = [v.profile(letter).values.tolist() for letter in v.letters]
        lines = [",".join(v.letters)]
        for row in zip(*columns, strict=True):
            lines.append(",".join(repr(cell) for cell in row))
        members.append((v.file, ("\n".join(lines) + "\n").encode("utf-8")))
    sidecar = build_sidecar(draft)
    if sidecar is not None:
        members.append((SIDECAR_NAME, sidecar))

    errors: list[str] = []
    if len(manifest) > limits.MAX_MANIFEST_BYTES:
        errors.append(
            f"{limits.MANIFEST_FILENAME}: {_mb(len(manifest))} exceeds the "
            f"{_mib(limits.MAX_MANIFEST_BYTES)} limit for the manifest"
        )
    if sidecar is not None and len(sidecar) > limits.MAX_MANIFEST_BYTES:
        errors.append(
            f"{SIDECAR_NAME}: {_mb(len(sidecar))} exceeds the "
            f"{_mib(limits.MAX_MANIFEST_BYTES)} limit for generator metadata"
        )
    for name, data in members[1:]:
        if len(data) > limits.MAX_ENTRY_UNCOMPRESSED_BYTES:
            errors.append(
                f"{name}: {_mb(len(data))} exceeds the "
                f"{_mib(limits.MAX_ENTRY_UNCOMPRESSED_BYTES)} limit for one library file"
            )
    total = sum(len(d) for _, d in members)
    if total > limits.MAX_TOTAL_UNCOMPRESSED_BYTES:
        errors.append(
            f"Library: {_mb(total)} exceeds the "
            f"{_mib(limits.MAX_TOTAL_UNCOMPRESSED_BYTES)} limit for a whole library"
        )
    if len(members) > limits.MAX_ARCHIVE_ENTRIES:
        errors.append(
            f"Library: {len(members)} files exceed the limit of "
            f"{limits.MAX_ARCHIVE_ENTRIES} files per library"
        )
    if errors:
        raise LibraryWriteError(errors)
    return members


def _write_zip(path: Path, members: list[tuple[str, bytes]]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members:
            info = zipfile.ZipInfo(name, _FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)


def write_library_zip(draft: DraftLibrary, path: str | os.PathLike[str]) -> Path:
    members = build_library_members(draft)
    target = Path(path)
    tmp = target.with_name(target.name + ".tmp")
    try:
        _write_zip(tmp, members)
        result, _ = load_library_zip(tmp)
        if not result.ok:
            raise LibraryWriteError(
                (INTERNAL_ERROR_LINE, *[i.format_line() for i in result.issues])
            )
        os.replace(tmp, target)
    except LibraryWriteError:
        tmp.unlink(missing_ok=True)
        raise
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        reason = (
            "file is in use"
            if isinstance(exc, PermissionError)
            else (exc.strerror or exc.__class__.__name__)
        )
        raise LibraryWriteError(
            (WRITE_FAILED_TEMPLATE.format(path=target, reason=reason),)
        ) from exc
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return target


def open_for_extend(
    path: str | os.PathLike[str],
) -> tuple[DraftLibrary | None, list[str]]:
    """Open an existing library ZIP as a locked-timing draft to extend (D-10).

    The archive goes through the unchanged strict `load_library_zip` first; on
    any problem no draft is returned, only the loader's own issue lines. Every
    existing waveform is kept exactly (never resampled or modified) and marked
    `from_file`. Descriptions and provenance come from a readable generator.yaml
    sidecar, else "(from file)". Other archive members are not carried over.
    The app's loaded library is not touched.
    """
    result, loaded = load_library_zip(path)
    if not result.ok or loaded is None:
        return None, [i.format_line() for i in result.issues]

    sidecar: dict = {}
    try:
        listing, _ = inspect_archive(path)
        if listing is not None:
            member = listing.manifest_dir + SIDECAR_NAME
            if member in listing.names:
                data, issues = read_members(path, [member])
                if not issues and member in data:
                    sidecar = parse_sidecar(data[member])
    except Exception:  # noqa: BLE001 - the sidecar is optional metadata
        sidecar = {}

    metadata = loaded.metadata
    variables = []
    for info in metadata.variables:
        profiles = []
        for letter in info.profiles:
            description, provenance = sidecar.get((info.name, letter), (FROM_FILE_DESCRIPTION, None))
            profiles.append(
                DraftProfile(
                    letter,
                    loaded.waveforms[(info.name, letter)],
                    description,
                    provenance,
                    from_file=True,
                )
            )
        variables.append(
            DraftVariable(
                info.name,
                info.unit,
                info.file,
                info.min_value,
                info.max_value,
                tuple(sorted(profiles, key=lambda p: p.letter)),
            )
        )
    draft = DraftLibrary(
        sample_rate_hz=metadata.sample_rate_hz,
        duration_s=metadata.duration_s,
        variables=tuple(variables),
        library_version=metadata.library_version,
        source_path=str(path),
        timing_locked=True,
    )
    return draft, []
