"""Pure path conversion for the Linux simulation host."""
import posixpath
import re
from pathlib import PureWindowsPath

from .ports import RiserError


class PathError(RiserError):
    pass


def _safe_text(value):
    if not isinstance(value, str) or not value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise PathError("path must be nonempty and contain no control characters")
    return value


def windows_to_wsl(path: str) -> str:
    _safe_text(path)
    if path.startswith("/"):
        return path
    windows = PureWindowsPath(path)
    if not re.fullmatch(r"[A-Za-z]:", windows.drive) or not windows.root:
        raise PathError(f"expected absolute Windows or POSIX path: {path!r}")
    return f"/mnt/{windows.drive[0].lower()}/" + "/".join(windows.parts[1:])


def wsl_to_windows(path: str) -> str | None:
    path = require_safe_abs_path(path)
    match = re.fullmatch(r"/mnt/([a-zA-Z])(?:/(.*))?", path)
    if match:
        return match[1].upper() + ":\\" + (match[2] or "").replace("/", "\\")
    return None


def require_safe_abs_path(path: str) -> str:
    path = windows_to_wsl(path)
    if not posixpath.isabs(path):
        raise PathError(f"path must be absolute: {path!r}")
    return path


def session_cache_dir(cache_root: str, session_id: str, home: str) -> str:
    _safe_text(session_id)
    if "/" in session_id or "\\" in session_id or ".." in session_id:
        raise PathError("session_id must be a single safe path component")
    if cache_root.startswith("~/"):
        cache_root = posixpath.join(require_safe_abs_path(home), cache_root[2:])
    return posixpath.join(require_safe_abs_path(cache_root), session_id)


def is_windows_mount(path: str) -> bool:
    return re.match(r"^/mnt/[a-zA-Z](?:/|$)", require_safe_abs_path(path)) is not None
