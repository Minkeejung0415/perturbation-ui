"""Stage A: open a library ZIP in memory, locate its manifest, read members.

The archive is untrusted input (D-22). It is only ever read in memory with
stdlib `zipfile` — never extracted to disk, because ZipFile's extraction
methods silently rewrite unsafe names, which would be a repair rather than a
rejection (LIB-08). A non-ZIP or corrupt file is an inline issue, never an
exception (D-23). Hostile entries (unsafe names, symlinks, encryption,
duplicates, zip-bomb sizes) reject the whole archive before any member byte
is read. Covers LIB-01, LIB-02 (zip level) and LIB-06.
"""

from __future__ import annotations

import os
import posixpath
import re
import stat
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


def _content_names(names: Sequence[str]) -> list[str]:
    return [n for n in names if not n.endswith("/") and not is_ignored_metadata(n)]


def _candidate_dir(content: Sequence[str]) -> str:
    """The single top-level folder "F/" holding all content, else the root ""."""
    top_levels = {n.split("/", 1)[0] if "/" in n else None for n in content}
    if len(top_levels) == 1 and None not in top_levels:
        (folder,) = top_levels
        return f"{folder}/"
    return ""


def _locate_manifest(names: Sequence[str]) -> str | None:
    """Return the manifest directory ("" or "F/"), or None if not locatable."""
    content = _content_names(names)
    if limits.MANIFEST_FILENAME in content:
        return ""
    manifest_dir = _candidate_dir(content)
    if manifest_dir and posixpath.join(manifest_dir, limits.MANIFEST_FILENAME) in content:
        return manifest_dir
    return None


def _misnamed_manifest(names: Sequence[str]) -> str | None:
    """A near-miss manifest name (wrong case or .yml) at the candidate location."""
    content = _content_names(names)
    candidate = _candidate_dir(content)
    near_misses = {limits.MANIFEST_FILENAME, "manifest.yml"}
    for name in content:
        directory, _, base = name.rpartition("/")
        if (directory + "/" if directory else "") == candidate and base.lower() in near_misses:
            return name
    return None


def _shown(name: str) -> str:
    return name.replace("\x00", "\\x00")


def _entry_issues(infos: Sequence[zipfile.ZipInfo], source_name: str) -> list[ValidationIssue]:
    """Per-entry safety checks applied to every entry, referenced or not."""
    issues: list[ValidationIssue] = []
    seen: set[str] = set()
    repeated: dict[str, None] = {}
    for info in infos:
        name = info.filename
        problem = entry_name_problem(name)
        if problem is not None:
            issues.append(ValidationIssue(f"entry {_shown(name)} {problem}", file=source_name))
        if info.flag_bits & 0x1:
            issues.append(
                ValidationIssue(
                    f"entry {_shown(name)} is encrypted "
                    "(password-protected entries are not supported)",
                    file=source_name,
                )
            )
        if stat.S_ISLNK(info.external_attr >> 16):
            issues.append(
                ValidationIssue(f"entry {_shown(name)} is a symbolic link", file=source_name)
            )
        if name in seen:
            repeated[name] = None
        seen.add(name)
    for name in repeated:
        issues.append(
            ValidationIssue(f"entry {_shown(name)} appears more than once", file=source_name)
        )
    return issues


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

    # Everything below uses central-directory metadata only; no member is read.
    # The count cap comes first so a huge archive cannot flood the issue list.
    if len(infos) > limits.MAX_ARCHIVE_ENTRIES:
        return None, [
            ValidationIssue(
                f"contains {len(infos)} entries; the limit is {limits.MAX_ARCHIVE_ENTRIES}",
                file=source_name,
            )
        ]
    names = tuple(info.filename for info in infos)

    issues = _entry_issues(infos, source_name)
    # Declared sizes are trustworthy: zipfile raises a CRC error rather than
    # returning more bytes than an entry declares.
    for info in infos:
        if info.file_size > limits.MAX_ENTRY_UNCOMPRESSED_BYTES:
            issues.append(
                ValidationIssue(
                    f"entry {_shown(info.filename)} declares {info.file_size} bytes "
                    f"uncompressed; the per-entry limit is "
                    f"{limits.MAX_ENTRY_UNCOMPRESSED_BYTES} bytes",
                    file=source_name,
                )
            )
    total = sum(info.file_size for info in infos)
    if total > limits.MAX_TOTAL_UNCOMPRESSED_BYTES:
        issues.append(
            ValidationIssue(
                f"declares {total} bytes uncompressed; "
                f"the limit is {limits.MAX_TOTAL_UNCOMPRESSED_BYTES} bytes",
                file=source_name,
            )
        )
    if issues:
        return None, issues

    manifest_dir = _locate_manifest(names)
    if manifest_dir is None:
        message = "no manifest.yaml found at the archive root or in a single top-level folder"
        misnamed = _misnamed_manifest(names)
        if misnamed is not None:
            message += (
                f" (found {_shown(misnamed)} — the file must be named "
                f"{limits.MANIFEST_FILENAME})"
            )
        return None, [ValidationIssue(message, file=source_name)]

    manifest_name = posixpath.join(manifest_dir, limits.MANIFEST_FILENAME)
    manifest_size = next(info.file_size for info in infos if info.filename == manifest_name)
    if manifest_size > limits.MAX_MANIFEST_BYTES:
        return None, [
            ValidationIssue(
                f"{limits.MANIFEST_FILENAME} is {manifest_size} bytes; "
                f"the limit is {limits.MAX_MANIFEST_BYTES} bytes",
                file=source_name,
            )
        ]
    listing = ArchiveListing(
        source_name=source_name,
        names=names,
        manifest_name=manifest_name,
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
