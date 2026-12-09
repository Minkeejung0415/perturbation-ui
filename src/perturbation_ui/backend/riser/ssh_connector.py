"""Production SSH connector (paramiko): pinned key-only connect and one-time key install.

Qt-free. paramiko is imported lazily. Exceptions are re-raised ``from None`` with fixed
messages so that credentials can never leak through chained exceptions.
"""

from __future__ import annotations

import os
import posixpath
import re
import shlex
import socket
import stat as stat_mod
import time
from pathlib import Path

from .connection_ports import (
    HostKeyInfo,
    HostKeyMismatch,
    HostKeyUnknown,
    HostUnreachable,
    KeyAuthRejected,
    KeyInstallFailed,
    PasswordRejected,
    RemoteCommandFailed,
    RemoteResult,
    SshTarget,
    TrustDecision,
)
from .ports import RiserError
from .ssh_target import private_key_problem
from .ssh_trust import KEY_TYPE, KnownHostsTrustStore, probe_host_key

PUBLIC_LINE_RE = re.compile(r"^ssh-ed25519 [A-Za-z0-9+/=]+( [A-Za-z0-9_.@-]+)?$")
_PASSPHRASE_MSG = (
    "Passphrase-protected keys are not supported; use a dedicated key without passphrase"
)

_INSTALL_SCRIPT = """\
umask 077
mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh" || exit 1
touch "$HOME/.ssh/authorized_keys" && chmod 600 "$HOME/.ssh/authorized_keys" || exit 1
key={key}
grep -qxF -- "$key" "$HOME/.ssh/authorized_keys" || {{
  [ -z "$(tail -c1 "$HOME/.ssh/authorized_keys")" ] || echo >> "$HOME/.ssh/authorized_keys"
  printf '%s\\n' "$key" >> "$HOME/.ssh/authorized_keys"
}}
"""


def _comment() -> str:
    host = re.sub(r"[^A-Za-z0-9_.-]", "-", socket.gethostname() or "host") or "host"
    return f"expmaster@{host}"


def _load_pkey(path: Path):
    import paramiko

    try:
        return paramiko.Ed25519Key.from_private_key_file(str(path))
    except paramiko.PasswordRequiredException:
        raise RiserError(_PASSPHRASE_MSG) from None
    except (paramiko.SSHException, ValueError, OSError):
        pass
    try:
        return paramiko.PKey.from_path(str(path))  # type: ignore[attr-defined]
    except paramiko.PasswordRequiredException:
        raise RiserError(_PASSPHRASE_MSG) from None
    except Exception:
        raise KeyAuthRejected(f"SSH key {path.as_posix()} could not be read") from None


def ensure_client_key(path: str | os.PathLike) -> str:
    """Reuse the key at `path` or generate an ed25519 one; return the public line."""
    p = Path(path).expanduser()
    pub_path = p.with_name(p.name + ".pub")
    if not p.exists():
        posix = p.as_posix()
        if posix.startswith("/mnt/"):
            raise KeyAuthRejected(private_key_problem(p) or "SSH key path is not usable")
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        p.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(p.parent, os.stat(p.parent).st_mode & 0o777 & ~0o022)
        private = Ed25519PrivateKey.generate()
        pem = private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        )
        try:
            fd = os.open(
                p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600
            )
        except FileExistsError:
            fd = None
        if fd is not None:
            try:
                os.write(fd, pem)
            finally:
                os.close(fd)
            pkey = _load_pkey(p)
            line = f"{pkey.get_name()} {pkey.get_base64()} {_comment()}"
            pub_path.write_text(line + "\n", encoding="ascii")
            return line
    problem = private_key_problem(p)
    if problem:
        raise KeyAuthRejected(problem)
    pkey = _load_pkey(p)
    if pub_path.is_file():
        existing = pub_path.read_text(encoding="ascii", errors="replace").strip()
        if existing.split(" ")[:2] == [pkey.get_name(), pkey.get_base64()]:
            return existing
    return f"{pkey.get_name()} {pkey.get_base64()}"


def _run_bash_s(transport, script: str, timeout_s: float) -> RemoteResult:
    """Run `script` on stdin of the fixed command ``bash -s``."""
    channel = None
    try:
        channel = transport.open_session(timeout=timeout_s)
        channel.exec_command("bash -s")
        channel.sendall(script.encode("utf-8"))
        channel.shutdown_write()
        out = bytearray()
        err = bytearray()
        deadline = time.monotonic() + timeout_s

        def drain() -> None:
            while channel.recv_ready():
                out.extend(channel.recv(65536))
            while channel.recv_stderr_ready():
                err.extend(channel.recv_stderr(65536))

        while not channel.exit_status_ready():
            drain()
            if channel.closed and not channel.exit_status_ready():
                break
            if time.monotonic() > deadline:
                raise RemoteCommandFailed("The remote command timed out")
            channel.status_event.wait(0.05)
        drain()
        if not channel.exit_status_ready():
            raise HostUnreachable("The connection to the robot computer was lost")
        status = channel.recv_exit_status()
        drain()
        return RemoteResult(
            status, out.decode("utf-8", errors="replace"), err.decode("utf-8", errors="replace")
        )
    except RiserError:
        raise
    except Exception:
        raise HostUnreachable("The connection to the robot computer was lost") from None
    finally:
        if channel is not None:
            try:
                channel.close()
            except Exception:
                pass


class ParamikoRemoteHost:
    def __init__(self, client):
        self._client = client
        self._closed = False

    def _transport(self):
        return self._client.get_transport() if self._client is not None else None

    def run(self, script: str, *, timeout_s: float) -> RemoteResult:
        transport = self._transport()
        if self._closed or transport is None or not transport.is_active():
            raise HostUnreachable("The connection to the robot computer is closed")
        return _run_bash_s(transport, script, timeout_s)

    def ensure_private_dir(self, path: str) -> None:
        transport = self._transport()
        if self._closed or transport is None or not transport.is_active():
            raise HostUnreachable("The connection to the robot computer is closed")
        import paramiko

        sftp = None
        try:
            sftp = paramiko.SFTPClient.from_transport(transport)
            if not path.startswith("/"):
                path = posixpath.join(sftp.normalize("."), path)
            path = posixpath.normpath(path)
            current = "/"
            for part in [p for p in path.split("/") if p]:
                current = posixpath.join(current, part)
                try:
                    attrs = sftp.stat(current)
                    if not stat_mod.S_ISDIR(attrs.st_mode or 0):
                        raise RemoteCommandFailed(f"{current} exists and is not a directory")
                except FileNotFoundError:
                    sftp.mkdir(current, 0o700)
                    sftp.chmod(current, 0o700)
            sftp.chmod(path, 0o700)
        except RiserError:
            raise
        except (OSError, EOFError, paramiko.SSHException):
            raise RemoteCommandFailed("Could not create the private folder on the robot") from None
        finally:
            if sftp is not None:
                try:
                    sftp.close()
                except Exception:
                    pass

    def is_active(self) -> bool:
        transport = self._transport()
        if self._closed or transport is None or not transport.is_active():
            return False
        try:
            transport.send_ignore()
        except Exception:
            return False
        return transport.is_active()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._client.close()
        except Exception:
            pass


class ParamikoSshConnector:
    def __init__(self, *, client_factory=None, transport_factory=None):
        self._client_factory = client_factory
        self._transport_factory = transport_factory

    def probe(self, target: SshTarget, timeout_s: float) -> HostKeyInfo:
        return probe_host_key(target, timeout_s, transport_factory=self._transport_factory)

    def client_public_line(self, target: SshTarget) -> str:
        return ensure_client_key(target.identity_file)

    def connect(self, target: SshTarget, timeout_s: float) -> ParamikoRemoteHost:
        import paramiko

        problem = private_key_problem(target.identity_file)
        if problem:
            raise KeyAuthRejected(problem)
        pkey = _load_pkey(Path(target.identity_file).expanduser())
        client = (self._client_factory or paramiko.SSHClient)()
        try:
            known_hosts = Path(target.known_hosts_path).expanduser()
            if known_hosts.is_file():
                client.load_host_keys(str(known_hosts))
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
            client.connect(
                target.hostname,
                port=target.port,
                username=target.user,
                pkey=pkey,
                allow_agent=False,
                look_for_keys=False,
                timeout=timeout_s,
                banner_timeout=timeout_s,
                auth_timeout=timeout_s,
            )
            transport = client.get_transport()
            transport.set_keepalive(15)
        except paramiko.BadHostKeyException:
            self._discard(client)
            raise HostKeyMismatch(
                "The robot computer's host key differs from the pinned one. Refusing to connect."
            ) from None
        except paramiko.AuthenticationException:
            self._discard(client)
            raise KeyAuthRejected(
                "The robot computer did not accept this laptop's key"
            ) from None
        except paramiko.SSHException as exc:
            self._discard(client)
            if "known_hosts" in str(exc):
                raise HostKeyUnknown(
                    "The robot computer's host key is not pinned yet"
                ) from None
            raise HostUnreachable("Could not complete the SSH handshake") from None
        except (OSError, EOFError):
            self._discard(client)
            raise HostUnreachable(
                f"Could not reach {target.hostname} on port {target.port}"
            ) from None
        return ParamikoRemoteHost(client)

    @staticmethod
    def _discard(client) -> None:
        try:
            client.close()
        except Exception:
            pass

    def install_key(self, target: SshTarget, password: str, timeout_s: float) -> None:
        import paramiko

        try:
            public_line = ensure_client_key(target.identity_file)
            if not PUBLIC_LINE_RE.fullmatch(public_line):
                raise KeyInstallFailed("The laptop's public key has an unexpected format")
            script = _INSTALL_SCRIPT.format(key=shlex.quote(public_line))
            transport = None
            try:
                if self._transport_factory is not None:
                    transport = self._transport_factory(target, timeout_s)
                else:
                    sock = socket.create_connection(
                        (target.hostname, target.port), timeout=timeout_s
                    )
                    transport = paramiko.Transport(sock)
                transport.get_security_options().key_types = (KEY_TYPE,)
                transport.start_client(timeout=timeout_s)
                key = transport.get_remote_server_key()
                if key.get_name() != KEY_TYPE:
                    raise HostKeyUnknown("The robot computer offers no ed25519 host key")
                info = HostKeyInfo(
                    host_label=target.host_label,
                    key_type=key.get_name(),
                    fingerprint=key.fingerprint,
                    public_line=f"{key.get_name()} {key.get_base64()}",
                )
                decision = KnownHostsTrustStore(target.known_hosts_path).check(info)
                if decision is TrustDecision.UNKNOWN:
                    raise HostKeyUnknown("The robot computer's host key is not pinned yet")
                if decision is TrustDecision.MISMATCH:
                    raise HostKeyMismatch(
                        "The robot computer's host key differs from the pinned one. "
                        "Password not sent."
                    )
                try:
                    transport.auth_password(target.user, password)
                except paramiko.AuthenticationException:
                    raise PasswordRejected("The robot computer rejected the password") from None
                result = _run_bash_s(transport, script, timeout_s)
                if result.exit_status != 0:
                    raise KeyInstallFailed("Installing the key on the robot computer failed")
            finally:
                password = None  # noqa: F841 - drop the reference
                if transport is not None:
                    try:
                        transport.close()
                    except Exception:
                        pass
        except RiserError:
            raise
        except paramiko.SSHException:
            raise HostUnreachable("Could not complete the SSH handshake") from None
        except (OSError, EOFError):
            raise HostUnreachable(
                f"Could not reach {target.hostname} on port {target.port}"
            ) from None
        # Only a fresh key-only connection proves the key works.
        host = self.connect(target, timeout_s)
        host.close()
