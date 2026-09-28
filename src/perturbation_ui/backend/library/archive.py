"""Stage A: open a library ZIP in memory, locate its manifest, read members.

The archive is untrusted input (D-22). It is only ever read in memory with
stdlib `zipfile` — never extracted to disk, because ZipFile's extraction
methods silently rewrite unsafe names, which would be a repair rather than a
rejection (LIB-08). A non-ZIP or corrupt file is an inline issue, never an
exception (D-23). Covers LIB-01, LIB-02 (zip level) and LIB-06 (names).
"""

from __future__ import annotations

import os
import posixpath
import re
import zipfile
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.models import ValidationIssue

_DRIVE_RE = re.compile(r"^[A-Za-z]:")


@dataclass(frozen=True)
class ArchiveListing:
    """Entry names and manifest location of an opened archive (no member bytes)."""

    source_name: str
    names: tuple[str, ...]
    manifest_name: str
    manifest_dir: str


def entry_name_problem(name: str) -> str | None:
    """Return why an archive entry name / manifest reference is unsafe, or None.

    Names are rejected, never rewritten (LIB-08).
    """
    if "\x00" in name:
        return "contains a NUL character"
    if "\\" in name:
        return "uses backslash separators"
    if name.startswith("/"):
        return "escapes the library root (is an absolute path)"
    if _DRIVE_RE.match(name):
        return "escapes the library root (starts with a drive letter)"
    parts = name.rstrip("/").split("/")
    if any(part == ".." for part in parts):
        return "escapes the library root (contains a '..' segment)"
    if any(part in ("", ".") for part in parts):
        return "contains an empty or '.' path segment"
    return None


def is_ignored_metadata(name: str) -> bool:
    """True for OS metadata entries (`__MACOSX/`, dotfiles, Thumbs.db, desktop.ini)."""
    parts = name.rstrip("/").split("/")
    if any(part in limits.IGNORED_METADATA_DIRS for part in parts):
        return True
    if any(part.startswith(".") and part not in (".", "..") for part in parts):
        return True
    return parts[-1] in limits.IGNORED_METADATA_FILES


def _locate_manifest(names: Sequence[str]) -> str | None:
    """Return the manifest directory ("" or "F/"), or None if not locatable."""
    content = {n for n in names if not n.endswith("/") and not is_ignored_metadata(n)}
    if limits.MANIFEST_FILENAME in content:
        return ""
    top_levels = {n.split("/", 1)[0] if "/" in n else None for n in content}
    if len(top_levels) != 1 or None in top_levels:
        return None
    (folder,) = top_levels
    manifest_dir = f"{folder}/"
    if posixpath.join(manifest_dir, limits.MANIFEST_FILENAME) in content:
        return manifest_dir
    return None


def inspect_archive(
    path: str | os.PathLike[str],
) -> tuple[ArchiveListing | None, list[ValidationIssue]]:
    """Open the archive and locate the manifest without reading member bytes."""
    source_name = Path(path).name
    file_path = Path(path)
    if not file_path.exists():
        return None, [ValidationIssue("file not found", file=source_name)]
    if not file_path.is_file():
        return None, [ValidationIssue("is not a file", file=source_name)]
    try:
        with zipfile.ZipFile(file_path) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError, EOFError):
        return None, [ValidationIssue("not a readable ZIP archive", file=source_name)]

    names = tuple(info.filename for info in infos)

    issues: list[ValidationIssue] = []
    # --- Per-entry safety and zip-bomb cap checks (plan 02-03) --------------
    # --- end per-entry checks ------------------------------------------------
    if issues:
        return None, issues

    manifest_dir = _locate_manifest(names)
    if manifest_dir is None:
        return None, [
            ValidationIssue(
                "no manifest.yaml found at the archive root or in a single top-level folder",
                file=source_name,
            )
        ]
    listing = ArchiveListing(
        source_name=source_name,
        names=names,
        manifest_name=posixpath.join(manifest_dir, limits.MANIFEST_FILENAME),
        manifest_dir=manifest_dir,
    )
    return listing, []


def read_members(
    path: str | os.PathLike[str], names: Sequence[str]
) -> tuple[dict[str, bytes], list[ValidationIssue]]:
    """Read the named members into memory; the handle is closed before returning."""
    data: dict[str, bytes] = {}
    issues: list[ValidationIssue] = []
    try:
        with zipfile.ZipFile(path) as zf:
            for name in names:
                try:
                    data[name] = zf.read(name)
                except KeyError:
                    issues.append(ValidationIssue("is not in the archive", file=name))
                except (
                    zipfile.BadZipFile,
                    NotImplementedError,
                    RuntimeError,
                    OSError,
                    EOFError,
                    zlib.error,
                ) as exc:
                    issues.append(
                        ValidationIssue(f"cannot be read from the archive ({exc})", file=name)
                    )
    except (zipfile.BadZipFile, OSError, EOFError):
        return {}, [ValidationIssue("not a readable ZIP archive", file=Path(path).name)]
    return data, issues
