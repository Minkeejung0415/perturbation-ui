import io
import subprocess
import pytest
from perturbation_ui.backend.riser.process_port import SubprocessProcessPort
from perturbation_ui.backend.riser.ports import RiserError
from perturbation_ui.backend.riser.settings import RiserSettings


class Process:
    pid = 123
    def __init__(self):
        self.stdout = io.StringIO("".join(f"line {n}\n" for n in range(2100)) + "Listening for topics\n")
        self.code = None
    def poll(self):
        return self.code
    def wait(self, timeout=None):
        if self.code is None:
            raise subprocess.TimeoutExpired("fake", timeout)
        return self.code


def port(process=None, kill=None, run=None):
    p = process or Process()
    calls = []
    def popen(argv, **kwargs):
        calls.append((argv, kwargs))
        return p
    obj = SubprocessProcessPort(RiserSettings(), popen=popen, killpg=kill or (lambda *a: None),
        getpgid=lambda pid: pid, signals=(2, 15, 9), run=run or subprocess.run)
    return obj, p, calls


def test_start_and_output_ring():
    obj, process, calls = port()
    handle = obj.start("bag", ["fake", "arg"], {"PATH": "/bin"})
    handle._reader.join(1)
    assert len(handle.output_tail(3000)) == 2000
    assert handle.output_tail(1) == ("Listening for topics",)
    assert handle.wait_for_output("Listening", .1)
    assert not handle.wait_for_output("never", .01)
    argv, kwargs = calls[0]
    assert argv == ["fake", "arg"] and kwargs["start_new_session"] is True
    assert kwargs["stdout"] == subprocess.PIPE and kwargs["stderr"] == subprocess.STDOUT
    assert kwargs["text"] and kwargs["bufsize"] == 1 and "shell" not in kwargs
    process.code = 0
    assert obj.stop(handle) == 0


def test_escalation_and_ownership():
    sent = []
    obj, process, _ = port(kill=lambda group, sig: sent.append((group, sig)))
    handle = obj.start("launch", ["fake"], {})
    assert obj.stop(handle, sigint_grace_s=0, sigterm_grace_s=0) is None
    assert sent == [(123, 2), (123, 15), (123, 9)]
    other, _, _ = port()
    with pytest.raises(RiserError, match="this UI did not start"):
        other.stop(handle)


def test_exited_leader_group_swept_once(monkeypatch):
    # A launch can exit on its own (required spawner died) leaving `gz sim`
    # alive in its group; stop() must still clean the group, exactly once.
    sent = []
    obj, process, _ = port(kill=lambda *args: sent.append(args))
    monkeypatch.setattr("perturbation_ui.backend.riser.process_port.time.sleep", lambda s: None)
    handle = obj.start("test", ["fake"], {})
    process.code = 3
    assert obj.stop(handle) == 3
    assert sent == [(123, 15), (123, 9)]
    assert obj.stop(handle) == 3 and sent == [(123, 15), (123, 9)]


def test_exited_leader_empty_group_is_clean(monkeypatch):
    sent = []
    def kill(group, sig):
        sent.append(sig)
        raise ProcessLookupError
    obj, process, _ = port(kill=kill)
    handle = obj.start("test", ["fake"], {})
    process.code = 0
    assert obj.stop(handle) == 0 and sent == [15]


def test_run_timeout():
    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 1)
    obj, _, _ = port(run=run)
    with pytest.raises(RiserError, match="fake"):
        obj.run(["fake", "arg"], {}, 1)


def test_environment_cached_and_failure():
    calls = []
    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"PATH=/test\0A=x=y\0")
    obj, _, _ = port(run=run)
    assert obj.ros_env()["A"] == "x=y"
    assert obj.ros_env()["PATH"] == "/test" and len(calls) == 1
    obj, _, _ = port(run=lambda *a, **k: subprocess.CompletedProcess(a[0], 1, b"missing setup"))
    with pytest.raises(RiserError, match="missing setup"):
        obj.ros_env()


def test_linux_required():
    obj = SubprocessProcessPort(RiserSettings(), killpg=None)
    with pytest.raises(RiserError, match="Linux"):
        obj.start("fake", ["fake"], {})


@pytest.mark.parametrize("prefixes, reuse", [
    ("/target/install/riser_bringup", True),
    ("/target/install", True),
    ("/other/install:/target/install", False),
    ("", False),
])
def test_reuses_only_matching_ros_overlay(monkeypatch, prefixes, reuse):
    from perturbation_ui.backend.riser import process_port

    monkeypatch.setenv("ROS_DISTRO", "jazzy")
    monkeypatch.setenv("AMENT_PREFIX_PATH", prefixes.replace(":", process_port.os.pathsep))
    monkeypatch.setattr(process_port.os.path, "isfile", lambda path: True)
    calls = []

    def run(argv, **kwargs):
        calls.append(kwargs["timeout"])
        return subprocess.CompletedProcess(argv, 0, b"FALLBACK=yes\0")

    settings = RiserSettings.from_environ({
        "EXPMASTER_RISER_WS": "/target/install/setup.bash",
        "EXPMASTER_RISER_ROS_SETUP_TIMEOUT_S": "150",
    })
    port = SubprocessProcessPort(settings, run=run)
    monkeypatch.setattr(port, "which", lambda executable, env: "/opt/ros/jazzy/bin/ros2")
    assert ("FALLBACK" not in port.ros_env()) == reuse
    assert port.ros_env()["PYTHONUNBUFFERED"] == "1"
    assert calls == ([] if reuse else [150])
