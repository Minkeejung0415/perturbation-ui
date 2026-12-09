"""Host-key probe and append-only known_hosts trust store. Qt-free."""

from __future__ import annotations

import hashlib
import os
import socket
from pathlib import Path

from .connection_ports import (
    HostKeyInfo,
    HostKeyMismatch,
    HostKeyUnknown,
    HostUnreachable,
    SshTarget,
    TrustDecision,
)

KEY_TYPE = "ssh-ed25519"


def probe_host_key(target: SshTarget, timeout_s: float, *, transport_factory=None) -> HostKeyInfo:
    """Read the server's ed25519 host key without authenticating (no credentials sent)."""
    import paramiko

    transport = None
    try:
        if transport_factory is not None:
            transport = transport_factory(target, timeout_s)
        else:
            sock = socket.create_connection((target.hostname, target.port), timeout=timeout_s)
            transport = paramiko.Transport(sock)
        transport.get_security_options().key_types = (KEY_TYPE,)
        transport.start_client(timeout=timeout_s)
        key = transport.get_remote_server_key()
    except paramiko.SSHException as exc:
        if "key" in str(exc).lower() or "negotiat" in str(exc).lower():
            raise HostKeyUnknown("The robot computer offers no ed25519 host key") from exc
        raise HostUnreachable(f"Could not reach {target.hostname}: {exc}") from exc
    except (OSError, EOFError) as exc:  # socket.timeout is an OSError
        raise HostUnreachable(
            f"Could not reach {target.hostname} on port {target.port}: {exc}"
        ) from exc
    finally:
        if transport is not None:
            try:
                transport.close()
            except Exception:
                pass
    if key.get_name() != KEY_TYPE:
        raise HostKeyUnknown("The robot computer offers no ed25519 host key")
    return HostKeyInfo(
        host_label=target.host_label,
        key_type=key.get_name(),
        fingerprint=key.fingerprint,
        public_line=f"{key.get_name()} {key.get_base64()}",
    )


class KnownHostsTrustStore:
    def __init__(self, known_hosts_path: str | os.PathLike):
        self.path = Path(known_hosts_path).expanduser()

    def _entries(self, host_label: str) -> dict:
        import paramiko

        if not self.path.is_file():
            return {}
        try:
            keys = paramiko.HostKeys(str(self.path))
        except (OSError, paramiko.SSHException, paramiko.hostkeys.InvalidHostKey):
            # unreadable file with unknown content: fail closed
            raise HostKeyMismatch(f"{self.path} could not be read; refusing to trust")
        found = keys.lookup(host_label)
        return dict(found.items()) if found is not None else {}

    def check(self, info: HostKeyInfo) -> TrustDecision:
        entries = self._entries(info.host_label)
        if not entries:
            return TrustDecision.UNKNOWN
        _type, _, b64 = info.public_line.partition(" ")
        for name, key in entries.items():
            if name == info.key_type and key.get_base64() == b64:
                return TrustDecision.MATCH
        return TrustDecision.MISMATCH

    def pin(self, info: HostKeyInfo) -> None:
        decision = self.check(info)
        if decision is TrustDecision.MISMATCH:
            raise HostKeyMismatch(
                f"The host key for {info.host_label} differs from the one already pinned. "
                "Refusing to trust it."
            )
        if decision is TrustDecision.MATCH:
            return
        line = f"{info.host_label} {info.public_line}\n".encode("ascii")
        parent = self.path.parent
        if not parent.exists():
            parent.mkdir(parents=True, mode=0o700)
        prefix = b""
        if self.path.is_file() and self.path.stat().st_size > 0:
            with self.path.open("rb") as handle:
                handle.seek(-1, os.SEEK_END)
                if handle.read(1) != b"\n":
                    prefix = b"\n"
        fd = os.open(
            self.path,
            os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0),
            0o600,
        )
        try:
            os.write(fd, prefix + line)
        finally:
            os.close(fd)
        if self.check(info) is not TrustDecision.MATCH:
            raise HostKeyMismatch(f"Pinning {info.host_label} did not take effect")


def sha256_of(path: str | os.PathLike) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
