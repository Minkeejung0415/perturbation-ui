"""SSH target resolution (ssh config alias -> HostName) and key-file checks. Qt-free."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .connection_ports import SshTarget
from .ports import RiserError
from .settings import parse_robot_host

DEFAULT_IDENTITY = "~/.ssh/id_ed25519_riserms"
_USER_RE = re.compile(r"[a-z_][a-z0-9_-]{0,31}")


def host_label_for(hostname: str, port: int) -> str:
    return hostname if port == 22 else f"[{hostname}]:{port}"


def resolve_ssh_target(
    host: str,
    user: str,
    port: int,
    identity_file: str | None,
    *,
    ssh_config_path: str | os.PathLike = "~/.ssh/config",
    known_hosts_path: str | os.PathLike = "~/.ssh/known_hosts",
) -> SshTarget:
    try:
        parse_robot_host(host)
    except ValueError as exc:
        raise RiserError(str(exc)) from exc
    if not isinstance(user, str) or not _USER_RE.fullmatch(user):
        raise RiserError("SSH user is not valid")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise RiserError("SSH port must be 1..65535")

    options: dict = {}
    cfg = Path(ssh_config_path).expanduser()
    if cfg.is_file():
        import paramiko

        parsed = paramiko.SSHConfig()
        with cfg.open(encoding="utf-8") as handle:
            parsed.parse(handle)
        options = parsed.lookup(host)
    hostname = options.get("hostname") or host
    try:
        parse_robot_host(hostname)
    except ValueError as exc:
        raise RiserError(f"ssh config HostName for {host} is not valid: {exc}") from exc

    if identity_file:
        chosen = identity_file
    else:
        configured = options.get("identityfile")
        chosen = configured[0] if configured else DEFAULT_IDENTITY
    identity = Path(chosen).expanduser().as_posix()
    return SshTarget(
        hostname=hostname,
        port=port,
        user=user,
        identity_file=identity,
        known_hosts_path=Path(known_hosts_path).expanduser().as_posix(),
        host_label=host_label_for(hostname, port),
    )


def private_key_problem(path: str | os.PathLike) -> str | None:
    """Return a human-readable problem with the private key file, or None if usable."""
    posix = Path(path).expanduser().as_posix()
    if posix.startswith("/mnt/"):
        return (
            "The SSH key is on a Windows drive (/mnt/...). Keep it under the Linux home "
            "so its permissions can be private."
        )
    p = Path(path).expanduser()
    if not p.is_file():
        return f"SSH key file not found: {posix}"
    if os.name == "posix":
        mode = p.stat().st_mode & 0o777
        if mode & 0o077:
            return (
                f"SSH key {posix} is readable by other users (mode {mode:03o}). "
                "Run chmod 600 on it."
            )
    return None
