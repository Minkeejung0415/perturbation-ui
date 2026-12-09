"""In-process paramiko stand-in SSH server for tests (127.0.0.1 only, never shipped)."""

from __future__ import annotations

import base64
import io
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import paramiko


def generate_ed25519_key() -> paramiko.Ed25519Key:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    pem = (
        Ed25519PrivateKey.generate()
        .private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        )
        .decode("ascii")
    )
    return paramiko.Ed25519Key.from_private_key(io.StringIO(pem))


def write_private_key(key: paramiko.Ed25519Key, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    key.write_private_key_file(str(path))
    if os.name == "posix":
        os.chmod(path, 0o600)


def public_line(key: paramiko.PKey) -> str:
    return f"{key.get_name()} {key.get_base64()}"


class _RootSftp(paramiko.SFTPServerInterface):
    """Maps absolute SFTP paths straight onto the local filesystem."""

    def __init__(self, server, *args, **kwargs):
        super().__init__(server, *args, **kwargs)

    @staticmethod
    def _p(path):
        return os.path.abspath(path)

    def list_folder(self, path):
        try:
            out = []
            for name in os.listdir(self._p(path)):
                attr = paramiko.SFTPAttributes.from_stat(
                    os.lstat(os.path.join(self._p(path), name)), name
                )
                out.append(attr)
            return out
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)

    def stat(self, path):
        try:
            return paramiko.SFTPAttributes.from_stat(os.stat(self._p(path)))
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)

    def lstat(self, path):
        try:
            return paramiko.SFTPAttributes.from_stat(os.lstat(self._p(path)))
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)

    def open(self, path, flags, attr):
        try:
            binary_flag = getattr(os, "O_BINARY", 0)
            mode = getattr(attr, "st_mode", None)
            fd = os.open(self._p(path), flags | binary_flag, mode if mode else 0o666)
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)
        if flags & os.O_WRONLY:
            fmode = "ab" if flags & os.O_APPEND else "wb"
        elif flags & os.O_RDWR:
            fmode = "a+b" if flags & os.O_APPEND else "r+b"
        else:
            fmode = "rb"
        try:
            f = os.fdopen(fd, fmode)
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)
        handle = paramiko.SFTPHandle(flags)
        handle.filename = self._p(path)
        handle.readfile = f
        handle.writefile = f
        return handle

    def remove(self, path):
        try:
            os.remove(self._p(path))
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK

    def rename(self, oldpath, newpath):
        try:
            if os.path.exists(self._p(newpath)):
                return paramiko.SFTP_FAILURE
            os.rename(self._p(oldpath), self._p(newpath))
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK

    def posix_rename(self, oldpath, newpath):
        try:
            os.replace(self._p(oldpath), self._p(newpath))
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK

    def mkdir(self, path, attr):
        try:
            os.mkdir(self._p(path))
            mode = getattr(attr, "st_mode", None)
            if mode:
                os.chmod(self._p(path), mode)
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK

    def rmdir(self, path):
        try:
            os.rmdir(self._p(path))
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK

    def chattr(self, path, attr):
        try:
            if getattr(attr, "st_mode", None) is not None:
                os.chmod(self._p(path), attr.st_mode)
        except OSError as exc:
            return paramiko.SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK


class _Interface(paramiko.ServerInterface):
    def __init__(self, owner: StandInSshServer):
        self.owner = owner

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def get_allowed_auths(self, username):
        return "publickey,password" if self.owner.password_enabled else "publickey"

    def check_auth_password(self, username, password):
        ok = (
            self.owner.password_enabled
            and username == self.owner.user
            and password == self.owner.password
        )
        self.owner.auth_log.append(("password", username, ok))
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        ok = False
        if username == self.owner.user:
            auth_file = self.owner.home / ".ssh" / "authorized_keys"
            try:
                text = auth_file.read_text(encoding="utf-8")
            except OSError:
                text = ""
            b64 = key.get_base64()
            for line in text.splitlines():
                parts = line.split()
                if b64 in parts[:3] and key.get_name() in parts[:2]:
                    ok = True
                    break
        self.owner.auth_log.append(("publickey", username, ok))
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_channel_exec_request(self, channel, command):
        if not sys.platform.startswith("linux"):
            channel.send_stderr(b"exec is only supported by the stand-in on Linux\n")
            return False
        cmd = command.decode("utf-8") if isinstance(command, bytes) else command
        ready = threading.Event()
        threading.Thread(
            target=self.owner._run_exec, args=(channel, cmd, ready), daemon=True
        ).start()
        # The reply is sent by paramiko after we return True; the worker waits for it.
        threading.Timer(0.05, ready.set).start()
        return True


class StandInSshServer:
    def __init__(
        self,
        home,
        user: str = "smplab",
        password: str = "pw",
        *,
        host_key: paramiko.PKey | None = None,
        port: int = 0,
        env_path: str | None = None,
        exec_timeout_s: float = 30.0,
    ):
        self.home = Path(home)
        self.user = user
        self.password = password
        self.password_enabled = True
        self.host_key = host_key or generate_ed25519_key()
        self.requested_port = port
        self.port = port
        self.env_path = env_path if env_path is not None else os.environ.get("PATH", "")
        self.exec_timeout_s = exec_timeout_s
        self.auth_log: list[tuple[str, str, bool]] = []
        self.exec_log: list[str] = []
        self._sock: socket.socket | None = None
        self._transports: list[paramiko.Transport] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.host_key_pub_path = self.home.parent / f"{self.home.name}_host_key.pub"

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> StandInSshServer:
        self.home.mkdir(parents=True, exist_ok=True)
        self.host_key_pub_path.write_text(public_line(self.host_key) + "\n", encoding="ascii")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", self.requested_port))
        sock.listen(16)
        sock.settimeout(0.2)
        self.port = sock.getsockname()[1]
        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self.drop_connections()
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def drop_connections(self) -> None:
        with self._lock:
            transports, self._transports = self._transports, []
        for transport in transports:
            try:
                transport.close()
            except Exception:
                pass

    def __enter__(self) -> StandInSshServer:
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    # -- internals ---------------------------------------------------------
    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            sock = self._sock
            if sock is None:
                return
            try:
                conn, _ = sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            conn.settimeout(None)
            try:
                transport = paramiko.Transport(conn)
                transport.add_server_key(self.host_key)
                transport.set_subsystem_handler("sftp", paramiko.SFTPServer, _RootSftp)
                with self._lock:
                    self._transports.append(transport)
                transport.start_server(server=_Interface(self))
            except Exception:
                try:
                    conn.close()
                except OSError:
                    pass

    def _run_exec(self, channel: paramiko.Channel, command: str, ready: threading.Event) -> None:
        ready.wait(2)
        try:
            self.exec_log.append(command)
            if command.strip() == "bash -s":
                chunks = []
                while True:
                    data = channel.recv(65536)
                    if not data:
                        break
                    chunks.append(data)
                argv = ["bash", "-s"]
                stdin = b"".join(chunks)
            else:
                argv = ["bash", "-c", command]
                stdin = b""
            env = {"HOME": str(self.home), "PATH": self.env_path}
            try:
                proc = subprocess.run(
                    argv,
                    input=stdin,
                    env=env,
                    cwd=str(self.home),
                    capture_output=True,
                    timeout=self.exec_timeout_s,
                )
                out, err, status = proc.stdout, proc.stderr, proc.returncode
            except subprocess.TimeoutExpired:
                out, err, status = b"", b"stand-in exec timeout\n", 124
            if out:
                channel.sendall(out)
            if err:
                channel.sendall_stderr(err)
            time.sleep(0.02)
            channel.send_exit_status(status)
        except Exception:
            pass
        finally:
            try:
                channel.close()
            except Exception:
                pass
