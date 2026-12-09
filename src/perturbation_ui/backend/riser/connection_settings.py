"""Persisted, non-secret RISER connection settings with env overrides (Qt-free).

Precedence is environment > settings file > defaults. The file stores a key
*path* only; passwords and key material are never persisted.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
import json
import os
from pathlib import Path
import re
import tempfile

from ..parameters import default_parameters_path
from .settings import (
    parse_backend_kind, parse_pendulum_mode, parse_remote_dir, parse_robot_host,
)

REAL_AXES = ("bottom", "hip", "torso")
SETTINGS_VERSION = 1
FORBIDDEN_KEYS = ("password", "passphrase", "private_key")

ENV_NAMES: dict[str, str] = {
    "backend": "EXPMASTER_RISER_KIND",
    "host": "EXPMASTER_RISER_ROBOT_HOST",
    "user": "EXPMASTER_RISER_ROBOT_USER",
    "port": "EXPMASTER_RISER_SSH_PORT",
    "ros_domain_id": "EXPMASTER_RISER_ROS_DOMAIN_ID",
    "enabled_axes": "EXPMASTER_RISER_ENABLED_AXES",
    "pendulum_mode": "EXPMASTER_RISER_PENDULUM_MODE",
    "force_plates": "EXPMASTER_RISER_FORCE_PLATES",
    "remote_csv_dir": "EXPMASTER_RISER_REMOTE_CSV_DIR",
    "remote_workspace": "EXPMASTER_RISER_REMOTE_WS",
    "identity_file": "EXPMASTER_RISER_SSH_KEY",
}

_USER_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,31}")
_SETUP_RE = re.compile(r"/[A-Za-z0-9_./-]+")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_host(value: object) -> str:
    try:
        return parse_robot_host(str(value))
    except ValueError:
        raise ValueError("Host: must be a host name, SSH alias or IP address") from None


def _parse_user(value: object) -> str:
    if not isinstance(value, str) or not _USER_RE.fullmatch(value):
        raise ValueError("User: must be a valid SSH user name")
    return value


def _parse_port(value: object) -> int:
    try:
        if isinstance(value, bool):
            raise ValueError
        port = int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        raise ValueError("Port: must be a number from 1 to 65535") from None
    if not 1 <= port <= 65535:
        raise ValueError("Port: must be a number from 1 to 65535")
    return port


def _parse_domain(value: object) -> int:
    try:
        if isinstance(value, bool):
            raise ValueError
        domain = int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        raise ValueError("ROS domain ID: must be a number from 0 to 232") from None
    if not 0 <= domain <= 232:
        raise ValueError("ROS domain ID: must be a number from 0 to 232")
    return domain


def _parse_axes(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        axes = tuple(a.strip() for a in value.split(","))
    elif isinstance(value, (list, tuple)):
        axes = tuple(value)
    else:
        raise ValueError("Axes: must be a list of axes")
    if "top" in axes:
        raise ValueError("Axes: the real robot has bottom, hip and torso only")
    if not axes or not set(axes) <= set(REAL_AXES) or len(set(axes)) != len(axes):
        raise ValueError("Axes: select unique axes from bottom, hip and torso")
    return axes


def _parse_mode(value: object) -> str:
    try:
        return parse_pendulum_mode(str(value))
    except ValueError:
        raise ValueError("Pendulum mode: must be footplate, backboard or ml") from None


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("1", "true", "0", "false"):
        return value.strip().lower() in ("1", "true")
    raise ValueError("Force plates: must be on or off")


def _parse_csv_dir(value: object) -> str:
    try:
        return parse_remote_dir(str(value))
    except ValueError:
        raise ValueError("Robot CSV folder: must be a safe absolute path") from None


def _parse_setup(caption: str) -> Callable[[object], str]:
    def parse(value: object) -> str:
        if (
            not isinstance(value, str) or not _SETUP_RE.fullmatch(value)
            or ".." in value.split("/") or "//" in value or not value.endswith("setup.bash")
        ):
            raise ValueError(f"{caption}: must be an absolute path to a setup.bash")
        return value
    return parse


def _parse_backend(value: object) -> str:
    try:
        return parse_backend_kind(str(value)).value
    except ValueError:
        raise ValueError("Backend: must be gazebo, mock_bench or real") from None


def _parse_identity(value: object) -> str:
    if (
        not isinstance(value, str) or not (value.startswith("~/") or value.startswith("/"))
        or value.startswith("/mnt/") or "\n" in value or "\x00" in value
    ):
        raise ValueError(
            "SSH key: must be a path under your Linux home (not /mnt/..., key files on "
            "Windows drives have unsafe permissions)"
        )
    return value


PARSERS: dict[str, Callable[[object], object]] = {
    "backend": _parse_backend,
    "host": _parse_host,
    "user": _parse_user,
    "port": _parse_port,
    "ros_domain_id": _parse_domain,
    "enabled_axes": _parse_axes,
    "pendulum_mode": _parse_mode,
    "force_plates": _parse_bool,
    "remote_csv_dir": _parse_csv_dir,
    "remote_workspace": _parse_setup("Workspace"),
    "remote_ros_setup": _parse_setup("ROS setup"),
    "identity_file": _parse_identity,
}


@dataclass(frozen=True)
class ConnectionSettings:
    backend: str = "gazebo"
    host: str = "riserms"
    user: str = "smplab"
    port: int = 22
    ros_domain_id: int = 63
    enabled_axes: tuple[str, ...] = REAL_AXES
    pendulum_mode: str = "footplate"
    force_plates: bool = True
    remote_csv_dir: str = "/home/smplab/expmaster-csv"
    remote_workspace: str = "/home/smplab/riser-control/install/setup.bash"
    remote_ros_setup: str = "/opt/ros/jazzy/setup.bash"
    identity_file: str = "~/.ssh/id_ed25519_riserms"

    def to_json_dict(self) -> dict[str, object]:
        data: dict[str, object] = {"version": SETTINGS_VERSION}
        for f in fields(self):
            value = getattr(self, f.name)
            data[f.name] = list(value) if isinstance(value, tuple) else value
        return data

    @classmethod
    def from_json_dict(cls, data: Mapping[str, object]) -> tuple[ConnectionSettings, tuple[str, ...]]:
        defaults = cls()
        kwargs: dict[str, object] = {}
        notices: list[str] = []
        for name, parse in PARSERS.items():
            if name not in data:
                continue
            try:
                kwargs[name] = parse(data[name])
            except ValueError as exc:
                notices.append(f"{exc} (saved value ignored, using default {getattr(defaults, name)!r})")
        return replace(defaults, **kwargs), tuple(notices)  # type: ignore[arg-type]


def validate_fields(settings: ConnectionSettings) -> tuple[str, ...]:
    """Return every "{Caption}: {reason}" issue; never repairs a value."""
    issues: list[str] = []
    for name, parse in PARSERS.items():
        try:
            parse(getattr(settings, name))
        except ValueError as exc:
            issues.append(str(exc))
    return tuple(issues)


def default_store_path() -> Path:
    return default_parameters_path().parent / "riser_connection.json"


class ConnectionSettingsStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    def load(self) -> tuple[ConnectionSettings, tuple[str, ...]]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ConnectionSettings(), ()
        except (OSError, UnicodeDecodeError) as exc:
            return ConnectionSettings(), (f"Connection settings file unreadable ({exc}); using defaults",)
        try:
            data = json.loads(text)
        except ValueError:
            return ConnectionSettings(), ("Connection settings file is not valid JSON; using defaults",)
        if not isinstance(data, dict):
            return ConnectionSettings(), ("Connection settings file is not a JSON object; using defaults",)
        return ConnectionSettings.from_json_dict(data)

    def save(self, settings: ConnectionSettings) -> None:
        data = settings.to_json_dict()
        for key in FORBIDDEN_KEYS:
            if key in data:
                raise ValueError(f"refusing to persist secret field {key!r}")
        issues = validate_fields(settings)
        if issues:
            raise ValueError("; ".join(issues))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=self.path.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            if os.name == "posix":
                os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


@dataclass(frozen=True)
class ResolvedConnectionSettings:
    settings: ConnectionSettings
    overridden: tuple[tuple[str, str], ...]
    notices: tuple[str, ...]


def resolve_connection_settings(
    environ: Mapping[str, str], stored: ConnectionSettings, notices: tuple[str, ...] = (),
) -> ResolvedConnectionSettings:
    kwargs: dict[str, object] = {}
    overridden: list[tuple[str, str]] = []
    for field, env_name in ENV_NAMES.items():
        raw = environ.get(env_name)
        if raw is None:
            continue
        try:
            kwargs[field] = PARSERS[field](raw)
        except ValueError as exc:
            raise ValueError(f"{env_name}: {exc}") from exc
        overridden.append((field, env_name))
    return ResolvedConnectionSettings(
        replace(stored, **kwargs), tuple(overridden), tuple(notices),  # type: ignore[arg-type]
    )
