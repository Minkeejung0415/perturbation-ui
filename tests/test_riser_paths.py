import pytest
from perturbation_ui.backend.riser.paths import (
    PathError, windows_to_wsl, wsl_to_windows, require_safe_abs_path,
    session_cache_dir, is_windows_mount,
)


@pytest.mark.parametrize("source, expected", [(r"C:\Users\owner\Data", "/mnt/c/Users/owner/Data"),
    ("D:/x y/z", "/mnt/d/x y/z"), ("/home/u", "/home/u")])
def test_windows_conversion(source, expected):
    assert windows_to_wsl(source) == expected
    assert require_safe_abs_path(source) == expected


def test_reverse_conversion():
    assert wsl_to_windows("/mnt/c/Users/owner/Data") == r"C:\Users\owner\Data"
    assert wsl_to_windows("/home/u/x") is None


@pytest.mark.parametrize("value", ["relative/dir", "C:relative", "/x\ny", "/x\ry", "/x\0", "/x\x1f", "/x\x7f"])
def test_unsafe_path(value):
    with pytest.raises(PathError):
        require_safe_abs_path(value)


def test_session_cache_and_mount():
    assert session_cache_dir("~/.cache/expmaster/riser", "20261127-101500", "/home/u") == "/home/u/.cache/expmaster/riser/20261127-101500"
    assert is_windows_mount("/mnt/c/x")
    assert not is_windows_mount("/home/u")


@pytest.mark.parametrize("session", ["../x", "x/y", "..", "x\\y", "x\ny", ""])
def test_invalid_session(session):
    with pytest.raises(PathError):
        session_cache_dir("/cache", session, "/home/u")
