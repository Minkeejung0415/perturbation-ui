from __future__ import annotations

import socket
import sys

import paramiko
import pytest

from tests.support.ssh_standin import (
    StandInSshServer,
    generate_ed25519_key,
    public_line,
)

linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="exec needs Linux")


@pytest.fixture
def standin(tmp_path):
    with StandInSshServer(tmp_path / "home", user="smplab", password="pw") as server:
        yield server


def _client(server, **kw):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    client.get_host_keys().add(
        f"[127.0.0.1]:{server.port}", server.host_key.get_name(), server.host_key
    )
    client.connect(
        "127.0.0.1",
        port=server.port,
        username=kw.pop("username", "smplab"),
        allow_agent=False,
        look_for_keys=False,
        timeout=5,
        **kw,
    )
    return client


def test_password_auth_and_log(standin):
    client = _client(standin, password="pw")
    client.close()
    with pytest.raises(paramiko.AuthenticationException):
        _client(standin, password="bad")
    assert ("password", "smplab", True) in standin.auth_log
    assert ("password", "smplab", False) in standin.auth_log


def test_password_disabled(standin):
    standin.password_enabled = False
    with pytest.raises(paramiko.AuthenticationException):
        _client(standin, password="pw")


def test_publickey_auth_follows_authorized_keys(standin):
    key = generate_ed25519_key()
    with pytest.raises(paramiko.AuthenticationException):
        _client(standin, pkey=key)
    ssh_dir = standin.home / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "authorized_keys").write_text(public_line(key) + " test\n", encoding="utf-8")
    _client(standin, pkey=key).close()
    assert ("publickey", "smplab", True) in standin.auth_log
    assert ("publickey", "smplab", False) in standin.auth_log


def test_host_key_pub_file(standin):
    text = standin.host_key_pub_path.read_text(encoding="ascii").strip()
    assert text == public_line(standin.host_key)
    assert text.startswith("ssh-ed25519 ")


@linux_only
def test_exec_round_trip(standin):
    client = _client(standin, password="pw")
    for _ in range(20):
        stdin, stdout, _stderr = client.exec_command("bash -s")
        stdin.write("echo $HOME; exit 3\n")
        stdin.channel.shutdown_write()
        out = stdout.read().decode()
        assert out.strip() == str(standin.home)
        assert stdout.channel.recv_exit_status() == 3
    client.close()


def test_sftp_put_and_posix_rename(standin):
    client = _client(standin, password="pw")
    sftp = client.open_sftp()
    target = standin.home / "up"
    sftp.mkdir(target.as_posix(), 0o700)
    tmp = (target / "a.part").as_posix()
    final = (target / "a.csv").as_posix()
    with sftp.open(tmp, "wb") as handle:
        handle.write(b"x,y\n1,2\n")
    sftp.posix_rename(tmp, final)
    assert sftp.stat(final).st_size == 8
    assert (target / "a.csv").read_bytes() == b"x,y\n1,2\n"
    sftp.chmod(final, 0o600)
    sftp.remove(final)
    assert not (target / "a.csv").exists()
    sftp.close()
    client.close()


def test_drop_connections(standin):
    client = _client(standin, password="pw")
    transport = client.get_transport()
    assert transport.is_active()
    standin.drop_connections()
    transport.join(2)
    assert not transport.is_active()
    client.close()


def test_restart_same_port_new_key(tmp_path):
    first = StandInSshServer(tmp_path / "h1").start()
    port = first.port
    old_key = first.host_key
    first.stop()
    new_key = generate_ed25519_key()
    second = StandInSshServer(tmp_path / "h2", host_key=new_key, port=port).start()
    try:
        assert second.port == port
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        transport = paramiko.Transport(sock)
        transport.start_client(timeout=5)
        seen = transport.get_remote_server_key()
        transport.close()
        assert seen.get_base64() == new_key.get_base64()
        assert seen.get_base64() != old_key.get_base64()
    finally:
        second.stop()
