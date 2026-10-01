"""Stage A archive tests: entry-name containment, metadata filtering, manifest
location, bounded in-memory member reads, and the hostile-archive safety gate.

Covers LIB-01 (open ZIP in memory), LIB-02 (zip-level structure: readable
archive, locatable manifest, readable members), LIB-06 (zip-slip, symlink,
encrypted, duplicate entries, zip-bomb caps) and LIB-08 (reject, never
repair), per D-17, D-18, D-22 and D-23. Special archives are built in
tmp_path; caps are tested by monkeypatching `limits`, never with real bombs.
Qt-free: imports only `perturbation_ui.backend.library`.
"""

from __future__ import annotations

import stat
import warnings
import zipfile
from pathlib import Path

import pytest

from perturbation_ui.backend.library import limits
from perturbation_ui.backend.library.archive import (
    entry_name_problem,
    inspect_archive,
    is_ignored_metadata,
    read_members,
)
from perturbation_ui.backend.library.loader import load_library_zip

NO_MANIFEST_LINE = (
    "library.zip: no manifest.yaml found at the archive root or in a single top-level folder"
)
FORCE_X_CSV = "A,B\n0.0,1.0\n0.1,1.1\n0.2,1.2\n0.3,1.3\n"


def raw_zipinfo(name: str) -> zipfile.ZipInfo:
    """A ZipInfo whose stored name is exactly `name` (bypasses constructor normalization)."""
    info = zipfile.ZipInfo("x")
    info.filename = name
    return info


def symlink_zipinfo(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    return info


def write_duplicate_entry(path: Path, name: str = "force_x.csv") -> None:
    """Append a second entry named `name` (zipfile only warns on duplicates)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with zipfile.ZipFile(path, "a") as zf:
            zf.writestr(name, FORCE_X_CSV)


def patch_first_entry_flag(path: Path) -> None:
    """Set the 'encrypted' flag bit on the first entry's local and central headers."""
    raw = bytearray(path.read_bytes())
    raw[raw.find(b"PK\x03\x04") + 6] |= 0x1
    raw[raw.find(b"PK\x01\x02") + 8] |= 0x1
    path.write_bytes(bytes(raw))


def patch_first_entry_method(path: Path, method: int) -> None:
    """Overwrite the first entry's compression method in local and central headers."""
    raw = bytearray(path.read_bytes())
    local = raw.find(b"PK\x03\x04") + 8
    central = raw.find(b"PK\x01\x02") + 10
    raw[local : local + 2] = method.to_bytes(2, "little")
    raw[central : central + 2] = method.to_bytes(2, "little")
    path.write_bytes(bytes(raw))


def corrupt_stored_payload(path: Path, needle: bytes) -> None:
    """Flip the first byte of `needle` inside a ZIP_STORED member (CRC now mismatches)."""
    raw = bytearray(path.read_bytes())
    at = raw.find(needle)
    assert at >= 0 and raw.find(needle, at + 1) < 0, "needle must occur exactly once"
    raw[at] ^= 0x01
    path.write_bytes(bytes(raw))


def issue_lines(issues) -> list[str]:
    return [issue.format_line() for issue in issues]


@pytest.mark.parametrize(
    "name",
    ["manifest.yaml", "force_x.csv", "my_library/force_x.csv", "my_library/", "a/b/c.csv"],
)
def test_containment_safe_names_have_no_problem(name: str) -> None:
    assert entry_name_problem(name) is None


@pytest.mark.parametrize(
    ("name", "expected_fragment"),
    [
        ("../evil.csv", "escapes the library root"),
        ("a/../../evil.csv", "escapes the library root"),
        ("/abs.csv", "escapes the library root"),
        ("C:/drive.csv", "escapes the library root"),
        ("c:evil.csv", "escapes the library root"),
        ("..\\back.csv", "backslash"),
        ("a//b.csv", "empty or '.'"),
        ("./a.csv", "empty or '.'"),
        ("a\x00b.csv", "NUL"),
    ],
)
def test_containment_unsafe_names_are_rejected(name: str, expected_fragment: str) -> None:
    problem = entry_name_problem(name)
    assert problem is not None, f"{name!r} should be rejected"
    assert expected_fragment in problem


@pytest.mark.parametrize(
    "name",
    [
        "__MACOSX/._force_x.csv",
        ".DS_Store",
        "my_library/.DS_Store",
        "Thumbs.db",
        "my_library/desktop.ini",
    ],
)
def test_structural_os_metadata_is_ignored(name: str) -> None:
    assert is_ignored_metadata(name) is True


@pytest.mark.parametrize("name", ["force_x.csv", "README.txt", "my_library/manifest.yaml"])
def test_structural_content_entries_are_not_ignored(name: str) -> None:
    assert is_ignored_metadata(name) is False


def test_structural_manifest_at_archive_root(make_library_zip) -> None:
    listing, issues = inspect_archive(make_library_zip())
    assert issues == []
    assert listing is not None
    assert listing.source_name == "library.zip"
    assert listing.manifest_name == "manifest.yaml"
    assert listing.manifest_dir == ""


def test_structural_manifest_in_single_top_level_folder(make_library_zip) -> None:
    listing, issues = inspect_archive(make_library_zip(prefix="my_library/"))
    assert issues == []
    assert listing is not None
    assert listing.manifest_name == "my_library/manifest.yaml"
    assert listing.manifest_dir == "my_library/"


def test_structural_macosx_metadata_does_not_break_manifest_location(make_library_zip) -> None:
    path = make_library_zip(
        prefix="my_library/",
        raw_entries=[(zipfile.ZipInfo("__MACOSX/my_library/._force_x.csv"), b"\x00\x05")],
    )
    listing, issues = inspect_archive(path)
    assert issues == []
    assert listing is not None
    assert listing.manifest_name == "my_library/manifest.yaml"
    assert "__MACOSX/my_library/._force_x.csv" in listing.names


def test_structural_two_top_level_folders_has_no_manifest(make_library_zip) -> None:
    path = make_library_zip(files={"a/manifest.yaml": "x: 1\n", "b/x.csv": "A\n1\n"})
    listing, issues = inspect_archive(path)
    assert listing is None
    assert [issue.format_line() for issue in issues] == [NO_MANIFEST_LINE]


def test_structural_not_a_zip_is_inline_issue(tmp_path) -> None:
    path = tmp_path / "library.zip"
    path.write_bytes(b"not a zip")
    listing, issues = inspect_archive(path)
    assert listing is None
    assert [issue.format_line() for issue in issues] == [
        "library.zip: not a readable ZIP archive"
    ]


def test_structural_empty_file_is_inline_issue(tmp_path) -> None:
    path = tmp_path / "library.zip"
    path.write_bytes(b"")
    listing, issues = inspect_archive(path)
    assert listing is None
    assert [issue.format_line() for issue in issues] == [
        "library.zip: not a readable ZIP archive"
    ]


def test_structural_missing_file_is_inline_issue(tmp_path) -> None:
    listing, issues = inspect_archive(tmp_path / "library.zip")
    assert listing is None
    assert [issue.format_line() for issue in issues] == ["library.zip: file not found"]


def test_structural_read_members_returns_exact_bytes(make_library_zip) -> None:
    data, issues = read_members(make_library_zip(), ["manifest.yaml", "force_x.csv"])
    assert issues == []
    assert data["force_x.csv"] == b"A,B\n0.0,1.0\n0.1,1.1\n0.2,1.2\n0.3,1.3\n"
    assert data["manifest.yaml"].startswith(b"library_version: '1.0'\n")


def test_structural_read_members_reports_missing_name(make_library_zip) -> None:
    data, issues = read_members(make_library_zip(), ["force_x.csv", "position_x.csv"])
    assert "force_x.csv" in data
    assert "position_x.csv" not in data
    assert len(issues) == 1
    assert issues[0].file == "position_x.csv"
    assert "is not in the archive" in issues[0].message


# --- LIB-06 safety gate -----------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "expected_line"),
    [
        (
            "../evil.csv",
            "library.zip: entry ../evil.csv escapes the library root (contains a '..' segment)",
        ),
        (
            "/abs.csv",
            "library.zip: entry /abs.csv escapes the library root (is an absolute path)",
        ),
        (
            "C:/drive.csv",
            "library.zip: entry C:/drive.csv escapes the library root "
            "(starts with a drive letter)",
        ),
        (
            "../evil.txt",
            "library.zip: entry ../evil.txt escapes the library root (contains a '..' segment)",
        ),
    ],
)
def test_containment_zip_slip_entry_rejects_library(
    make_library_zip, entry: str, expected_line: str
) -> None:
    path = make_library_zip(raw_entries=[(raw_zipinfo(entry), "A\n1\n")])
    result, loaded = load_library_zip(path)
    assert result.ok is False
    assert loaded is None
    assert expected_line in issue_lines(result.issues)


def test_containment_backslash_entry_rejected_on_every_os(make_library_zip) -> None:
    path = make_library_zip(raw_entries=[(raw_zipinfo("..\\back.csv"), "A\n1\n")])
    result, _ = load_library_zip(path)
    assert result.ok is False
    lines = issue_lines(result.issues)
    assert lines
    assert all(line.startswith("library.zip: entry") for line in lines)


def test_containment_symlink_entry_rejected(make_library_zip) -> None:
    path = make_library_zip(raw_entries=[(symlink_zipinfo("link.csv"), "force_x.csv")])
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == ["library.zip: entry link.csv is a symbolic link"]


def test_containment_duplicate_entry_rejected(make_library_zip) -> None:
    path = make_library_zip()
    write_duplicate_entry(path)
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == ["library.zip: entry force_x.csv appears more than once"]


def test_containment_duplicate_entry_reported_once_per_name(make_library_zip) -> None:
    path = make_library_zip()
    write_duplicate_entry(path)
    write_duplicate_entry(path)
    _, issues = inspect_archive(path)
    assert issue_lines(issues) == ["library.zip: entry force_x.csv appears more than once"]


def test_containment_encrypted_entry_rejected(make_library_zip) -> None:
    path = make_library_zip()
    patch_first_entry_flag(path)
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == [
        "library.zip: entry manifest.yaml is encrypted "
        "(password-protected entries are not supported)"
    ]


def test_containment_entry_count_cap_is_single_issue(make_library_zip, monkeypatch) -> None:
    path = make_library_zip(raw_entries=[(raw_zipinfo("../evil.csv"), "A\n1\n")])
    monkeypatch.setattr(limits, "MAX_ARCHIVE_ENTRIES", 2)
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == ["library.zip: contains 4 entries; the limit is 2"]


def test_containment_entry_count_cap_on_valid_fixture(make_library_zip, monkeypatch) -> None:
    path = make_library_zip()
    monkeypatch.setattr(limits, "MAX_ARCHIVE_ENTRIES", 2)
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == ["library.zip: contains 3 entries; the limit is 2"]


def test_containment_total_uncompressed_cap(make_library_zip, monkeypatch) -> None:
    path = make_library_zip()
    with zipfile.ZipFile(path) as zf:
        total = sum(info.file_size for info in zf.infolist())
    assert total > 100
    monkeypatch.setattr(limits, "MAX_TOTAL_UNCOMPRESSED_BYTES", 100)
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == [
        f"library.zip: declares {total} bytes uncompressed; the limit is 100 bytes"
    ]


def test_containment_manifest_size_cap(make_library_zip, valid_library_files, monkeypatch) -> None:
    path = make_library_zip()
    size = len(valid_library_files["manifest.yaml"].encode("utf-8"))
    monkeypatch.setattr(limits, "MAX_MANIFEST_BYTES", 10)
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == [
        f"library.zip: manifest.yaml is {size} bytes; the limit is 10 bytes"
    ]


def test_containment_rejected_archive_reads_no_member_bytes(
    make_library_zip, monkeypatch
) -> None:
    path = make_library_zip(raw_entries=[(raw_zipinfo("../evil.csv"), "A\n1\n")])

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("member bytes must not be read when Stage A fails")

    monkeypatch.setattr(zipfile.ZipFile, "read", _forbidden)
    monkeypatch.setattr(zipfile.ZipFile, "open", _forbidden)
    result, loaded = load_library_zip(path)
    assert result.ok is False
    assert loaded is None
    assert result.issues


@pytest.mark.parametrize("misnamed", ["Manifest.yaml", "manifest.yml", "MANIFEST.YAML"])
def test_structural_misnamed_manifest_at_root_gets_hint(
    make_library_zip, valid_library_files, misnamed: str
) -> None:
    valid_library_files[misnamed] = valid_library_files.pop("manifest.yaml")
    listing, issues = inspect_archive(make_library_zip(files=valid_library_files))
    assert listing is None
    assert issue_lines(issues) == [
        f"{NO_MANIFEST_LINE} (found {misnamed} — the file must be named manifest.yaml)"
    ]


def test_structural_misnamed_manifest_in_single_folder_gets_hint(
    make_library_zip, valid_library_files
) -> None:
    valid_library_files["Manifest.yaml"] = valid_library_files.pop("manifest.yaml")
    path = make_library_zip(files=valid_library_files, prefix="my_library/")
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == [
        f"{NO_MANIFEST_LINE} (found my_library/Manifest.yaml — "
        "the file must be named manifest.yaml)"
    ]


def test_structural_misnamed_manifest_is_never_loaded(
    make_library_zip, valid_library_files
) -> None:
    valid_library_files["Manifest.yaml"] = valid_library_files.pop("manifest.yaml")
    result, loaded = load_library_zip(make_library_zip(files=valid_library_files))
    assert result.ok is False
    assert loaded is None
    assert result.metadata is None


def test_structural_truncated_zip_is_inline_issue(make_library_zip) -> None:
    path = make_library_zip()
    path.write_bytes(path.read_bytes()[:-30])
    listing, issues = inspect_archive(path)
    assert listing is None
    assert issue_lines(issues) == ["library.zip: not a readable ZIP archive"]


def test_structural_unsupported_compression_is_member_issue(
    make_library_zip, valid_library_files
) -> None:
    files = {"force_x.csv": valid_library_files.pop("force_x.csv"), **valid_library_files}
    path = make_library_zip(files=files)
    patch_first_entry_method(path, 9)  # Deflate64
    result, loaded = load_library_zip(path)
    assert result.ok is False
    assert loaded is None
    member_issues = [i for i in result.issues if i.file == "force_x.csv"]
    assert member_issues
    assert member_issues[0].message.startswith("cannot be read from the archive")


def test_structural_crc_mismatch_is_member_issue(make_library_zip, valid_library_files) -> None:
    csv_text = valid_library_files.pop("force_x.csv")
    path = make_library_zip(
        files=valid_library_files, raw_entries=[(zipfile.ZipInfo("force_x.csv"), csv_text)]
    )
    corrupt_stored_payload(path, b"0.2,1.2")
    result, loaded = load_library_zip(path)
    assert result.ok is False
    assert loaded is None
    member_issues = [i for i in result.issues if i.file == "force_x.csv"]
    assert len(member_issues) == 1
    assert member_issues[0].message.startswith("cannot be read from the archive (")
    assert "CRC" in member_issues[0].message


def test_no_repair_slip_entry_never_renamed_and_archive_unchanged(make_library_zip) -> None:
    path = make_library_zip(raw_entries=[(raw_zipinfo("../evil.csv"), "A\n1\n")])
    before = path.read_bytes()
    result, loaded = load_library_zip(path)
    assert result.ok is False
    assert loaded is None
    lines = issue_lines(result.issues)
    assert not any("entry evil.csv" in line for line in lines)
    assert any("entry ../evil.csv" in line for line in lines)
    assert path.read_bytes() == before


def test_containment_per_entry_size_cap(make_library_zip, monkeypatch) -> None:
    # WR-04: one oversized entry is rejected even when the total cap is not hit.
    path = make_library_zip()
    with zipfile.ZipFile(path) as zf:
        biggest = max(info.file_size for info in zf.infolist())
    assert biggest > 50
    monkeypatch.setattr(limits, "MAX_ENTRY_UNCOMPRESSED_BYTES", 50)
    listing, issues = inspect_archive(path)
    assert listing is None
    lines = issue_lines(issues)
    assert lines
    assert all("per-entry limit is 50 bytes" in line for line in lines)
