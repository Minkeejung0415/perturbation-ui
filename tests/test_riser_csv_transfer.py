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
    with pytest.raises(RiserError, match="EXPMASTER_RISER_ROBOT_HOST"):
        UnconfiguredFileTransfer().upload("x", "/tmp", "x.csv", 1)
