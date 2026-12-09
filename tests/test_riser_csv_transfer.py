from types import SimpleNamespace
from unittest.mock import MagicMock

import paramiko
import pytest

from perturbation_ui.backend.riser.csv_transfer import SftpFileTransfer, UnconfiguredFileTransfer
from perturbation_ui.backend.riser.ports import RiserError


@pytest.fixture
def transfer(tmp_path):
    source = tmp_path / "trial.csv"
    source.write_bytes(b"1,2\n")
    ssh = MagicMock()
    sftp = ssh.open_sftp.return_value.__enter__.return_value
    sftp.stat.return_value = SimpleNamespace(st_size=4)
    config = tmp_path / "config"
    config.write_text("Host robot\n  HostName riser.local\n  User researcher\n  Port 2200\n")
    client = SftpFileTransfer("robot", ssh_config_path=str(config), client_factory=lambda: ssh)
    return source, ssh, sftp, client


def test_atomic_upload(transfer):
    source, ssh, sftp, client = transfer
    target = client.upload(str(source), "/data/csv", "trial.csv", 1)
    assert target == "/data/csv/trial.csv"
    assert ssh.connect.call_args.kwargs["hostname"] == "riser.local"
    assert ssh.connect.call_args.kwargs["port"] == 2200
    assert isinstance(ssh.set_missing_host_key_policy.call_args.args[0], paramiko.RejectPolicy)
    pending = sftp.put.call_args.args[1]
    assert pending.endswith(".part")
    sftp.posix_rename.assert_called_once_with(pending, target)
    ssh.close.assert_called_once()


def test_bad_size_cleanup(transfer):
    source, ssh, sftp, client = transfer
    sftp.stat.return_value.st_size = 3
    with pytest.raises(RiserError, match="size mismatch"):
        client.upload(str(source), "/data/csv", "trial.csv", 1)
    sftp.remove.assert_called_once_with(sftp.put.call_args.args[1])
    sftp.posix_rename.assert_not_called()
    ssh.close.assert_called_once()


@pytest.mark.parametrize("directory,name", [
    ("relative", "a.csv"), ("/tmp/../etc", "a.csv"), ("/tmp", "../a.csv"),
    ("/tmp", "a.txt"), ("/tmp", "a b.csv"),
])
def test_invalid_paths_rejected(transfer, directory, name):
    source, ssh, _, client = transfer
    with pytest.raises(RiserError):
        client.upload(str(source), directory, name, 1)
    ssh.connect.assert_not_called()


@pytest.mark.parametrize("fault,message", [
    (paramiko.AuthenticationException(), "key-based SSH login"),
    (paramiko.SSHException("not found in known_hosts"), "is not pinned"),
    (OSError(), "CSV upload"),
])
def test_connect_failures_close_client(transfer, fault, message):
    source, ssh, _, client = transfer
    ssh.connect.side_effect = fault
    with pytest.raises(RiserError, match=message):
        client.upload(str(source), "/tmp", "a.csv", 1)
    ssh.close.assert_called_once()


def test_unconfigured_transfer():
    with pytest.raises(RiserError, match="Connect to the robot in the Robot connection panel first"):
        UnconfiguredFileTransfer().upload("x", "/tmp", "x.csv", 1)


def _override_transfer(tmp_path, **kwargs):
    source = tmp_path / "trial.csv"
    source.write_bytes(b"1,2\n")
    ssh = MagicMock()
    sftp = ssh.open_sftp.return_value.__enter__.return_value
    sftp.stat.return_value = SimpleNamespace(st_size=4)
    config = tmp_path / "config"
    config.write_text("Host robot\n  HostName riser.local\n  User researcher\n  Port 2200\n")
    client = SftpFileTransfer(
        "robot", ssh_config_path=str(config), client_factory=lambda: ssh, **kwargs,
    )
    return source, ssh, client


def test_overrides_beat_ssh_config_and_force_key_only(tmp_path):
    source, ssh, client = _override_transfer(
        tmp_path, user="smplab", port=2222, identity_file="/home/u/.ssh/id_ed25519_riserms",
    )
    client.upload(str(source), "/data/csv", "trial.csv", 1)
    kwargs = ssh.connect.call_args.kwargs
    assert kwargs["username"] == "smplab"
    assert kwargs["port"] == 2222
    assert kwargs["key_filename"] == "/home/u/.ssh/id_ed25519_riserms"
    assert kwargs["allow_agent"] is False and kwargs["look_for_keys"] is False
    assert kwargs["hostname"] == "riser.local"
    assert isinstance(ssh.set_missing_host_key_policy.call_args.args[0], paramiko.RejectPolicy)
    ssh.close.assert_called_once()


def test_without_overrides_legacy_behaviour(transfer):
    source, ssh, _, client = transfer
    client.upload(str(source), "/data/csv", "trial.csv", 1)
    kwargs = ssh.connect.call_args.kwargs
    assert kwargs["username"] == "researcher"
    assert kwargs["allow_agent"] is True and kwargs["look_for_keys"] is True


def test_identity_file_under_mnt_rejected(tmp_path):
    with pytest.raises(RiserError, match="/mnt"):
        _override_transfer(tmp_path, identity_file="/mnt/c/Users/x/key")


@pytest.mark.parametrize("kwargs", [{"user": "bad user"}, {"port": 0}, {"port": 70000}])
def test_invalid_overrides_rejected(tmp_path, kwargs):
    with pytest.raises(RiserError):
        _override_transfer(tmp_path, **kwargs)


def test_close_called_on_connect_failure(tmp_path):
    source, ssh, client = _override_transfer(tmp_path, user="smplab")
    ssh.connect.side_effect = paramiko.AuthenticationException()
    with pytest.raises(RiserError):
        client.upload(str(source), "/data/csv", "trial.csv", 1)
    ssh.close.assert_called_once()
