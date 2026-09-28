"""Stage A archive tests: entry-name containment, metadata filtering, manifest
location, and bounded in-memory member reads.

Covers LIB-01 (open ZIP in memory), LIB-02 (zip-level structure: readable
archive, locatable manifest), and the LIB-06 name-containment rule, per
D-17, D-18, D-22 and D-23. Qt-free: imports only `perturbation_ui.backend.library`.
"""

from __future__ import annotations

import zipfile

import pytest

from perturbation_ui.backend.library.archive import (
    entry_name_problem,
    inspect_archive,
    is_ignored_metadata,
    read_members,
)

NO_MANIFEST_LINE = (
    "library.zip: no manifest.yaml found at the archive root or in a single top-level folder"
)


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
