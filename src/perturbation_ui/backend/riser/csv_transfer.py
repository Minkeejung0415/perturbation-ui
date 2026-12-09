"""Send prepared CSV files with a verified SSH host key and atomic rename."""

from contextlib import suppress
import math
import os
from pathlib import Path
import posixpath
import re
from uuid import uuid4

from .ports import RiserError
from .settings import parse_remote_dir, parse_robot_host


class SftpFileTransfer:
    def __init__(
        self, host_alias, *, ssh_config_path="~/.ssh/config",
        known_hosts_path="~/.ssh/known_hosts", client_factory=None,
        user=None, port=None, identity_file=None,
    ):
        try:
            self.host_alias = parse_robot_host(host_alias)
        except ValueError as exc:
            raise RiserError(str(exc)) from exc
        self.ssh_config_path = Path(ssh_config_path).expanduser()
        self.known_hosts_path = Path(known_hosts_path).expanduser()
        self.client_factory = client_factory
        try:
            if user is not None and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,31}", user):
                raise ValueError("SSH user is not valid")
            if port is not None and (
                isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535
            ):
                raise ValueError("SSH port must be 1..65535")
            if identity_file is not None:
                expanded = Path(identity_file).expanduser().as_posix()
                if not expanded.startswith("/") or expanded.startswith("/mnt/"):
                    raise ValueError(
                        "SSH key must be an absolute path under the Linux home, not /mnt/..."
                    )
        except ValueError as exc:
            raise RiserError(f"Cannot configure CSV upload to {self.host_alias}: {exc}") from exc
        self.user = user
        self.port = port
        self.identity_file = identity_file

    def upload(self, local_path, remote_dir, remote_name, timeout_s):
        try:
            parse_remote_dir(remote_dir)
            if not re.fullmatch(r"[A-Za-z0-9_.-]+\.csv", remote_name):
                raise ValueError("Remote file name must be a plain CSV name")
            if not math.isfinite(timeout_s) or timeout_s <= 0:
                raise ValueError("SFTP timeout must be finite and positive")
            size = os.path.getsize(local_path)
            if not os.path.isfile(local_path):
                raise ValueError("Local CSV must be a regular file")
        except (OSError, ValueError) as exc:
            raise RiserError(f"Cannot prepare CSV upload to {self.host_alias}: {exc}") from exc

        import paramiko

        client = None
        try:
            options = {}
            if self.ssh_config_path.is_file():
                with self.ssh_config_path.open(encoding="utf-8") as config:
                    parsed = paramiko.SSHConfig()
                    parsed.parse(config)
                options = parsed.lookup(self.host_alias)
            client = (self.client_factory or paramiko.SSHClient)()
            client.load_system_host_keys()
            if self.known_hosts_path.is_file():
                client.load_host_keys(str(self.known_hosts_path))
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
            if self.identity_file is not None:
                key_filename = Path(self.identity_file).expanduser().as_posix()
                allow_agent = look_for_keys = False
            else:
                key_filename = options.get("identityfile")
                allow_agent = look_for_keys = True
            client.connect(
                hostname=options.get("hostname", self.host_alias),
                username=self.user if self.user is not None else options.get("user"),
                port=self.port if self.port is not None else int(options.get("port", 22)),
                key_filename=key_filename, allow_agent=allow_agent, look_for_keys=look_for_keys,
                timeout=timeout_s, banner_timeout=timeout_s, auth_timeout=timeout_s,
            )
            target = posixpath.join(remote_dir, remote_name)
            pending = f"{target}.{uuid4().hex}.part"
            with client.open_sftp() as sftp:
                sftp.get_channel().settimeout(timeout_s)
                try:
                    sftp.put(local_path, pending)
                    if sftp.stat(pending).st_size != size:
                        raise RiserError(f"uploaded CSV size mismatch on {self.host_alias}")
                    sftp.posix_rename(pending, target)
                except (OSError, paramiko.SSHException, RiserError):
                    with suppress(OSError, paramiko.SSHException):
                        sftp.remove(pending)
                    raise
            return target
        except paramiko.AuthenticationException as exc:
            raise RiserError(f"key-based SSH login to {self.host_alias} failed") from exc
        except paramiko.BadHostKeyException as exc:
            raise RiserError(f"host key for {self.host_alias} does not match the pinned key") from exc
        except paramiko.SSHException as exc:
            if "not found in known_hosts" in str(exc):
                raise RiserError(
                    f"host key for {self.host_alias} is not pinned; run `ssh {self.host_alias}` once to verify and pin it"
                ) from exc
            raise RiserError(f"SSH upload to {self.host_alias} failed") from exc
        except (OSError, ValueError) as exc:
            raise RiserError(f"CSV upload to {self.host_alias} failed") from exc
        finally:
            if client is not None:
                client.close()


class UnconfiguredFileTransfer:
    def upload(self, local_path, remote_dir, remote_name, timeout_s):
        raise RiserError(
            "Robot CSV transfer is not configured. "
            "Connect to the robot in the Robot connection panel first."
        )
