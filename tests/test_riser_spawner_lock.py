import subprocess
import sys
import textwrap

import pytest

from perturbation_ui.backend.riser.commands import apply_ros_env_overrides
from perturbation_ui.backend.riser.ports import RiserError
from perturbation_ui.backend.riser.settings import (
    BackendKind, KIND_PROFILES, RiserSettings, effective_ros_home,
)
from perturbation_ui.backend.riser.spawner_lock import (
    SPAWNER_WAIT_MARKERS, SpawnerLockError, spawner_lock_held, spawner_lock_message, spawner_lock_path,
)
from perturbation_ui.backend.riser import bringup
from perturbation_ui.backend.riser import service as riser_service


def test_dev_launch_checks_spawner_lock_before_loading_ros(monkeypatch):
    from types import SimpleNamespace

    def refuse(env):
        assert env["ROS_HOME"] == "/tmp/riser-test-ros"
        raise SpawnerLockError("controller spawner lock held")

    monkeypatch.setattr(riser_service, "check_spawner_lock_free", refuse)
    session = SimpleNamespace(settings=RiserSettings(ros_home="/tmp/riser-test-ros"))
    with pytest.raises(SpawnerLockError, match="controller spawner lock"):
        riser_service.RiserService._connect_dev(session, launch=True)


def test_lock_path():
    assert spawner_lock_path("/x") == "/x/locks/ros2-control-controller-spawner.lock"


@pytest.mark.skipif(sys.platform != "linux", reason="flock probe is Linux-only")
def test_lock_held_by_other_process(tmp_path):
    (tmp_path / "locks").mkdir()
    assert not spawner_lock_held(str(tmp_path))  # missing file
    lock = tmp_path / "locks" / "ros2-control-controller-spawner.lock"
    lock.write_text("")
    assert not spawner_lock_held(str(tmp_path))  # unlocked
    code = textwrap.dedent("""
        import fcntl, sys
        fd = open(sys.argv[1], "w")
        fcntl.flock(fd, fcntl.LOCK_EX)
        print("held", flush=True)
        sys.stdin.readline()
    """)
    holder = subprocess.Popen([sys.executable, "-c", code, str(lock)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert spawner_lock_held(str(tmp_path))
    finally:
        holder.stdin.write("\n")
        holder.stdin.close()
        holder.wait(10)
    assert not spawner_lock_held(str(tmp_path))


@pytest.mark.skipif(sys.platform == "linux", reason="non-Linux behaviour")
def test_lock_probe_false_without_fcntl(tmp_path):
    assert spawner_lock_held(str(tmp_path)) is False


def test_effective_ros_home_default_and_override():
    home = effective_ros_home(RiserSettings())
    assert home.replace("\\", "/").endswith(".cache/expmaster/riser/ros_home")
    s = RiserSettings.from_environ({"EXPMASTER_RISER_ROS_HOME": "/srv/rh"})
    assert effective_ros_home(s) == "/srv/rh"
    for bad in ("rel/path", "/a/../b", "/a//b"):
        with pytest.raises(ValueError):
            RiserSettings.from_environ({"EXPMASTER_RISER_ROS_HOME": bad})


def test_overrides_set_ros_home():
    assert apply_ros_env_overrides({}, ros_home="/a/ros_home")["ROS_HOME"] == "/a/ros_home"


class Ros:
    def controller_manager_available(self):
        return False


class Proc:
    def __init__(self):
        self.started = []

    def start(self, name, argv, env):
        self.started.append(name)
        return object()


def test_start_launch_refuses_when_lock_held():
    proc = Proc()
    env = {"ROS_HOME": "/rh"}
    with pytest.raises(RiserError) as err:
        bringup.start_launch(Ros(), proc, env, "/m.yaml", lock_held=lambda home: True)
    assert str(err.value) == spawner_lock_message("/rh/locks/ros2-control-controller-spawner.lock")
    assert proc.started == []
    bringup.start_launch(Ros(), proc, env, "/m.yaml", lock_held=lambda home: False)
    assert proc.started == ["riser_launch"]


def test_start_kind_launch_refuses_when_lock_held():
    proc = Proc()
    profile = KIND_PROFILES[BackendKind.MOCK_BENCH]
    with pytest.raises(SpawnerLockError):
        bringup.start_kind_launch(Ros(), proc, {"ROS_HOME": "/rh"}, ["x"], profile=profile,
                                  lock_held=lambda home: True)
    assert proc.started == []
    # no ROS_HOME in env (e.g. attach-only flows): nothing to probe
    bringup.start_kind_launch(Ros(), proc, {}, ["x"], profile=profile, lock_held=lambda home: True)
    assert proc.started == ["riser_launch"]


class Handle:
    def __init__(self, tail):
        self.tail = tail

    def poll(self):
        return None

    def output_tail(self, n=3000):
        return self.tail


@pytest.mark.parametrize("marker", SPAWNER_WAIT_MARKERS)
def test_wait_ready_raises_immediately_on_lock_marker(marker):
    ros = Ros()
    handle = Handle((f"[spawner] {marker} ...",))
    settings = RiserSettings(launch_ready_s=1000.0)
    profile = KIND_PROFILES[BackendKind.MOCK_BENCH]
    with pytest.raises(SpawnerLockError, match="controller spawner lock"):
        bringup.wait_kind_ready(ros, profile, handle, settings=settings, sleep=lambda s: None)
    with pytest.raises(SpawnerLockError, match="controller spawner lock"):
        bringup.wait_launch_ready(ros, handle, settings=settings, sleep=lambda s: None)
