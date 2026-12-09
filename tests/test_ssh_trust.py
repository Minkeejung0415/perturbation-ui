from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time

import paramiko
import pytest

from perturbation_ui.backend.riser.connection_ports import (
    HostKeyInfo,
    HostKeyMismatch,
    HostKeyUnknown,
    HostUnreachable,
    TrustDecision,
)
from perturbation_ui.backend.riser.ssh_target import (
    private_key_problem,
    resolve_ssh_target,
)
from perturbation_ui.backend.riser.ssh_trust import (
    KnownHostsTrustStore,
    probe_host_key,
    sha256_of,
)
from tests.support.ssh_standin import StandInSshServer, generate_ed25519_key, public_line

posix_only = pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")


@pytest.fixture
def standin(tmp_path):
    with StandInSshServer(tmp_path / "home") as server:
        yield server


def _target(server, tmp_path):
    return resolve_ssh_target(
        "127.0.0.1",
        "smplab",
        server.port,
        str(tmp_path / "id"),
        ssh_config_path=tmp_path / "nocfg",
        known_hosts_path=tmp_path / "kh" / "known_hosts",
    )


# -- resolve_ssh_target -------------------------------------------------------
def test_alias_resolves_to_hostname_and_config_identity(tmp_path):
    cfg = tmp_path / "config"
    cfg.write_text(
        "Host riserms\n HostName 10.34.191.186\n IdentityFile ~/.ssh/id_ed25519_riserms\n",
        encoding="utf-8",
    )
    t = resolve_ssh_target("riserms", "smplab", 22, None, ssh_config_path=cfg)
    assert t.hostname == "10.34.191.186"
    assert t.host_label == "10.34.191.186"
    assert t.identity_file.endswith("/.ssh/id_ed25519_riserms")
    assert "~" not in t.identity_file


def test_explicit_identity_wins_over_config(tmp_path):
    cfg = tmp_path / "config"
    cfg.write_text("Host riserms\n HostName 10.0.0.1\n IdentityFile ~/.ssh/other\n")
    t = resolve_ssh_target("riserms", "smplab", 22, "/home/x/key", ssh_config_path=cfg)
    assert t.identity_file == "/home/x/key"


def test_no_config_defaults(tmp_path):
    t = resolve_ssh_target("riserms", "smplab", 22, None, ssh_config_path=tmp_path / "none")
    assert t.hostname == "riserms"
    assert t.identity_file.endswith("/.ssh/id_ed25519_riserms")
    assert "~" not in t.identity_file


def test_nondefault_port_label(tmp_path):
    t = resolve_ssh_target("127.0.0.1", "smplab", 2222, None, ssh_config_path=tmp_path / "n")
    assert t.host_label == "[127.0.0.1]:2222"


@pytest.mark.parametrize("host,user,port", [("bad host", "smplab", 22), ("h", "Bad User", 22), ("h", "u", 0)])
def test_resolve_rejects_bad_input(tmp_path, host, user, port):
    from perturbation_ui.backend.riser.ports import RiserError

    with pytest.raises(RiserError):
        resolve_ssh_target(host, user, port, None, ssh_config_path=tmp_path / "n")


# -- private_key_problem ------------------------------------------------------
def test_private_key_problem_missing_and_mnt(tmp_path):
    assert "not found" in private_key_problem(tmp_path / "nokey")
    assert "/mnt/" in private_key_problem("/mnt/c/Users/x/id")


@posix_only
def test_private_key_problem_permissions(tmp_path):
    key = tmp_path / "id"
    key.write_text("x")
    os.chmod(key, 0o644)
    if str(key).startswith("/mnt/"):
        pytest.skip("tmp on drvfs")
    assert "chmod 600" in private_key_problem(key)
    os.chmod(key, 0o600)
    assert private_key_problem(key) is None


# -- probe --------------------------------------------------------------------
def test_probe_matches_ssh_keygen_and_sends_no_credentials(standin, tmp_path):
    info = probe_host_key(_target(standin, tmp_path), 5.0)
    assert info.key_type == "ssh-ed25519"
    assert info.public_line == public_line(standin.host_key)
    assert info.host_label == f"[127.0.0.1]:{standin.port}"
    assert standin.auth_log == []
    if shutil.which("ssh-keygen"):
        out = subprocess.run(
            ["ssh-keygen", "-lf", str(standin.host_key_pub_path)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        assert info.fingerprint == out[1]


def test_probe_closed_port_unreachable(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    t = resolve_ssh_target("127.0.0.1", "smplab", port, None, ssh_config_path=tmp_path / "n")
    start = time.monotonic()
    with pytest.raises(HostUnreachable):
        probe_host_key(t, 3.0)
    assert time.monotonic() - start < 6


def test_probe_no_ed25519_offered(tmp_path):
    rsa = paramiko.RSAKey.generate(2048)
    with StandInSshServer(tmp_path / "home", host_key=rsa) as server:
        with pytest.raises(HostKeyUnknown, match="no ed25519 host key"):
            probe_host_key(_target(server, tmp_path), 5.0)


# -- trust store --------------------------------------------------------------
def _info(label="10.0.0.1", key=None):
    key = key or generate_ed25519_key()
    return HostKeyInfo(label, "ssh-ed25519", key.fingerprint, public_line(key)), key


def test_unknown_when_missing_or_no_entry(tmp_path):
    info, _ = _info()
    store = KnownHostsTrustStore(tmp_path / "known_hosts")
    assert store.check(info) is TrustDecision.UNKNOWN
    (tmp_path / "known_hosts").write_text("# c\nother ssh-ed25519 " + public_line(_info()[1]).split()[1] + "\n")
    assert store.check(info) is TrustDecision.UNKNOWN


def test_hashed_entry_matches(tmp_path):
    info, key = _info()
    hk = paramiko.HostKeys()
    hk.add(info.host_label, "ssh-ed25519", key)
    entry = paramiko.HostKeys.hash_host(info.host_label)
    path = tmp_path / "known_hosts"
    path.write_text(f"{entry} {public_line(key)}\n")
    assert KnownHostsTrustStore(path).check(info) is TrustDecision.MATCH


def test_mismatch_any_entry_fail_closed(tmp_path):
    info, _ = _info()
    other = generate_ed25519_key()
    path = tmp_path / "known_hosts"
    path.write_text(f"{info.host_label} {public_line(other)}\n")
    assert KnownHostsTrustStore(path).check(info) is TrustDecision.MISMATCH
    before = sha256_of(path)
    with pytest.raises(HostKeyMismatch):
        KnownHostsTrustStore(path).pin(info)
    assert sha256_of(path) == before


def test_pin_creates_dir_and_file_with_one_line(tmp_path):
    info, _ = _info("[127.0.0.1]:2222")
    path = tmp_path / "newdir" / "known_hosts"
    store = KnownHostsTrustStore(path)
    store.pin(info)
    assert path.read_text() == f"{info.host_label} {info.public_line}\n"
    assert store.check(info) is TrustDecision.MATCH
    if os.name == "posix":
        assert (path.stat().st_mode & 0o777) == 0o600
        assert (path.parent.stat().st_mode & 0o777) == 0o700


def test_pin_appends_after_missing_newline_and_preserves_existing(tmp_path):
    info, _ = _info()
    path = tmp_path / "known_hosts"
    existing = b"# my comment\nfoo " + public_line(generate_ed25519_key()).encode()
    path.write_bytes(existing)
    KnownHostsTrustStore(path).pin(info)
    data = path.read_bytes()
    assert data.startswith(existing + b"\n")
    assert data == existing + b"\n" + f"{info.host_label} {info.public_line}\n".encode()
    assert KnownHostsTrustStore(path).check(info) is TrustDecision.MATCH


def test_pin_twice_does_not_duplicate(tmp_path):
    info, _ = _info()
    store = KnownHostsTrustStore(tmp_path / "known_hosts")
    store.pin(info)
    store.pin(info)
    assert (tmp_path / "known_hosts").read_text().count("\n") == 1


def test_end_to_end_probe_pin_then_changed_key_mismatch(tmp_path):
    with StandInSshServer(tmp_path / "h1") as first:
        port = first.port
        target = _target(first, tmp_path)
        store = KnownHostsTrustStore(target.known_hosts_path)
        info = probe_host_key(target, 5.0)
        assert store.check(info) is TrustDecision.UNKNOWN
        store.pin(info)
        assert store.check(probe_host_key(target, 5.0)) is TrustDecision.MATCH
    with StandInSshServer(tmp_path / "h2", host_key=generate_ed25519_key(), port=port) as second:
        assert second.port == port
        assert store.check(probe_host_key(target, 5.0)) is TrustDecision.MISMATCH
