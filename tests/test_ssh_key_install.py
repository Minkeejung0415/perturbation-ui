from __future__ import annotations

import logging
import os
import socket
import sys
import time

import pytest

from perturbation_ui.backend.riser.connection_ports import (
    HostKeyInfo,
    HostKeyMismatch,
    HostKeyUnknown,
    HostUnreachable,
    KeyAuthRejected,
    KeyInstallFailed,
    PasswordRejected,
    RiserError,
)
from perturbation_ui.backend.riser.ssh_connector import (
    ParamikoSshConnector,
    ensure_client_key,
)
from perturbation_ui.backend.riser.ssh_target import resolve_ssh_target
from perturbation_ui.backend.riser.ssh_trust import KnownHostsTrustStore
from tests.support.ssh_standin import StandInSshServer, generate_ed25519_key, public_line

posix_only = pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="stand-in exec")

SENTINEL = "S3ntinel-pw-do-not-leak"


@pytest.fixture
def standin(tmp_path):
    with StandInSshServer(tmp_path / "home", password=SENTINEL) as server:
        yield server


def _target(server, tmp_path):
    return resolve_ssh_target(
        "127.0.0.1",
        "smplab",
        server.port,
        str(tmp_path / "keys" / "id"),
        ssh_config_path=tmp_path / "nocfg",
        known_hosts_path=tmp_path / "kh" / "known_hosts",
    )


def _pin(server, target):
    key = server.host_key
    KnownHostsTrustStore(target.known_hosts_path).pin(
        HostKeyInfo(target.host_label, key.get_name(), key.fingerprint, public_line(key))
    )


def _authorize(server, line):
    ssh = server.home / ".ssh"
    ssh.mkdir(parents=True, exist_ok=True)
    (ssh / "authorized_keys").write_text(line + "\n", encoding="utf-8")


def _ready(server, tmp_path):
    target = _target(server, tmp_path)
    _pin(server, target)
    line = ensure_client_key(target.identity_file)
    _authorize(server, line)
    return target, line


# -- ensure_client_key --------------------------------------------------------
@posix_only
def test_generates_0600_then_reuses(tmp_path):
    path = tmp_path / "k" / "id"
    first = ensure_client_key(path)
    assert first.startswith("ssh-ed25519 ")
    assert (path.stat().st_mode & 0o777) == 0o600
    assert path.with_name("id.pub").is_file()
    assert ensure_client_key(path) == first


@posix_only
def test_loose_permissions_refused(tmp_path):
    path = tmp_path / "id"
    ensure_client_key(path)
    path.chmod(0o644)
    with pytest.raises(KeyAuthRejected) as exc:
        ensure_client_key(path)
    assert "chmod 600" in str(exc.value)


def test_passphrase_key_refused(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    pem = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.OpenSSH,
        serialization.BestAvailableEncryption(b"secret"),
    )
    path = tmp_path / "id"
    path.write_bytes(pem)
    if os.name == "posix":
        path.chmod(0o600)
    with pytest.raises(RiserError, match="Passphrase-protected keys are not supported"):
        ensure_client_key(path)


# -- connect ------------------------------------------------------------------
def test_connect_key_only(standin, tmp_path):
    target, _ = _ready(standin, tmp_path)
    host = ParamikoSshConnector().connect(target, 5)
    try:
        assert host.is_active()
    finally:
        host.close()
        host.close()  # idempotent
    assert standin.auth_log and all(entry[0] == "publickey" for entry in standin.auth_log)


def test_connect_key_not_authorized(standin, tmp_path):
    target = _target(standin, tmp_path)
    _pin(standin, target)
    ensure_client_key(target.identity_file)
    with pytest.raises(KeyAuthRejected):
        ParamikoSshConnector().connect(target, 5)


def test_connect_unpinned(standin, tmp_path):
    target = _target(standin, tmp_path)
    ensure_client_key(target.identity_file)
    with pytest.raises(HostKeyUnknown):
        ParamikoSshConnector().connect(target, 5)


def test_connect_mismatched_pin(standin, tmp_path):
    target = _target(standin, tmp_path)
    other = generate_ed25519_key()
    KnownHostsTrustStore(target.known_hosts_path).pin(
        HostKeyInfo(target.host_label, other.get_name(), other.fingerprint, public_line(other))
    )
    ensure_client_key(target.identity_file)
    with pytest.raises(HostKeyMismatch):
        ParamikoSshConnector().connect(target, 5)


def test_connect_closed_port(tmp_path):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    target = resolve_ssh_target(
        "127.0.0.1", "smplab", port, str(tmp_path / "id"),
        ssh_config_path=tmp_path / "nocfg", known_hosts_path=tmp_path / "kh",
    )
    ensure_client_key(target.identity_file)
    with pytest.raises(HostUnreachable):
        ParamikoSshConnector().connect(target, 2)


@linux_only
def test_run_uses_bash_s_on_stdin(standin, tmp_path):
    target, _ = _ready(standin, tmp_path)
    host = ParamikoSshConnector().connect(target, 5)
    try:
        result = host.run("echo hi; exit 3", timeout_s=5)
    finally:
        host.close()
    assert (result.exit_status, result.stdout) == (3, "hi\n")
    assert standin.exec_log == ["bash -s"]


@linux_only
def test_ensure_private_dir(standin, tmp_path):
    target, _ = _ready(standin, tmp_path)
    host = ParamikoSshConnector().connect(target, 5)
    leaf = standin.home / "expmaster-csv" / "sub"
    try:
        host.ensure_private_dir(str(leaf))
        host.ensure_private_dir(str(leaf))  # existing is fine
    finally:
        host.close()
    assert leaf.is_dir()
    assert (leaf.stat().st_mode & 0o777) == 0o700


def test_is_active_false_after_drop(standin, tmp_path):
    target, _ = _ready(standin, tmp_path)
    host = ParamikoSshConnector().connect(target, 5)
    try:
        assert host.is_active()
        standin.drop_connections()
        deadline = time.monotonic() + 3
        while host.is_active() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not host.is_active()
    finally:
        host.close()


# -- install_key --------------------------------------------------------------
@linux_only
def test_install_key_idempotent_and_modes(standin, tmp_path):
    target = _target(standin, tmp_path)
    _pin(standin, target)
    line = ParamikoSshConnector().client_public_line(target)
    ssh = standin.home / ".ssh"
    ssh.mkdir(parents=True)
    existing = b"ssh-ed25519 AAAAexisting other@box"  # no trailing newline
    (ssh / "authorized_keys").write_bytes(existing)

    connector = ParamikoSshConnector()
    connector.install_key(target, SENTINEL, 10)
    connector.install_key(target, SENTINEL, 10)

    data = (ssh / "authorized_keys").read_bytes()
    assert data.startswith(existing + b"\n")
    assert data.decode().splitlines().count(line) == 1
    assert len(data.decode().splitlines()) == 2
    assert (ssh.stat().st_mode & 0o777) == 0o700
    assert ((ssh / "authorized_keys").stat().st_mode & 0o777) == 0o600

    standin.auth_log.clear()
    host = connector.connect(target, 5)
    host.close()
    assert all(entry[0] == "publickey" for entry in standin.auth_log)


@linux_only
def test_install_wrong_password(standin, tmp_path):
    target = _target(standin, tmp_path)
    _pin(standin, target)
    with pytest.raises(PasswordRejected):
        ParamikoSshConnector().install_key(target, "nope", 10)
    assert not (standin.home / ".ssh" / "authorized_keys").exists()


@pytest.mark.parametrize("mode", ["unknown", "mismatch"])
def test_install_refuses_before_password(standin, tmp_path, mode):
    target = _target(standin, tmp_path)
    if mode == "mismatch":
        other = generate_ed25519_key()
        KnownHostsTrustStore(target.known_hosts_path).pin(
            HostKeyInfo(target.host_label, other.get_name(), other.fingerprint, public_line(other))
        )
        expected = HostKeyMismatch
    else:
        expected = HostKeyUnknown
    with pytest.raises(expected):
        ParamikoSshConnector().install_key(target, SENTINEL, 10)
    assert not [e for e in standin.auth_log if e[0] == "password"]


def test_bad_public_line_refused_before_network(tmp_path, monkeypatch):
    target = resolve_ssh_target(
        "127.0.0.1", "smplab", 1, str(tmp_path / "id"),
        ssh_config_path=tmp_path / "nocfg", known_hosts_path=tmp_path / "kh",
    )
    import perturbation_ui.backend.riser.ssh_connector as mod

    monkeypatch.setattr(mod, "ensure_client_key", lambda path: "ssh-ed25519 AAAA bad comment;rm")

    def boom(*a, **k):
        raise AssertionError("network used")

    monkeypatch.setattr(mod.socket, "create_connection", boom)
    with pytest.raises(KeyInstallFailed):
        ParamikoSshConnector().install_key(target, SENTINEL, 1)


@linux_only
def test_password_never_leaks(standin, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    target = _target(standin, tmp_path)
    _pin(standin, target)
    standin.password_enabled = True
    errors = []
    try:
        ParamikoSshConnector().install_key(target, SENTINEL + "x", 10)
    except Exception as exc:  # wrong password
        errors.append(exc)
    # also an unpinned failure
    target2 = resolve_ssh_target(
        "127.0.0.1", "smplab", standin.port, str(tmp_path / "keys" / "id"),
        ssh_config_path=tmp_path / "nocfg", known_hosts_path=tmp_path / "kh2" / "known_hosts",
    )
    try:
        ParamikoSshConnector().install_key(target2, SENTINEL, 10)
    except Exception as exc:
        errors.append(exc)
    assert errors
    for exc in errors:
        link = exc
        while link is not None:
            assert SENTINEL not in str(link) and SENTINEL not in repr(link)
            link = link.__cause__ or link.__context__
    assert SENTINEL not in caplog.text
