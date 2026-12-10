"""SshBringupDriver: pure tests (all platforms) and real-process lifecycle tests (Linux)."""

from __future__ import annotations

import os
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fakes_connection import FakeRemoteHost
from support.local_bash_host import LocalBashRemoteHost

from perturbation_ui.backend.riser.bringup_driver import SshBringupDriver
from perturbation_ui.backend.riser.connection_ports import (
    BringupSpec,
    RemoteCommandFailed,
    RemoteResult,
)
from perturbation_ui.backend.riser.ports import RiserError
from perturbation_ui.backend.riser.remote_bringup import (
    EthercatRecipe,
    parse_status,
    render_start_script,
)

# ---------------------------------------------------------------- pure tests


def test_start_sends_exact_script_and_parses_status() -> None:
    spec, recipe = BringupSpec(), EthercatRecipe()
    host = FakeRemoteHost({"": RemoteResult(0, "STATE=started\nPID=42\n")})
    status = SshBringupDriver(host).start(spec, recipe)
    assert host.scripts == [render_start_script(spec, recipe)]
    assert status == parse_status("STATE=started\nPID=42\n")
    assert status.pid == 42


def test_default_spec_reaches_host_inhibited() -> None:
    host = FakeRemoteHost({"": RemoteResult(0, "STATE=started\nPID=1\n")})
    SshBringupDriver(host).start(BringupSpec(), EthercatRecipe())
    assert "commissioning_disabled:=1" in host.scripts[0]
    assert "commissioning_disabled:=0" not in host.scripts[0]


def test_invalid_spec_raises_before_host_run() -> None:
    host = FakeRemoteHost()
    with pytest.raises(RiserError):
        SshBringupDriver(host).start(BringupSpec(enabled_axes=()), EthercatRecipe())
    assert host.scripts == []


def test_nonzero_exit_raises_with_last_20_lines() -> None:
    out = "\n".join(f"line{i}" for i in range(40))
    host = FakeRemoteHost({"": RemoteResult(3, out, "boom")})
    with pytest.raises(RemoteCommandFailed) as err:
        SshBringupDriver(host).status()
    text = str(err.value)
    assert "line39" in text and "boom" in text and "line5\n" not in text


def test_unparsable_stdout_raises_remote_command_failed() -> None:
    host = FakeRemoteHost({"": RemoteResult(0, "garbage\n")})
    with pytest.raises(RemoteCommandFailed):
        SshBringupDriver(host).status()


def test_tail_returns_tuple_of_lines() -> None:
    host = FakeRemoteHost({"": RemoteResult(0, "a\nb\nc\n")})
    assert SshBringupDriver(host).tail(200) == ("a", "b", "c")


def test_stop_script_timeout_covers_int_term_and_margin() -> None:
    host = FakeRemoteHost({"": RemoteResult(0, "STATE=stopped\n")})
    SshBringupDriver(host, int_timeout_s=5, term_timeout_s=3).stop()
    assert host.calls[0] == ("run", 5 + 3 + 15)


def test_no_shell_true_in_driver() -> None:
    import perturbation_ui.backend.riser.bringup_driver as mod

    assert "shell=True" not in open(mod.__file__, encoding="utf-8").read()



# ------------------------------------------------- real-process Linux tests

SHIMS = Path(__file__).parent / "support" / "fake_ros2"
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs Linux bash/setsid//proc")


class Env:
    def __init__(self, root: Path) -> None:
        self.home = root / "home"
        self.home.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        for name in ("ros2", "ros2_control_node"):
            dest = self.bin / name
            shutil.copyfile(SHIMS / name, dest)
            dest.chmod(dest.stat().st_mode | stat.S_IXUSR)
        self.ros_setup = root / "ros_setup.bash"
        self.ros_setup.write_text("")
        self.ws_setup = root / "ws_setup.bash"
        self.ws_setup.write_text("")
        self.state = self.home / ".local" / "state" / "expmaster-ui"
        self.args = self.home / "ros2_args.txt"
        self.extra: list = []
        self.foreign: list[subprocess.Popen] = []

    def spec(self, **kw) -> BringupSpec:
        return BringupSpec(ros_setup=str(self.ros_setup), workspace_setup=str(self.ws_setup), **kw)

    def driver(self, env: dict[str, str] | None = None, **kw) -> SshBringupDriver:
        host = LocalBashRemoteHost(str(self.home), str(self.bin), env)
        kw.setdefault("int_timeout_s", 1)
        kw.setdefault("term_timeout_s", 1)
        kw.setdefault("script_timeout_s", 30)
        return SshBringupDriver(host, **kw)

    def pidfile_pid(self) -> int | None:
        try:
            return int((self.state / "bringup.pid").read_text().split()[0])
        except (OSError, ValueError, IndexError):
            return None

    def cleanup(self) -> None:
        pid = self.pidfile_pid()
        if pid:
            try:
                os.killpg(pid, signal.SIGKILL)  # test-side only; production never SIGKILLs
            except OSError:
                pass
        for proc in self.foreign + self.extra:
            if proc.poll() is None:
                proc.kill()
            proc.wait()


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.cleanup()


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def wait_dead(pid: int, timeout: float = 5.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return False


@pytest.mark.standin
@linux_only
def test_start_detached_session_args_and_ros_home(env) -> None:
    status = env.driver().start(env.spec(), EthercatRecipe())
    assert status.state == "started" and status.pid
    args = env.args.read_text()
    assert "commissioning_disabled:=1" in args and "backend:=ethercat" in args
    stat_fields = Path(f"/proc/{status.pid}/stat").read_text().rsplit(") ", 1)[1].split()
    assert int(stat_fields[3]) == status.pid  # session id == pid (setsid)
    environ = Path(f"/proc/{status.pid}/environ").read_bytes().split(b"\0")
    assert f"ROS_HOME={env.home}/.local/state/expmaster-ui/ros_home".encode() in environ


@pytest.mark.standin
@linux_only
def test_bringup_survives_and_new_driver_reattaches(env) -> None:
    started = env.driver().start(env.spec(), EthercatRecipe())
    assert alive(started.pid)
    status = env.driver().status()  # a brand-new driver instance
    assert status.state == "running" and status.pid == started.pid
    assert status.commissioning_disabled is True


@pytest.mark.standin
@linux_only
def test_second_start_returns_running_without_second_process(env) -> None:
    first = env.driver().start(env.spec(), EthercatRecipe())
    second = env.driver().start(env.spec(), EthercatRecipe())
    assert second.state == "running" and second.pid == first.pid


@pytest.mark.standin
@linux_only
def test_concurrent_start_returns_busy(env) -> None:
    import fcntl

    env.state.mkdir(parents=True)
    with open(env.state / "start.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        status = env.driver().start(env.spec(), EthercatRecipe())
    assert status.state == "busy"
    assert not env.args.exists()


@pytest.mark.standin
@linux_only
def test_stop_sends_sigint_and_removes_pidfile(env) -> None:
    started = env.driver().start(env.spec(), EthercatRecipe())
    status = env.driver().stop()
    assert status.state == "stopped"
    assert wait_dead(started.pid)
    assert "SIGINT" in (env.state / "bringup.log").read_text()
    assert not (env.state / "bringup.pid").exists()


@pytest.mark.standin
@linux_only
def test_stop_escalates_to_sigterm_when_int_ignored(env) -> None:
    drv = env.driver({"FAKE_ROS2_IGNORE_INT": "1"})
    started = drv.start(env.spec(), EthercatRecipe())
    assert drv.stop().state == "stopped"
    assert wait_dead(started.pid)
    assert "SIGTERM" in (env.state / "bringup.log").read_text()


@pytest.mark.standin
@linux_only
def test_stop_reports_stuck_without_sigkill(env) -> None:
    drv = env.driver({"FAKE_ROS2_IGNORE_INT": "1", "FAKE_ROS2_IGNORE_TERM": "1"})
    started = drv.start(env.spec(), EthercatRecipe())
    status = drv.stop()
    assert status.state == "stuck" and status.pid == started.pid
    assert alive(started.pid)


@pytest.mark.standin
@linux_only
def test_reused_pid_is_not_ours_and_untouched(env) -> None:
    other = subprocess.Popen(["sleep", "60"])
    env.extra.append(other)
    env.state.mkdir(parents=True)
    (env.state / "bringup.pid").write_text(f"{other.pid} 1\n")
    status = env.driver().status()
    assert status.state == "stopped"
    assert not (env.state / "bringup.pid").exists()
    assert env.driver().stop().state == "stopped"
    assert alive(other.pid)


def _foreign(env) -> subprocess.Popen:
    proc = subprocess.Popen(["bash", str(env.bin / "ros2_control_node")])
    env.foreign.append(proc)
    time.sleep(0.5)
    return proc


@pytest.mark.standin
@linux_only
def test_foreign_launch_reported_refused_and_never_signalled(env) -> None:
    proc = _foreign(env)
    drv = env.driver()
    status = drv.status()
    assert status.state == "foreign" and status.foreign_count >= 1
    assert drv.start(env.spec(), EthercatRecipe()).state == "foreign"
    assert not env.args.exists()
    assert drv.stop().state == "stopped"
    assert proc.poll() is None


@pytest.mark.standin
@linux_only
def test_workspace_missing_launches_nothing(env) -> None:
    missing = env.ws_setup.parent / "nope" / "setup.bash"
    spec = BringupSpec(ros_setup=str(env.ros_setup), workspace_setup=str(missing))
    status = env.driver().start(spec, EthercatRecipe())
    assert status.state == "workspace_missing" and status.detail == str(missing)
    assert not env.args.exists() and env.pidfile_pid() is None


@pytest.mark.standin
@linux_only
def test_spawner_lock_held_refused_quickly_then_succeeds(env) -> None:
    locks = env.state / "ros_home" / "locks"
    locks.mkdir(parents=True)
    code = (
        "import fcntl,sys\n"
        "f=open(sys.argv[1],'a'); fcntl.flock(f, fcntl.LOCK_EX)\n"
        "print('ready', flush=True); sys.stdin.read()\n"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", code, str(locks / "ros2-control-controller-spawner.lock")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    env.extra.append(holder)
    assert holder.stdout.readline().strip() == "ready"
    t0 = time.time()
    status = env.driver().start(env.spec(), EthercatRecipe())
    assert time.time() - t0 < 5
    assert status.state == "spawner_lock_held"
    assert not env.args.exists() and env.pidfile_pid() is None
    holder.stdin.close()
    holder.wait(timeout=5)
    assert env.driver().start(env.spec(), EthercatRecipe()).state == "started"


@pytest.mark.standin
@linux_only
def test_tail_returns_last_log_lines(env) -> None:
    drv = env.driver()
    drv.start(env.spec(), EthercatRecipe())
    lines = drv.tail(5)
    assert "fake ros2 started" in lines and len(lines) <= 5


@pytest.mark.standin
@linux_only
def test_non_default_spec_renders_commissioning_zero(env) -> None:
    drv = env.driver()
    drv.start(env.spec(commissioning_disabled=False), EthercatRecipe())
    assert "commissioning_disabled:=0" in env.args.read_text()
    assert drv.status().commissioning_disabled is False
