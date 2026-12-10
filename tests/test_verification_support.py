import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from perturbation_ui.backend.riser.connection_ports import BringupSpec  # noqa: E402
from perturbation_ui.backend.riser.ports import RiserError  # noqa: E402
from perturbation_ui.backend.riser.settings import BackendKind  # noqa: E402
from verification import oracles  # noqa: E402
from verification.standin_recipe import StandInMockRecipe  # noqa: E402

linux = pytest.mark.skipif(sys.platform != "linux", reason="Linux only")


def test_recipe_argv():
    r = StandInMockRecipe()
    assert r.launch_argv(BringupSpec()) == [
        "ros2", "launch", "riser_bringup", "ethercat.launch.py", "drive_backend:=mock",
        "enabled_axes:=bottom,hip,torso", "commissioning_disabled:=1", "load_motion_inactive:=true"]
    assert "commissioning_disabled:=0" in r.launch_argv(BringupSpec(commissioning_disabled=False))
    assert r.session_kind == BackendKind.MOCK_BENCH and r.discovery_range == "LOCALHOST"
    with pytest.raises(RiserError):
        r.launch_argv(BringupSpec(commissioning_disabled="yes"))


def test_src_never_imports_harness():
    for p in (ROOT / "src" / "perturbation_ui").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        assert "import verification" not in text and "from verification" not in text


def test_known_hosts_and_sha(tmp_path):
    f = tmp_path / "kh"
    f.write_text("a\nb\n")
    n, digest = oracles.known_hosts_lines(f)
    assert n == 2 and digest == oracles.sha256_file(f)


def test_log_spawner_wait():
    assert oracles.log_has_spawner_wait("x Waiting for the spawner lock y")
    assert oracles.log_has_spawner_wait("Failed to acquire lock")
    assert not oracles.log_has_spawner_wait("all good")


def test_write_oracles(tmp_path):
    assert oracles.write_oracles(tmp_path, {"a": True, "b": True}) is True
    assert oracles.write_oracles(tmp_path, {"a": True, "b": False}) is False
    assert (tmp_path / "oracles.json").exists()


@linux
def test_spawner_lock_states(tmp_path):
    import fcntl
    assert oracles.spawner_lock_state(tmp_path) == "absent"
    lock = tmp_path / "locks" / "ros2-control-controller-spawner.lock"
    lock.parent.mkdir()
    lock.write_text("")
    assert oracles.spawner_lock_state(tmp_path) == "free"
    with open(lock, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        assert oracles.spawner_lock_state(tmp_path) == "held"


@linux
def test_process_env_and_ros_processes():
    env = oracles.process_env(os.getpid())
    assert "PATH" in env
    assert isinstance(oracles.ros_processes(), list)


@linux
def test_workdir_and_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    out = tmp_path / "out"
    work = oracles.make_workdir(out, "flowb", 1)
    assert oct(work.stat().st_mode & 0o777) == "0o700" and not str(work).startswith("/mnt/")
    assert (out / "workdir.txt").read_text().strip() == str(work)
    ssh = work / "home" / ".ssh"
    ssh.mkdir(parents=True, mode=0o700)
    (ssh / "authorized_keys").write_text("ssh-ed25519 AAAA comment\n")
    os.chmod(ssh / "authorized_keys", 0o600)
    (ssh / "id_ed25519").write_text("PRIVATE")
    (work / "known_hosts").write_text("h key\n")
    lines, dmode, fmode = oracles.authorized_keys_state(work / "home")
    assert (dmode, fmode) == ("0700", "0600") and len(lines) == 1
    ev = oracles.copy_evidence(work, out)
    assert (ev / "known_hosts").exists() and (ev / "modes.txt").exists()
    assert not any("PRIVATE" in p.read_text() or "AAAA" in p.read_text() for p in ev.iterdir())


@linux
def test_scripts_syntax_and_cap(tmp_path):
    for s in ("capture.sh", "run_loop.sh"):
        assert subprocess.run(["bash", "-n", str(ROOT / "verification" / s)]).returncode == 0
    flow = "99-x"
    for k in range(1, 6):
        (tmp_path / flow / f"attempt-{k}").mkdir(parents=True)
    r = subprocess.run(["bash", str(ROOT / "verification" / "run_loop.sh"), flow, "nope.py"],
                       env={**os.environ, "EXPMASTER_RECORDINGS_ROOT": str(tmp_path)},
                       capture_output=True, text=True)
    assert r.returncode == 9 and "attempt cap (5) reached" in (r.stdout + r.stderr)


@linux
@pytest.mark.parametrize("args, owned", [
    (["drive_backend:=mock"], True),
    (["drive_backend:=real"], False),
    ([], False),
])
def test_standin_cleanup_targets_only_owned_mock(tmp_path, monkeypatch, args, owned):
    from verification.flows import standin_common

    directory = tmp_path / ".local/state/expmaster-ui"
    directory.mkdir(parents=True)
    calls = []

    class Driver:
        def __init__(self, host):
            assert host.home == str(tmp_path)

        def stop(self):
            calls.append("stop")

    monkeypatch.setattr(standin_common, "SshBringupDriver", Driver)
    with subprocess.Popen(
        [sys.executable, "-u", "-c", "import time; print('ready'); time.sleep(30)", *args],
        stdout=subprocess.PIPE, env={**os.environ, "HOME": str(tmp_path)}, text=True,
    ) as child:
        try:
            assert child.stdout.readline().strip() == "ready"
            (directory / "bringup.pid").write_text(f"{child.pid} 0\n")
            standin_common.clean_failed_standin(tmp_path)
            assert calls == (["stop"] if owned else [])
        finally:
            child.terminate()
